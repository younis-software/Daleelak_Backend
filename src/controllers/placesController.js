import { readPulseStats } from '../pulseStats.js';
import { withCommons } from '../commonsPilot.js';
import { getPlaceOpenStatus, jordanTime } from '../placeOpenStatus.js';
import db from '../config/db.js';
import { boundaryGeoJSON, nearbyLocation } from '../nearbyLocation.js';
import { drivingMetres, rankDriving } from '../../routing/drive.mjs';

// دالة مساعدة لتوليد رابط Google Maps حقيقي لأي مكان
const buildGoogleMapsUrl = (dbUrl, lat, lng) => {
    if (dbUrl && !dbUrl.includes('example.test')) {
        return dbUrl;
    }
return 'https://' + 'www.google.com' + '/maps/dir/?api=1&destination=' + lat + ',' + lng;
};
// Check all categories, including secondary hotel classifications.
const hotelSql = `EXISTS (
    SELECT 1 FROM place_categories pc JOIN categories cat USING (category_id)
    WHERE pc.place_id = p.place_id AND (LOWER(TRIM(cat.name_en)) IN ('hotel', 'hotels')
        OR TRIM(cat.name_ar) IN ('فنادق', 'فندق', 'الفنادق'))
) AS is_hotel`;

const hoursFields = 'day_of_week, period_number, opens_at, closes_at, closes_next_day, is_closed, is_24_hours';

function statusFlag(place, now) {
    const status = getPlaceOpenStatus(place, now);
    return status === null ? null : Number(status);
}

// One batch for all periods that could cover the current instant, including overnight shifts.
async function withOpeningStatus(places, now = jordanTime()) {
    if (!places.length) return [];
    const [rows] = await db.query(
        `SELECT place_id, ${hoursFields} FROM opening_hours WHERE place_id IN (?) AND day_of_week IN (?, ?)`,
        [places.map(p => p.place_id), now.day, now.previous]
    );
    const byPlace = new Map();
    for (const row of rows) {
        if (!byPlace.has(row.place_id)) byPlace.set(row.place_id, []);
        byPlace.get(row.place_id).push(row);
    }
    return places.map(({ is_hotel, ...place }) => ({
        ...place,
        is_open: statusFlag({ is_hotel, opening_hours: byPlace.get(place.place_id) }, now),
    }));
}

export const getPulseStats = async (_req, res) => {
    res.set('Cache-Control', 'no-store');
    try {
        return res.json(await readPulseStats(db));
    } catch (error) {
        console.error('Pulse statistics failed:', error.code || error.message);
        return res.status(500).json({ message: 'تعذّر تحميل إحصاءات دليلك حاليًا.' });
    }
};

