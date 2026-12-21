import express from 'express';
import { login, register } from '../controllers/authController.js';

const router = express.Router();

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

            if (currentErrors === 3) {
                lockUntilTime[ip] = Date.now() + (1 * 60 * 1000);
            } else if (currentErrors === 5) {
                lockUntilTime[ip] = Date.now() + (3 * 60 * 1000);
            } else if (currentErrors >= 7) {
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
router.post('/register', register);

export default router;
