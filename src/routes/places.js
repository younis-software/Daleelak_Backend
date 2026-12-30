import { watchPlaces } from '../placeEvents.js';
import express from 'express';
import rateLimit from 'express-rate-limit';
import { 
    getPulseStats,
    getPlaceById, 
    getOpenNowCount,          
    getNearbyPlaces,          
    getTrendingPlaces,        
    getAllPlacesWithFilters,
    getCategoriesAndLocations
} from '../controllers/placesController.js';


const router = express.Router();

const placesLimiter = rateLimit({
    windowMs: 1 * 60 * 1000, // دقيقة واحدة
    max: 150, // الحد الأقصى 150 طلب في الدقيقة لكل IP
    message: { success: false, message: 'عذراً، تم حظر جهازك مؤقتاً بسبب كثرة الطلبات.' }
});

// ==========================================
// 🔓 روابط عامة ومصفاة (متوافقة مع جميع شاشاتك)
// ==========================================

// 1. صفحة كل الأماكن + الفلترة بالتصنيف والمنطقة + دعم نتائج AI
router.get('/', placesLimiter, getAllPlacesWithFilters);

// 2. رابط إضافي لصفحة اكتشف والبحث المفلتر
router.get('/explore', placesLimiter, getAllPlacesWithFilters);
router.get('/pulse-stats', placesLimiter, getPulseStats);

// 3. عداد الأماكن الفاتحة الآن (للصفحة الرئيسية)
router.get('/changes', placesLimiter, watchPlaces);
router.get('/open-count', placesLimiter, getOpenNowCount);

// 4. أقرب 15 مكان جغرافي للـ GPS (لصفحة اكتشف + صفحة الـ 15 مكان)
router.get('/nearby', placesLimiter, getNearbyPlaces);

// 5. قوائم صفحة اكتشف تحت الخريطة (الأكثر زيارة، الأعلى تقييماً، الأكثر شهرة)
router.get('/trending', placesLimiter, getTrendingPlaces);

// جلب التصنيفات والمدن والمناطق للفلاتر
router.get('/filters-data', placesLimiter, getCategoriesAndLocations);

// 6. تفاصيل مكان محدد بالـ ID (مع الصور، المرافق، أوقات الدوام، التعليقات، ورابط جوجل ماب)
router.get('/:id', placesLimiter, getPlaceById);

export default router;
