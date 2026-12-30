import { createHmac, randomInt, timingSafeEqual } from 'node:crypto';
import { emailService } from './emailService.js';
import { hashPassword } from './password.js';

const codeLifetimeMinutes = 10;
const resendCooldownSeconds = 60;
const maximumAttempts = 5;

export class PasswordResetError extends Error {
    constructor(message, status) {
        super(message);
        this.name = 'PasswordResetError';
        this.status = status;
    }
}

export function hashPasswordResetCode(secret, userId, code) {
    if (typeof secret !== 'string' || secret.length < 32) {
        throw new PasswordResetError('إعداد جلسات الخادم غير مكتمل.', 503);
    }
    return createHmac('sha256', secret)
        .update(`password-reset:${userId}:${code}`)
        .digest('hex');
}

function createCode() {
    return String(randomInt(0, 1_000_000)).padStart(6, '0');
}

function isCodeMatch(secret, userId, code, storedHash) {
    if (typeof storedHash !== 'string' || !/^[a-f0-9]{64}$/i.test(storedHash)) return false;
    const expected = Buffer.from(hashPasswordResetCode(secret, userId, code), 'hex');
    const actual = Buffer.from(storedHash, 'hex');
    return actual.length === expected.length && timingSafeEqual(actual, expected);
}

function normalizeEmail(email) {
    return typeof email === 'string' ? email.trim().toLowerCase() : '';
}

function validEmail(email) {
    return email.length <= 255 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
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
                throw new AggregateError([error, rollbackError], 'Password reset transaction and rollback failed.');
            }
        }
        throw error;
    } finally {
        connection.release();
    }
}

