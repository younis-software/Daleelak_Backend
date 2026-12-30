import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';
import { hashPassword } from '../src/password.js';

dotenv.config({ path: fileURLToPath(new URL('../.env', import.meta.url)), quiet: true });
const apiBase = process.env.OWNER_TEST_BASE_URL || 'http://127.0.0.1:5021';
const runId = randomUUID().replaceAll('-', '');
const pool = mysql.createPool({
    host: process.env.DB_HOST,
    port: Number(process.env.DB_PORT || 3306),
    user: process.env.DB_USER,
    password: process.env.DB_PASSWORD,
    database: process.env.DB_NAME,
    connectionLimit: 2,
});
const accounts = [];
let adminId;
let adminToken;

function signSession(userId) {
    const encoded = Buffer.from(JSON.stringify({
        userId: String(userId),
        expiresAt: Date.now() + 60 * 60 * 1000,
    })).toString('base64url');
    return encoded + '.' + createHmac('sha256', process.env.SESSION_SECRET).update(encoded).digest('base64url');
}

async function createAccount(label) {
    const email = `owner-test-${label}-${runId}@example.invalid`;
    const [result] = await pool.query(
        `INSERT INTO users
         (first_name, last_name, email, email_verified_at, password_hash, role, status, created_at, updated_at)
         VALUES ('Owner', 'Test', ?, NOW(), ?, 'user', 'active', NOW(), NOW())`,
        [email, hashPassword('Owner-test-password-42')],
    );
    const userId = String(result.insertId);
    accounts.push({ email, userId });
    await pool.query(
        'INSERT INTO user_profiles (user_id, display_name, preferred_language) VALUES (?, ?, ?)',
        [userId, `Owner Test ${label} ${runId}`, 'ar'],
    );
    return { email, userId, token: signSession(userId) };
}

async function request(path, { method = 'GET', token, body } = {}) {
    const headers = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    if (body && !(body instanceof FormData)) headers['Content-Type'] = 'application/json';
    const response = await fetch(apiBase + path, {
        method,
        headers,
        body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body),
        signal: AbortSignal.timeout(20000),
    });
    return { status: response.status, response, body: response.status === 204 ? null : await response.json() };
}

function applicationForm() {
    const form = new FormData();
    form.set('phone', '0791234567');
    form.set('businessDescription', 'مقهى يقدم خدمات ترفيهية للزوار في وسط المدينة');
    form.append('proofs', new Blob([Buffer.from([0xff, 0xd8, 0xff, 0xd9])], { type: 'image/jpeg' }), 'proof.jpg');
    return form;
}

