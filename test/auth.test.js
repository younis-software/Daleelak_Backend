import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';
import { hashEmailVerificationCode } from '../src/emailVerificationService.js';
import { hashPasswordResetCode } from '../src/passwordResetService.js';
import { hashPassword } from '../src/password.js';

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
    'SELECT user_id, email, password_hash, role, status, email_verified_at FROM users WHERE email = ?',
    [email],
  );
  return rows;
}

async function createFixture({ name, email, password: accountPassword, status = 'active' }) {
  const [firstName, ...rest] = name.split(/\s+/);
  const [result] = await pool.query(
    `INSERT INTO users
     (first_name, last_name, email, email_verified_at, password_hash, phone, age, gender,
      profile_image, role, status, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, NULL, 25, 'female', '/uploads/profiles/default-avatar.png',
             'user', ?, NOW(), NOW())`,
    [
      firstName,
      rest.join(' '),
      email,
      status === 'active' ? new Date() : null,
      hashPassword(accountPassword),
      status,
    ],
  );
  const userId = String(result.insertId);
  ownedAccounts.set(email, userId);
  await pool.query(
    'INSERT INTO user_profiles (user_id, display_name, preferred_language) VALUES (?, ?, ?)',
    [userId, name, 'ar'],
  );
  return { userId, email, name, password: accountPassword };
}

