import express from 'express';
import db from '../config/db.js';
import { requireAuth } from '../middleware/requireAuth.js';
import { notifyAccount, watchAccount } from '../notificationEvents.js';

const router = express.Router();
router.use(requireAuth, (req, res, next) => {
    res.set('Cache-Control', 'no-store');
    next();
});

router.get('/events', watchAccount);
router.get('/', async (req, res, next) => {
    try {
        const [rows] = await db.query(
            `SELECT CAST(notification_id AS CHAR) AS id, notification_type AS type, title, message,
                    is_read, UNIX_TIMESTAMP(created_at) AS created_seconds, entity_type, entity_id,
                    (SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0) AS unread
             FROM notifications WHERE user_id = ?
             ORDER BY notification_id DESC LIMIT 50`, [req.userId, req.userId]);
        const notifications = rows.map(({ unread, created_seconds, ...item }) => ({
            ...item, is_read: Boolean(item.is_read), created_at: new Date(Number(created_seconds) * 1000),
        }));
        res.json({ notifications, unreadCount: Number(rows[0]?.unread || 0) });
    } catch (error) { next(error); }
});

async function markRead(req, res, next) {
    const { id } = req.params;
    if (id !== undefined && !/^[1-9]\d{0,19}$/.test(id)) return res.sendStatus(400);
    try {
        const [result] = await db.query(
            'UPDATE notifications SET is_read = 1, read_at = NOW() WHERE user_id = ? AND is_read = 0'
            + (id ? ' AND notification_id = ?' : ''), id ? [req.userId, id] : [req.userId]);
        if (result.affectedRows) notifyAccount(req.userId);
        res.status(204).end();
    } catch (error) { next(error); }
}
router.patch('/read-all', markRead);
router.patch('/:id/read', markRead);
export default router;
