import jwt from 'jsonwebtoken';
import db from './db.js';
import { getSessionUserId } from '../middleware/requireAuth.js';

// دالة موحدة لفحص التوكن + فحص حالة الحساب في الداتا بيس فوراً لمنع المحظورين
const authenticateToken = async (req, res, requiredRole = null) => {
    const authHeader = req.headers['authorization'];
    const token = authHeader && authHeader.split(' ')[1];

    if (!token) {
        res.status(401).json({ success: false, message: 'عذراً، يجب تسجيل الدخول أولاً للقيام بهذه العملية' });
        return null;
    }

    try {
        let verified;
        let userId = getSessionUserId(token);
        if (userId) {
            verified = { id: Number(userId), user_id: Number(userId), role: null };
        } else {
            try {
                verified = jwt.verify(token, process.env.JWT_SECRET);
                userId = String(verified.id || verified.user_id);
            } catch {
                res.status(401).json({ success: false, message: 'بطاقة الدخول غير صالحة أو منتهية الصلاحية' });
                return null;
            }
        }

        const [users] = await db.query(
            'SELECT user_id, role, status FROM users WHERE user_id = ? AND deleted_at IS NULL',
            [userId]
        );

        if (users.length === 0) {
            res.status(401).json({ success: false, message: 'الحساب غير موجود' });
            return null;
        }

        const currentUser = users[0];

        if (currentUser.status !== 'active') {
            res.status(403).json({ success: false, message: 'تم إيقاف أو حظر حسابك من قبل الإدارة' });
            return null;
        }

        if (requiredRole && currentUser.role !== requiredRole) {
            res.status(403).json({ success: false, message: `عذراً، هذه الصلاحية خاصة بـ (${requiredRole}) فقط!` });
            return null;
        }

        return verified;
    } catch (error) {
        res.status(401).json({ success: false, message: 'بطاقة الدخول غير صالحة أو منتهية الصلاحية' });
        return null;
    }
};

const verifyAdmin = async (req, res, next) => {
    const user = await authenticateToken(req, res, 'admin');
    if (user) { req.user = user; next(); }
};

export const verifyOwner = async (req, res, next) => {
    const user = await authenticateToken(req, res, 'owner');
    if (user) { req.user = user; next(); }
};

export const verifyUser = async (req, res, next) => {
    const user = await authenticateToken(req, res, null);
    if (user) { req.user = user; next(); }
};

export default verifyAdmin;
