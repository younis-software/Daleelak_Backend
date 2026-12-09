import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';

dotenv.config({ path: fileURLToPath(new URL('../.env', import.meta.url)), quiet: true });
const apiBase = process.env.AUTH_TEST_BASE_URL || 'http://127.0.0.1:5020';
const runId = randomUUID().replaceAll('-', '');
const password = 'Integration-' + randomUUID();
const ownedAccounts = new Map();
const pool = mysql.createPool({
  host: process.env.DB_HOST,
  port: Number(process.env.DB_PORT || 3306),
  user: process.env.DB_USER,
  password: process.env.DB_PASSWORD,
  database: process.env.DB_NAME,
  connectionLimit: 2,
});

function fixtureEmail(label) {
  return 'auth-test-' + label + '-' + runId + '@example.invalid';
}

async function request(path, { method = 'GET', body, token } = {}) {
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = 'Bearer ' + token;
  const response = await fetch(apiBase + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  });
  assert.match(
    response.headers.get('content-type') || '',
    /^application\/json\b/i,
    method + ' ' + path + ' must return JSON, including errors',
  );
  return { status: response.status, body: await response.json() };
}

async function lookupAccount(email) {
  const [rows] = await pool.query(
    'SELECT user_id, email, password_hash, role, status FROM users WHERE email = ?',
    [email],
  );
  return rows;
}

async function registerFixture(payload) {
  // Verify ownership before making the request; never adopt or remove an existing user.
  const before = await lookupAccount(payload.email);
  if (!ownedAccounts.has(payload.email)) {
    assert.equal(before.length, 0, 'Generated fixture email must not exist before registration');
  }
  const response = await request('/api/auth/register', { method: 'POST', body: payload });
  const persisted = await lookupAccount(payload.email);
  if (before.length === 0 && persisted.length === 1) {
    ownedAccounts.set(payload.email, String(persisted[0].user_id));
  }
  return { ...response, persisted };
}

function assertPublicUser(user, accountId, email) {
  assert.equal(String(user.user_id), String(accountId));
  assert.equal(user.email, email);
  assert.equal(user.role, 'user');
  assert.equal(user.status, 'active');
  assert.equal(Object.hasOwn(user, 'password'), false);
  assert.equal(Object.hasOwn(user, 'password_hash'), false);
  assert.equal(user.is_mock, undefined);
}

function signSession(payload) {
  const secret = process.env.SESSION_SECRET;
  assert.ok(secret, 'Persist SESSION_SECRET in the backend .env before running auth tests');
  const encoded = Buffer.from(JSON.stringify(payload)).toString('base64url');
  return encoded + '.' + createHmac('sha256', secret).update(encoded).digest('base64url');
}

