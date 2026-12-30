import { notifyAccount } from '../notificationEvents.js';
import { inTransaction } from '../transaction.js';
import { saveHours, attachHours } from '../placeHours.js';
import { notifyPlaces } from '../placeEvents.js';
import db from '../config/db.js';
import { locationParams, placeSlug } from '../placeFields.js';

// ==========================================
// 1. إدارة طلبات الأونر (القبول والرفض)
// ==========================================

export const getPendingPlaces = async (req, res) => {
  try {
    const [places] = await db.query(`
      SELECT p.place_id, p.owner_id, p.area_id, p.name_ar, p.name_en, p.description_ar, p.description_en,
             p.address, ST_Latitude(p.place_location) AS latitude, ST_Longitude(p.place_location) AS longitude,
             p.phone, p.email, p.website, p.google_maps_url, p.price_level, p.status, p.created_at, p.updated_at,
             u.first_name AS owner_first_name, u.last_name AS owner_last_name, u.email AS owner_email,
             a.name_ar AS area_name_ar, a.name_en AS area_name_en, c.name_ar AS city_name_ar,
             (SELECT cat.name_ar FROM place_categories pc JOIN categories cat USING(category_id)
              WHERE pc.place_id = p.place_id ORDER BY pc.is_primary DESC, pc.category_id LIMIT 1) AS category_name_ar
      FROM places p
      LEFT JOIN users u ON p.owner_id = u.user_id
      LEFT JOIN areas a ON p.area_id = a.area_id
      LEFT JOIN cities c ON c.city_id = a.city_id
      WHERE p.status = 'pending' AND p.deleted_at IS NULL
      ORDER BY p.updated_at DESC
    `);

    await attachHours(db, places);
    if (places.length) {
      const byId = new Map(places.map(place => [place.place_id, place]));
      const [images] = await db.query(
        'SELECT place_id, image_id, image_url, alt_text FROM place_images WHERE place_id IN (?) AND deleted_at IS NULL ORDER BY display_order',
        [[...byId.keys()]]
      );
      for (const image of images) (byId.get(image.place_id).images ??= []).push(image);
    }
    return res.status(200).json({ success: true, count: places.length, data: places });
  } catch (error) {
    console.error('Error in getPendingPlaces:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء جلب الطلبات المعلقة' });
  }
};

export const reviewPlaceRequest = async (req, res) => {
  try {
    const adminId = req.user.id || req.user.user_id;
    const placeId = parseInt(req.params.id);
    const { decision, rejection_reason } = req.body;

    if (!['approved', 'rejected'].includes(decision)) {
      return res.status(400).json({ success: false, message: 'القرار يجب أن يكون approved أو rejected' });
    }

    const reviewed = await inTransaction(db, async connection => {
      const [places] = await connection.query(
        `SELECT place_id, owner_id, name_ar, name_en FROM places WHERE place_id = ? AND deleted_at IS NULL AND status = 'pending' FOR UPDATE`,
        [placeId]
      );

      if (!places.length) return null;

      const place = places[0];
      const pubStatus = decision === 'approved' ? 'published' : 'draft';

      await connection.query(
        'UPDATE places SET status = ?, publication_status = ?, updated_by = ? WHERE place_id = ?',
        [decision, pubStatus, adminId, placeId]
      );

      await connection.query(
        'INSERT INTO admin_activity_logs (admin_user_id, action_type, entity_type, entity_id, description) VALUES (?, ?, ?, ?, ?)',
        [adminId, decision === 'approved' ? 'approve' : 'reject', 'place', placeId, `Admin ${decision} place: ${place.name_en}`]
      );

      if (place.owner_id) {
        const notifTitle = decision === 'approved' ? 'تمت الموافقة على مكانك' : 'تم رفض طلب المكان';
        const notifMsg = decision === 'approved'
          ? `تمت الموافقة على نشر (${place.name_ar}) وأصبح ظاهراً للزوار.`
          : `تم رفض طلب (${place.name_ar}). ${rejection_reason ? 'السبب: ' + rejection_reason : ''}`;

        await connection.query(
          'INSERT INTO notifications (user_id, notification_type, title, message, entity_type, entity_id) VALUES (?, ?, ?, ?, ?, ?)',
          [place.owner_id, `place_${decision}`, notifTitle, notifMsg, 'place', placeId]
        );
      }
      return place;
    });
    if (!reviewed) return res.status(409).json({ success: false, message: 'المكان غير متاح للمراجعة أو سبق اتخاذ القرار.' });
    if (reviewed.owner_id) notifyAccount(reviewed.owner_id, 'place');
    if (decision === 'approved') notifyPlaces('catalogue');

    return res.status(200).json({
      success: true,
      message: decision === 'approved' ? 'تمت الموافقة على المكان ونشره بنجاح' : 'تم رفض الطلب بنجاح'
    });
  } catch (error) {
    console.error('Error in reviewPlaceRequest:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء معالجة الطلب' });
  }
};

