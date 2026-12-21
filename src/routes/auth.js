<<<<<<< HEAD
import express from 'express';
import { login, register } from '../controllers/authController.js'; // ✨ تعديل: تم استدعاء دالة الـ register من الـ Controller

const router = express.Router();

// 🧠 سجلات سرية في الذاكرة لتتبع الأخطاء لكل جهاز (IP)
const failureAttempts = {}; // بعد المحاولات الفاشلة
const lockUntilTime = {};   // يخزن وقت انتهاء الحظر بالملي ثانية

// 🚀 البرمجية الوسيطة (حارس الأمن التصاعدي المطور الحين)
const incrementalAuthGuard = (req, res, next) => {
    const ip = req.ip;
    const now = Date.now();

    // 1. فحص هل هاد الـ IP واقع تحت فترة الحظر حالياً؟
    if (lockUntilTime[ip] && now < lockUntilTime[ip]) {
        const timeLeft = Math.ceil((lockUntilTime[ip] - now) / 1000); // حساب الثواني المتبقية بالثانية
        const totalErrors = failureAttempts[ip] || 0;

        let lockMessage = "دقيقة واحدة";
        if (totalErrors >= 5 && totalErrors < 7) lockMessage = "3 دقائق";
        if (totalErrors >= 7) lockMessage = "15 دقيقة";

        return res.status(429).json({ 
            message: `عذراً، لقد تجاوزت الحد الأقصى للمحاولات. تم حظر جهازك مؤقتاً لمدة [ ${lockMessage} ] لحماية الحساب. يرجى الانتظار ${timeLeft} ثانية قبل إعادة المحاولة.` 
        });
    }

    // 2. إذا انتهى وقت الحظر القديم والمستخدم رجع يحاول، بنسمح للطلب يمر للـ Login
    // وسنقوم بالتقاط رد السيرفر؛ إذا السيرفر رجع خطأ 401 (يعني الباسورد غلط)، بنزيد العداد فوراً!
    
    // حركة برمجية ذكية لالتقاط رد الـ Controller بدون تعديل ملفات أخرى:
    const originalJson = res.json;
    res.json = function (data) {
        // إذا رجع الـ controller كود خطأ بالباسورد أو الإيميل (حالة 401)
        if (res.statusCode === 401) {
            failureAttempts[ip] = (failureAttempts[ip] || 0) + 1;
            const currentErrors = failureAttempts[ip];

            // تطبيق قواعد البزنس رول التصاعدية بدقة الحين عند الفشل الحقيقي:
            if (currentErrors === 3) {
                lockUntilTime[ip] = Date.now() + (1 * 60 * 1000);  // 🔒 قفل دقيقة بعد أول 3 أخطاء
            } else if (currentErrors === 5) {
                lockUntilTime[ip] = Date.now() + (3 * 60 * 1000);  // 🔒 قفل 3 دقائق بعد محاولتين إضافيتين
            } else if (currentErrors >= 7) {
                lockUntilTime[ip] = Date.now() + (15 * 60 * 1000); // 🔒 قفل ربع ساعة لامتناهي لو استمر بالهجوم
            }
        } else if (res.statusCode === 200) {
            // 🎉 إذا نجح تسجيل الدخول، بنصفر عداد الأخطاء لهذا الـ IP فوراً!
            failureAttempts[ip] = 0;
            lockUntilTime[ip] = 0;
        }
        
        return originalJson.call(this, data);
    };

    next();
};

// 🚀 تفعيل الرابط وحمايته بالحارس التصاعدي المكتمل الحين
router.post('/login', incrementalAuthGuard, login);

// ✨ الرابط الجديد المطور لإنشاء الحساب لأول مرة (يمر مباشرة دون تقييد الحارس الأمني للـ Login)
router.post('/register', register);
=======
import { promisify } from 'node:util';
import { randomBytes, scrypt as scryptCallback, timingSafeEqual } from 'node:crypto';
import bcrypt from 'bcryptjs';
import express from 'express';
import db from '../config/db.js';
import { createSessionToken, requireAuth } from '../middleware/requireAuth.js';

const router = express.Router();
const scrypt = promisify(scryptCallback);

function publicUser(row) {
  return {
    user_id: String(row.user_id),
    name: row.name,
    first_name: row.first_name,
    last_name: row.last_name,
    email: row.email,
    role: row.role,
    status: row.status,
    created_at: row.created_at,
  };
}

async function getPublicUser(userId, executor = db) {
  const [rows] = await executor.query(
    `SELECT u.user_id,
            COALESCE(NULLIF(up.display_name, ''), CONCAT_WS(' ', u.first_name, u.last_name)) AS name,
            u.first_name, u.last_name, u.email, u.role, u.status, u.created_at
       FROM users AS u
       LEFT JOIN user_profiles AS up ON up.user_id = u.user_id
      WHERE u.user_id = ? AND u.deleted_at IS NULL
      LIMIT 1`,
    [userId],
  );
  return rows[0] || null;
}

async function hashPassword(password) {
  const salt = randomBytes(16).toString('hex');
  const hash = await scrypt(password, salt, 64);
  return `scrypt$v1$${salt}$${hash.toString('hex')}`;
}

