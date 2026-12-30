import { createHmac, randomInt, timingSafeEqual } from 'node:crypto';
import { saveOwnerRequest, validateSubmission } from './ownerApplicationService.js';
import { emailService } from './emailService.js';

const verificationLifetimeMinutes = 10;
const resendCooldownSeconds = 60;
const maximumAttempts = 5;

export class EmailVerificationError extends Error {
    constructor(message, status, { accountCreated = false, email = null } = {}) {
        super(message);
        this.name = 'EmailVerificationError';
        this.status = status;
        this.accountCreated = accountCreated;
        this.email = email;
    }
}

export function hashEmailVerificationCode(secret, userId, code) {
    if (typeof secret !== 'string' || secret.length < 32) {
        throw new EmailVerificationError('إعداد جلسات الخادم غير مكتمل.', 503);
    }
    return createHmac('sha256', secret).update(`${userId}:${code}`).digest('hex');
}

function createCode() {
    return String(randomInt(0, 1_000_000)).padStart(6, '0');
}

function isCodeMatch(secret, userId, code, storedHash) {
    if (typeof storedHash !== 'string' || !/^[a-f0-9]{64}$/i.test(storedHash)) return false;
    const expected = Buffer.from(hashEmailVerificationCode(secret, userId, code), 'hex');
    const actual = Buffer.from(storedHash, 'hex');
    return actual.length === expected.length && timingSafeEqual(actual, expected);
}

async function inTransaction(database, callback) {
    const connection = await database.getConnection();
    let started = false;
    try {
        await connection.beginTransaction();
        started = true;
        const result = await callback(connection);
        await connection.commit();
        started = false;
        return result;
    } catch (error) {
        if (started) {
            try {
                await connection.rollback();
            } catch (rollbackError) {
                throw new AggregateError([error, rollbackError], 'Email verification transaction and rollback failed.');
            }
        }
        if (error?.code === 'ER_DUP_ENTRY') {
            throw new EmailVerificationError('البريد الإلكتروني مستخدم بالفعل.', 409);
        }
        throw error;
    } finally {
        connection.release();
    }
}