// ==========================================
// 2. إدارة الأماكن مباشرة من الأدمن
// ==========================================

export const addPlaceByAdmin = async (req, res) => {
  try {
    const adminId = req.user.id || req.user.user_id;
    const {
      area_id, name_ar, name_en, description_ar, description_en,
      address, latitude, longitude, phone, email, website, google_maps_url, price_level, is_featured
    } = req.body;

    if (!area_id || !name_ar || !name_en || !address) {
      return res.status(400).json({ success: false, message: 'يرجى تعبئة الحقول الأساسية' });
    }

    const slug = placeSlug(name_en);
    const point = locationParams(latitude, longitude);
    if (!point) return res.status(400).json({ success: false, message: 'إحداثيات المكان مطلوبة ويجب أن تكون صحيحة.' });
    const [lng, lat] = point;
    const defaultNavUrl = 'https://' + 'www.google.com' + '/maps/dir/?api=1&destination=' + lat + ',' + lng;
    const finalMapsUrl = google_maps_url || defaultNavUrl;

    const result = await inTransaction(db, async connection => {
      const [created] = await connection.query(
        `INSERT INTO places
        (area_id, name_ar, name_en, description_ar, description_en, slug, address, place_location, phone, email, website, google_maps_url, price_level, is_featured, is_verified, status, publication_status, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, ST_SRID(POINT(?, ?), 4326), ?, ?, ?, ?, ?, ?, TRUE, 'approved', 'published', ?)`,
        [area_id, name_ar, name_en, description_ar || null, description_en || null, slug, address, lng, lat, phone || null, email || null, website || null, finalMapsUrl, price_level || null, is_featured ? 1 : 0, adminId]
      );
      await saveHours(connection, created.insertId, req.hours);
      return created;
    });
    notifyPlaces('catalogue');

    return res.status(201).json({ success: true, message: 'تم إضافة المكان ونشره بنجاح', placeId: result.insertId });
  } catch (error) {
    console.error('Error in addPlaceByAdmin:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء إضافة المكان' });
  }
};

export const updatePlaceByAdmin = async (req, res) => {
  try {
    const adminId = req.user.id || req.user.user_id;
    const placeId = parseInt(req.params.id);

    const {
      area_id, name_ar, name_en, description_ar, description_en,
      address, latitude, longitude, phone, email, website, google_maps_url, price_level, status, is_featured
    } = req.body;

    let locationSql = '';
    let queryParams = [
      area_id || null, name_ar || null, name_en || null, description_ar || null, description_en || null,
      address || null, phone || null, email || null, website || null, google_maps_url || null, price_level || null
    ];

    if (latitude != null || longitude != null) {
      const point = locationParams(latitude, longitude);
      if (!point) return res.status(400).json({ success: false, message: 'إحداثيات المكان غير صالحة.' });
      locationSql = `, place_location = ST_SRID(POINT(?, ?), 4326)`;
      queryParams.push(...point);
    }

    const mappedPubStatus = status === 'approved' ? 'published' : (status === 'rejected' || status === 'pending' ? 'draft' : null);

    queryParams.push(
      status || null,
      mappedPubStatus,
      is_featured !== undefined ? (is_featured ? 1 : 0) : null,
      adminId,
      placeId
    );

    const result = await inTransaction(db, async connection => {
      const [updated] = await connection.query(
        `UPDATE places SET
          area_id = COALESCE(?, area_id),
          name_ar = COALESCE(?, name_ar),
          name_en = COALESCE(?, name_en),
          description_ar = COALESCE(?, description_ar),
          description_en = COALESCE(?, description_en),
          address = COALESCE(?, address),
          phone = COALESCE(?, phone),
          email = COALESCE(?, email),
          website = COALESCE(?, website),
          google_maps_url = COALESCE(?, google_maps_url),
          price_level = COALESCE(?, price_level)
          ${locationSql},
          status = COALESCE(?, status),
          publication_status = COALESCE(?, publication_status),
          is_featured = COALESCE(?, is_featured),
          updated_by = ?
        WHERE place_id = ? AND deleted_at IS NULL`,
        queryParams
      );
      if (updated.affectedRows) await saveHours(connection, placeId, req.hours, true);
      return updated;
    });

    if (result.affectedRows === 0) {
      return res.status(404).json({ success: false, message: 'المكان غير موجود' });
    }

    notifyPlaces(req.hours && Object.keys(req.body).length === 1 ? 'hours' : 'catalogue');
    return res.status(200).json({ success: true, message: 'تم تحديث بيانات المكان بنجاح' });
  } catch (error) {
    console.error('Error in updatePlaceByAdmin:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء تعديل المكان' });
  }
};

