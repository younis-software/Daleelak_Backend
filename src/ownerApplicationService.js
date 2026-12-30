import { notifyAccount } from './notificationEvents.js';
import { inTransaction } from './transaction.js';
import { emailService } from './emailService.js';

const maximumImages = 5;
const maximumImageBytes = 320000;

export class OwnerApplicationError extends Error {
    constructor(message, status) {
        super(message);
        this.name = 'OwnerApplicationError';
        this.status = status;
    }
}

export function validateSubmission({ phone, businessName, businessDescription, images }) {
    const name = typeof businessName === 'string' ? businessName.trim() : '';
    const normalizedPhone = typeof phone === 'string' ? phone.trim() : '';
    const description = typeof businessDescription === 'string' ? businessDescription.trim() : '';
    if (!/^07\d{8}$/.test(normalizedPhone)) {
        throw new OwnerApplicationError('أدخل رقم هاتف أردنيًا صحيحًا يبدأ بـ 07.', 400);
    }
    if (businessName !== undefined && (name.length < 2 || name.length > 255)) {
        throw new OwnerApplicationError('أدخل اسم المنشأة من حرفين إلى 255 حرفًا.', 400);
    }
    if (!name && (description.length < 15 || description.length > 350)) {
        throw new OwnerApplicationError('يجب أن يتراوح وصف المنشأة بين 15 و350 حرفًا.', 400);
    }
    if (!Array.isArray(images) || images.length < 1 || images.length > maximumImages) {
        throw new OwnerApplicationError('أرفق صورة واحدة إلى خمس صور لإثبات الملكية.', 400);
    }
    for (const image of images) {
        if (!Buffer.isBuffer(image?.buffer) || image.buffer.length < 1
            || image.buffer.length > maximumImageBytes || image.mimetype !== 'image/jpeg'
            || image.buffer[0] !== 0xff || image.buffer[1] !== 0xd8 || image.buffer[2] !== 0xff) {
            throw new OwnerApplicationError('صور الإثبات يجب أن تكون JPG سليمة، وألا يتجاوز حجم كل صورة 320 كيلوبايت.', 400);
        }
    }
    return { images, phone: normalizedPhone, businessName: name || null, businessDescription: name ? null : description };
}

// Registration reserves the request with the account. Admin reads are gated on verified email.
export async function saveOwnerRequest(connection, userId, input) {
    const { phone, businessName, businessDescription } = input;
    const [created] = await connection.query(
        `INSERT INTO owner_applications (user_id, phone, business_name, business_description)
         VALUES (?, ?, ?, ?)`,
        [userId, phone, businessName, businessDescription],
    );
    for (const [index, image] of input.images.entries()) {
        await connection.query(
            `INSERT INTO owner_application_images
             (owner_application_id, display_order, mime_type, image_data, byte_size)
             VALUES (?, ?, 'image/jpeg', ?, ?)`,
            [created.insertId, index + 1, image.buffer, image.buffer.length],
        );
    }
    await connection.query(
        `INSERT INTO notifications
         (user_id, notification_type, title, message, entity_type, entity_id)
         VALUES (?, 'owner_application_submitted', 'طلبك قيد المراجعة',
                 'تم استلام طلب صاحب المنشأة، وسيظهر لك القرار بعد مراجعته.', 'owner_application', ?)`,
        [userId, created.insertId],
    );
    return {
        owner_application_id: created.insertId,
        status: 'pending',
        submitted_at: new Date(),
    };
}

function sanitizeErrorCode(error) {
    const code = typeof error?.code === 'string' ? error.code : 'EMAIL_DELIVERY_FAILED';
    return code.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 100) || 'EMAIL_DELIVERY_FAILED';
}

