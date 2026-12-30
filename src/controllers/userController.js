import { notifyPlaces } from '../placeEvents.js';
import db from '../config/db.js';
import { hashPassword, verifyPassword } from '../password.js';

// ⭐ 1. إضافة أو تحديث تقييم وتعليق لمكان معين (مع حماية قرار الأدمن)
export const addOrUpdateReview = async (req, res) => {
  try {
    const userId = req.user.id || req.user.user_id;
    const placeId = parseInt(req.params.placeId);
    const { rating, review_text } = req.body;

    const parsedRating = parseInt(rating);
    if (!parsedRating || parsedRating < 1 || parsedRating > 5) {
      return res.status(400).json({ success: false, message: 'الرجاء اختيار تقييم صحيح من 1 إلى 5 نجوم' });
    }

    const [places] = await db.query(
      "SELECT place_id FROM places WHERE place_id = ? AND deleted_at IS NULL AND status = 'approved' AND publication_status = 'published'",
      [placeId]
    );

    if (places.length === 0) {
      return res.status(404).json({ success: false, message: 'المكان غير موجود' });
    }

    const [existingReview] = await db.query(
      'SELECT review_id, status, deleted_at FROM reviews WHERE user_id = ? AND place_id = ?',
      [userId, placeId]
    );

    if (existingReview.length > 0) {
      const oldRev = existingReview[0];

      // 🛡️ منع إعادة نشر تعليق قام الأدمن بحذفه أو إخفائه
      if (oldRev.deleted_at !== null || oldRev.status === 'hidden') {
        return res.status(403).json({
          success: false,
          message: 'عذراً، تم إخفاء تقييمك السابق على هذا المكان من قبل الإدارة لمخالفته السياسات ولا يمكن تعديله.'
        });
      }

      await db.query(
        'UPDATE reviews SET rating = ?, review_text = ?, updated_at = NOW() WHERE review_id = ?',
        [parsedRating, review_text || null, oldRev.review_id]
      );

      if (oldRev.status === 'approved') notifyPlaces('ratings');
      return res.status(200).json({ success: true, message: 'تم تحديث تقييمك وتعليقك بنجاح!' });
    }

    await db.query(
      "INSERT INTO reviews (place_id, user_id, rating, review_text, status) VALUES (?, ?, ?, ?, 'approved')",
      [placeId, userId, parsedRating, review_text || null]
    );

    notifyPlaces('ratings');
    await db.query(
      "INSERT INTO user_interactions (user_id, place_id, interaction_type, metadata_json) VALUES (?, ?, 'review', ?)",
      [userId, placeId, JSON.stringify({ rating: parsedRating })]
    );

    return res.status(201).json({ success: true, message: 'تم إضافة تقييمك وتعليقك بنجاح!' });
  } catch (error) {
    console.error('Error in addOrUpdateReview:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء إرسال التقييم' });
  }
};

// ❤️ 2. إضافة أو إزالة مكان من المفضلة
export const toggleFavorite = async (req, res) => {
  try {
    const userId = req.user.id || req.user.user_id;
    const placeId = parseInt(req.params.placeId);

    const [placeCheck] = await db.query(
      "SELECT place_id FROM places WHERE place_id = ? AND deleted_at IS NULL AND status = 'approved' AND publication_status = 'published'",
      [placeId]
    );
    if (placeCheck.length === 0) {
      return res.status(404).json({ success: false, message: 'المكان غير موجود أو غير متاح' });
    }

    const [existing] = await db.query(
      'SELECT * FROM favorites WHERE user_id = ? AND place_id = ?',
      [userId, placeId]
    );

    if (existing.length > 0) {
      await db.query('DELETE FROM favorites WHERE user_id = ? AND place_id = ?', [userId, placeId]);
      return res.status(200).json({ success: true, is_favorite: false, message: 'تمت إزالة المكان من المفضلة' });
    } else {
      await db.query('INSERT INTO favorites (user_id, place_id) VALUES (?, ?)', [userId, placeId]);
      
      await db.query(
        "INSERT INTO user_interactions (user_id, place_id, interaction_type) VALUES (?, ?, 'favorite')",
        [userId, placeId]
      );

      return res.status(201).json({ success: true, is_favorite: true, message: 'تمت إضافة المكان إلى المفضلة بنجاح!' });
    }
  } catch (error) {
    console.error('Error in toggleFavorite:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء تحديث المفضلة' });
  }
};

// 📋 3. جلب قائمة الأماكن المحفوظة (المفضلة) للمستخدم الحالي
export const getMyFavorites = async (req, res) => {
  try {
    const userId = req.user.id || req.user.user_id;

    const [favorites] = await db.query(
      `SELECT p.place_id, p.area_id, p.name_ar, p.name_en, p.description_ar, p.description_en,
              p.address, p.average_rating, p.review_count, p.external_rating, p.external_review_count, p.view_count, p.price_level,
              p.google_maps_url,
              ST_Latitude(p.place_location) AS latitude, ST_Longitude(p.place_location) AS longitude,
              a.name_ar AS area_name_ar, a.name_en AS area_name_en,
              (SELECT image_url FROM place_images WHERE place_id = p.place_id AND is_primary = TRUE AND deleted_at IS NULL LIMIT 1) AS primary_image,
              f.created_at AS saved_at
       FROM favorites f
       JOIN places p ON f.place_id = p.place_id
       JOIN areas a ON p.area_id = a.area_id
       WHERE f.user_id = ? AND p.deleted_at IS NULL AND p.status = 'approved' AND p.publication_status = 'published'
       ORDER BY f.created_at DESC`,
      [userId]
    );

    const formattedFavorites = favorites.map(place => {
      const fallbackUrl = 'https://' + 'www.google.com' + '/maps/dir/?api=1&destination=' + place.latitude + ',' + place.longitude;
      const navUrl = (place.google_maps_url && !place.google_maps_url.includes('example.test'))
        ? place.google_maps_url
        : fallbackUrl;

      return { ...place, navigation_url: navUrl };
    });

    return res.status(200).json({ success: true, count: formattedFavorites.length, data: formattedFavorites });
  } catch (error) {
    console.error('Error in getMyFavorites:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء جلب قائمة المفضلة' });
  }
};

