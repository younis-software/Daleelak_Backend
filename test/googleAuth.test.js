import test from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, randomUUID } from 'node:crypto';
import jwt from 'jsonwebtoken';
import express from 'express';
import { OAuth2Client } from 'google-auth-library';
import { verifyGoogleCredential } from '../src/googleAuthService.js';
import { hashPasswordResetCode } from '../src/passwordResetService.js';
import { hashPassword } from '../src/password.js';

const { privateKey, publicKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const audience = 'test.apps.googleusercontent.com';
const uid = randomUUID();
const identity = {
    aud: audience, iss: 'https://accounts.google.com', sub: uid, email_verified: true,
    email: uid + '@example.invalid', name: 'اسم اختبار', picture: 'https://lh3.googleusercontent.com/test',
};
function credential(overrides = {}) {
    return jwt.sign({ exp: Math.floor(Date.now() / 1000) + 600, ...identity, ...overrides },
        privateKey, { algorithm: 'RS256', keyid: 'fixture' });
}
function useTestIssuer(t) {
    const previous = process.env.GOOGLE_CLIENT_ID;
    process.env.GOOGLE_CLIENT_ID = audience;
    t.after(() => {
        if (previous === undefined) delete process.env.GOOGLE_CLIENT_ID;
        else process.env.GOOGLE_CLIENT_ID = previous;
    });
    // Only substitute the public certificate source. Google still verifies the JWT.
    t.mock.method(OAuth2Client.prototype, 'getFederatedSignonCertsAsync', async () => ({
        certs: { fixture: publicKey.export({ type: 'spki', format: 'pem' }) },
    }));
}

test('Google verifies signature, audience, issuer, expiry, subject and boolean verified email', async t => {
    useTestIssuer(t);
    const good = credential();
    assert.equal((await verifyGoogleCredential(good)).sub, uid);
    const tampered = good.split('.');
    tampered[1] = credential({ sub: 'different' }).split('.')[1];
    for (const invalid of [null, 'bad', tampered.join('.'), credential({ aud: 'other' }),
        credential({ iss: 'https://example.invalid' }), credential({ iss: 'googleapis.com' }), credential({ exp: Math.floor(Date.now()/1000) - 1 }),
        credential({ sub: '' }), credential({ email_verified: false }), credential({ email_verified: 'true' })]) {
        await assert.rejects(verifyGoogleCredential(invalid), { status: 401 });
    }
    delete process.env.GOOGLE_CLIENT_ID;
    await assert.rejects(verifyGoogleCredential(good), { status: 503 });
});

// Opt in only with a disposable local MySQL instance configured with the Daleelak schema.
test('Google and local HTTP sessions share users, roles, profile data and ban enforcement',
    { skip: process.env.GOOGLE_TEST_DB !== '1' }, async t => {
    assert.ok(['localhost', '127.0.0.1'].includes(process.env.DB_HOST));
    assert.ok(Number(process.env.DB_PORT) > 0 && Number(process.env.DB_PORT) !== 3306);
    useTestIssuer(t);
    const { default: db } = await import('../src/config/db.js');
    const { default: auth } = await import('../src/routes/auth.js');
    const { default: users } = await import('../src/routes/userRoutes.js');
    const app = express();
    app.use(express.json());
    app.use('/api/auth', auth);
    app.use('/api/users', users);
    const server = app.listen(0, '127.0.0.1');
    await new Promise(resolve => server.once('listening', resolve));
    const ownerEmail = 'owner-' + identity.email;
    const thirdParty = 'third-' + identity.email;
    const emails = [identity.email, ownerEmail, thirdParty];
    t.after(async () => {
        server.close();
        try { await db.query('DELETE FROM users WHERE email IN (?)', [emails]); }
        finally { await db.end(); }
    });
    async function api(path, body, status, token, method = 'POST') {
        const response = await fetch('http://127.0.0.1:' + server.address().port + '/api/' + path, {
            method, body: JSON.stringify(body),
            headers: { 'Content-Type': 'application/json', ...(token && { Authorization: 'Bearer ' + token }) },
        });
        assert.equal(response.status, status, path);
        return response.json();
    }
    const google = (payload, status = 200, extra = {}) => api('auth/google',
        { credential: credential(payload), intent: 'login', ...extra }, status);
    await api('auth/google', { credential: 'invalid' }, 401);
    await google({ email_verified: false }, 401);
    await google({ aud: 'wrong' }, 401);
    await google({}, 400, { intent: 'owner' });
    const [first, second] = await Promise.all([
        google({}, 200, { role: 'admin', name: 'spoof', email: ownerEmail, intent: 'register' }), google({}),
    ]);
    assert.equal(first.user.id, second.user.id);
    assert.equal(first.user.role, 'user');
    assert.equal(first.user.full_name, identity.name);
    assert.equal(first.user.email, identity.email);
    assert.equal(first.user.avatar_url, identity.picture);
    assert.equal(first.user.auth_provider, 'google');
    assert.ok(first.user.email_verified_at);
    assert.ok(!('password_hash' in first.user || 'google_id' in first.user));
    const [[row]] = await db.query('SELECT password_hash, display_name FROM users JOIN user_profiles USING (user_id) WHERE user_id=?', [first.user.id]);
    assert.equal(row.password_hash, null);
    assert.equal(row.display_name, identity.name);
    assert.deepEqual((await api('auth/me', undefined, 200, first.token, 'GET')).user, first.user);
    await api('auth/login', { email: identity.email, password: 'wrong' }, 401);
    const update = { new_password: 'new-pwd', confirm_new_password: 'new-pwd' };
    assert.match((await api('users/profile', update, 400, first.token, 'PUT')).message, /Google/);
    await google({ sub: 'other-' + uid }, 409);
    const resetCode = '428516';
    await db.query(
        `INSERT INTO password_reset_codes (user_id, code_hash, expires_at, last_sent_at)
         VALUES (?, ?, DATE_ADD(UTC_TIMESTAMP(3), INTERVAL 5 MINUTE), UTC_TIMESTAMP(3))`,
        [first.user.id, hashPasswordResetCode(process.env.SESSION_SECRET, first.user.id, resetCode)]);
    const reset = { email: identity.email, password: randomUUID() };
    await api('auth/password-reset/complete', { ...reset, code: resetCode }, 200);
    const afterReset = await api('auth/login', reset, 200);
    assert.equal(afterReset.user.auth_provider, 'both');
    assert.deepEqual((await google({})).user, afterReset.user);
    const password = randomUUID();
    const [owner] = await db.query(
        `INSERT INTO users (email, first_name, last_name, password_hash, email_verified_at, role, profile_image)
         VALUES (?, 'Local', 'Owner', ?, NOW(), 'owner', '/custom.jpg'), (?, 'Account', 'User', ?, NOW(), 'user', NULL)`,
        [ownerEmail, hashPassword(password), thirdParty, hashPassword(password)]);
    await db.query(`INSERT INTO owner_applications (user_id, phone, business_name, status, rejection_reason)
                    VALUES (?, '0790000000', 'Test Place', 'rejected', 'reason')`, [owner.insertId]);
    const ownerClaims = { sub: 'owner-' + uid, email: ownerEmail, hd: 'example.invalid' };
    const linked = await google(ownerClaims);
    assert.equal(linked.user.id, owner.insertId);
    assert.equal(linked.user.role, 'owner');
    assert.equal(linked.user.full_name, 'Local Owner');
    assert.equal(linked.user.profile_image, '/custom.jpg');
    assert.equal(linked.user.auth_provider, 'both');
    assert.equal(linked.user.ownerRequestStatus, 'rejected');
    assert.equal(linked.user.rejectionReason, 'reason');
    assert.deepEqual((await api('auth/login', { email: ownerEmail, password }, 200)).user, linked.user);
    assert.equal((await google({ ...ownerClaims, email: identity.email })).user.id, owner.insertId);
    await api('users/profile', { ...update, current_password: 'wrong' }, 403, linked.token, 'PUT');
    await api('users/profile', { ...update, current_password: password }, 200, linked.token, 'PUT');
    await db.query("UPDATE users SET status='suspended' WHERE user_id=?", [owner.insertId]);
    const banned = await google(ownerClaims, 403);
    assert.equal(banned.message, (await api('auth/login', { email: ownerEmail, password: update.new_password }, 403)).message);
    const external = { sub: 'external-' + uid, email: thirdParty };
    assert.equal((await google(external, 401)).code, 'LINK_PASSWORD_REQUIRED');
    await google(external, 401, { current_password: 'wrong' });
    assert.equal((await google(external, 200, { current_password: password })).user.auth_provider, 'both');
    await db.query('UPDATE users SET deleted_at=NOW() WHERE email=?', [thirdParty]);
    await google(external, 403);
});
