import { parseProofUploads } from '../ownerProofs.js';
import express from 'express';
import rateLimit from 'express-rate-limit';
import {
    getCurrentUser,
    googleLogin,
    login,
    register,
    resendEmailVerification,
    requestPasswordReset,
    verifyPasswordResetCode,
    completePasswordReset,
    verifyEmail,
} from '../controllers/authController.js';
import { requireAuth } from '../middleware/requireAuth.js';

const router = express.Router();
const registrationLimiter = rateLimit({
    windowMs: 60 * 60 * 1000,
    limit: 10,
    standardHeaders: 'draft-8',
    legacyHeaders: false,
    handler: (req, res) => res.status(429).json({ message: 'تجاوزت عدد محاولات إنشاء الحساب. حاول لاحقًا.' }),
});
const emailCodeLimiter = rateLimit({
    windowMs: 15 * 60 * 1000,
    limit: 20,
    standardHeaders: 'draft-8',
    legacyHeaders: false,
    handler: (req, res) => res.status(429).json({ message: 'تجاوزت عدد محاولات تأكيد البريد. حاول لاحقًا.' }),
});
const passwordResetLimiter = rateLimit({
    windowMs: 15 * 60 * 1000,
    limit: 20,
    standardHeaders: 'draft-8',
    legacyHeaders: false,
    handler: (req, res) => res.status(429).json({ message: 'تجاوزت عدد محاولات استعادة كلمة المرور. حاول لاحقًا.' }),
});

// 🧠 سجلات سرية في الذاكرة لتتبع الأخطاء لكل جهاز (IP)
const failureAttempts = {};
const lockUntilTime = {};

// 🚀 البرمجية الوسيطة (حارس الأمن التصاعدي)
const incrementalAuthGuard = (req, res, next) => {
    const ip = req.ip;
    const now = Date.now();

    if (lockUntilTime[ip] && now < lockUntilTime[ip]) {
        const timeLeft = Math.ceil((lockUntilTime[ip] - now) / 1000);
        const totalErrors = failureAttempts[ip] || 0;

        let lockMessage = "دقيقة واحدة";
        if (totalErrors >= 5 && totalErrors < 7) lockMessage = "3 دقائق";
        if (totalErrors >= 7) lockMessage = "15 دقيقة";

        return res.status(429).json({ 
            message: `عذراً، لقد تجاوزت الحد الأقصى للمحاولات. تم حظر جهازك مؤقتاً لمدة [ ${lockMessage} ] لحماية الحساب. يرجى الانتظار ${timeLeft} ثانية قبل إعادة المحاولة.` 
        });
    }

    const originalJson = res.json;
    res.json = function (data) {
        if (res.statusCode === 401) {
            failureAttempts[ip] = (failureAttempts[ip] || 0) + 1;
            const currentErrors = failureAttempts[ip];

            if (currentErrors === 10) {
                lockUntilTime[ip] = Date.now() + (1 * 60 * 1000);
            } else if (currentErrors === 15) {
                lockUntilTime[ip] = Date.now() + (3 * 60 * 1000);
            } else if (currentErrors >= 20) {
                lockUntilTime[ip] = Date.now() + (15 * 60 * 1000);
            }
        } else if (res.statusCode === 200) {
            failureAttempts[ip] = 0;
            lockUntilTime[ip] = 0;
        }
        
        return originalJson.call(this, data);
    };

    next();
};

router.post('/login', incrementalAuthGuard, login);
router.post('/google', rateLimit({
    windowMs: 15 * 60 * 1000,
    limit: 30,
    standardHeaders: 'draft-8',
    legacyHeaders: false,
    handler: (req, res) => res.status(429).json({ message: 'تجاوزت عدد محاولات الدخول عبر Google. حاول لاحقًا.' }),
}), googleLogin);
router.post('/register', registrationLimiter, parseProofUploads, register);
router.post('/verify-email', emailCodeLimiter, verifyEmail);
router.post('/resend-verification', emailCodeLimiter, resendEmailVerification);
router.post('/password-reset/request', passwordResetLimiter, requestPasswordReset);
router.post('/password-reset/verify', passwordResetLimiter, verifyPasswordResetCode);
router.post('/password-reset/complete', passwordResetLimiter, completePasswordReset);
router.get('/me', requireAuth, getCurrentUser);

export default router;