test('owner application HTTP flow stores private evidence and protects approval decisions', {
    timeout: 120000,
}, async t => {
    t.after(async () => {
        try {
            if (adminId && accounts.length) {
                const userIds = accounts.map(account => account.userId);
                const [applications] = await pool.query(
                    'SELECT owner_application_id FROM owner_applications WHERE user_id IN (?)',
                    [userIds],
                );
                const applicationIds = applications.map(row => row.owner_application_id);
                if (applicationIds.length) {
                    await pool.query(
                        `DELETE FROM admin_activity_logs
                         WHERE admin_user_id = ? AND entity_type = 'owner_application' AND entity_id IN (?)`,
                        [adminId, applicationIds],
                    );
                }
                for (const account of accounts) {
                    await pool.query('DELETE FROM users WHERE user_id = ? AND email = ?', [account.userId, account.email]);
                }
            }
        } finally {
            await pool.end();
        }
    });

    const [admins] = await pool.query("SELECT user_id FROM users WHERE role = 'admin' AND status = 'active' LIMIT 1");
    assert.equal(admins.length, 1, 'An active admin fixture must exist');
    adminId = String(admins[0].user_id);
    adminToken = signSession(adminId);

    const applicant = await createAccount('approve');
    const submitted = await request('/api/owner/applications', {
        method: 'POST',
        token: applicant.token,
        body: applicationForm(),
    });
    assert.equal(submitted.status, 201);
    const applicationId = String(submitted.body.data.owner_application_id);
    const [rows] = await pool.query(
        `SELECT oa.status, oa.phone, oa.business_description, COUNT(oi.image_id) AS image_count
         FROM owner_applications oa
         JOIN owner_application_images oi USING (owner_application_id)
         WHERE oa.owner_application_id = ? GROUP BY oa.owner_application_id`,
        [applicationId],
    );
    assert.equal(rows[0].status, 'pending');
    assert.equal(rows[0].image_count, 1);
    assert.equal(rows[0].phone, '0791234567');

    const mine = await request('/api/owner/applications/me', { token: applicant.token });
    assert.equal(mine.status, 200);
    assert.equal(String(mine.body.data.owner_application_id), applicationId);
    assert.equal(mine.body.data.status, 'pending');
    const session = token => request('/api/auth/me', { token }).then(result => result.body.user);
    assert.equal((await session(applicant.token)).ownerRequestStatus, 'pending');
    assert.equal((await request('/api/owner/places', { method: 'POST', token: applicant.token })).status, 403);
    const duplicate = await request('/api/owner/applications', {
        method: 'POST',
        token: applicant.token,
        body: applicationForm(),
    });
    assert.equal(duplicate.status, 409);

    const adminList = await request('/api/admin/owner-applications?status=pending', { token: adminToken });
    assert.equal(adminList.status, 200);
    assert.ok(adminList.body.data.some(row => String(row.owner_application_id) === applicationId));
    const forbiddenList = await request('/api/admin/owner-applications?status=all', { token: applicant.token });
    assert.equal(forbiddenList.status, 403);
    const detail = await request(`/api/admin/owner-applications/${applicationId}`, { token: adminToken });
    assert.equal(detail.status, 200);
    const imageId = String(detail.body.data.images[0].image_id);
    const forbiddenImage = await request(`/api/admin/owner-applications/${applicationId}/images/${imageId}`, {
        token: applicant.token,
    });
    assert.equal(forbiddenImage.status, 403);
    const proof = await fetch(
        `${apiBase}/api/admin/owner-applications/${applicationId}/images/${imageId}`,
        { headers: { Authorization: `Bearer ${adminToken}` } },
    );
    assert.equal(proof.status, 200);
    assert.equal(proof.headers.get('content-type'), 'image/jpeg');
    assert.deepEqual(Buffer.from(await proof.arrayBuffer()), Buffer.from([0xff, 0xd8, 0xff, 0xd9]));

    const approval = await request(`/api/admin/owner-applications/${applicationId}/decision`, {
        method: 'PUT',
        token: applicant.token,
        body: { decision: 'approved' },
    });
    assert.equal(approval.status, 403);
    const adminApproval = await request(`/api/admin/owner-applications/${applicationId}/decision`, {
        method: 'PUT',
        token: adminToken,
        body: { decision: 'approved' },
    });
    assert.equal(adminApproval.status, 200);
    assert.equal(adminApproval.body.data.emailStatus, 'failed', 'Test server SMTP is intentionally unreachable');
    const [approvedUser] = await pool.query('SELECT role FROM users WHERE user_id = ?', [applicant.userId]);
    assert.equal(approvedUser[0].role, 'owner');
    const promoted = await session(applicant.token);
    assert.equal(promoted.ownerRequestStatus, 'approved');
    assert.equal(promoted.role, 'owner');
    assert.equal(promoted.rejectionReason, null);
    assert.equal((await request('/api/owner/my-places', { token: applicant.token })).status, 200);
    const [approvedApplication] = await pool.query(
        'SELECT status, notification_status FROM owner_applications WHERE owner_application_id = ?',
        [applicationId],
    );
    assert.equal(approvedApplication[0].status, 'approved');
    assert.equal(approvedApplication[0].notification_status, 'failed');

    const retry = await request(`/api/admin/owner-applications/${applicationId}/resend-email`, {
        method: 'POST',
        token: adminToken,
    });
    assert.equal(retry.status, 503);
    assert.equal(retry.body.data.emailStatus, 'failed');

    const rejectedApplicant = await createAccount('reject');
    const rejectedSubmission = await request('/api/owner/applications', {
        method: 'POST',
        token: rejectedApplicant.token,
        body: applicationForm(),
    });
    assert.equal(rejectedSubmission.status, 201);
    const rejectedId = String(rejectedSubmission.body.data.owner_application_id);
    const missingReason = await request(`/api/admin/owner-applications/${rejectedId}/decision`, {
        method: 'PUT',
        token: adminToken,
        body: { decision: 'rejected' },
    });
    assert.equal(missingReason.status, 400);
    const rejectionReason = 'إثبات الملكية غير واضح';
    const rejection = await request(`/api/admin/owner-applications/${rejectedId}/decision`, {
        method: 'PUT',
        token: adminToken,
        body: { decision: 'rejected', rejection_reason: rejectionReason },
    });
    assert.equal(rejection.status, 200);
    assert.equal(rejection.body.data.emailStatus, 'failed');
    const [rejectedUser] = await pool.query('SELECT role FROM users WHERE user_id = ?', [rejectedApplicant.userId]);
    assert.equal(rejectedUser[0].role, 'user');
    const rejectedStatus = await request('/api/owner/applications/me', { token: rejectedApplicant.token });
    assert.equal(rejectedStatus.body.data.status, 'rejected');
    assert.equal(rejectedStatus.body.data.rejection_reason, rejectionReason);
    const rejected = await session(rejectedApplicant.token);
    assert.equal(rejected.ownerRequestStatus, 'rejected');
    assert.equal(rejected.rejectionReason, rejectionReason);
    assert.equal((await request('/api/owner/places', { method: 'POST', token: rejectedApplicant.token })).status, 403);
    const inbox = token => request('/api/notifications', { token }).then(result => result.body);
    const denied = await inbox(rejectedApplicant.token);
    assert.equal(denied.notifications[0].type, 'owner_application_rejected');
    assert.equal((await inbox(applicant.token)).notifications[0].type, 'owner_application_approved');
    const readPath = '/api/notifications/' + denied.notifications[0].id + '/read';
    await request(readPath, { method: 'PATCH', token: applicant.token });
    assert.equal((await inbox(rejectedApplicant.token)).unreadCount, denied.unreadCount);
    await request(readPath, { method: 'PATCH', token: rejectedApplicant.token });
    assert.equal((await inbox(rejectedApplicant.token)).unreadCount, denied.unreadCount - 1);
    await request('/api/notifications/read-all', { method: 'PATCH', token: rejectedApplicant.token });
    assert.equal((await inbox(rejectedApplicant.token)).unreadCount, 0);
    const form = applicationForm();
    form.delete('businessDescription');
    form.set('businessName', 'مقهى');
    const retryRequest = await request('/api/owner/applications', {
        method: 'POST', token: rejectedApplicant.token, body: form,
    });
    assert.equal(retryRequest.status, 201);
    const reopened = await session(rejectedApplicant.token);
    assert.equal(reopened.ownerRequestStatus, 'pending');
    assert.equal(reopened.rejectionReason, null);
});
