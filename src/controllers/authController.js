import { OwnerApplicationError } from '../ownerApplicationService.js';
import { googleAccount, GoogleAuthError, inactiveMessage, verifyGoogleCredential } from '../googleAuthService.js';
import db from '../config/db.js';
import { createSessionToken } from '../middleware/requireAuth.js';
import { hashPassword, verifyPassword } from '../password.js';
import { emailVerificationService, EmailVerificationError } from '../emailVerificationService.js';
import { passwordResetService, PasswordResetError } from '../passwordResetService.js';

const passwordResetRequestMessage = 'إذا كان البريد مرتبطًا بحساب نشط، فسيُرسل إليه رمز استعادة كلمة المرور.';

// Resolve the role and latest request in one snapshot, including same-second resubmissions.
const accountSql = `SELECT u.*, oa.status AS ownerRequestStatus, oa.rejection_reason AS rejectionReason,
                           oa.business_name AS ownerBusinessName, oa.phone AS ownerPhone,
                           oa.business_description AS ownerDescription
                    FROM users u
                    LEFT JOIN owner_applications oa ON oa.owner_application_id = (
                        SELECT a.owner_application_id FROM owner_applications a
                        WHERE a.user_id = u.user_id
                        ORDER BY a.submitted_at DESC, a.owner_application_id DESC LIMIT 1
                    )`;

function publicUser(user) {
    const name = [user.first_name, user.last_name].filter(Boolean).join(' ').trim();
    return {
        id: user.user_id,
        full_name: name,
        avatar_url: user.profile_image ?? null,
        auth_provider: user.auth_provider,
        user_id: user.user_id,
        first_name: user.first_name,
        last_name: user.last_name,
        name,
        email: user.email,
        phone: user.phone ?? null,
        age: user.age ?? null,
        gender: user.gender ?? null,
        profile_image: user.profile_image ?? null,
        role: user.role,
        ownerRequestStatus: user.ownerRequestStatus || 'none',
        rejectionReason: user.ownerRequestStatus === 'rejected' ? user.rejectionReason : null,
        ownerBusinessName: user.ownerBusinessName ?? null,
        ownerPhone: user.ownerPhone ?? null,
        ownerDescription: user.ownerDescription ?? null,
        status: user.status,
        email_verified_at: user.email_verified_at ?? null,
    };
}

function splitName(name) {
    const cleaned = String(name ?? '').trim().replace(/\s+/g, ' ');
    const [firstName, ...rest] = cleaned.split(' ');
    return { firstName, lastName: rest.join(' ') };
}

function loginResponse(res, user) {
    return res.set('Cache-Control', 'no-store').json({
        message: 'تم تسجيل الدخول بنجاح!',
        token: createSessionToken(user.user_id),
        user: publicUser(user),
    });
}

export const googleLogin = async (req, res) => {
    const { credential, intent, current_password } = req.body || {};
    if (intent !== undefined && !['login', 'register'].includes(intent)) {
        return res.status(400).json({ message: 'طلب تسجيل الدخول غير صالح.' });
    }
    try {
        const identity = await verifyGoogleCredential(credential);
        const user = await googleAccount(db, identity, current_password, accountSql);
        return loginResponse(res, user);
    } catch (error) {
        if (error instanceof GoogleAuthError) {
            return res.status(error.status).json({ message: error.message, code: error.code });
        }
        console.error('Google login error:', error.code || 'unexpected');
        return res.status(500).json({ message: 'تعذّر إكمال تسجيل الدخول عبر Google. حاول مرة أخرى.' });
    }
};

