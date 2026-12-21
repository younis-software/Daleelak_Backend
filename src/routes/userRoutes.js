import express from 'express';
import {
  addOrUpdateReview,
  toggleFavorite,
  getMyFavorites,
  getMyProfile,
  updateMyProfile
} from '../controllers/userController.js';
import { verifyUser } from '../config/middleware.js';

const router = express.Router();

// جميع هذه المسارات تتطلب تسجيل دخول (Token)

// 1. البروفايل الشخصي (جلب وتعديل البيانات)
router.get('/profile', verifyUser, getMyProfile);
router.put('/profile', verifyUser, updateMyProfile);

// 2. التقييمات والتعليقات
router.post('/reviews/:placeId', verifyUser, addOrUpdateReview);

// 3. الأماكن المحفوظة (المفضلة)
router.post('/favorites/:placeId', verifyUser, toggleFavorite);
router.get('/favorites', verifyUser, getMyFavorites);

export default router;