test('real HTTP authentication persists accounts and rejects invalid credentials', { timeout: 120000 }, async (t) => {
  t.after(async () => {
    try {
      // Both the generated email and captured ID must match; foreign-key cleanup
      // affects only profiles/favorites belonging to accounts created by this run.
      for (const [email, userId] of ownedAccounts) {
        await pool.query('DELETE FROM users WHERE user_id = ? AND email = ?', [userId, email]);
      }
    } finally {
      await pool.end();
    }
  });

  const health = await request('/api/health');
  assert.equal(health.status, 200);
  assert.equal(health.body.service, 'daleelak-backend');

  const name = 'Auth Integration ' + runId;
  const email = fixtureEmail('primary');
  const registration = await registerFixture({ name, email, password, role: 'admin' });
  assert.equal(registration.status, 201);
  assert.equal(registration.persisted.length, 1, 'Registration must create a real database row');
  const accountId = String(registration.persisted[0].user_id);
  const token = registration.body.token;
  assert.equal(typeof token, 'string');
  assert.ok(token.length > 20);
  assert.equal(token.startsWith('local-mock:'), false);
  assert.equal(registration.body.mock, undefined);
  assertPublicUser(registration.body.user, accountId, email);
  assert.equal(registration.body.user.name, name);
  assert.notEqual(registration.persisted[0].password_hash, password);
  assert.match(registration.persisted[0].password_hash, /^scrypt\$v1\$/);

  await t.test('registration stores the display name and ignores a requested admin role', async () => {
    const [profiles] = await pool.query(
      'SELECT display_name FROM user_profiles WHERE user_id = ?',
      [accountId],
    );
    assert.equal(profiles.length, 1);
    assert.equal(profiles[0].display_name, name);
    assert.equal(registration.persisted[0].role, 'user');
  });

  await t.test('email and display-name login authenticate the persisted account', async () => {
    for (const identifier of ['  ' + email.toUpperCase() + '  ', name]) {
      const login = await request('/api/auth/login', {
        method: 'POST', body: { identifier, password },
      });
      assert.equal(login.status, 200);
      assert.equal(login.body.mock, undefined);
      assert.equal(typeof login.body.token, 'string');
      assertPublicUser(login.body.user, accountId, email);
      const me = await request('/api/auth/me', { token: login.body.token });
      assert.equal(me.status, 200);
      assertPublicUser(me.body.user, accountId, email);
    }
  });

  await t.test('wrong password and unknown account return JSON 401 without fake sessions', async () => {
    for (const credentials of [
      { identifier: email, password: 'Definitely-wrong-password' },
      { identifier: fixtureEmail('missing'), password },
    ]) {
      const rejected = await request('/api/auth/login', { method: 'POST', body: credentials });
      assert.equal(rejected.status, 401);
      assert.equal(typeof rejected.body.message, 'string');
      assert.equal(rejected.body.token, undefined);
      assert.equal(rejected.body.user, undefined);
    }
  });

  await t.test('invalid login and registration fields return JSON 400', async () => {
    for (const body of [
      {}, { identifier: email }, { identifier: 123, password },
      { identifier: email, password: 123 }, { identifier: 'x'.repeat(256), password },
      { identifier: email, password: 'x'.repeat(129) },
    ]) {
      const rejected = await request('/api/auth/login', { method: 'POST', body });
      assert.equal(rejected.status, 400);
      assert.equal(rejected.body.token, undefined);
    }
    const invalidRegistrations = [
      { name: '', email: fixtureEmail('emptyname'), password },
      { name: 'Valid Name', email: fixtureEmail('shortpassword'), password: 'short' },
      { name: 'x'.repeat(101), email: fixtureEmail('longfirstname'), password },
      { name: 'Valid ' + 'x'.repeat(101), email: fixtureEmail('longlastname'), password },
    ];
    for (const body of invalidRegistrations) {
      const rejected = await registerFixture(body);
      assert.equal(rejected.status, 400);
      assert.equal(rejected.persisted.length, 0);
      assert.equal(rejected.body.token, undefined);
    }
  });

  await t.test('duplicate email returns JSON 409 and preserves the original account', async () => {
    const duplicate = await registerFixture({ name, email, password: 'Different-password-42' });
    assert.equal(duplicate.status, 409);
    assert.equal(duplicate.persisted.length, 1);
    assert.equal(String(duplicate.persisted[0].user_id), accountId);
    assert.equal(duplicate.persisted[0].password_hash, registration.persisted[0].password_hash);
    assert.equal(duplicate.body.token, undefined);
  });

  await t.test('missing, tampered, expired and malformed sessions cannot access protected routes', async () => {
    const [payload, signature] = token.split('.');
    assert.equal(signature, createHmac('sha256', process.env.SESSION_SECRET).update(payload).digest('base64url'),
      'Issued tokens must use the persisted session secret');
    const changedSignature = (signature[0] === 'A' ? 'B' : 'A') + signature.slice(1);
    const rejectedTokens = [
      undefined,
      'local-mock:' + email,
      payload + '.' + changedSignature,
      token + '.extra',
      signSession({ userId: accountId, expiresAt: Date.now() - 1000 }),
      signSession({ userId: accountId }),
      signSession({ userId: accountId, expiresAt: 'invalid-expiry' }),
    ];
    for (const invalidToken of rejectedTokens) {
      for (const path of ['/api/auth/me', '/api/favorites']) {
        const rejected = await request(path, { token: invalidToken });
        assert.equal(rejected.status, 401);
        assert.equal(rejected.body.user, undefined);
      }
    }
  });

  await t.test('authenticated favorites start empty and user identity remains persisted', async () => {
    const favorites = await request('/api/favorites', { token });
    assert.equal(favorites.status, 200);
    assert.deepEqual(favorites.body, []);
    const me = await request('/api/auth/me', { token });
    assert.equal(me.status, 200);
    assertPublicUser(me.body.user, accountId, email);
    assert.equal((await lookupAccount(email)).length, 1);
  });

  await t.test('unsupported password hash prefixes cannot authenticate', async () => {
    const originalHash = registration.persisted[0].password_hash;
    try {
      await pool.query('UPDATE users SET password_hash = ? WHERE user_id = ? AND email = ?',
        [originalHash.replace(/^scrypt\$/, 'unsupported$'), accountId, email]);
      const rejected = await request('/api/auth/login', {
        method: 'POST', body: { identifier: email, password },
      });
      assert.equal(rejected.status, 401);
      assert.equal(rejected.body.token, undefined);
    } finally {
      await pool.query('UPDATE users SET password_hash = ? WHERE user_id = ? AND email = ?',
        [originalHash, accountId, email]);
    }
  });

  await t.test('ambiguous display names do not select an arbitrary account', async () => {
    const secondEmail = fixtureEmail('samename');
    const second = await registerFixture({ name, email: secondEmail, password: 'Second-fixture-password-42' });
    assert.equal(second.status, 201);
    const ambiguous = await request('/api/auth/login', { method: 'POST', body: { identifier: name, password } });
    assert.equal(ambiguous.status, 401);
    assert.equal(ambiguous.body.token, undefined);
    const byEmail = await request('/api/auth/login', { method: 'POST', body: { identifier: email, password } });
    assert.equal(byEmail.status, 200);
    assertPublicUser(byEmail.body.user, accountId, email);
  });
});
