import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import dotenv from 'dotenv';
import db from '../config/db.js';

dotenv.config();
const TOKEN_SECRET = process.env.SESSION_SECRET || randomBytes(32).toString('hex');

export function createSessionToken(userId) {
  const payload = Buffer.from(JSON.stringify({
    userId: String(userId),
    expiresAt: Date.now() + 7 * 24 * 60 * 60 * 1000,
  })).toString('base64url');
  const signature = createHmac('sha256', TOKEN_SECRET).update(payload).digest('base64url');
  return `${payload}.${signature}`;
}

export function getSessionUserId(token) {
  const [payload, signature, extra] = token.split('.');
  if (!/^[A-Za-z0-9_-]+$/.test(payload || '')
      || !/^[A-Za-z0-9_-]{43}$/.test(signature || '') || extra !== undefined) return null;

  const expected = createHmac('sha256', TOKEN_SECRET).update(payload).digest();
  let actual;
  try {
    actual = Buffer.from(signature, 'base64url');
  } catch {
    return null;
  }
  if (actual.length !== expected.length || !timingSafeEqual(actual, expected)) return null;

  try {
    const session = JSON.parse(Buffer.from(payload, 'base64url').toString('utf8'));
    if (typeof session.userId !== 'string' || !/^[1-9]\d{0,19}$/.test(session.userId)
        || !Number.isSafeInteger(session.expiresAt) || session.expiresAt <= Date.now()) return null;
    return session.userId;
  } catch {
    return null;
  }
}

export async function requireAuth(req, res, next) {
  const authorization = req.get('authorization') || '';
  const match = authorization.match(/^Bearer\s+(.+)$/i);
  const userId = match && match[1].length <= 2048 ? getSessionUserId(match[1]) : null;

  if (!userId) {
    return res.status(401).json({ message: 'يرجى تسجيل الدخول للمتابعة.' });
  }

  try {
    const [users] = await db.query(
      "SELECT user_id FROM users WHERE user_id = ? AND status = 'active' AND deleted_at IS NULL LIMIT 1",
      [userId],
    );
    if (!users.length) {
      return res.status(401).json({ message: 'انتهت صلاحية الجلسة. يرجى تسجيل الدخول مجدداً.' });
    }
    req.userId = userId;
    return next();
  } catch (error) {
    console.error('Error validating session:', error.code || error.message);
    return res.status(500).json({ message: 'تعذر التحقق من جلسة الدخول حالياً.' });
  }
}
