import express from 'express';
import { addPlaceByOwner, getMyPlaces, updateMyPlace, deleteMyPlace } from '../controllers/ownerController.js';
import { verifyOwner } from '../config/middleware.js';

const router = express.Router();

// جميع هذه المسارات محمية ولا تعمل إلا بتوكن صاحب مكان (Owner)
router.post('/places', verifyOwner, addPlaceByOwner);       // إضافة مكان جديد (ينزل pending)
router.get('/my-places', verifyOwner, getMyPlaces);         // عرض أماكن الأونر وحالة موافقتها
router.put('/places/:id', verifyOwner, updateMyPlace);      // تعديل بيانات مكان تابع للأونر
router.delete('/places/:id', verifyOwner, deleteMyPlace);   // حذف مكان تابع للأونر (Soft Delete)

export default router;
