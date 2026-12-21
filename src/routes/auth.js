import express from 'express';
import { login, register } from '../controllers/authController.js'; // ✨ تعديل: تم استدعاء دالة الـ register من الـ Controller

const router = express.Router();

// 🧠 سجلات سرية في الذاكرة لتتبع الأخطاء لكل جهاز (IP)
const failureAttempts = {}; // بعد المحاولات الفاشلة
const lockUntilTime = {};   // يخزن وقت انتهاء الحظر بالملي ثانية

// 🚀 البرمجية الوسيطة (حارس الأمن التصاعدي المطور الحين)
const incrementalAuthGuard = (req, res, next) => {
    const ip = req.ip;
    const now = Date.now();

    // 1. فحص هل هاد الـ IP واقع تحت فترة الحظر حالياً؟
    if (lockUntilTime[ip] && now < lockUntilTime[ip]) {
        const timeLeft = Math.ceil((lockUntilTime[ip] - now) / 1000); // حساب الثواني المتبقية بالثانية
        const totalErrors = failureAttempts[ip] || 0;

        let lockMessage = "دقيقة واحدة";
        if (totalErrors >= 5 && totalErrors < 7) lockMessage = "3 دقائق";
        if (totalErrors >= 7) lockMessage = "15 دقيقة";

        return res.status(429).json({ 
            message: `عذراً، لقد تجاوزت الحد الأقصى للمحاولات. تم حظر جهازك مؤقتاً لمدة [ ${lockMessage} ] لحماية الحساب. يرجى الانتظار ${timeLeft} ثانية قبل إعادة المحاولة.` 
        });
    }

    // 2. إذا انتهى وقت الحظر القديم والمستخدم رجع يحاول، بنسمح للطلب يمر للـ Login
    // وسنقوم بالتقاط رد السيرفر؛ إذا السيرفر رجع خطأ 401 (يعني الباسورد غلط)، بنزيد العداد فوراً!
    
    // حركة برمجية ذكية لالتقاط رد الـ Controller بدون تعديل ملفات أخرى:
    const originalJson = res.json;
    res.json = function (data) {
        // إذا رجع الـ controller كود خطأ بالباسورد أو الإيميل (حالة 401)
        if (res.statusCode === 401) {
            failureAttempts[ip] = (failureAttempts[ip] || 0) + 1;
            const currentErrors = failureAttempts[ip];

            // تطبيق قواعد البزنس رول التصاعدية بدقة الحين عند الفشل الحقيقي:
            if (currentErrors === 3) {
                lockUntilTime[ip] = Date.now() + (1 * 60 * 1000);  // 🔒 قفل دقيقة بعد أول 3 أخطاء
            } else if (currentErrors === 5) {
                lockUntilTime[ip] = Date.now() + (3 * 60 * 1000);  // 🔒 قفل 3 دقائق بعد محاولتين إضافيتين
            } else if (currentErrors >= 7) {
                lockUntilTime[ip] = Date.now() + (15 * 60 * 1000); // 🔒 قفل ربع ساعة لامتناهي لو استمر بالهجوم
            }
        } else if (res.statusCode === 200) {
            // 🎉 إذا نجح تسجيل الدخول، بنصفر عداد الأخطاء لهذا الـ IP فوراً!
            failureAttempts[ip] = 0;
            lockUntilTime[ip] = 0;
        }
        
        return originalJson.call(this, data);
    };

    next();
};

// 🚀 تفعيل الرابط وحمايته بالحارس التصاعدي المكتمل الحين
router.post('/login', incrementalAuthGuard, login);

// ✨ الرابط الجديد المطور لإنشاء الحساب لأول مرة (يمر مباشرة دون تقييد الحارس الأمني للـ Login)
router.post('/register', register);

export default router;
