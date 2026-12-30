import express from 'express';
import { parseProofUploads } from '../ownerProofs.js';
import rateLimit from 'express-rate-limit';
import {
    getMyOwnerApplication,
    submitOwnerApplication,
} from '../controllers/ownerApplicationController.js';
import { verifyUser } from '../config/middleware.js';

const router = express.Router();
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

router.get('/applications/me', verifyUser, getMyOwnerApplication);
router.post('/applications', verifyUser, submissionLimiter, parseProofUploads, submitOwnerApplication);

export default router;