export const login = async (req, res) => {
    try {
        const identifier = typeof req.body?.identifier === 'string'
            ? req.body.identifier.trim()
            : typeof req.body?.email === 'string' ? req.body.email.trim() : '';
        const password = req.body?.password;

        if (!identifier || typeof password !== 'string') {
            return res.status(400).json({ message: 'الرجاء إدخال بيانات تسجيل الدخول بشكل صحيح' });
        }
        if (identifier.length > 255 || password.length > 128) {
            return res.status(400).json({ message: 'بيانات تسجيل الدخول غير صالحة' });
        }

        let users;
        if (identifier.includes('@')) {
            [users] = await db.query(
                `${accountSql} WHERE LOWER(u.email) = ? AND u.deleted_at IS NULL LIMIT 2`,
                [identifier.toLowerCase()],
            );
        } else {
            const [profiles] = await db.query(
                `${accountSql}
                 JOIN user_profiles up ON up.user_id = u.user_id
                 WHERE up.display_name = ? AND u.deleted_at IS NULL`,
                [identifier],
            );
            if (profiles.length !== 1) {
                return res.status(401).json({ message: 'اسم المستخدم أو كلمة المرور غير صحيحة' });
            }
            users = profiles;
        }

        if (users.length !== 1) {
            return res.status(401).json({ message: 'البريد الإلكتروني أو كلمة المرور غير صحيحة' });
        }

        const user = users[0];
        if (!user.email_verified_at) {
            return res.status(403).json({ message: 'يرجى تأكيد البريد الإلكتروني قبل تسجيل الدخول.' });
        }
        if (user.status !== 'active') {
            return res.status(403).json({ message: inactiveMessage });
        }
        if (!verifyPassword(password, user.password_hash)) {
            return res.status(401).json({ message: 'البريد الإلكتروني أو كلمة المرور غير صحيحة' });
        }

        await db.query('UPDATE users SET last_login_at = NOW() WHERE user_id = ?', [user.user_id]);
        return loginResponse(res, user);
    } catch (error) {
        console.error('Login Error:', error);
        return res.status(500).json({ message: 'حدث خطأ في الخادم أثناء محاولة تسجيل الدخول' });
    }
};

export const register = async (req, res) => {
    try {
        if ((req.files?.length || req.body?.ownerIntent != null) && req.body?.ownerIntent !== 'owner') {
            return res.status(400).json({ success: false, message: 'حدّد نوع الحساب قبل إرسال إثبات الملكية.' });
        }
        const name = typeof req.body?.name === 'string' ? req.body.name.trim().replace(/\s+/g, ' ') : '';
        const firstName = name ? splitName(name).firstName : String(req.body?.first_name ?? '').trim();
        const lastName = name ? splitName(name).lastName : String(req.body?.last_name ?? '').trim();
        const email = typeof req.body?.email === 'string' ? req.body.email.trim().toLowerCase() : '';
        const password = typeof req.body?.password === 'string' ? req.body.password : '';
        const confirmPassword = req.body?.confirm_password;

        if (!firstName || !email || !password) {
            return res.status(400).json({ success: false, message: 'الرجاء تعبئة جميع الحقول المطلوبة' });
        }
        if (name ? name.length > 100 : (firstName.length + lastName.length + 1) > 100) {
            return res.status(400).json({ success: false, message: 'الاسم طويل جداً' });
        }
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || email.length > 255) {
            return res.status(400).json({ success: false, message: 'البريد الإلكتروني غير صالح' });
        }
        if (password.length < 6 || password.length > 128) {
            return res.status(400).json({ success: false, message: 'كلمة المرور يجب أن تكون من 6 إلى 128 خانة' });
        }
        if (confirmPassword !== undefined && confirmPassword !== password) {
            return res.status(400).json({ success: false, message: 'كلمتا المرور غير متطابقتين' });
        }

        const parsedAge = req.body?.age === undefined ? null : Number.parseInt(req.body.age, 10);
        if (parsedAge !== null && (!Number.isInteger(parsedAge) || parsedAge < 10 || parsedAge > 120)) {
            return res.status(400).json({ success: false, message: 'الرجاء إدخال عمر صحيح' });
        }
        const gender = req.body?.gender === undefined ? null : String(req.body.gender).toLowerCase();
        if (gender !== null && !['male', 'female'].includes(gender)) {
            return res.status(400).json({ success: false, message: 'قيمة الجنس غير صالحة' });
        }
        const displayName = [firstName, lastName].filter(Boolean).join(' ').trim();
        const pending = await emailVerificationService.registerPendingUser({
            firstName,
            lastName,
            email,
            passwordHash: hashPassword(password),
            phone: req.body?.ownerIntent === 'owner' ? null : req.body?.phone || null,
            ownerRequest: req.body?.ownerIntent === 'owner' ? {
                businessName: req.body.businessName ?? '',
                phone: req.body.phone,
                images: req.files || [],
            } : null,
            age: parsedAge,
            gender,
            displayName,
        });
        return res.status(202).json({
            success: true,
            emailVerificationRequired: true,
            email: pending.email,
            message: 'أُنشئ الحساب. أدخل رمز التحقق المرسل إلى بريدك الإلكتروني لتفعيله.',
        });
    } catch (error) {
        if (error instanceof OwnerApplicationError) {
            return res.status(error.status).json({ success: false, message: error.message });
        }
        if (error instanceof EmailVerificationError) {
            return res.status(error.status).json({
                success: false,
                message: error.message,
                ...(error.accountCreated ? { emailVerificationRequired: true, email: error.email } : {}),
            });
        }
        if (error?.code === 'ER_DUP_ENTRY') {
            return res.status(409).json({ success: false, message: 'البريد الإلكتروني مستخدم بالفعل' });
        }
        console.error('Register Error:', error);
        return res.status(500).json({ success: false, message: 'حدث خطأ في الخادم أثناء محاولة إنشاء الحساب' });
    }
};

