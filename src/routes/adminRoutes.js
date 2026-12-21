import express from 'express';
import {
  getPendingPlaces,
  reviewPlaceRequest,
  addPlaceByAdmin,
  updatePlaceByAdmin,
  deletePlaceByAdmin,
  getAllUsersWithReviews,
  toggleUserBan,
  deleteReviewByAdmin
} from '../controllers/adminController.js';
import verifyAdmin from '../config/middleware.js';

const router = express.Router();

// 1. إدارة طلبات الأونر (الموافقة والرفض)
router.get('/places/pending', verifyAdmin, getPendingPlaces);         // عرض الطلبات المعلقة
router.put('/places/:id/review', verifyAdmin, reviewPlaceRequest);    // قبول (approved) أو رفض (rejected)

// 2. إدارة الأماكن مباشرة من الأدمن
router.post('/places', verifyAdmin, addPlaceByAdmin);                 // إضافة مكان مباشر
router.put('/places/:id', verifyAdmin, updatePlaceByAdmin);           // تعديل أي مكان
router.delete('/places/:id', verifyAdmin, deletePlaceByAdmin);        // حذف أي مكان

// 3. إدارة المستخدمين والتعليقات
router.get('/users-reviews', verifyAdmin, getAllUsersWithReviews);    // عرض كل المستخدمين مع تعليقاتهم
router.put('/users/:id/status', verifyAdmin, toggleUserBan);          // حظر (suspended) أو تفعيل (active)
router.delete('/reviews/:id', verifyAdmin, deleteReviewByAdmin);      // حذف تعليق مخالف

export default router;