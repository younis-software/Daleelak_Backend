import { OAuth2Client } from 'google-auth-library';
import { verifyPassword } from './password.js';
import { inTransaction } from './transaction.js';

export const inactiveMessage = 'هذا الحساب غير نشط أو محظور من قبل الإدارة';
const invalidMessage = 'تعذّر التحقق من حساب Google. يرجى تسجيل الدخول مرة أخرى.';
const conflictMessage = 'تعذّر ربط هذا البريد بحساب Google. استخدم طريقة الدخول المرتبطة بحسابك.';

export class GoogleAuthError extends Error {
    constructor(status, message, code) {
        super(message);
        this.status = status;
        this.code = code;
    }
}

let client;
export async function verifyGoogleCredential(credential) {
    if (typeof credential !== 'string' || credential.length > 8192 ||
        !/^[\w-]+\.[\w-]+\.[\w-]+$/.test(credential)) {
        throw new GoogleAuthError(401, invalidMessage);
    }
    const audience = process.env.GOOGLE_CLIENT_ID?.trim();
    if (!audience) throw new GoogleAuthError(503, 'تسجيل الدخول عبر Google غير متاح حاليًا.');
    client ??= new OAuth2Client(audience);
    let payload;
    try {
        const ticket = await client.verifyIdToken({ idToken: credential, audience });
        payload = ticket.getPayload();
    } catch {
        // The library's error can include the JWT. Never log or return it.
        throw new GoogleAuthError(401, invalidMessage);
    }
    const { sub, email, name, picture, hd, exp } = payload || {};
    // Enforce expiry even during the library's clock-skew allowance.
    if (!['https://accounts.google.com', 'accounts.google.com'].includes(payload?.iss) ||
        payload.email_verified !== true || !Number.isSafeInteger(exp) || exp * 1000 <= Date.now() ||
        typeof sub !== 'string' || !/^[\x21-\x7e]{1,255}$/.test(sub) ||
        typeof email !== 'string' || email.length > 255 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        throw new GoogleAuthError(401, invalidMessage);
    }
    const address = email.toLowerCase();
    const displayName = (typeof name === 'string' && name.trim().replace(/\s+/g, ' ')) || address.split('@')[0];
    const [first, ...rest] = displayName.split(' ');
    return {
        sub,
        email: address,
        authoritative: address.endsWith('@gmail.com') || (typeof hd === 'string' && !!hd.trim()),
        firstName: Array.from(first).slice(0, 100).join(''),
        lastName: Array.from(rest.join(' ')).slice(0, 100).join(''),
        picture: typeof picture === 'string' && picture.length <= 2048 &&
            /^https:\/\/(?:[a-z0-9-]+\.)*googleusercontent\.com\/[^\s]+$/i.test(picture) ? picture : null,
    };
}

async function resolveAccount(connection, identity, password) {
    const { sub, email, firstName, lastName, picture, authoritative } = identity;
    // Always prefer the stable subject, even if Google now returns a different address.
    const [[linked]] = await connection.query(
        'SELECT user_id, status, deleted_at FROM users WHERE google_id = ? FOR UPDATE', [sub],
    );
    if (linked) {
        if (linked.deleted_at || linked.status !== 'active') throw new GoogleAuthError(403, inactiveMessage);
        return linked.user_id;
    }
    const [[local]] = await connection.query(
        `SELECT user_id, email, google_id, status, deleted_at, email_verified_at, password_hash
         FROM users WHERE email = ? FOR UPDATE`, [email],
    );
    if (local) {
        // MySQL's email index is accent-insensitive. Never link a look-alike address.
        if (local.email.toLowerCase() !== email || local.google_id !== null) {
            throw new GoogleAuthError(409, conflictMessage);
        }
        if (local.deleted_at || local.status === 'suspended') throw new GoogleAuthError(403, inactiveMessage);
        // A pending registration may have been created with someone else's password.
        if (!local.email_verified_at || local.status !== 'active') {
            throw new GoogleAuthError(403, 'يرجى تأكيد البريد الإلكتروني للحساب المحلي قبل ربطه بحساب Google.');
        }
        if (!authoritative && !(typeof password === 'string' && password.length <= 128 &&
            verifyPassword(password, local.password_hash))) {
            throw new GoogleAuthError(401, password ? 'كلمة المرور غير صحيحة. حاول مرة أخرى.' :
                'لتأكيد ملكية الحساب وربطه بحساب Google، أدخل كلمة مرور دليلك.', 'LINK_PASSWORD_REQUIRED');
        }
        await connection.query(
            "UPDATE users SET google_id = ?, auth_provider = 'both' WHERE user_id = ? AND google_id IS NULL",
            [sub, local.user_id],
        );
        return local.user_id;
    }

    const [created] = await connection.query(
        `INSERT INTO users (google_id, auth_provider, first_name, last_name, email,
                            password_hash, profile_image, role, status, email_verified_at)
         VALUES (?, 'google', ?, ?, ?, NULL, ?, 'user', 'active', NOW())`,
        [sub, firstName, lastName, email, picture],
    );
    const display = Array.from([firstName, lastName].filter(Boolean).join(' ')).slice(0, 150).join('');
    await connection.query(
        "INSERT INTO user_profiles (user_id, display_name, preferred_language) VALUES (?, ?, 'ar')",
        [created.insertId, display],
    );
    return created.insertId;
}

export async function googleAccount(database, identity, password, accountSql) {
    const attempt = () => inTransaction(database, async connection => {
        const id = await resolveAccount(connection, identity, password);
        await connection.query(
            `UPDATE users SET last_login_at = NOW(), email_verified_at = COALESCE(email_verified_at, NOW()),
               profile_image = CASE WHEN profile_image IS NULL OR profile_image IN ('', '/uploads/profiles/default-avatar.png')
                                    THEN COALESCE(?, profile_image) ELSE profile_image END
             WHERE user_id = ?`, [identity.picture, id],
        );
        const [[user]] = await connection.query(`${accountSql} WHERE u.user_id = ?`, [id]);
        return user;
    });
    try {
        return await attempt();
    } catch (error) {
        // Concurrent first sign-ins can race on either unique index. Re-read the winner.
        if (!['ER_DUP_ENTRY', 'ER_LOCK_DEADLOCK'].includes(error.code)) throw error;
        return attempt();
    }
}
