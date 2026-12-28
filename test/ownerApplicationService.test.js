import assert from 'node:assert/strict';
import test from 'node:test';
import {
    createOwnerApplicationService,
    OwnerApplicationError,
} from '../src/ownerApplicationService.js';

function jpeg(byte = 0x11) {
    return { mimetype: 'image/jpeg', buffer: Buffer.from([0xff, 0xd8, 0xff, byte]) };
}

function fakeDatabase({ verified = true, role = 'user', sendEmail } = {}) {
    const calls = [];
    const state = {
        verified,
        role,
        applicationStatus: 'pending',
        notificationStatus: 'not_applicable',
        reason: null,
        attempts: 0,
    };

    async function query(sql, params = []) {
        calls.push({ sql, params });
        if (sql.includes('SELECT user_id, role, status, email_verified_at')) {
            return [[{
                user_id: 7,
                role: state.role,
                status: 'active',
                email_verified_at: state.verified ? new Date() : null,
            }]];
        }
        if (sql.includes('SELECT owner_application_id FROM owner_applications')) return [[]];
        if (sql.includes('INSERT INTO owner_applications')) return [{ insertId: 31 }];
        if (sql.includes('INSERT INTO owner_application_images') || sql.includes('INSERT INTO notifications')
            || sql.includes('INSERT INTO admin_activity_logs')) return [{ affectedRows: 1 }];
        if (sql.includes('SELECT oa.owner_application_id, oa.user_id, oa.status')) {
            return [[{
                owner_application_id: 31,
                user_id: 7,
                status: state.applicationStatus,
                email_verified_at: state.verified ? new Date() : null,
                role: state.role,
            }]];
        }
        if (sql.includes("UPDATE users SET role = 'owner'")) {
            state.role = 'owner';
            return [{ affectedRows: 1 }];
        }
        if (sql.includes('SET status = ?, rejection_reason = ?')) {
            state.applicationStatus = params[0];
            state.reason = params[1];
            state.notificationStatus = 'pending';
            return [{ affectedRows: 1 }];
        }
        if (sql.includes('SELECT first_name, email FROM users')) {
            return [[{ first_name: 'Applicant', email: 'applicant@example.com' }]];
        }
        if (sql.includes("SET notification_status = 'sending'")) {
            const canSend = ['pending', 'failed'].includes(state.notificationStatus);
            if (canSend) {
                state.notificationStatus = 'sending';
                state.attempts += 1;
            }
            return [{ affectedRows: canSend ? 1 : 0 }];
        }
        if (sql.includes('SELECT oa.status, oa.rejection_reason, u.email')) {
            return [[{
                status: state.applicationStatus,
                rejection_reason: state.reason,
                email: 'applicant@example.com',
                email_verified_at: state.verified ? new Date() : null,
            }]];
        }
        if (sql.includes("SET notification_status = 'sent'")) {
            state.notificationStatus = 'sent';
            return [{ affectedRows: 1 }];
        }
        if (sql.includes("SET notification_status = 'failed'")) {
            state.notificationStatus = 'failed';
            return [{ affectedRows: 1 }];
        }
        if (sql.includes('SELECT status, notification_status FROM owner_applications')) {
            return [[{ status: state.applicationStatus, notification_status: state.notificationStatus }]];
        }
        if (sql.includes('SELECT notification_status FROM owner_applications')) {
            return [[{ notification_status: state.notificationStatus }]];
        }
        throw new Error('Unexpected query: ' + sql);
    }

    const connection = {
        beginTransaction: async () => calls.push({ sql: 'BEGIN' }),
        query,
        commit: async () => calls.push({ sql: 'COMMIT' }),
        rollback: async () => calls.push({ sql: 'ROLLBACK' }),
        release: () => {},
    };

    const mailer = {
        async sendOwnerApplicationDecision(email, content) {
            if (sendEmail) await sendEmail(email, content);
        },
    };

    return {
        calls,
        state,
        database: { getConnection: async () => connection, query },
        mailer,
    };
}