export function createPasswordResetService({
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
            throw new PasswordResetError('إعداد جلسات الخادم غير مكتمل.', 503);
        }
        return value;
    }

    function nextCode() {
        const code = codeGenerator();
        if (typeof code !== 'string' || !/^\d{6}$/.test(code)) {
            throw new Error('Password reset code generator must return exactly six digits.');
        }
        return code;
    }

    async function getUser(connection, email) {
        const [users] = await connection.query(
            `SELECT user_id, email, status, email_verified_at
             FROM users WHERE LOWER(email) = ? AND deleted_at IS NULL LIMIT 1 FOR UPDATE`,
            [email],
        );
        if (!users.length || users[0].status !== 'active' || !users[0].email_verified_at) return null;
        return users[0];
    }

    async function getCode(connection, userId) {
        const [codes] = await connection.query(
            `SELECT code_hash, attempt_count, (expires_at <= UTC_TIMESTAMP(3)) AS expired
             FROM password_reset_codes WHERE user_id = ? LIMIT 1 FOR UPDATE`,
            [userId],
        );
        return codes[0] || null;
    }

    function codeError(codeRow) {
        if (!codeRow) return new PasswordResetError('رمز الاستعادة غير صالح أو انتهت صلاحيته.', 400);
        if (Number(codeRow.attempt_count) >= maximumAttempts) {
            return new PasswordResetError('تجاوزت عدد المحاولات. اطلب رمزًا جديدًا.', 429);
        }
        if (Number(codeRow.expired)) {
            return new PasswordResetError('انتهت صلاحية رمز الاستعادة. اطلب رمزًا جديدًا.', 400);
        }
        return null;
    }

    async function requestCode(emailInput) {
        const email = normalizeEmail(emailInput);
        if (!validEmail(email)) throw new PasswordResetError('أدخل بريدًا إلكترونيًا صالحًا.', 400);
        const codeSecret = secret();

        const result = await transaction(async connection => {
            const user = await getUser(connection, email);
            if (!user) return { sent: false };

            const [codes] = await connection.query(
                `SELECT (last_sent_at > UTC_TIMESTAMP(3) - INTERVAL ${resendCooldownSeconds} SECOND) AS cooling_down
                 FROM password_reset_codes WHERE user_id = ? LIMIT 1 FOR UPDATE`,
                [user.user_id],
            );
            if (codes.length && Number(codes[0].cooling_down)) return { sent: false };

            try {
                mailer.assertConfigured();
            } catch (error) {
                throw new PasswordResetError(error.message, 503);
            }

            const code = nextCode();
            const codeHash = hashPasswordResetCode(codeSecret, user.user_id, code);
            if (codes.length) {
                await connection.query(
                    `UPDATE password_reset_codes
                     SET code_hash = ?, attempt_count = 0,
                         expires_at = DATE_ADD(UTC_TIMESTAMP(3), INTERVAL ${codeLifetimeMinutes} MINUTE),
                         last_sent_at = UTC_TIMESTAMP(3)
                     WHERE user_id = ?`,
                    [codeHash, user.user_id],
                );
            } else {
                await connection.query(
                    `INSERT INTO password_reset_codes
                     (user_id, code_hash, attempt_count, expires_at, last_sent_at)
                     VALUES (?, ?, 0, DATE_ADD(UTC_TIMESTAMP(3), INTERVAL ${codeLifetimeMinutes} MINUTE),
                             UTC_TIMESTAMP(3))`,
                    [user.user_id, codeHash],
                );
            }
            return { sent: true, email: user.email, code };
        });

        if (result.sent) {
            try {
                await mailer.sendPasswordResetCode(result.email, result.code);
            } catch (error) {
                console.error('Password reset email delivery failed:', error.code || error.message);
                throw new PasswordResetError('تعذر إرسال رمز الاستعادة حاليًا. حاول بعد قليل.', 503);
            }
        }
        return { sent: result.sent };
    }

    async function verifyCode(emailInput, codeInput) {
        const email = normalizeEmail(emailInput);
        const code = typeof codeInput === 'string' ? codeInput : '';
        if (!validEmail(email) || !/^\d{6}$/.test(code)) {
            throw new PasswordResetError('أدخل البريد ورمز الاستعادة المكوّن من 6 أرقام.', 400);
        }
        const codeSecret = secret();

        const result = await transaction(async connection => {
            const user = await getUser(connection, email);
            const codeRow = user ? await getCode(connection, user.user_id) : null;
            const invalid = codeError(codeRow);
            if (invalid) return { error: invalid };
            if (!isCodeMatch(codeSecret, user.user_id, code, codeRow.code_hash)) {
                await connection.query(
                    'UPDATE password_reset_codes SET attempt_count = attempt_count + 1 WHERE user_id = ?',
                    [user.user_id],
                );
                return { error: new PasswordResetError('رمز الاستعادة غير صحيح.', 400) };
            }
            return { valid: true };
        });

        if (result.error) throw result.error;
        return { valid: result.valid };
    }

    async function resetPassword(emailInput, codeInput, password) {
        const email = normalizeEmail(emailInput);
        const code = typeof codeInput === 'string' ? codeInput : '';
        if (!validEmail(email) || !/^\d{6}$/.test(code)) {
            throw new PasswordResetError('أدخل البريد ورمز الاستعادة المكوّن من 6 أرقام.', 400);
        }
        if (typeof password !== 'string' || password.length < 6 || password.length > 128) {
            throw new PasswordResetError('كلمة المرور يجب أن تكون من 6 إلى 128 خانة.', 400);
        }
        const codeSecret = secret();

        const result = await transaction(async connection => {
            const user = await getUser(connection, email);
            const codeRow = user ? await getCode(connection, user.user_id) : null;
            const invalid = codeError(codeRow);
            if (invalid) return { error: invalid };
            if (!isCodeMatch(codeSecret, user.user_id, code, codeRow.code_hash)) {
                await connection.query(
                    'UPDATE password_reset_codes SET attempt_count = attempt_count + 1 WHERE user_id = ?',
                    [user.user_id],
                );
                return { error: new PasswordResetError('رمز الاستعادة غير صحيح.', 400) };
            }

            await connection.query(
                "UPDATE users SET password_hash = ?, auth_provider = IF(google_id IS NULL, 'local', 'both'), updated_at = NOW() WHERE user_id = ?",
                [hashPassword(password), user.user_id],
            );
            await connection.query('DELETE FROM password_reset_codes WHERE user_id = ?', [user.user_id]);
            return { reset: true };
        });

        if (result.error) throw result.error;
        return { reset: result.reset };
    }

    return { requestCode, verifyCode, resetPassword };
}

export const passwordResetService = createPasswordResetService();
