import { notifyPlaces } from '../placeEvents.js';
import { inTransaction } from '../transaction.js';
import { saveHours, attachHours } from '../placeHours.js';
import { savePlaceImages, discardImages } from '../placeUploads.js';
import db from '../config/db.js';
import { locationParams, placeSlug } from '../placeFields.js';

// 1. إضافة مكان جديد بواسطة الأونر (ينزل بحالة pending بانتظار الأدمن)
export const addPlaceByOwner = async (req, res) => {
  const written = [];
  try {
    const ownerId = req.user.id || req.user.user_id;
    const {
      area_id, name_ar, name_en, description_ar, description_en,
      address, latitude, longitude, phone, email, website, google_maps_url, price_level
    } = req.body;

    if (!area_id || !name_ar || !name_en || !address) {
      return res.status(400).json({
        success: false,
        message: 'يرجى تعبئة الحقول الأساسية (رقم المنطقة، الاسم بالعربي، الاسم بالإنجليزي، والعنوان)'
      });
    }

    const slug = placeSlug(name_en);
    const point = locationParams(latitude, longitude);
    if (!point) return res.status(400).json({ success: false, message: 'إحداثيات المكان مطلوبة ويجب أن تكون صحيحة.' });
    const [lng, lat] = point;
    const defaultNavUrl = 'https://' + 'www.google.com' + '/maps/dir/?api=1&destination=' + lat + ',' + lng;
    const finalMapsUrl = google_maps_url || defaultNavUrl;

    const query = `
      INSERT INTO places 
      (owner_id, area_id, name_ar, name_en, description_ar, description_en, slug, address, place_location, phone, email, website, google_maps_url, price_level, status, publication_status, created_by) 
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ST_SRID(POINT(?, ?), 4326), ?, ?, ?, ?, ?, 'pending', 'pending', ?)
    `;

    const category = Number(req.body.category_id);
    if (!Number.isSafeInteger(category) || category < 1) {
      return res.status(400).json({ success: false, message: 'اختر تصنيف المكان.' });
    }
    const [categories] = await db.query('SELECT category_id FROM categories WHERE category_id = ? AND is_active = TRUE', [category]);
    if (!categories.length) return res.status(400).json({ success: false, message: 'التصنيف غير متاح.' });

    const result = await inTransaction(db, async connection => {
      const [created] = await connection.query(query, [
        ownerId, area_id, name_ar, name_en, description_ar || null, description_en || null,
        slug, address, lng, lat, phone || null, email || null, website || null,
        finalMapsUrl, price_level || null, ownerId
      ]);
      await connection.query('INSERT INTO place_categories (place_id, category_id, is_primary) VALUES (?, ?, 1)', [created.insertId, category]);
      await saveHours(connection, created.insertId, req.hours);
      await savePlaceImages(connection, created.insertId, req.files, written);
      return created;
    });

    return res.status(201).json({
      success: true,
      message: 'تم إرسال طلب إضافة المكان بنجاح، وهو الآن قيد المراجعة من قبل الإدارة',
      placeId: result.insertId
    });
  } catch (error) {
    await discardImages(written);
    console.error('Error in addPlaceByOwner:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ في السيرفر أثناء إضافة المكان' });
  }
};

// 2. جلب الأماكن الخاصة بالأونر فقط
export const getMyPlaces = async (req, res) => {
  try {
    const ownerId = req.user.id || req.user.user_id;

    const [places] = await db.query(
      `SELECT place_id, area_id, name_ar, name_en, description_ar, description_en, address, 
              ST_Latitude(place_location) AS latitude, ST_Longitude(place_location) AS longitude,
              phone, email, website, google_maps_url,
              (SELECT image_url FROM place_images i WHERE i.place_id = places.place_id AND i.is_primary AND i.deleted_at IS NULL LIMIT 1) AS primary_image,
              price_level, status, publication_status, average_rating, review_count, external_rating, external_review_count, view_count, created_at
       FROM places 
       WHERE owner_id = ? AND deleted_at IS NULL 
       ORDER BY created_at DESC`,
      [ownerId]
    );

    await attachHours(db, places);
    const formattedPlaces = places.map(place => {
      const fallbackUrl = 'https://' + 'www.google.com' + '/maps/dir/?api=1&destination=' + place.latitude + ',' + place.longitude;
      return {
        ...place,
        navigation_url: (place.google_maps_url && !place.google_maps_url.includes('example.test'))
          ? place.google_maps_url
          : fallbackUrl
      };
    });

    return res.status(200).json({ success: true, count: formattedPlaces.length, data: formattedPlaces });
  } catch (error) {
    console.error('Error in getMyPlaces:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء جلب أماكنك' });
  }
};

// 3. تعديل مكان خاص بالأونر
export const updateMyPlace = async (req, res) => {
  try {
    const ownerId = req.user.id || req.user.user_id;
    const placeId = parseInt(req.params.id);

    const [existing] = await db.query(
      'SELECT place_id, status, publication_status FROM places WHERE place_id = ? AND owner_id = ? AND deleted_at IS NULL',
      [placeId, ownerId]
    );

    if (existing.length === 0) {
      return res.status(404).json({ success: false, message: 'المكان غير موجود أو لا تملك صلاحية تعديله' });
    }

    const {
      area_id, name_ar, name_en, description_ar, description_en,
      address, latitude, longitude, phone, email, website, google_maps_url, price_level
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

    queryParams.push(ownerId, placeId, ownerId);

    const updateQuery = `
      UPDATE places SET 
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
        status = 'pending',
        publication_status = 'pending',
        updated_by = ?
      WHERE place_id = ? AND owner_id = ?
    `;

    await db.query(updateQuery, queryParams);
    if (existing[0].status === 'approved' && existing[0].publication_status === 'published') {
      notifyPlaces('catalogue');
    }

    return res.status(200).json({
      success: true,
      message: 'تم إرسال تعديلات مكانك بنجاح، وهي الآن قيد المراجعة من قبل الإدارة'
    });
  } catch (error) {
    console.error('Error in updateMyPlace:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء تحديث بيانات المكان' });
  }
};

// 4. حذف مكان خاص بالأونر (حذف ناعم)
export const deleteMyPlace = async (req, res) => {
  try {
    const ownerId = req.user.id || req.user.user_id;
    const placeId = parseInt(req.params.id);

    const [existing] = await db.query(
      'SELECT place_id, status, publication_status FROM places WHERE place_id = ? AND owner_id = ? AND deleted_at IS NULL',
      [placeId, ownerId]
    );

    if (existing.length === 0) {
      return res.status(404).json({ success: false, message: 'المكان غير موجود أو لا تملك صلاحية حذفه' });
    }

    await db.query(
      "UPDATE places SET deleted_at = NOW(), publication_status = 'archived', updated_by = ? WHERE place_id = ? AND owner_id = ?",
      [ownerId, placeId, ownerId]
    );

    if (existing[0].status === 'approved' && existing[0].publication_status === 'published') {
      notifyPlaces('catalogue');
    }
    return res.status(200).json({ success: true, message: 'تم حذف مكانك بنجاح' });
  } catch (error) {
    console.error('Error in deleteMyPlace:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء حذف المكان' });
  }
};