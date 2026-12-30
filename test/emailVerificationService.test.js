import assert from 'node:assert/strict';
import test from 'node:test';
import {
    createEmailVerificationService,
    EmailVerificationError,
    hashEmailVerificationCode,
} from '../src/emailVerificationService.js';

const secret = 'test-session-secret-that-is-long-enough-for-hmac';

function fakeDatabase(responses = {}) {
    const calls = [];
    const connection = {
        async beginTransaction() {
            calls.push({ sql: 'BEGIN' });
        },
        async query(sql, params = []) {
            calls.push({ sql, params });
            if (sql.includes('SELECT user_id FROM users WHERE email')) return [responses.existing || []];
            if (sql.includes('INSERT INTO owner_applications')) return [{ insertId: 21 }];
            if (sql.includes('INSERT INTO owner_application_images')) {
                if (responses.proofFailure) throw new Error('Proof storage failed');
                return [{ affectedRows: 1 }];
            }
            if (sql.includes('INSERT INTO notifications')) return [{ affectedRows: 1 }];
            if (sql.includes('INSERT INTO users')) return [{ insertId: 19 }];
            if (sql.includes('SELECT user_id, first_name')) return [responses.userRows || []];
            if (sql.includes('SELECT code_hash, attempt_count')) return [responses.codeRows || []];
            if (sql.includes('SELECT user_id, email, status')) return [responses.pendingUsers || []];
            if (sql.includes('SELECT (last_sent_at')) return [responses.cooldownRows || []];
            if (sql.includes('UPDATE users SET status')) return [{ affectedRows: 1 }];
            if (sql.includes('UPDATE email_verification_codes')) return [{ affectedRows: 1 }];
            if (sql.includes('INSERT INTO user_profiles')
                || sql.includes('INSERT INTO email_verification_codes')
                || sql.includes('DELETE FROM email_verification_codes')) return [{ affectedRows: 1 }];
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
        async sendVerificationCode(email, code) {
            if (failSending) throw new Error('SMTP unavailable');
            sent.push({ email, code });
        },
    };
}

test('registration stores only an HMAC of a six-digit code and keeps the account pending', async () => {
    const { database, calls } = fakeDatabase();
    const mailer = fakeMailer();
    const service = createEmailVerificationService({
        database, mailer, secretProvider: () => secret, codeGenerator: () => '004271',
    });

    const result = await service.registerPendingUser({
        firstName: 'Test',
        lastName: 'User',
        email: ' TEST@EXAMPLE.COM ',
        passwordHash: 'scrypt$v1$test$hash',
        phone: null,
        age: 25,
        gender: 'female',
        displayName: 'Test User',
    });
    const insert = calls.find(call => call.sql.includes('INSERT INTO email_verification_codes'));

    assert.deepEqual(result, { email: 'test@example.com', userId: 19 });
    assert.equal(mailer.sent[0].code, '004271');
    assert.equal(insert.params[1], hashEmailVerificationCode(secret, 19, '004271'));
    assert.notEqual(insert.params[1], mailer.sent[0].code);
    assert.match(calls.find(call => call.sql.includes('INSERT INTO users')).sql, /'user', 'pending'/);
    assert.equal(calls.at(-1).sql, 'COMMIT');
});

test('owner account, application and private proof are atomic before sending a code', async () => {
    for (const proofFailure of [false, true]) {
        const { database, calls } = fakeDatabase({ proofFailure });
        const mailer = fakeMailer();
        const service = createEmailVerificationService({ database, mailer, secretProvider: () => secret });
        const registration = service.registerPendingUser({
            firstName: 'Test', lastName: 'Owner', email: 'owner@example.invalid', passwordHash: 'test',
            displayName: 'Test Owner', ownerRequest: {
                businessName: 'مقهى', phone: '0791234567',
                images: [{ mimetype: 'image/jpeg', buffer: Buffer.from([255, 216, 255, 217]) }],
            },
        });
        if (proofFailure) await assert.rejects(registration, /Proof storage failed/);
        else await registration;
        assert.equal(calls.at(-1).sql, proofFailure ? 'ROLLBACK' : 'COMMIT');
        assert.equal(mailer.sent.length, proofFailure ? 0 : 1);
        assert.deepEqual(calls.find(c => c.sql.includes('INSERT INTO owner_applications')).params,
            [19, '0791234567', 'مقهى', null]);
        assert.equal(calls.find(c => c.sql.includes('INSERT INTO owner_application_images')).params[0], 21);
    }
});

test('registration does not insert an account when SMTP is not configured', async () => {
    const { database, calls } = fakeDatabase();
    const service = createEmailVerificationService({
        database,
        mailer: fakeMailer({ configured: false }),
        secretProvider: () => secret,
        codeGenerator: () => '004271',
    });

    await assert.rejects(
        service.registerPendingUser({
            firstName: 'Test', lastName: 'User', email: 'test@example.com',
            passwordHash: 'hash', phone: null, age: null, gender: null, displayName: 'Test User',
        }),
        { status: 503 },
    );
    assert.ok(calls.some(call => call.sql.includes('SELECT user_id FROM users WHERE email')));
    assert.equal(calls.some(call => call.sql.includes('INSERT INTO users')), false);
    assert.equal(calls.at(-1).sql, 'ROLLBACK');
});

test('a correct code activates the account and deletes the one-time code', async () => {
    const user = {
        user_id: 19, first_name: 'Test', last_name: 'User', email: 'test@example.com',
        phone: null, age: 25, gender: 'female', profile_image: null,
        role: 'user', status: 'pending', email_verified_at: null,
    };
    const { database, calls } = fakeDatabase({
        userRows: [user],
        codeRows: [{
            code_hash: hashEmailVerificationCode(secret, 19, '004271'),
            attempt_count: 0,
            expired: 0,
        }],
    });
    const service = createEmailVerificationService({ database, mailer: fakeMailer(), secretProvider: () => secret });

    const verified = await service.verifyCode('TEST@example.com', '004271');

    assert.equal(verified.user_id, 19);
    assert.equal(verified.status, 'active');
    assert.ok(verified.email_verified_at);
    assert.ok(calls.some(call => call.sql.includes('UPDATE users SET status')));
    assert.ok(calls.some(call => call.sql.includes('DELETE FROM email_verification_codes')));
    assert.equal(calls.at(-1).sql, 'COMMIT');
});

test('wrong codes count toward the five-attempt limit without activating the account', async () => {
    const { database, calls } = fakeDatabase({
        userRows: [{
            user_id: 19, status: 'pending', email_verified_at: null,
        }],
        codeRows: [{
            code_hash: hashEmailVerificationCode(secret, 19, '004271'),
            attempt_count: 0,
            expired: 0,
        }],
    });
    const service = createEmailVerificationService({ database, mailer: fakeMailer(), secretProvider: () => secret });

    await assert.rejects(service.verifyCode('test@example.com', '004272'), { status: 400 });

    assert.ok(calls.some(call => call.sql.includes('attempt_count = attempt_count + 1')));
    assert.equal(calls.some(call => call.sql.includes('UPDATE users SET status')), false);
    assert.equal(calls.at(-1).sql, 'COMMIT');
});

test('resend cooldown prevents another message from being sent', async () => {
    const { database, calls } = fakeDatabase({
        pendingUsers: [{
            user_id: 19, email: 'test@example.com', status: 'pending', email_verified_at: null,
        }],
        cooldownRows: [{ cooling_down: 1 }],
    });
    const mailer = fakeMailer();
    const service = createEmailVerificationService({
        database, mailer, secretProvider: () => secret, codeGenerator: () => '004271',
    });

    const result = await service.resendCode('test@example.com');

    assert.deepEqual(result, { sent: false });
    assert.equal(mailer.sent.length, 0);
    assert.equal(calls.some(call => call.sql.includes('UPDATE email_verification_codes')), false);
    assert.equal(calls.at(-1).sql, 'COMMIT');
});

test('delivery failure is explicit after the pending account has been committed', async () => {
    const { database, calls } = fakeDatabase();
    const service = createEmailVerificationService({
        database,
        mailer: fakeMailer({ failSending: true }),
        secretProvider: () => secret,
        codeGenerator: () => '004271',
    });

    await assert.rejects(
        service.registerPendingUser({
            firstName: 'Test', lastName: 'User', email: 'test@example.com',
            passwordHash: 'hash', phone: null, age: null, gender: null, displayName: 'Test User',
        }),
        error => error instanceof EmailVerificationError
            && error.status === 503 && error.accountCreated && error.email === 'test@example.com',
    );
    assert.equal(calls.at(-1).sql, 'COMMIT');
});