export const verifyEmail = async (req, res) => {
    try {
        const verified = await emailVerificationService.verifyCode(req.body?.email, req.body?.code);
        const [[user]] = await db.query(`${accountSql} WHERE u.user_id = ?`, [verified.user_id]);
        return res.json({
            success: true,
            message: 'تم تأكيد البريد الإلكتروني بنجاح.',
            token: createSessionToken(user.user_id),
            user: publicUser(user),
        });
    } catch (error) {
        if (error instanceof EmailVerificationError) {
            return res.status(error.status).json({ success: false, message: error.message });
        }
        console.error('Email verification error:', error.code || error.message);
        return res.status(500).json({ success: false, message: 'تعذر تأكيد البريد الإلكتروني حاليًا.' });
    }
};

export const resendEmailVerification = async (req, res) => {
    try {
        await emailVerificationService.resendCode(req.body?.email);
        return res.status(202).json({
            success: true,
            message: 'إذا كان البريد مرتبطًا بحساب غير مؤكد، فسيُرسل إليه رمز التحقق.',
        });
    } catch (error) {
        if (error instanceof EmailVerificationError) {
            return res.status(error.status).json({ success: false, message: error.message });
        }
        console.error('Resend email verification error:', error.code || error.message);
        return res.status(500).json({ success: false, message: 'تعذر إرسال رمز التحقق حاليًا.' });
    }
};

export const requestPasswordReset = async (req, res) => {
    try {
        await passwordResetService.requestCode(req.body?.email);
        return res.status(202).json({ success: true, message: passwordResetRequestMessage });
    } catch (error) {
        if (error instanceof PasswordResetError) {
            return res.status(error.status).json({ success: false, message: error.message });
        }
        console.error('Password reset request error:', error.code || error.message);
        return res.status(500).json({ success: false, message: 'تعذر بدء استعادة كلمة المرور حاليًا.' });
    }
};

export const verifyPasswordResetCode = async (req, res) => {
    try {
        await passwordResetService.verifyCode(req.body?.email, req.body?.code);
        return res.json({ success: true, valid: true, message: 'تم التحقق من الرمز. أدخل كلمة المرور الجديدة.' });
    } catch (error) {
        if (error instanceof PasswordResetError) {
            return res.status(error.status).json({ success: false, message: error.message });
        }
        console.error('Password reset code verification error:', error.code || error.message);
        return res.status(500).json({ success: false, message: 'تعذر التحقق من رمز الاستعادة حاليًا.' });
    }
};

export const completePasswordReset = async (req, res) => {
    try {
        await passwordResetService.resetPassword(req.body?.email, req.body?.code, req.body?.password);
        return res.json({ success: true, message: 'تم تغيير كلمة المرور بنجاح. يمكنك تسجيل الدخول الآن.' });
    } catch (error) {
        if (error instanceof PasswordResetError) {
            return res.status(error.status).json({ success: false, message: error.message });
        }
        console.error('Password reset completion error:', error.code || error.message);
        return res.status(500).json({ success: false, message: 'تعذر تغيير كلمة المرور حاليًا.' });
    }
};

export const getCurrentUser = async (req, res) => {
    try {
        const [rows] = await db.query(
            `${accountSql} WHERE u.user_id = ? AND u.deleted_at IS NULL LIMIT 1`,
            [req.userId],
        );
        if (!rows.length) {
            return res.status(401).json({ message: 'انتهت صلاحية الجلسة. يرجى تسجيل الدخول مجدداً.' });
        }
        if (rows[0].status !== 'active') {
            return res.status(403).json({ message: 'تم إيقاف أو حظر حسابك.' });
        }
        return res.set('Cache-Control', 'no-store').json({ success: true, user: publicUser(rows[0]) });
    } catch (error) {
        console.error('Get current user error:', error);
        return res.status(500).json({ message: 'تعذر تحميل بيانات الحساب حالياً.' });
    }
};
