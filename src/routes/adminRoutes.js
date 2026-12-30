import { validateHours } from '../placeHours.js';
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
import {
  decideOwnerApplication,
  getOwnerApplicationDetails,
  getOwnerApplicationImage,
  listOwnerApplications,
  retryOwnerApplicationEmail,
} from '../controllers/ownerApplicationController.js';
import verifyAdmin from '../config/middleware.js';

const router = express.Router();

router.get('/owner-applications', verifyAdmin, listOwnerApplications);
router.get('/owner-applications/:id/images/:imageId', verifyAdmin, getOwnerApplicationImage);
router.get('/owner-applications/:id', verifyAdmin, getOwnerApplicationDetails);
router.put('/owner-applications/:id/decision', verifyAdmin, decideOwnerApplication);
router.post('/owner-applications/:id/resend-email', verifyAdmin, retryOwnerApplicationEmail);

// 1. إدارة طلبات الأونر (الموافقة والرفض)
router.get('/places/pending', verifyAdmin, getPendingPlaces);         // عرض الطلبات المعلقة
router.put('/places/:id/review', verifyAdmin, reviewPlaceRequest);    // قبول (approved) أو رفض (rejected)

// 2. إدارة الأماكن مباشرة من الأدمن
router.post('/places', verifyAdmin, validateHours(), addPlaceByAdmin);                 // إضافة مكان مباشر
router.put('/places/:id', verifyAdmin, validateHours(), updatePlaceByAdmin);           // تعديل أي مكان
router.delete('/places/:id', verifyAdmin, deletePlaceByAdmin);        // حذف أي مكان

// 3. إدارة المستخدمين والتعليقات
router.get('/users-reviews', verifyAdmin, getAllUsersWithReviews);    // عرض كل المستخدمين مع تعليقاتهم
router.put('/users/:id/status', verifyAdmin, toggleUserBan);          // حظر (suspended) أو تفعيل (active)
router.delete('/reviews/:id', verifyAdmin, deleteReviewByAdmin);      // حذف تعليق مخالف

export default router;