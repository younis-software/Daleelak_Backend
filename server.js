import express from 'express';
import cors from 'cors';
import dotenv from 'dotenv';
import db from './src/config/db.js'; 
import placesRoutes from './src/routes/places.js'; 
import authRoutes from './src/routes/auth.js'; 
import adminRoutes from './src/routes/adminRoutes.js';
import ownerRoutes from './src/routes/ownerRoutes.js'; // 1. استدعاء مسارات صاحب المكان (Owner)
import userRoutes from './src/routes/userRoutes.js';   // 2. استدعاء مسارات المستخدمين (التعليقات والمفضلة)

dotenv.config();

const app = express();
const PORT = process.env.PORT || 5020;


app.use(express.json());
app.use(cors());
app.get('/', (req, res) => {
    res.send('مرحباً بك في خادم منصة دليلك الحقيقي والمليء ببيانات الأردن!');
});

// الروابط والـ APIs الرسمية والآمنة للمشروع كامل
app.use('/api/places', placesRoutes);
app.use('/api/auth', authRoutes);
app.use('/api/admin', adminRoutes);
app.use('/api/owner', ownerRoutes); // 3. تفعيل روابط صاحب المكان
app.use('/api/users', userRoutes);  // 4. تفعيل روابط التعليقات والمفضلة

// تشغيل السيرفر
app.listen(PORT, () => {
    console.log(`Server is running on http://localhost:${PORT}`);
});