test('submission requires verified active user and stores proof privately in the database', async () => {
    const fixture = fakeDatabase();
    const service = createOwnerApplicationService({
        database: fixture.database,
        mailer: fixture.mailer,
        logger: { error() {} },
    });

    const result = await service.submit(7, {
        phone: '0791234567',
        businessDescription: 'منشأة تقدم خدمات ترفيهية للزوار',
        images: [jpeg()],
    });

    assert.equal(result.status, 'pending');
    assert.equal(result.owner_application_id, 31);
    assert.ok(fixture.calls.some(call => call.sql.includes('INSERT INTO owner_application_images')
        && Buffer.isBuffer(call.params[2])));
    assert.ok(fixture.calls.some(call => call.sql.includes('INSERT INTO notifications')));
    assert.equal(fixture.calls.at(-1).sql, 'COMMIT');
});

test('unverified account cannot create an owner application', async () => {
    const fixture = fakeDatabase({ verified: false });
    const service = createOwnerApplicationService({ database: fixture.database, mailer: fixture.mailer });

    await assert.rejects(
        service.submit(7, {
            phone: '0791234567',
            businessDescription: 'منشأة تقدم خدمات ترفيهية للزوار',
            images: [jpeg()],
        }),
        error => error instanceof OwnerApplicationError && error.status === 403,
    );
    assert.equal(fixture.calls.some(call => call.sql.includes('INSERT INTO owner_applications')), false);
    assert.equal(fixture.calls.at(-1).sql, 'ROLLBACK');
});

test('approval grants owner role and sends approval email', async () => {
    let delivered;
    const fixture = fakeDatabase({
        sendEmail: async (email, content) => { delivered = { email, content }; },
    });
    const service = createOwnerApplicationService({
        database: fixture.database,
        mailer: fixture.mailer,
        logger: { error() {} },
    });

    const result = await service.decide(31, 2, 'approved');

    assert.equal(fixture.state.role, 'owner');
    assert.equal(fixture.state.applicationStatus, 'approved');
    assert.equal(result.emailStatus, 'sent');
    assert.deepEqual(delivered, {
        email: 'applicant@example.com',
        content: { decision: 'approved', rejectionReason: null },
    });
});

test('rejection requires a reason and emails the reason without granting owner role', async () => {
    const fixture = fakeDatabase();
    const service = createOwnerApplicationService({
        database: fixture.database,
        mailer: fixture.mailer,
        logger: { error() {} },
    });

    await assert.rejects(service.decide(31, 2, 'rejected', '  '), { status: 400 });
    const result = await service.decide(31, 2, 'rejected', 'إثبات الملكية غير واضح');

    assert.equal(fixture.state.role, 'user');
    assert.equal(fixture.state.applicationStatus, 'rejected');
    assert.equal(fixture.state.reason, 'إثبات الملكية غير واضح');
    assert.equal(result.emailStatus, 'sent');
});

test('failed decision email can be retried and records delivery state', async () => {
    let shouldFail = true;
    const fixture = fakeDatabase({
        sendEmail: async () => {
            if (shouldFail) throw Object.assign(new Error('SMTP failed'), { code: 'ECONNECTION' });
        },
    });
    const service = createOwnerApplicationService({
        database: fixture.database,
        mailer: fixture.mailer,
        logger: { error() {} },
    });

    const decision = await service.decide(31, 2, 'approved');
    assert.equal(decision.emailStatus, 'failed');
    assert.equal(fixture.state.notificationStatus, 'failed');

    shouldFail = false;
    const retried = await service.retryDecisionEmail(31);
    assert.equal(retried.emailStatus, 'sent');
    assert.equal(fixture.state.notificationStatus, 'sent');
    assert.equal(fixture.state.attempts, 2);
});

test('invalid image content and phone are rejected before database access', async () => {
    const fixture = fakeDatabase();
    const service = createOwnerApplicationService({ database: fixture.database, mailer: fixture.mailer });

    await assert.rejects(
        service.submit(7, {
            phone: '123',
            businessDescription: 'منشأة تقدم خدمات ترفيهية للزوار',
            images: [jpeg()],
        }),
        { status: 400 },
    );
    await assert.rejects(
        service.submit(7, {
            phone: '0791234567',
            businessDescription: 'منشأة تقدم خدمات ترفيهية للزوار',
            images: [{ ...jpeg(), buffer: Buffer.from('not an image') }],
        }),
        { status: 400 },
    );
    assert.equal(fixture.calls.length, 0);
});
