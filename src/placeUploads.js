import multer from 'multer';
import { randomUUID } from 'node:crypto';
import { mkdir, writeFile, unlink } from 'node:fs/promises';

// OwnerDashboard converts the selected photos to JPEG before submitting.
const upload = multer({
  storage: multer.memoryStorage(),
  limits: { files: 5, fileSize: 3 * 1024 * 1024, fields: 25, fieldSize: 65536 },
}).array('images', 5);

export function receivePlace(req, res, next) {
  upload(req, res, error => {
    if (error || req.files?.some(file => file.mimetype !== 'image/jpeg' ||
      !file.buffer.subarray(0, 3).equals(Buffer.from([255, 216, 255])) ||
      !file.buffer.subarray(-2).equals(Buffer.from([255, 217])))) {
      return res.status(400).json({ success: false, message: 'تحقق من بيانات الطلب وصور المكان. الحد خمس صور JPG بحجم 3 ميغابايت لكل صورة.' });
    }
    next();
  });
}

export async function savePlaceImages(connection, id, files, written) {
  if (!files?.length) return;
  const folder = new URL('../public/places_images/', import.meta.url);
  await mkdir(folder, { recursive: true });
  const rows = [];
  for (const file of files) {
    const name = 'owner_' + randomUUID() + '_1.jpg';
    const path = new URL(name, folder);
    await writeFile(path, file.buffer, { flag: 'wx' });
    written.push(path);
    rows.push([id, '/places_images/' + name, rows.length, Number(rows.length === 0)]);
  }
  await connection.query('INSERT INTO place_images (place_id, image_url, display_order, is_primary) VALUES ?', [rows]);
}

export const discardImages = files => Promise.allSettled(files.map(path => unlink(path)));
