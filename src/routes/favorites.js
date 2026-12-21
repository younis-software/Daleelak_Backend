import express from 'express';
import db from '../config/db.js';
import { requireAuth } from '../middleware/requireAuth.js';

const router = express.Router();
router.use(requireAuth);

router.get('/', async (req, res) => {
  try {
    const [rows] = await db.query(
      `SELECT p.*, f.created_at AS favorited_at,
              (SELECT image.image_url
                 FROM place_images AS image
                WHERE image.place_id = p.place_id AND image.deleted_at IS NULL
                ORDER BY image.is_primary DESC, image.display_order, image.image_id
                LIMIT 1) AS image_url,
              (SELECT category.name_ar
                 FROM place_categories AS place_category
                 JOIN categories AS category ON category.category_id = place_category.category_id
                WHERE place_category.place_id = p.place_id
                ORDER BY place_category.is_primary DESC, place_category.category_id
                LIMIT 1) AS category_name_ar
         FROM favorites AS f
         JOIN v_active_places AS p ON p.place_id = f.place_id
        WHERE f.user_id = ?
        ORDER BY f.created_at DESC`,
      [req.userId],
    );
    return res.json(rows);
  } catch (error) {
    console.error('Error fetching favorites:', error.code || error.message);
    return res.status(500).json({ message: 'تعذر تحميل الأماكن المفضلة حالياً.' });
  }
});

router.post('/:placeId', async (req, res) => {
  const { placeId } = req.params;
  if (!/^[1-9]\d*$/.test(placeId)) {
    return res.status(400).json({ message: 'معرّف المكان غير صالح.' });
  }

  try {
    const [places] = await db.query(
      'SELECT place_id FROM v_active_places WHERE place_id = ? LIMIT 1',
      [placeId],
    );
    if (!places.length) {
      return res.status(404).json({ message: 'المكان غير موجود أو غير متاح.' });
    }
    await db.query(
      'INSERT IGNORE INTO favorites (user_id, place_id) VALUES (?, ?)',
      [req.userId, placeId],
    );
    return res.status(201).json({ place_id: String(placeId), is_favorite: true });
  } catch (error) {
    console.error('Error saving favorite:', error.code || error.message);
    return res.status(500).json({ message: 'تعذر حفظ المكان في المفضلة حالياً.' });
  }
});

router.delete('/:placeId', async (req, res) => {
  const { placeId } = req.params;
  if (!/^[1-9]\d*$/.test(placeId)) {
    return res.status(400).json({ message: 'معرّف المكان غير صالح.' });
  }

  try {
    await db.query(
      'DELETE FROM favorites WHERE user_id = ? AND place_id = ?',
      [req.userId, placeId],
    );
    return res.status(204).end();
  } catch (error) {
    console.error('Error removing favorite:', error.code || error.message);
    return res.status(500).json({ message: 'تعذر إزالة المكان من المفضلة حالياً.' });
  }
});

export default router;
