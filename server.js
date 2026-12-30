import express from 'express';
import { fileURLToPath } from 'node:url';
import cors from 'cors';
import { commonsRoot, isCatalogPhoto } from './src/commonsPilot.js';
import dotenv from 'dotenv';
import db from './src/config/db.js';
import placesRoutes from './src/routes/places.js';
import notifications from './src/routes/notifications.js';
import authRoutes from './src/routes/auth.js';
import adminRoutes from './src/routes/adminRoutes.js';
import ownerRoutes from './src/routes/ownerRoutes.js';
import userRoutes from './src/routes/userRoutes.js';
import chatRoutes from './src/routes/chat.js';
import favoritesRoutes from './src/routes/favorites.js';
import ownerApplicationRoutes from './src/routes/ownerApplicationRoutes.js';

dotenv.config();

const app = express();
const PORT = process.env.PORT || 5020;

app.use(express.json());
app.use(cors());

// Only publish validated catalogue files, never the original OneDrive directory.
const photoRoot = fileURLToPath(new URL('./public/places_images/', import.meta.url));
app.use('/places_images/commons', (req, res, next) => {
    if (!isCatalogPhoto(req.path) || !/^\/osm_(node|way|relation)_\d+_[12]\.(jpg|png|webp)$/.test(req.path)) return res.sendStatus(404);
    res.set('X-Content-Type-Options', 'nosniff');
    next();
}, express.static(commonsRoot, { index: false, redirect: false, maxAge: '1h' }));
app.use('/places_images', (req, res, next) => {
    if (!/^\/[A-Za-z0-9_-]+_[12]\.(jpg|png|webp)$/.test(req.path)) return res.sendStatus(404);
    res.set('X-Content-Type-Options', 'nosniff');
    next();
}, express.static(photoRoot, { index: false, redirect: false, maxAge: '1h' }));

app.get('/', (req, res) => {
    res.send('مرحباً بك في خادم منصة دليلك الحقيقي والمليء ببيانات الأردن!');
});

// فحص صحة السيرفر وقاعدة البيانات
app.get('/api/health', async (req, res) => {
    try {
        await db.query('SELECT place_id FROM v_active_places LIMIT 1');
        res.json({ status: 'ok', service: 'daleelak-backend', database: 'ok' });
    } catch {
        res.status(503).json({ status: 'error', service: 'daleelak-backend', database: 'unavailable' });
    }
});

// الروابط والـ APIs الرسمية والآمنة للمشروع كامل
app.use('/api/places', placesRoutes);
app.use('/api/auth', authRoutes);
app.use('/api/notifications', notifications);
app.use('/api/admin', adminRoutes);
app.use('/api/owner', ownerRoutes);
app.use('/api/owner', ownerApplicationRoutes);
app.use('/api/users', userRoutes);
app.use('/api/chat', chatRoutes);
app.use('/api/favorites', favoritesRoutes);

// معالجة المسارات غير الموجودة وأخطاء صيغة JSON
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