export const deletePlaceByAdmin = async (req, res) => {
  try {
    const adminId = req.user.id || req.user.user_id;
    const placeId = parseInt(req.params.id);

    const [result] = await db.query(
      "UPDATE places SET deleted_at = NOW(), publication_status = 'archived', updated_by = ? WHERE place_id = ? AND deleted_at IS NULL",
      [adminId, placeId]
    );

    if (result.affectedRows === 0) {
      return res.status(404).json({ success: false, message: 'المكان غير موجود' });
    }

    notifyPlaces('catalogue');
    return res.status(200).json({ success: true, message: 'تم حذف المكان بنجاح' });
  } catch (error) {
    console.error('Error in deletePlaceByAdmin:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء حذف المكان' });
  }
};

// ==========================================
// 3. إدارة المستخدمين والتعليقات
// ==========================================

export const getAllUsersWithReviews = async (req, res) => {
  try {
    const [users] = await db.query(`
      SELECT user_id, first_name, last_name, email, phone, role, status, created_at, last_login_at
      FROM users
      WHERE deleted_at IS NULL
      ORDER BY created_at DESC
    `);

    const [reviews] = await db.query(`
      SELECT r.review_id, r.user_id, r.place_id, r.rating, r.review_text, r.status, r.created_at,
             p.name_ar AS place_name_ar, p.name_en AS place_name_en
      FROM reviews r
      JOIN places p ON r.place_id = p.place_id
      WHERE r.deleted_at IS NULL
      ORDER BY r.created_at DESC
    `);

    const usersWithReviews = users.map(user => ({
      ...user,
      reviews: reviews.filter(rev => rev.user_id === user.user_id)
    }));

    return res.status(200).json({ success: true, count: usersWithReviews.length, data: usersWithReviews });
  } catch (error) {
    console.error('Error in getAllUsersWithReviews:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء جلب المستخدمين والتعليقات' });
  }
};

export async function toggleUserBan(req, res) {
  try {
    const adminId = req.user.id || req.user.user_id;
    const targetUserId = parseInt(req.params.id);
    const { status } = req.body;

    if (!['suspended', 'active'].includes(status)) {
      return res.status(400).json({ success: false, message: 'الحالة يجب أن تكون suspended أو active' });
    }if (targetUserId === adminId) {
return res.status(400).json({ success: false, message: 'لا يمكنك حظر حسابك الشخصي' });
}
const [result] = await db.query(
'UPDATE users SET status = ? WHERE user_id = ? AND deleted_at IS NULL',
[status, targetUserId]
);
if (result.affectedRows === 0) {
return res.status(404).json({ success: false, message: 'المستخدم غير موجود' });
}
await db.query(
'INSERT INTO admin_activity_logs (admin_user_id, action_type, entity_type, entity_id, description) VALUES (?, ?, ?, ?, ?)',
[adminId, status === 'suspended' ? 'ban_user' : 'unban_user', 'user', targetUserId, `Admin changed user status to ${status}`]
);
return res.status(200).json({
success: true,
message: status === 'suspended' ? 'تم حظر المستخدم بنجاح' : 'تم فك الحظر عن المستخدم بنجاح'
});
} catch (error) {
console.error('Error in toggleUserBan:', error);
return res.status(500).json({ success: false, message: 'حدث خطأ أثناء تحديث حالة المستخدم' });
}
}
export const deleteReviewByAdmin = async (req, res) => {
try {
const adminId = req.user.id || req.user.user_id;
const reviewId = parseInt(req.params.id);
const [result] = await db.query(
"UPDATE reviews SET deleted_at = NOW(), status = 'hidden', moderated_by = ?, moderated_at = NOW() WHERE review_id = ? AND deleted_at IS NULL",
[adminId, reviewId]
);
if (result.affectedRows === 0) {
return res.status(404).json({ success: false, message: 'التعليق غير موجود' });
}
notifyPlaces('ratings');
await db.query(
'INSERT INTO admin_activity_logs (admin_user_id, action_type, entity_type, entity_id, description) VALUES (?, ?, ?, ?, ?)',
[adminId, 'delete_review', 'review', reviewId, 'Admin deleted/hid a review']
);
return res.status(200).json({ success: true, message: 'تم حذف التعليق بنجاح' });
} catch (error) {
console.error('Error in deleteReviewByAdmin:', error);
return res.status(500).json({ success: false, message: 'حدث خطأ أثناء حذف التعليق' });
}
};
