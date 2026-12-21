import db from '../config/db.js'; // استدعاء جسر الداتا بيس بالدوكر
import bcrypt from 'bcrypt';      // استدعاء مكتبة مقارنة الباسوردات المشفرة
import jwt from 'jsonwebtoken';    // استدعاء مكتبة إصدار بطاقات الدخول (Tokens)

export const login = async (req, res) => {
    try {
        // 1. استقبال البيانات القادمة من شاشة الفرونت إيند (الإيميل والباسورد)
        const { email, password } = req.body;

        // 2. فحص أمني: التأكد أن المستخدم كتب الإيميل والباسورد ولم يتركهما فارغين
        if (!email || !password) {
            return res.status(400).json({ message: 'الرجاء إدخال البريد الإلكتروني وكلمة المرور' });
        }

        // 3. الذهاب للداتا بيس والبحث عن هذا الإيميل بالتحديد (مع التأكد أن الحساب غير محذوف حذف ناعم)
        const [users] = await db.query('SELECT * FROM users WHERE email = ? AND deleted_at IS NULL', [email.trim().toLowerCase()]);

        // 4. إذا لم يجد الإيميل في الداتا بيس (المصفوفة فارغة)، ارفع شارة خطأ فوراً
        if (users.length === 0) {
            return res.status(401).json({ message: 'البريد الإلكتروني أو كلمة المرور غير صحيحة' });
        }

        const user = users[0]; // أخذ بيانات المستخدم الذي عثرنا عليه

        // 5. فحص حالة الحساب: إذا كان الحساب محظوراً (Banned)، ارفض دخوله
        if (user.status !== 'active') {
            return res.status(403).json({ message: 'هذا الحساب غير نشط أو محظور من قبل الإدارة' });
        }

        // 6. المقارنة السحرية: مقارنة الباسورد العادي القادم من الفرونت مع الهاش المشفر بالداتا بيس
        const isMatch = bcrypt.compareSync(password, user.password_hash);

        // 7. إذا لم يتطابق الباسورد، ارفع شارة خطأ 
        if (!isMatch) {
            return res.status(401).json({ message: 'البريد الإلكتروني أو كلمة المرور غير صحيحة' });
        }

        // ✨ التحديث الأمني الجديد المتبقي: تحديث خانة last_login_at بوقت السيرفر الحالي فورا عند نجاح الدخول
        await db.query('UPDATE users SET last_login_at = NOW() WHERE user_id = ?', [user.user_id]);

        // 8. إصدار بطاقة الدخول (JWT Token): نضع داخلها الـ ID والـ Role (أدمن أو مستخدم) كما هي في مشروعك
        const token = jwt.sign(
            { id: user.user_id, role: user.role },
            process.env.JWT_SECRET,
            { expiresIn: '24h' }
        );

        // 9. إرسال رد النجاح للفرونت إيند مع الحفاظ التام على هيكلة البيانات القديمة لضمان العداد والربط الصحيح
        res.json({
            message: 'تم تسجيل الدخول بنجاح!',
            token,
            user: {
                id: user.user_id, // حافظنا عليها تماماً عشان العداد والملفات المعتمدة عليها
                firstName: user.first_name,
                lastName: user.last_name,
                email: user.email,
                phone: user.phone,                  // تمت إضافتها للبروفايل
                profileImage: user.profile_image,    // تمت إضافتها للبروفايل
                role: user.role                     // مهمة جداً للفرونت إيند
            }
        });

    } catch (error) {
        console.error('Login Error:', error);
        res.status(500).json({ message: 'حدث خطأ في الخادم أثناء محاولة تسجيل الدخول' });
    }
};
export const register = async (req, res) => {
    try {
        // 1. استقبال جميع الحقول من شاشة إنشاء الحساب
        const { 
            first_name, 
            last_name, 
            email, 
            password, 
            confirm_password, 
            age, 
            gender, 
            role,
            phone 
        } = req.body;

        // 2. التحقق من الحقول الأساسية المطلوبة
        if (!first_name || !last_name || !email || !password || !confirm_password || !age || !gender) {
            return res.status(400).json({ 
                success: false,
                message: 'الرجاء تعبئة جميع الحقول المطلوبة (الاسم، الإيميل، كلمة المرور وتأكيدها، العمر، والجنس)' 
            });
        }

        // 3. التحقق من طول كلمة المرور وتطابقها
        if (password.length < 6) {
            return res.status(400).json({ 
                success: false,
                message: 'كلمة المرور يجب أن تكون 6 خانات على الأقل' 
            });
        }

        if (password !== confirm_password) {
            return res.status(400).json({ 
                success: false,
                message: 'كلمة المرور وتأكيد كلمة المرور غير متطابقتين' 
            });
        }

        // 4. التحقق من صحة العمر
        const parsedAge = parseInt(age);
        if (isNaN(parsedAge) || parsedAge < 10 || parsedAge > 120) {
            return res.status(400).json({ 
                success: false,
                message: 'الرجاء إدخال عمر صحيح' 
            });
        }

        // 5. التحقق من قيمة الجنس ('male' أو 'female')
        const normalizedGender = gender.toLowerCase().trim();
        if (!['male', 'female'].includes(normalizedGender)) {
            return res.status(400).json({ 
                success: false,
                message: 'قيمة الجنس يجب أن تكون male أو female' 
            });
        }

        // 6. تحديد الدور المسموح به أمنياً ('user' أو 'owner' فقط، ويمنع تسجيل 'admin')
        const finalRole = ['user', 'owner'].includes(role) ? role : 'user';

        // 7. تنظيف الإيميل والتحقق من عدم تكراره
        const cleanEmail = email.trim().toLowerCase();
        const [existingUser] = await db.query('SELECT user_id FROM users WHERE email = ?', [cleanEmail]);
        if (existingUser.length > 0) {
            return res.status(400).json({ 
                success: false,
                message: 'البريد الإلكتروني مستخدم بالفعل، الرجاء تسجيل الدخول' 
            });
        }

        // 8. تشفير كلمة المرور
        const saltRounds = 10;
        const password_hash = bcrypt.hashSync(password, saltRounds);
        const default_profile_image = '/uploads/profiles/default-avatar.png';

        // 9. حفظ المستخدم الجديد في جدول users
        const insertQuery = `
            INSERT INTO users 
            (first_name, last_name, email, password_hash, phone, age, gender, profile_image, role, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', NOW(), NOW())
        `;

        const [result] = await db.query(insertQuery, [
            first_name.trim(),
            last_name.trim(),
            cleanEmail,
            password_hash,
            phone || null,
            parsedAge,
            normalizedGender,
            default_profile_image,
            finalRole
        ]);

        const newUserId = result.insertId;

        // 10. إنشاء سجل بروفايل افتراضي في جدول user_profiles
        await db.query(
            `INSERT INTO user_profiles (user_id, display_name, preferred_language) VALUES (?, ?, 'ar')`,
            [newUserId, `${first_name.trim()} ${last_name.trim()}`]
        );

        return res.status(201).json({
            success: true,
            message: finalRole === 'owner' 
                ? 'تم إنشاء حساب صاحب المكان (Owner) بنجاح!' 
                : 'تم إنشاء حسابك بنجاح!',
            userId: newUserId,
            role: finalRole
        });

    } catch (error) {
        console.error('Register Error:', error);
        return res.status(500).json({ 
            success: false,
            message: 'حدث خطأ في الخادم أثناء محاولة إنشاء الحساب' 
        });
    }
};