export function createEmailVerificationService({
    database,
    mailer = emailService,
    secretProvider = () => process.env.SESSION_SECRET,
    codeGenerator = createCode,
} = {}) {
    async function transaction(callback) {
        const connectionPool = database || (await import('./config/db.js')).default;
        return inTransaction(connectionPool, callback);
    }

    function secret() {
        const value = secretProvider();
        if (typeof value !== 'string' || value.length < 32) {
            throw new EmailVerificationError('إعداد جلسات الخادم غير مكتمل.', 503);
        }
        return value;
    }

    function nextCode() {
        const code = codeGenerator();
        if (typeof code !== 'string' || !/^\d{6}$/.test(code)) {
            throw new Error('Verification code generator must return exactly six digits.');
        }
        return code;
    }

    async function send(email, code, accountCreated = false) {
        try {
            await mailer.sendVerificationCode(email, code);
        } catch (error) {
            console.error('Email verification delivery failed:', error.code || error.message);
            throw new EmailVerificationError(
                accountCreated
                    ? 'تم إنشاء الحساب، لكن تعذر إرسال رمز التحقق. أعد المحاولة بعد قليل.'
                    : 'تعذر إرسال رمز التحقق. أعد المحاولة بعد قليل.',
                503,
                { accountCreated, email },
            );
        }
    }

    async function registerPendingUser(user) {
        secret();
        const request = user.ownerRequest && validateSubmission(user.ownerRequest);
        const email = user.email.trim().toLowerCase();
        const code = nextCode();
        const codeSecret = secret();

        let userId;
        try {
            userId = await transaction(async connection => {
                const [existing] = await connection.query(
                    'SELECT user_id FROM users WHERE email = ? LIMIT 1 FOR UPDATE',
                    [email],
                );
                if (existing.length) {
                    throw new EmailVerificationError('البريد الإلكتروني مستخدم بالفعل.', 409);
                }
                try {
                    mailer.assertConfigured();
                } catch (error) {
                    throw new EmailVerificationError(error.message, 503);
                }

                const [result] = await connection.query(
                    `INSERT INTO users
                     (first_name, last_name, email, email_verified_at, password_hash, phone, age, gender,
                      profile_image, role, status, created_at, updated_at)
                     VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, 'user', 'pending', NOW(), NOW())`,
                    [
                        user.firstName,
                        user.lastName,
                        email,
                        user.passwordHash,
                        user.phone,
                        user.age,
                        user.gender,
                        '/uploads/profiles/default-avatar.png',
                    ],
                );
                await connection.query(
                    'INSERT INTO user_profiles (user_id, display_name, preferred_language) VALUES (?, ?, ?)',
                    [result.insertId, user.displayName, 'ar'],
                );
                await connection.query(
                    `INSERT INTO email_verification_codes
                     (user_id, code_hash, attempt_count, expires_at, last_sent_at)
                     VALUES (?, ?, 0, DATE_ADD(UTC_TIMESTAMP(3), INTERVAL ${verificationLifetimeMinutes} MINUTE),
                             UTC_TIMESTAMP(3))`,
                    [result.insertId, hashEmailVerificationCode(codeSecret, result.insertId, code)],
                );
                if (request) {
                    await saveOwnerRequest(connection, result.insertId, request);
                }
                return result.insertId;
            });
        } catch (error) {
            if (error instanceof EmailVerificationError) throw error;
            if (error?.code === 'ER_DUP_ENTRY') {
                throw new EmailVerificationError('البريد الإلكتروني مستخدم بالفعل.', 409);
            }
            throw error;
        }

        await send(email, code, true);
        return { email, userId };
    }

    async function verifyCode(emailInput, code) {
        const email = typeof emailInput === 'string' ? emailInput.trim().toLowerCase() : '';
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || !/^\d{6}$/.test(code || '')) {
            throw new EmailVerificationError('أدخل البريد ورمز التحقق المكوّن من 6 أرقام.', 400);
        }
        const codeSecret = secret();

        const result = await transaction(async connection => {
            const [users] = await connection.query(
                `SELECT user_id, first_name, last_name, email, phone, age, gender, profile_image, role, status,
                        email_verified_at
                 FROM users WHERE LOWER(email) = ? AND deleted_at IS NULL LIMIT 1 FOR UPDATE`,
                [email],
            );
            if (!users.length || users[0].status !== 'pending' || users[0].email_verified_at) {
                return { error: new EmailVerificationError('رمز التحقق غير صالح أو انتهت صلاحيته.', 400) };
            }

            const user = users[0];
            const [codes] = await connection.query(
                `SELECT code_hash, attempt_count, (expires_at <= UTC_TIMESTAMP(3)) AS expired
                 FROM email_verification_codes WHERE user_id = ? LIMIT 1 FOR UPDATE`,
                [user.user_id],
            );
            if (!codes.length) {
                return { error: new EmailVerificationError('رمز التحقق غير صالح أو انتهت صلاحيته.', 400) };
            }
            const verification = codes[0];
            if (Number(verification.attempt_count) >= maximumAttempts) {
                return { error: new EmailVerificationError('تجاوزت عدد المحاولات. اطلب رمزًا جديدًا.', 429) };
            }
            if (Number(verification.expired)) {
                return { error: new EmailVerificationError('انتهت صلاحية رمز التحقق. اطلب رمزًا جديدًا.', 400) };
            }
            if (!isCodeMatch(codeSecret, user.user_id, code, verification.code_hash)) {
                await connection.query(
                    'UPDATE email_verification_codes SET attempt_count = attempt_count + 1 WHERE user_id = ?',
                    [user.user_id],
                );
                return { error: new EmailVerificationError('رمز التحقق غير صحيح.', 400) };
            }

            const [update] = await connection.query(
                `UPDATE users SET status = 'active', email_verified_at = NOW(), updated_at = NOW()
                 WHERE user_id = ? AND status = 'pending' AND email_verified_at IS NULL`,
                [user.user_id],
            );
            if (update.affectedRows !== 1) {
                return { error: new EmailVerificationError('تعذر تفعيل الحساب. أعد المحاولة.', 409) };
            }
            await connection.query('DELETE FROM email_verification_codes WHERE user_id = ?', [user.user_id]);
            user.status = 'active';
            user.email_verified_at = new Date();
            return { user };
        });

        if (result.error) throw result.error;
        return result.user;
    }

    async function resendCode(emailInput) {
        const email = typeof emailInput === 'string' ? emailInput.trim().toLowerCase() : '';
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
            throw new EmailVerificationError('أدخل بريدًا إلكترونيًا صالحًا.', 400);
        }
        const codeSecret = secret();

        const result = await transaction(async connection => {
            const [users] = await connection.query(
                `SELECT user_id, email, status, email_verified_at
                 FROM users WHERE LOWER(email) = ? AND deleted_at IS NULL LIMIT 1 FOR UPDATE`,
                [email],
            );
            if (!users.length || users[0].status !== 'pending' || users[0].email_verified_at) {
                return { sent: false };
            }

            const user = users[0];
            const [codes] = await connection.query(
                `SELECT (last_sent_at > UTC_TIMESTAMP(3) - INTERVAL ${resendCooldownSeconds} SECOND) AS cooling_down
                 FROM email_verification_codes WHERE user_id = ? LIMIT 1 FOR UPDATE`,
                [user.user_id],
            );
            if (codes.length && Number(codes[0].cooling_down)) {
                return { sent: false };
            }
            try {
                mailer.assertConfigured();
            } catch (error) {
                throw new EmailVerificationError(error.message, 503);
            }
            const code = nextCode();
            const hash = hashEmailVerificationCode(codeSecret, user.user_id, code);
            if (codes.length) {
                await connection.query(
                    `UPDATE email_verification_codes
                     SET code_hash = ?, attempt_count = 0,
                         expires_at = DATE_ADD(UTC_TIMESTAMP(3), INTERVAL ${verificationLifetimeMinutes} MINUTE),
                         last_sent_at = UTC_TIMESTAMP(3)
                     WHERE user_id = ?`,
                    [hash, user.user_id],
                );
            } else {
                await connection.query(
                    `INSERT INTO email_verification_codes
                     (user_id, code_hash, attempt_count, expires_at, last_sent_at)
                     VALUES (?, ?, 0, DATE_ADD(UTC_TIMESTAMP(3), INTERVAL ${verificationLifetimeMinutes} MINUTE),
                             UTC_TIMESTAMP(3))`,
                    [user.user_id, hash],
                );
            }
            return { sent: true, email: user.email, code };
        });

        if (result.sent) await send(result.email, result.code);
        return { sent: result.sent };
    }

    return { registerPendingUser, verifyCode, resendCode };
}

export const emailVerificationService = createEmailVerificationService();