async function verifyPassword(password, storedHash) {
  if (typeof storedHash !== 'string') return false;
  if (storedHash.startsWith('$2')) {
    return bcrypt.compare(password, storedHash);
  }

  const [algorithm, version, salt, hashHex, extra] = storedHash.split('$');
  if (algorithm !== 'scrypt' || version !== 'v1' || extra !== undefined
      || !/^[a-f\d]{32}$/i.test(salt || '') || !/^[a-f\d]{128}$/i.test(hashHex || '')) return false;
  const actual = await scrypt(password, salt, 64);
  const expected = Buffer.from(hashHex, 'hex');
  return actual.length === expected.length && timingSafeEqual(actual, expected);
}

router.post('/register', async (req, res) => {
  const name = typeof req.body?.name === 'string' ? req.body.name.trim() : '';
  const email = typeof req.body?.email === 'string' ? req.body.email.trim().toLowerCase() : '';
  const password = typeof req.body?.password === 'string' ? req.body.password : '';
  const [firstName, ...lastNameParts] = name.split(/\s+/);
  const lastName = lastNameParts.join(' ');

  if (!name || name.length > 150 || firstName.length > 100 || lastName.length > 100
      || email.length > 255 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    return res.status(400).json({ message: 'يرجى إدخال الاسم والبريد الإلكتروني بشكل صحيح.' });
  }
  if (password.length < 8 || password.length > 128) {
    return res.status(400).json({ message: 'يجب أن تتكون كلمة المرور من 8 أحرف على الأقل.' });
  }

  let connection;
  let transactionStarted = false;
  try {
    connection = await db.getConnection();
    const passwordHash = await hashPassword(password);
    await connection.beginTransaction();
    transactionStarted = true;
    const [result] = await connection.query(
      `INSERT INTO users (first_name, last_name, email, password_hash)
       VALUES (?, ?, ?, ?)`,
      [firstName, lastName, email, passwordHash],
    );
    await connection.query(
      'INSERT INTO user_profiles (user_id, display_name, preferred_language) VALUES (?, ?, ?)',
      [result.insertId, name, /[ء-ي]/.test(name) ? 'ar' : 'en'],
    );
    // Reuse the transaction connection so concurrent registrations cannot exhaust the pool.
    const user = await getPublicUser(result.insertId, connection);
    if (!user) throw new Error('Registered user could not be loaded');
    const token = createSessionToken(result.insertId);
    await connection.commit();
    transactionStarted = false;
    return res.status(201).json({ token, user: publicUser(user) });
  } catch (error) {
    if (connection && transactionStarted) {
      try {
        await connection.rollback();
      } catch (rollbackError) {
        console.error('Error rolling back registration:', rollbackError.code || rollbackError.message);
      }
    }
    if (error.code === 'ER_DUP_ENTRY') {
      return res.status(409).json({ message: 'هذا البريد الإلكتروني مسجل بالفعل.' });
    }
    console.error('Error registering user:', error.code || error.message);
    return res.status(500).json({ message: 'تعذر إنشاء الحساب حالياً.' });
  } finally {
    connection?.release();
  }
});

router.post('/login', async (req, res) => {
  const identifier = typeof req.body?.identifier === 'string' ? req.body.identifier.trim() : '';
  const password = typeof req.body?.password === 'string' ? req.body.password : '';
  if (!identifier || identifier.length > 255 || !password || password.length > 128) {
    return res.status(400).json({ message: 'أدخل البريد الإلكتروني أو اسم المستخدم وكلمة المرور.' });
  }

  try {
    // Prefer the unique email; display names are accepted only when unambiguous.
    let [rows] = await db.query(
      `SELECT user_id, password_hash, status FROM users
        WHERE deleted_at IS NULL AND LOWER(email) = LOWER(?) LIMIT 1`,
      [identifier],
    );
    if (!rows.length) {
      [rows] = await db.query(
        `SELECT u.user_id, u.password_hash, u.status
         FROM users AS u
         LEFT JOIN user_profiles AS up ON up.user_id = u.user_id
        WHERE u.deleted_at IS NULL
          AND (up.display_name = ? OR CONCAT_WS(' ', u.first_name, u.last_name) = ?)
        LIMIT 2`,
        [identifier, identifier],
      );
    }
    const account = rows[0];
    if (rows.length !== 1 || !(await verifyPassword(password, account.password_hash))) {
      return res.status(401).json({ message: 'بيانات تسجيل الدخول غير صحيحة.' });
    }
    if (account.status !== 'active') {
      return res.status(403).json({ message: 'هذا الحساب غير نشط حالياً.' });
    }

    const user = await getPublicUser(account.user_id);
    return res.json({ token: createSessionToken(account.user_id), user: publicUser(user) });
  } catch (error) {
    console.error('Error signing in user:', error.code || error.message);
    return res.status(500).json({ message: 'تعذر تسجيل الدخول حالياً.' });
  }
});

router.get('/me', requireAuth, async (req, res) => {
  try {
    const user = await getPublicUser(req.userId);
    if (!user || user.status !== 'active') {
      return res.status(401).json({ message: 'انتهت صلاحية الجلسة. يرجى تسجيل الدخول مجدداً.' });
    }
    return res.json({ user: publicUser(user) });
  } catch (error) {
    console.error('Error fetching user profile:', error.code || error.message);
    return res.status(500).json({ message: 'تعذر تحميل بيانات الحساب حالياً.' });
  }
});
>>>>>>> 3f3eb36b4137bbec9f050f17e9e4ea04129e794b

export default router;
