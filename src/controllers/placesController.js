import { withCommons } from '../commonsPilot.js';
import db from '../config/db.js';
import { locationParams } from '../placeFields.js';

// دالة مساعدة لتوليد رابط Google Maps حقيقي لأي مكان
const buildGoogleMapsUrl = (dbUrl, lat, lng) => {
    if (dbUrl && !dbUrl.includes('example.test')) {
        return dbUrl;
    }
return 'https://' + 'www.google.com' + '/maps/dir/?api=1&destination=' + lat + ',' + lng;
};
// 📊 1. دالة جلب عداد الأماكن الفاتحة الآن
export const getOpenNowCount = async (req, res) => {
    try {
        // ISO 8601: Monday = 1. The catalogue follows Jordan time.
        const clock = new Intl.DateTimeFormat('en-GB', {
            timeZone: 'Asia/Amman', weekday: 'short', hourCycle: 'h23',
            hour: '2-digit', minute: '2-digit', second: '2-digit',
        });
        const now = Object.fromEntries(clock.formatToParts(new Date()).map(p => [p.type, p.value]));
        const today = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].indexOf(now.weekday) + 1;
        const evaluationDay = Number(req.query.custom_day ?? today);
        const currentTime = req.query.custom_time ?? [now.hour, now.minute, now.second].join(':');
        if (!Number.isInteger(evaluationDay) || evaluationDay < 1 || evaluationDay > 7 ||
            typeof currentTime !== 'string' || !/^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$/.test(currentTime)) {
            return res.status(400).json({ success: false, message: 'اليوم أو الوقت غير صالح.' });
        }
        const previousDay = evaluationDay === 1 ? 7 : evaluationDay - 1;
        const query = `
            SELECT COUNT(DISTINCT p.place_id) AS open_count
            FROM places p
            JOIN opening_hours oh ON p.place_id = oh.place_id
            WHERE p.deleted_at IS NULL AND p.status = 'approved' AND p.publication_status = 'published'
              AND oh.is_closed = FALSE
              AND (
                (oh.day_of_week = ? AND (oh.is_24_hours = TRUE OR
                  (oh.opens_at <= CAST(? AS TIME) AND (oh.closes_next_day = TRUE OR oh.closes_at > CAST(? AS TIME)))))
                OR (oh.day_of_week = ? AND oh.closes_next_day = TRUE AND oh.closes_at > CAST(? AS TIME))
              )
        `;
        const [result] = await db.query(query, [evaluationDay, currentTime, currentTime, previousDay, currentTime]);
        const finalCount = result[0]?.open_count || 0;

        return res.status(200).json({
            success: true,
            day_evaluated: evaluationDay,
            time_evaluated: currentTime,
            openNowCount: finalCount
        });
    } catch (error) {
        console.error('Error in getOpenNowCount:', error);
        return res.status(500).json({ success: false, message: "خطأ في حساب عداد الأماكن المفتوحة حالياً" });
    }
};
// 🗺️ 2. دالة جلب أقرب 15 مكان جغرافي (مع رابط جوجل ماب والصورة لكل مكان)
export const getNearbyPlaces = async (req, res) => {
    try {
        const { lat, lng } = req.query;

        const point = locationParams(lat, lng);
        if (!point) {
            return res.status(400).json({
                success: false,
                message: "الرجاء تفعيل الـ GPS لتحديد موقعك الحالي."
            });
        }

        const query = `
            SELECT p.place_id, p.external_id, p.area_id, p.name_ar, p.name_en, p.description_ar, p.description_en,
                   p.address, p.average_rating, p.review_count, p.external_rating, p.external_review_count, p.view_count, p.price_level,
                   p.google_maps_url,
                   ST_Latitude(p.place_location) AS latitude,
                   ST_Longitude(p.place_location) AS longitude,
                   (SELECT image_url FROM place_images WHERE place_id = p.place_id AND is_primary = TRUE AND deleted_at IS NULL LIMIT 1) AS primary_image,
                   ST_Distance_Sphere(p.place_location, ST_SRID(POINT(?, ?), 4326)) AS distance_meters
            FROM places p
            WHERE p.deleted_at IS NULL
              AND p.status = 'approved'
              AND p.publication_status = 'published'
            ORDER BY distance_meters ASC
            LIMIT 15
        `;

        const [places] = await db.query(query, point);

        const formattedPlaces = places.map(place => withCommons({
            ...place,
            distance_km: Number((place.distance_meters / 1000).toFixed(2)),
            navigation_url: buildGoogleMapsUrl(place.google_maps_url, place.latitude, place.longitude)
        }));

        return res.status(200).json({
            success: true,
            count: formattedPlaces.length,
            data: formattedPlaces
        });
    } catch (error) {
        console.error("Error in getNearbyPlaces:", error);
        return res.status(500).json({ success: false, message: "حدث خطأ أثناء حساب المعالم القريبة جغرافياً." });
    }
};
// 📈 3. دالة جلب قوائم صفحة "اكتشف" تحت الخريطة (الأكثر زيارة، الأعلى تقييماً، الأكثر شهرة)
export const getTrendingPlaces = async (req, res) => {
    try {
        const baseSelect = `
            SELECT p.place_id, p.external_id, p.name_ar, p.name_en, p.address, p.average_rating, p.review_count, p.external_rating, p.external_review_count, p.view_count,
                   p.google_maps_url,
                   ST_Latitude(p.place_location) AS latitude,
                   ST_Longitude(p.place_location) AS longitude,
                   (SELECT image_url FROM place_images WHERE place_id = p.place_id AND is_primary = TRUE AND deleted_at IS NULL LIMIT 1) AS primary_image
        `;

        // أ. الأكثر زيارة
        const [mostVisited] = await db.query(`
            ${baseSelect}
            FROM places p
            WHERE p.deleted_at IS NULL AND p.status = 'approved' AND p.publication_status = 'published'
            ORDER BY p.view_count DESC, p.average_rating DESC
            LIMIT 6
        `);

        // ب. الأعلى تقييماً
        const [topRated] = await db.query(`
            ${baseSelect}
            FROM places p
            WHERE p.deleted_at IS NULL AND p.status = 'approved' AND p.publication_status = 'published'
            ORDER BY IF(p.review_count > 0, p.average_rating, COALESCE(p.external_rating, 0)) DESC,
                     IF(p.review_count > 0, p.review_count, p.external_review_count) DESC
            LIMIT 6
        `);

        // ج. الأكثر شهرة (حسب المفضلات والزيارات)
        const [mostPopular] = await db.query(`
            ${baseSelect}, (SELECT COUNT(*) FROM favorites f WHERE f.place_id = p.place_id) AS favorite_count
            FROM places p
            WHERE p.deleted_at IS NULL AND p.status = 'approved' AND p.publication_status = 'published'
            ORDER BY favorite_count DESC, p.view_count DESC, p.average_rating DESC
            LIMIT 6
        `);

        const attachNav = list => list.map(place => withCommons({
            ...place,
            navigation_url: buildGoogleMapsUrl(place.google_maps_url, place.latitude, place.longitude)
        }));

        return res.status(200).json({
            success: true,
            data: {
                most_visited: attachNav(mostVisited),
                top_rated: attachNav(topRated),
                most_popular: attachNav(mostPopular)
            }
        });

    } catch (error) {
        console.error("Error in getTrendingPlaces:", error);
        return res.status(500).json({ success: false, message: "حدث خطأ أثناء جلب الأماكن الأكثر شهرة وزيارة." });
    }
};
// 🔍 4. دالة صفحة "كل الأماكن" مع التصنيفات والربط الجاهز مع موديل الـ AI
export const getAllPlacesWithFilters = async (req, res) => {
    try {
        const { category_id, city_id, area_id, ai_ids } = req.query;

        let query = `
            SELECT p.place_id, p.external_id, p.area_id, p.name_ar, p.name_en, p.description_ar, p.description_en,
                            p.address, p.average_rating, p.review_count, p.external_rating, p.external_review_count, p.view_count, p.price_level, p.is_featured,
                            p.google_maps_url,
                            ST_Latitude(p.place_location) AS latitude,
                            ST_Longitude(p.place_location) AS longitude,
                            c.city_id, c.name_ar AS city_name_ar, c.name_en AS city_name_en,
                            (SELECT cat.name_ar FROM place_categories pc JOIN categories cat USING (category_id)
                             WHERE pc.place_id = p.place_id
                             ORDER BY pc.is_primary DESC, pc.category_id LIMIT 1) AS category_name_ar,
                            a.name_ar AS area_name_ar, a.name_en AS area_name_en,
                            (SELECT image_url FROM place_images WHERE place_id = p.place_id AND is_primary = TRUE AND deleted_at IS NULL LIMIT 1) AS primary_image
            FROM places p
            JOIN areas a ON p.area_id = a.area_id
            JOIN cities c ON c.city_id = a.city_id
            WHERE p.deleted_at IS NULL
              AND p.status = 'approved'
              AND p.publication_status = 'published'
        `;

        let queryParams = [];

        // أ. الفلترة حسب التصنيف والجغرافيا
        if (category_id) {
            query += ` AND EXISTS (SELECT 1 FROM place_categories pc WHERE pc.place_id = p.place_id AND pc.category_id = ?)`;
            queryParams.push(parseInt(category_id));
        }
        if (area_id) {
            query += ` AND p.area_id = ?`;
            queryParams.push(parseInt(area_id));
        } else if (city_id) {
            query += ` AND a.city_id = ?`;
            queryParams.push(parseInt(city_id));
        }

        // Keep provider IDs case-sensitive. Never truncate a text ID with parseInt.
        let rank;
        if (ai_ids !== undefined) {
            if (typeof ai_ids !== 'string') return res.status(400).json({ success: false });
            const ids = [...new Set(ai_ids.split(',').map(id => id.trim()))];
            if (ids.some(id => !/^[A-Za-z0-9_-]{1,128}$/.test(id))) {
                return res.status(400).json({ success: false, message: 'معرّفات الأماكن غير صالحة.' });
            }
            rank = new Map(ids.map((id, i) => [id, i]));
            const internal = ids.filter(id => /^[1-9]\d{0,19}$/.test(id));
            const external = ids.filter(id => !/^[1-9]\d{0,19}$/.test(id));
            const clauses = [];
            if (internal.length) {
                clauses.push('p.place_id IN (?)');
                queryParams.push(internal);
            }
            if (external.length) {
                clauses.push('p.external_id IN (?)');
                queryParams.push(external);
            }
            query += ' AND (' + clauses.join(' OR ') + ')';
        } else {
            query += ' ORDER BY p.is_featured DESC, p.created_at DESC, p.place_id DESC';
        }

        const [rows] = await db.query(query, queryParams);
        if (rank) {
            const position = p => Math.min(rank.get(String(p.place_id)) ?? Infinity, rank.get(p.external_id) ?? Infinity);
            rows.sort((a, b) => position(a) - position(b));
        }

        const formattedRows = rows.map(place => withCommons({
            ...place,
            image_url: place.primary_image,
            navigation_url: buildGoogleMapsUrl(place.google_maps_url, place.latitude, place.longitude)
        }));

        return res.status(200).json({ success: true, count: formattedRows.length, data: formattedRows });
    } catch (error) {
        console.error('Error in getAllPlacesWithFilters:', error);
        return res.status(500).json({ success: false, message: "حدث خطأ أثناء جلب دليل الأماكن المفلتر." });
    }
};
// 📑 5. دالة جلب تفاصيل مكان محدد بالـ ID مع رابط جوجل ماب والصور والمرافق وأوقات الدوام والتعليقات
export const getPlaceById = async (req, res) => {
  try {
    const placeId = parseInt(req.params.id);

    if (isNaN(placeId) || placeId <= 0) {
      return res.status(400).json({ success: false, message: 'رقم المكان غير صالح' });
    }
   const [rows] = await db.query(
      `SELECT p.*,
              ST_Latitude(p.place_location) AS latitude,
              ST_Longitude(p.place_location) AS longitude,
              a.name_ar AS area_name_ar, a.name_en AS area_name_en,
              (SELECT cat.name_ar FROM place_categories pc JOIN categories cat USING (category_id)
                             WHERE pc.place_id = p.place_id
                             ORDER BY pc.is_primary DESC, pc.category_id LIMIT 1) AS category_name_ar,
              c.city_id, c.name_ar AS city_name_ar, c.name_en AS city_name_en
       FROM places p
       JOIN areas a ON p.area_id = a.area_id
       JOIN cities c ON a.city_id = c.city_id
       WHERE p.place_id = ?
         AND p.deleted_at IS NULL
         AND p.status = 'approved'
         AND p.publication_status = 'published'`,
      [placeId]
    );

    if (rows.length === 0) {
      return res.status(404).json({ success: false, message: 'عذراً، هذا المكان غير موجود في قاعدة البيانات' });
    }

    const placeData = rows[0];

    // تحديث عداد الزيارات تلقائياً
    await db.query('UPDATE places SET view_count = view_count + 1 WHERE place_id = ?', [placeId]);

    // جلب ألبوم الصور
    const [imagesRows] = await db.query(
      'SELECT image_url, title, is_primary FROM place_images WHERE place_id = ? AND deleted_at IS NULL ORDER BY display_order ASC',
      [placeId]
    );

    // جلب المرافق والخدمات
    const [amenitiesRows] = await db.query(
      `SELECT am.name_ar, am.name_en, am.icon_name
       FROM place_amenities pa
       JOIN amenities am ON pa.amenity_id = am.amenity_id
       WHERE pa.place_id = ?`,
      [placeId]
    );

    // جلب أوقات الدوام
    const [hoursRows] = await db.query(
      'SELECT day_of_week, period_number, opens_at, closes_at, closes_next_day, is_closed, is_24_hours FROM opening_hours WHERE place_id = ? ORDER BY day_of_week, period_number',
      [placeId]
    );

    // جلب التعليقات المعتمدة
    const [reviewsRows] = await db.query(
      `SELECT r.review_id, r.rating, r.review_text, r.created_at,
              u.first_name, u.last_name, u.profile_image
       FROM reviews r
       LEFT JOIN users u ON r.user_id = u.user_id
       WHERE r.place_id = ? AND r.status = 'approved' AND r.deleted_at IS NULL
       ORDER BY r.created_at DESC`,
      [placeId]
    );

    return res.status(200).json({
        success: true,
        data: withCommons({
            ...placeData,
            navigation_url: buildGoogleMapsUrl(placeData.google_maps_url, placeData.latitude, placeData.longitude),
            images: imagesRows.map(img => img.image_url),
            amenities: amenitiesRows,
            opening_hours: hoursRows,
            reviews: reviewsRows
        })
    });

  } catch (error) {
    console.error('Error fetching place by ID:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ في الخادم أثناء جلب تفاصيل المكان' });
  }
};
// 📂 6. دالة جلب التصنيفات والمدن والمناطق (للفلاتر في صفحة كل الأماكن ولإضافة مكان)
export const getCategoriesAndLocations = async (req, res) => {
  try {
    const [categories] = await db.query(
      'SELECT category_id, parent_category_id, name_ar, name_en, slug FROM categories WHERE is_active = TRUE ORDER BY category_id ASC'
    );

    const [cities] = await db.query(
      'SELECT city_id, country_id, name_ar, name_en FROM cities WHERE is_active = TRUE ORDER BY city_id ASC'
    );

    const [areas] = await db.query(
      'SELECT area_id, city_id, name_ar, name_en FROM areas WHERE is_active = TRUE ORDER BY area_id ASC'
    );

    return res.status(200).json({
      success: true,
      data: {
        categories,
        cities,
        areas
      }
    });
  } catch (error) {
    console.error('Error in getCategoriesAndLocations:', error);
    return res.status(500).json({ success: false, message: 'حدث خطأ أثناء جلب التصنيفات والمناطق' });
  }
};