// 👤 4. جلب بيانات البروفايل الشخصي للمستخدم الحالي
export const getMyProfile = async (req, res) => {
  try {
    const userId = req.user.id || req.user.user_id;

    const [users] = await db.query(
      `SELECT u.user_id, u.first_name, u.last_name, u.email, u.phone, u.age, u.gender, 
              u.profile_image, u.auth_provider, u.role, u.created_at,
              up.display_name, up.bio, up.preferred_language
       FROM users u
       LEFT JOIN user_profiles up ON u.user_id = up.user_id
       WHERE u.user_id = ? AND u.deleted_at IS NULL`,
      [userId]
    );

    if (users.length === 0) {
      return res.status(404).json({ success: false, message: 'المستخدم غير موجود' });
    }

    return res.status(200).json({ success: true, data: users[0] });
  } catch (error) {
    console.error('Error in getMyProfile:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء جلب بيانات الحساب' });
  }
};

// ✏️ 5. تعديل بيانات البروفايل الشخصي للمستخدم
export const updateMyProfile = async (req, res) => {
  try {
    const userId = req.user.id || req.user.user_id;
    const {
      first_name, last_name, phone, age, gender, profile_image,
      bio, preferred_language, current_password, new_password, confirm_new_password
    } = req.body;

    let parsedAge = null;
    if (age !== undefined && age !== null && age !== '') {
      parsedAge = parseInt(age);
      if (isNaN(parsedAge) || parsedAge < 10 || parsedAge > 120) {
        return res.status(400).json({ success: false, message: 'الرجاء إدخال عمر صحيح' });
      }
    }

    let normalizedGender = null;
    if (gender) {
      normalizedGender = gender.toLowerCase().trim();
      if (!['male', 'female'].includes(normalizedGender)) {
        return res.status(400).json({ success: false, message: 'قيمة الجنس يجب أن تكون male أو female' });
      }
    }

    let passwordSql = '';
    const passwordParams = [];
    let oldHash;
    if (new_password !== undefined) {
      const [[account]] = await db.query(
        'SELECT auth_provider, password_hash FROM users WHERE user_id = ? AND deleted_at IS NULL',
        [userId]
      );
      if (account?.auth_provider === 'google') {
        return res.status(400).json({ success: false, message: 'حسابك مرتبط بـ Google ولا يملك كلمة مرور محلية. استخدم «نسيت كلمة المرور» لتعيينها عبر بريدك الإلكتروني.' });
      }
      if (typeof current_password !== 'string' || current_password.length > 128 ||
          !verifyPassword(current_password, account?.password_hash)) {
        return res.status(403).json({ success: false, message: 'كلمة المرور الحالية غير صحيحة.' });
      }
      if (typeof new_password !== 'string' || new_password.length < 6 || new_password.length > 128) {
        return res.status(400).json({ success: false, message: 'كلمة المرور الجديدة يجب أن تكون من 6 إلى 128 خانة.' });
      }
      if (new_password !== confirm_new_password) {
        return res.status(400).json({ success: false, message: 'كلمة المرور الجديدة وتأكيدها غير متطابقتين' });
      }
      oldHash = account.password_hash;
      const hashed = hashPassword(new_password);
      passwordSql = ', password_hash = ?';
      passwordParams.push(hashed);
    }


    const [result] = await db.query(
      `UPDATE users SET
        first_name = COALESCE(?, first_name),
        last_name = COALESCE(?, last_name),
        phone = COALESCE(?, phone),
        age = COALESCE(?, age),
        gender = COALESCE(?, gender),
        profile_image = COALESCE(?, profile_image),
        updated_at = NOW()
        ${passwordSql}
      WHERE user_id = ? AND deleted_at IS NULL
        ${oldHash ? 'AND BINARY password_hash = ?' : ''}`,
      [
        first_name ? first_name.trim() : null,
        last_name ? last_name.trim() : null,
        phone || null,
        parsedAge,
        normalizedGender,
        profile_image || null,
        ...passwordParams,
        userId,
        ...(oldHash ? [oldHash] : [])
      ]
    );
    if (oldHash && result.affectedRows !== 1) {
      return res.status(409).json({ success: false, message: 'تغيّرت بيانات الحساب. حاول مرة أخرى.' });
    }

    const fullDisplayName = (first_name && last_name) ? `${first_name.trim()} ${last_name.trim()}` : null;
    const validLang = ['ar', 'en'].includes(preferred_language) ? preferred_language : null;

    await db.query(
      `UPDATE user_profiles SET
        display_name = COALESCE(?, display_name),
        bio = COALESCE(?, bio),
        preferred_language = COALESCE(?, preferred_language),
        updated_at = NOW()
      WHERE user_id = ?`,
      [fullDisplayName, bio !== undefined ? bio : null, validLang, userId]
    );

    return res.status(200).json({ success: true, message: 'تم تحديث بيانات حسابك بنجاح!' });
  } catch (error) {
    console.error('Error in updateMyProfile:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء تحديث بيانات الحساب' });
  }
};