export function createOwnerApplicationService({
    database,
    mailer = emailService,
    logger = console,
} = {}) {
    async function getDatabase() {
        return database || (await import('./config/db.js')).default;
    }

    async function submit(userId, input) {
        const validated = validateSubmission(input);
        const store = await getDatabase();
        const result = await inTransaction(store, async connection => {
            const [users] = await connection.query(
                `SELECT user_id, role, status, email_verified_at
                 FROM users WHERE user_id = ? AND deleted_at IS NULL LIMIT 1 FOR UPDATE`,
                [userId],
            );
            if (!users.length || users[0].status !== 'active') {
                throw new OwnerApplicationError('يجب تسجيل الدخول بحساب نشط لتقديم الطلب.', 401);
            }
            if (!users[0].email_verified_at) {
                throw new OwnerApplicationError('أكد بريدك الإلكتروني قبل تقديم طلب صاحب المنشأة.', 403);
            }
            if (users[0].role !== 'user') {
                throw new OwnerApplicationError('هذا النوع من الحسابات لا يمكنه تقديم طلب صاحب منشأة.', 409);
            }
            const [pending] = await connection.query(
                `SELECT owner_application_id FROM owner_applications
                 WHERE user_id = ? AND status = 'pending' LIMIT 1 FOR UPDATE`,
                [userId],
            );
            if (pending.length) {
                throw new OwnerApplicationError('لديك طلب صاحب منشأة قيد المراجعة بالفعل.', 409);
            }

            return saveOwnerRequest(connection, userId, validated);
        });
        notifyAccount(userId, 'owner');
        return result;
    }

    async function getMine(userId) {
        const store = await getDatabase();
        const [applications] = await store.query(
            `SELECT owner_application_id, phone, business_name, business_description, status, rejection_reason,
                    submitted_at, reviewed_at, notification_status
             FROM owner_applications WHERE user_id = ?
             ORDER BY submitted_at DESC, owner_application_id DESC LIMIT 1`,
            [userId],
        );
        return applications[0] || null;
    }

    async function listForAdmin(status = 'pending') {
        if (!['pending', 'approved', 'rejected', 'all'].includes(status)) {
            throw new OwnerApplicationError('حالة طلبات أصحاب المنشآت غير صالحة.', 400);
        }
        const condition = status === 'all' ? '' : 'AND oa.status = ?';
        const params = status === 'all' ? [] : [status];
        const store = await getDatabase();
        const [applications] = await store.query(
            `SELECT oa.owner_application_id, oa.user_id, oa.phone, oa.business_name, oa.business_description,
                    oa.status, oa.rejection_reason, oa.submitted_at, oa.reviewed_at,
                    oa.notification_status, oa.notification_attempts, u.first_name, u.last_name,
                    u.email, u.age,
                    (SELECT COUNT(*) FROM owner_application_images oi
                     WHERE oi.owner_application_id = oa.owner_application_id) AS image_count
             FROM owner_applications oa
             JOIN users u ON u.user_id = oa.user_id
             WHERE u.email_verified_at IS NOT NULL AND u.deleted_at IS NULL
             ${condition}
             ORDER BY (oa.status = 'pending') DESC, oa.submitted_at DESC
             LIMIT 100`,
            params,
        );
        return applications;
    }

    async function getAdminDetails(applicationId) {
        const store = await getDatabase();
        const [applications] = await store.query(
            `SELECT oa.owner_application_id, oa.user_id, oa.phone, oa.business_name, oa.business_description,
                    oa.status, oa.rejection_reason, oa.submitted_at, oa.reviewed_at,
                    oa.notification_status, oa.notification_attempts,
                    u.first_name, u.last_name, u.email, u.age
             FROM owner_applications oa
             JOIN users u ON u.user_id = oa.user_id
             WHERE oa.owner_application_id = ? AND u.email_verified_at IS NOT NULL AND u.deleted_at IS NULL LIMIT 1`,
            [applicationId],
        );
        if (!applications.length) throw new OwnerApplicationError('طلب صاحب المنشأة غير موجود.', 404);
        const [images] = await store.query(
            `SELECT image_id, display_order, byte_size
             FROM owner_application_images WHERE owner_application_id = ?
             ORDER BY display_order`,
            [applicationId],
        );
        return { ...applications[0], images };
    }

    async function getAdminImage(applicationId, imageId) {
        const store = await getDatabase();
        const [images] = await store.query(
            `SELECT mime_type, image_data, byte_size
             FROM owner_application_images oi
             JOIN owner_applications oa USING (owner_application_id)
             JOIN users u ON u.user_id = oa.user_id
             WHERE u.email_verified_at IS NOT NULL AND u.deleted_at IS NULL
               AND oi.owner_application_id = ? AND oi.image_id = ? LIMIT 1`,
            [applicationId, imageId],
        );
        if (!images.length) throw new OwnerApplicationError('صورة إثبات الملكية غير موجودة.', 404);
        return images[0];
    }

    async function deliverDecision(applicationId) {
        const store = await getDatabase();
        const [claim] = await store.query(
            `UPDATE owner_applications
             SET notification_status = 'sending', notification_attempts = notification_attempts + 1,
                 notification_attempted_at = NOW(), notification_error_code = NULL
             WHERE owner_application_id = ?
               AND (notification_status IN ('pending', 'failed')
                    OR (notification_status = 'sending'
                        AND notification_attempted_at < NOW() - INTERVAL 10 MINUTE))`,
            [applicationId],
        );
        if (claim.affectedRows !== 1) {
            const [rows] = await store.query(
                'SELECT notification_status FROM owner_applications WHERE owner_application_id = ?',
                [applicationId],
            );
            if (!rows.length) throw new OwnerApplicationError('طلب صاحب المنشأة غير موجود.', 404);
            return { emailStatus: rows[0].notification_status };
        }

        const [rows] = await store.query(
            `SELECT oa.status, oa.rejection_reason, u.email, u.email_verified_at
             FROM owner_applications oa JOIN users u ON u.user_id = oa.user_id
             WHERE oa.owner_application_id = ?`,
            [applicationId],
        );
        if (!rows.length) throw new OwnerApplicationError('طلب صاحب المنشأة غير موجود.', 404);
        const application = rows[0];
        try {
            if (!application.email_verified_at || !['approved', 'rejected'].includes(application.status)) {
                throw new Error('Application decision or verified recipient is missing.');
            }
            await mailer.sendOwnerApplicationDecision(application.email, {
                decision: application.status,
                rejectionReason: application.rejection_reason,
            });
            await store.query(
                `UPDATE owner_applications SET notification_status = 'sent', notification_error_code = NULL
                 WHERE owner_application_id = ? AND notification_status = 'sending'`,
                [applicationId],
            );
            return { emailStatus: 'sent' };
        } catch (error) {
            logger.error('Owner application decision email failed:', sanitizeErrorCode(error));
            await store.query(
                `UPDATE owner_applications SET notification_status = 'failed', notification_error_code = ?
                 WHERE owner_application_id = ? AND notification_status = 'sending'`,
                [sanitizeErrorCode(error), applicationId],
            );
            return { emailStatus: 'failed' };
        }
    }

    async function decide(applicationId, adminId, decision, rejectionReasonInput) {
        if (!['approved', 'rejected'].includes(decision)) {
            throw new OwnerApplicationError('القرار يجب أن يكون موافقة أو رفضًا.', 400);
        }
        const rejectionReason = typeof rejectionReasonInput === 'string' ? rejectionReasonInput.trim() : '';
        if (decision === 'rejected' && (!rejectionReason || rejectionReason.length > 1000)) {
            throw new OwnerApplicationError('سبب الرفض مطلوب وألا يتجاوز 1000 حرف.', 400);
        }

        const store = await getDatabase();
        const applicantId = await inTransaction(store, async connection => {
            const [rows] = await connection.query(
                `SELECT oa.owner_application_id, oa.user_id, oa.status, u.email_verified_at, u.role
                 FROM owner_applications oa
                 JOIN users u ON u.user_id = oa.user_id
                 WHERE oa.owner_application_id = ? LIMIT 1 FOR UPDATE`,
                [applicationId],
            );
            if (!rows.length) throw new OwnerApplicationError('طلب صاحب المنشأة غير موجود.', 404);
            const current = rows[0];
            if (current.status !== 'pending') {
                throw new OwnerApplicationError('تمت مراجعة هذا الطلب مسبقًا.', 409);
            }
            if (!current.email_verified_at) {
                throw new OwnerApplicationError('لا يمكن مراجعة طلب قبل تأكيد بريد صاحبه.', 409);
            }
            if (decision === 'approved') {
                if (current.role !== 'user') {
                    throw new OwnerApplicationError('لا يمكن منح صلاحية صاحب منشأة لهذا الحساب.', 409);
                }
                const [updatedUser] = await connection.query(
                    `UPDATE users SET role = 'owner', updated_at = NOW()
                     WHERE user_id = ? AND role = 'user' AND status = 'active'`,
                    [current.user_id],
                );
                if (updatedUser.affectedRows !== 1) {
                    throw new OwnerApplicationError('تعذر تحديث صلاحية الحساب. أعد المحاولة.', 409);
                }
            }
            await connection.query(
                `UPDATE owner_applications
                 SET status = ?, rejection_reason = ?, reviewed_at = NOW(), reviewed_by = ?,
                     notification_status = 'pending', notification_error_code = NULL
                 WHERE owner_application_id = ? AND status = 'pending'`,
                [decision, decision === 'rejected' ? rejectionReason : null, adminId, applicationId],
            );
            const message = decision === 'approved'
                ? 'تمت الموافقة على طلبك لتصبح صاحب منشأة. تحقق من بريدك الإلكتروني.'
                : `تم رفض طلب صاحب المنشأة. السبب: ${rejectionReason}`;
            await connection.query(
                `INSERT INTO notifications
                 (user_id, notification_type, title, message, entity_type, entity_id)
                 VALUES (?, ?, ?, ?, 'owner_application', ?)`,
                [
                    current.user_id,
                    `owner_application_${decision}`,
                    decision === 'approved' ? 'تمت الموافقة على طلبك' : 'تم رفض طلبك',
                    message,
                    applicationId,
                ],
            );
            await connection.query(
                `INSERT INTO admin_activity_logs
                 (admin_user_id, action_type, entity_type, entity_id, description)
                 VALUES (?, ?, 'owner_application', ?, ?)`,
                [adminId, decision, applicationId, `Admin ${decision} owner application #${applicationId}`],
            );
            return current.user_id;
        });

        notifyAccount(applicantId, 'owner');
        const notification = await deliverDecision(applicationId);
        return { decision, ...notification };
    }

    async function retryDecisionEmail(applicationId) {
        const store = await getDatabase();
        const [rows] = await store.query(
            `SELECT status, notification_status FROM owner_applications
             WHERE owner_application_id = ? LIMIT 1`,
            [applicationId],
        );
        if (!rows.length) throw new OwnerApplicationError('طلب صاحب المنشأة غير موجود.', 404);
        if (!['approved', 'rejected'].includes(rows[0].status)) {
            throw new OwnerApplicationError('لا يوجد قرار نهائي لإرسال إشعار عنه.', 409);
        }
        if (rows[0].notification_status === 'sent') return { emailStatus: 'sent' };
        return deliverDecision(applicationId);
    }

    return { submit, getMine, listForAdmin, getAdminDetails, getAdminImage, decide, retryDecisionEmail };
}

export const ownerApplicationService = createOwnerApplicationService();
