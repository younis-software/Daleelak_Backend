import express from 'express';
import cors from 'cors';
import dotenv from 'dotenv';
import db from './src/config/db.js'; // استدعاء جسر قاعدة البيانات بالدوكر
import placesRoutes from './src/routes/places.js'; // استدعاء روابط الأماكن الحقيقية
import chatRoutes from './src/routes/chat.js';
import authRoutes from './src/routes/auth.js';
import favoritesRoutes from './src/routes/favorites.js';

// تفعيل قراءة ملف الـ .env
dotenv.config();

const app = express();
const PORT = process.env.PORT || 5020;

// الإعدادات البرمجية الأساسية
app.use(cors());
app.use(express.json());

// المسار الرئيسي لفحص عمل الخادم
app.get('/', (req, res) => {
    res.send('مرحباً بك في خادم منصة دليلك الحقيقي والمليء ببيانات الأردن!');
});

// 🚀 ربط مسارات الأماكن الحقيقية بالداتا بيس (بدل الكود الوهمي القديم)
// Let the launcher distinguish this backend and verify the places view is ready.
app.get('/api/health', async (req, res) => {
    try {
        await db.query('SELECT place_id FROM v_active_places LIMIT 1');
        res.json({ status: 'ok', service: 'daleelak-backend', database: 'ok' });
    } catch {
        res.status(503).json({ status: 'error', service: 'daleelak-backend', database: 'unavailable' });
    }
});

app.use('/api/places', placesRoutes);
app.use('/api/chat', chatRoutes);
app.use('/api/auth', authRoutes);
app.use('/api/favorites', favoritesRoutes);

// API clients expect JSON, including missing routes and malformed request bodies.
app.use('/api', (req, res) => {
    res.status(404).json({ message: 'الخدمة المطلوبة غير متاحة.' });
});
app.use((error, req, res, next) => {
    if (res.headersSent) return next(error);
    if (error.type === 'entity.parse.failed') {
        return res.status(400).json({ message: 'صيغة الطلب غير صالحة.' });
    }
    console.error('API request failed:', error.code || error.message);
    return res.status(500).json({ message: 'تعذر تنفيذ الطلب حالياً.' });
});

// تشغيل السيرفر
app.listen(PORT, () => {
    console.log(`Server is running on http://localhost:${PORT}`);
});

