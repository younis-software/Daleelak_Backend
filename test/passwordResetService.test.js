import assert from 'node:assert/strict';
import test from 'node:test';
import {
    createPasswordResetService,
    hashPasswordResetCode,
} from '../src/passwordResetService.js';
import { verifyPassword } from '../src/password.js';

const secret = 'test-session-secret-that-is-long-enough-for-hmac';
const validUser = {
    user_id: 29,
    email: 'person@example.com',
    status: 'active',
    email_verified_at: new Date(),
};

function fakeDatabase(responses = {}) {
    const calls = [];
    const connection = {
        async beginTransaction() {
            calls.push({ sql: 'BEGIN' });
        },
        async query(sql, params = []) {
            calls.push({ sql, params });
            if (sql.includes('SELECT user_id, email, status')) return [responses.users || []];
            if (sql.includes('SELECT (last_sent_at')) return [responses.cooldownRows || []];
            if (sql.includes('SELECT code_hash, attempt_count')) return [responses.codeRows || []];
            if (sql.includes('INSERT INTO password_reset_codes')
                || sql.includes('UPDATE password_reset_codes')
                || sql.includes('DELETE FROM password_reset_codes')
                || sql.includes('UPDATE users SET password_hash')) {
                return [{ affectedRows: 1 }];
            }
            throw new Error('Unexpected query: ' + sql);
        },
        async commit() {
            calls.push({ sql: 'COMMIT' });
        },
        async rollback() {
            calls.push({ sql: 'ROLLBACK' });
        },
        release() {},
    };
    return { database: { getConnection: async () => connection }, calls };
}

function fakeMailer({ configured = true, failSending = false } = {}) {
    const sent = [];
    return {
        sent,
        assertConfigured() {
            if (!configured) throw new Error('SMTP missing');
        },
        async sendPasswordResetCode(email, code) {
            if (failSending) throw new Error('SMTP unavailable');
            sent.push({ email, code });
        },
    };
}

test('reset request stores an HMAC and sends a six-digit code for active verified accounts', async () => {
    const { database, calls } = fakeDatabase({ users: [validUser] });
    const mailer = fakeMailer();
    const service = createPasswordResetService({
        database, mailer, secretProvider: () => secret, codeGenerator: () => '004271',
    });

    const result = await service.requestCode(' PERSON@EXAMPLE.COM ');
    const insert = calls.find(call => call.sql.includes('INSERT INTO password_reset_codes'));

    assert.deepEqual(result, { sent: true });
    assert.deepEqual(mailer.sent, [{ email: validUser.email, code: '004271' }]);
    assert.equal(insert.params[1], hashPasswordResetCode(secret, validUser.user_id, '004271'));
    assert.notEqual(insert.params[1], mailer.sent[0].code);
});

test('reset request does not disclose unknown accounts or resend during the cooldown', async () => {
    const unknown = fakeDatabase();
    const unknownMailer = fakeMailer();
    const unknownService = createPasswordResetService({
        database: unknown.database, mailer: unknownMailer, secretProvider: () => secret,
    });
    assert.deepEqual(await unknownService.requestCode('missing@example.com'), { sent: false });
    assert.equal(unknownMailer.sent.length, 0);

    const coolingDown = fakeDatabase({
        users: [validUser],
        cooldownRows: [{ cooling_down: 1 }],
    });
    const coolingMailer = fakeMailer();
    const coolingService = createPasswordResetService({
        database: coolingDown.database, mailer: coolingMailer, secretProvider: () => secret,
    });
    assert.deepEqual(await coolingService.requestCode(validUser.email), { sent: false });
    assert.equal(coolingMailer.sent.length, 0);
});

test('incorrect codes count toward the attempt limit and the correct code verifies', async () => {
    const { database, calls } = fakeDatabase({
        users: [validUser],
        codeRows: [{
            code_hash: hashPasswordResetCode(secret, validUser.user_id, '004271'),
            attempt_count: 0,
            expired: 0,
        }],
    });
    const service = createPasswordResetService({ database, secretProvider: () => secret });

    await assert.rejects(service.verifyCode(validUser.email, '004272'), { status: 400 });
    assert.deepEqual(await service.verifyCode(validUser.email, '004271'), { valid: true });
    assert.ok(calls.some(call => call.sql.includes('attempt_count = attempt_count + 1')));
});

test('password reset hashes the new password and consumes the code', async () => {
    const { database, calls } = fakeDatabase({
        users: [validUser],
        codeRows: [{
            code_hash: hashPasswordResetCode(secret, validUser.user_id, '004271'),
            attempt_count: 0,
            expired: 0,
        }],
    });
    const service = createPasswordResetService({ database, secretProvider: () => secret });

    assert.deepEqual(await service.resetPassword(validUser.email, '004271', 'New-password-42'), { reset: true });
    const update = calls.find(call => call.sql.includes('UPDATE users SET password_hash'));
    assert.notEqual(update.params[0], 'New-password-42');
    assert.equal(verifyPassword('New-password-42', update.params[0]), true);
    assert.ok(calls.some(call => call.sql.includes('DELETE FROM password_reset_codes')));
});

test('password reset rejects short passwords before opening a database transaction', async () => {
    const { database, calls } = fakeDatabase({ users: [validUser] });
    const service = createPasswordResetService({ database, secretProvider: () => secret });

    await assert.rejects(service.resetPassword(validUser.email, '004271', 'short'), { status: 400 });
    assert.equal(calls.length, 0);
});
