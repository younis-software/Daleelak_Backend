import express from 'express';

const router = express.Router();

const CHATBOT_TIMEOUT_MS = 60000;
const getChatbotUrl = () => process.env.CHATBOT_URL || 'http://127.0.0.1:5001';

router.post('/', async (req, res) => {
    const { message, session_id, location } = req.body || {};

    if (typeof message !== 'string' || !message.trim()) {
        return res.status(400).json({ error: 'يجب إرسال الرسالة كنص غير فارغ' });
    }

    try {
        const response = await fetch(`${getChatbotUrl()}/chat`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message, session_id, ...(location ? { location } : {}) }),
            signal: AbortSignal.timeout(CHATBOT_TIMEOUT_MS),
        });

        const data = await response.json();
        const { debug, ...publicData } = data;
        return res.status(response.status).json(publicData);
    } catch (error) {
        console.error('❌ تعذّر الاتصال بخدمة الشات بوت:', error.message);
        return res.status(503).json({ error: 'خدمة المساعد غير متاحة حالياً، يُرجى المحاولة لاحقاً.' });
    }
});

export default router;