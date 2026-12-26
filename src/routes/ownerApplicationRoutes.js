import express from 'express';
import multer from 'multer';
import rateLimit from 'express-rate-limit';
import {
    getMyOwnerApplication,
    submitOwnerApplication,
} from '../controllers/ownerApplicationController.js';
import { verifyUser } from '../config/middleware.js';

const router = express.Router();
const uploadProofs = multer({
    storage: multer.memoryStorage(),
    limits: { fileSize: 320000, files: 5, fields: 2, parts: 7 },
    fileFilter: (req, file, callback) => {
        if (file.mimetype !== 'image/jpeg') {
            callback(new multer.MulterError('LIMIT_UNEXPECTED_FILE', file.fieldname));
            return;
        }
        callback(null, true);
    },
});
const submissionLimiter = rateLimit({
    windowMs: 60 * 60 * 1000,
    limit: 5,
    standardHeaders: 'draft-8',
    legacyHeaders: false,
    handler: (req, res) => res.status(429).json({
        success: false,
        message: 'تجاوزت عدد محاولات تقديم الطلب. حاول لاحقًا.',
    }),
});

function parseProofUploads(req, res, next) {
    uploadProofs.array('proofs', 5)(req, res, error => {
        if (!error) return next();
        const tooLarge = error instanceof multer.MulterError && error.code === 'LIMIT_FILE_SIZE';
        return res.status(tooLarge ? 413 : 400).json({
            success: false,
            message: tooLarge
                ? 'حجم صورة الإثبات يجب ألا يتجاوز 320 كيلوبايت.'
                : 'تعذر قراءة صور الإثبات. أرفق حتى خمس صور بصيغة JPG.',
        });
    });
}

router.get('/applications/me', verifyUser, getMyOwnerApplication);
router.post('/applications', verifyUser, submissionLimiter, parseProofUploads, submitOwnerApplication);

export default router;