function assertPublicUser(user, accountId, email, status = 'active') {
  assert.equal(String(user.user_id), String(accountId));
  assert.equal(user.email, email);
  assert.equal(user.role, 'user');
  assert.equal(user.status, status);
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

test('real HTTP authentication persists and verifies accounts', { timeout: 120000 }, async (t) => {
  t.after(async () => {
    try {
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
  const account = await createFixture({ name, email, password });
  const persisted = await lookupAccount(email);
  assert.equal(persisted.length, 1);
  assert.notEqual(persisted[0].password_hash, password);
  assert.match(persisted[0].password_hash, /^scrypt\$v1\$/);
  assert.ok(persisted[0].email_verified_at);

  let token;
  await t.test('email and display-name login authenticate the persisted account', async () => {
    for (const identifier of ['  ' + email.toUpperCase() + '  ', name]) {
      const login = await request('/api/auth/login', {
        method: 'POST', body: { identifier, password },
      });
      assert.equal(login.status, 200);
      assert.equal(login.body.mock, undefined);
      assert.equal(typeof login.body.token, 'string');
      token = login.body.token;
      assertPublicUser(login.body.user, account.userId, email);
      assert.equal(login.body.user.name, name);
      const me = await request('/api/auth/me', { token });
      assert.equal(me.status, 200);
      assertPublicUser(me.body.user, account.userId, email);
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
      const rejected = await request('/api/auth/register', { method: 'POST', body });
      assert.equal(rejected.status, 400);
      assert.equal((await lookupAccount(body.email)).length, 0);
      assert.equal(rejected.body.token, undefined);
    }
  });

  await t.test('duplicate email returns JSON 409 and preserves the original account', async () => {
    const duplicate = await request('/api/auth/register', {
      method: 'POST',
      body: { name, email, password: 'Different-password-42' },
    });
    assert.equal(duplicate.status, 409);
    const current = await lookupAccount(email);
    assert.equal(current.length, 1);
    assert.equal(String(current[0].user_id), account.userId);
    assert.equal(current[0].password_hash, persisted[0].password_hash);
    assert.equal(duplicate.body.token, undefined);
  });

  await t.test('pending accounts activate only after a valid email code', async () => {
    const pendingEmail = fixtureEmail('pending');
    const pending = await createFixture({
      name: 'Pending User ' + runId,
      email: pendingEmail,
      password: 'Pending-password-42',
      status: 'pending',
    });
    const code = '004271';
    const codeHash = hashEmailVerificationCode(process.env.SESSION_SECRET, pending.userId, code);
    await pool.query(
      `INSERT INTO email_verification_codes
       (user_id, code_hash, attempt_count, expires_at, last_sent_at)
       VALUES (?, ?, 0, DATE_ADD(UTC_TIMESTAMP(3), INTERVAL 10 MINUTE), UTC_TIMESTAMP(3))`,
      [pending.userId, codeHash],
    );

    const beforeVerification = await request('/api/auth/login', {
      method: 'POST', body: { identifier: pendingEmail, password: pending.password },
    });
    assert.equal(beforeVerification.status, 403);

    const verification = await request('/api/auth/verify-email', {
      method: 'POST', body: { email: pendingEmail, code },
    });
    assert.equal(verification.status, 200);
    assert.equal(typeof verification.body.token, 'string');
    assertPublicUser(verification.body.user, pending.userId, pendingEmail);
    assert.ok((await lookupAccount(pendingEmail))[0].email_verified_at);
  });

  await t.test('password reset verifies the code, changes the hash, and consumes the code', async () => {
    const resetAccount = await createFixture({
      name: 'Password Reset ' + runId,
      email: fixtureEmail('password-reset'),
      password: 'Old-password-42',
    });
    const code = '006314';
    await pool.query(
      `INSERT INTO password_reset_codes
       (user_id, code_hash, attempt_count, expires_at, last_sent_at)
       VALUES (?, ?, 0, DATE_ADD(UTC_TIMESTAMP(3), INTERVAL 10 MINUTE), UTC_TIMESTAMP(3))`,
      [resetAccount.userId, hashPasswordResetCode(process.env.SESSION_SECRET, resetAccount.userId, code)],
    );

    const verified = await request('/api/auth/password-reset/verify', {
      method: 'POST', body: { email: resetAccount.email, code },
    });
    assert.equal(verified.status, 200);
    assert.equal(verified.body.valid, true);

    const changed = await request('/api/auth/password-reset/complete', {
      method: 'POST', body: { email: resetAccount.email, code, password: 'New-password-42' },
    });
    assert.equal(changed.status, 200);
    assert.equal(changed.body.success, true);
    assert.equal((await pool.query('SELECT user_id FROM password_reset_codes WHERE user_id = ?', [resetAccount.userId]))[0].length, 0);

    const oldPassword = await request('/api/auth/login', {
      method: 'POST', body: { identifier: resetAccount.email, password: 'Old-password-42' },
    });
    const newPassword = await request('/api/auth/login', {
      method: 'POST', body: { identifier: resetAccount.email, password: 'New-password-42' },
    });
    assert.equal(oldPassword.status, 401);
    assert.equal(newPassword.status, 200);
  });

  await t.test('password reset request responds generically for an unknown email', async () => {
    const response = await request('/api/auth/password-reset/request', {
      method: 'POST',
      body: { email: fixtureEmail('password-reset-missing') },
    });

    assert.equal(response.status, 202);
    assert.match(response.body.message, /إذا كان البريد مرتبطًا بحساب نشط/);
  });

  await t.test('missing, tampered, expired and malformed sessions cannot access protected routes', async () => {
    assert.ok(token);
    const [payload, signature] = token.split('.');
    assert.equal(signature, createHmac('sha256', process.env.SESSION_SECRET).update(payload).digest('base64url'),
      'Issued tokens must use the persisted session secret');
    const changedSignature = (signature[0] === 'A' ? 'B' : 'A') + signature.slice(1);
    const rejectedTokens = [
      undefined,
      'local-mock:' + email,
      payload + '.' + changedSignature,
      token + '.extra',
      signSession({ userId: account.userId, expiresAt: Date.now() - 1000 }),
      signSession({ userId: account.userId }),
      signSession({ userId: account.userId, expiresAt: 'invalid-expiry' }),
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
    assertPublicUser(me.body.user, account.userId, email);
    assert.equal((await lookupAccount(email)).length, 1);
  });

  await t.test('unsupported password hash prefixes cannot authenticate', async () => {
    const originalHash = persisted[0].password_hash;
    try {
      await pool.query('UPDATE users SET password_hash = ? WHERE user_id = ? AND email = ?',
        [originalHash.replace(/^scrypt\$/, 'unsupported$'), account.userId, email]);
      const rejected = await request('/api/auth/login', {
        method: 'POST', body: { identifier: email, password },
      });
      assert.equal(rejected.status, 401);
      assert.equal(rejected.body.token, undefined);
    } finally {
      await pool.query('UPDATE users SET password_hash = ? WHERE user_id = ? AND email = ?',
        [originalHash, account.userId, email]);
    }
  });

  await t.test('ambiguous display names do not select an arbitrary account', async () => {
    const secondEmail = fixtureEmail('samename');
    await createFixture({ name, email: secondEmail, password: 'Second-fixture-password-42' });
    const ambiguous = await request('/api/auth/login', { method: 'POST', body: { identifier: name, password } });
    assert.equal(ambiguous.status, 401);
    assert.equal(ambiguous.body.token, undefined);
    const byEmail = await request('/api/auth/login', { method: 'POST', body: { identifier: email, password } });
    assert.equal(byEmail.status, 200);
    assertPublicUser(byEmail.body.user, account.userId, email);
  });
});