export const getOpenNowCount = async (req, res) => {
    try {
        const clock = jordanTime(new Date(), req.query);
        if (!clock) return res.status(400).json({ success: false, message: 'اليوم أو الوقت غير صالح.' });
        const { day: evaluationDay, time: currentTime } = clock;
        const [places] = await db.query(`
            SELECT p.place_id, ${hotelSql} FROM places p
            WHERE p.deleted_at IS NULL AND p.status = 'approved' AND p.publication_status = 'published'`);
        const statuses = await withOpeningStatus(places, clock);
        const finalCount = statuses.filter(place => place.is_open === 1).length;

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

const catalogueFields = `, EXISTS (SELECT 1 FROM opening_hours oh WHERE oh.place_id = p.place_id) AS has_opening_hours,
                            p.external_id, p.area_id, p.name_ar, p.name_en, p.description_ar, p.description_en,
                            p.address, p.average_rating, p.review_count, p.external_rating, p.external_review_count, p.view_count, p.price_level, p.is_featured,
                            p.google_maps_url,
                            ST_Latitude(p.place_location) AS latitude,
                            ST_Longitude(p.place_location) AS longitude,
                            c.city_id, c.name_ar AS city_name_ar, c.name_en AS city_name_en,
                            (SELECT cat.name_ar FROM place_categories pc JOIN categories cat USING (category_id)
                             WHERE pc.place_id = p.place_id
                             ORDER BY pc.is_primary DESC, pc.category_id LIMIT 1) AS category_name_ar,
                            a.name_ar AS area_name_ar, a.name_en AS area_name_en,
                            (SELECT image_url FROM place_images WHERE place_id = p.place_id AND is_primary = TRUE AND deleted_at IS NULL LIMIT 1) AS primary_image`;

// 🗺️ 2. دالة جلب أقرب 15 مكان جغرافي (مع رابط جوجل ماب والصورة لكل مكان)
export const getNearbyPlaces = async (req, res) => {
    try {
        const { lat, lng } = req.query;

        res.set('Cache-Control', 'no-store');
        const origin = nearbyLocation(lat, lng);
        if (!origin) {
            return res.status(400).json({
                success: false,
                message: "الرجاء تفعيل الـ GPS لتحديد موقعك الحالي."
            });
        }

        const { governorate } = origin;
        if (!governorate) {
            return res.json({ success: true, governorate: null, count: 0, data: [] });
        }

        // Never pre-limit by direct distance. A more distant destination can
        // be a shorter drive because of access roads or one-way streets.
        const candidates = req.query.scope === 'city';
        const openOnly = req.query.open === '1';
        const query = `
            SELECT p.place_id, ${hotelSql} ${catalogueFields},
                   ST_Distance_Sphere(p.place_location, ST_SRID(POINT(?, ?), 4326)) AS direct_distance_meters
            FROM places p
            JOIN areas a ON a.area_id = p.area_id
            JOIN cities c ON c.city_id = a.city_id
            WHERE (c.name_ar = ? OR LOWER(c.name_en) = ?)
              AND ST_Intersects(ST_GeomFromGeoJSON(?, 1, 0), ST_SRID(p.place_location, 0))
              AND p.deleted_at IS NULL
              AND p.status = 'approved'
              AND p.publication_status = 'published'
            ORDER BY p.place_id ASC
        `;

        const [places] = await db.query(query, [
            ...origin.point, governorate.name, governorate.key, boundaryGeoJSON(governorate.key),
        ]);
        let results = await withOpeningStatus(places);
        if (openOnly) results = results.filter(place => place.is_open === 1);
        if (res.destroyed) return;
        if (results.length) {
            try {
                const metres = await drivingMetres(origin.point, results);
                results = rankDriving(results, metres);
            } catch {
                return res.status(503).json({ success: false, code: 'ROUTING_UNAVAILABLE',
                    message: 'تعذّر حساب مسافات القيادة الآن. أعد المحاولة بعد قليل.' });
            }
            if (!results.length) {
                return res.status(422).json({ success: false, code: 'NO_DRIVING_ROUTE',
                    message: 'لم نجد مسار سيارة من هذه النقطة إلى الأماكن المتاحة.' });
            }
        }
        if (!candidates) results = results.slice(0, 15);
        const formattedPlaces = results.map(place => withCommons({
            ...place,
            image_url: place.primary_image,
            distance_km: Number((place.distance_meters / 1000).toFixed(2)),
            navigation_url: buildGoogleMapsUrl(place.google_maps_url, place.latitude, place.longitude)
        }));

        return res.status(200).json({
            success: true,
            governorate,
            count: formattedPlaces.length,
            data: formattedPlaces
        });
    } catch (error) {
        console.error("Error in getNearbyPlaces:", error.code);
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
        const statusOnly = req.query.fields === 'opening_status';
        const details = statusOnly ? '' : catalogueFields;
        let query = `
            SELECT p.place_id, ${hotelSql} ${details}
            FROM places p
            JOIN areas a ON p.area_id = a.area_id
            JOIN cities c ON c.city_id = a.city_id
            WHERE p.deleted_at IS NULL
              AND p.status = 'approved'
              AND p.publication_status = 'published'
        `;

        const queryParams = [];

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
        }
        if (!rank && !statusOnly) {
            query += ' ORDER BY p.is_featured DESC, p.created_at DESC, p.place_id DESC';
        }

        const [rows] = await db.query(query, queryParams);
        if (rank) {
            const position = p => Math.min(rank.get(String(p.place_id)) ?? Infinity, rank.get(p.external_id) ?? Infinity);
            rows.sort((a, b) => position(a) - position(b));
        }

        const statuses = await withOpeningStatus(rows);
        const results = req.query.open === '1' ? statuses.filter(p => p.is_open === 1) : statuses;
        const formattedRows = statusOnly ? results : results.map(place => withCommons({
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
      `SELECT p.*, ${hotelSql},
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

    const { is_hotel, ...placeData } = rows[0];
    const [hoursRows] = await db.query(
      `SELECT ${hoursFields} FROM opening_hours WHERE place_id = ? ORDER BY day_of_week, period_number`,
      [placeId]
    );
    const now = new Date();
    const status = {
        place_id: placeData.place_id,
        opening_hours: hoursRows,
        evaluated_at: now.toISOString(),
        is_open: statusFlag({ is_hotel, opening_hours: hoursRows }, now),
    };
    if (req.query.hours_only === '1') return res.json({ success: true, data: status });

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
            ...status,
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
