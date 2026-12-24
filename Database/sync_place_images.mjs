// npm run images:sync [-- --check] — inspect the OneDrive folder, then add missing image links.
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';
import sharp from 'sharp';

const local = path => fileURLToPath(new URL(path, import.meta.url));
const source = local('../../places_images/');
const destination = local('../public/places_images/');
const manifestPath = local('../../Daleelak_Front/images_manifest.json');
const checkOnly = process.argv.includes('--check');
if (process.argv.slice(2).some(arg => arg !== '--check')) throw Error('Expected --check or no arguments');
const digest = bytes => createHash('sha256').update(bytes).digest('hex');

async function inspect(bytes) {
  if (!bytes.length) throw Error('empty file');
  const jpeg = bytes.subarray(0, 3).toString('hex') === 'ffd8ff';
  const png = bytes.subarray(0, 8).toString('hex') === '89504e470d0a1a0a';
  if (!jpeg && !png) throw Error('unexpected file signature');
  if (jpeg && !bytes.includes(Buffer.from([255, 217]))) throw Error('missing JPEG end marker');
  if (png && !bytes.includes(Buffer.from('49454e44ae426082', 'hex'))) throw Error('missing PNG end marker');
  const image = sharp(bytes, { failOn: 'warning', limitInputPixels: 25_000_000 });
  const meta = await image.metadata();
  if (meta.format !== (jpeg ? 'jpeg' : 'png')) throw Error('invalid format');
  await image.raw().toBuffer(); // Decode all pixels, including the last scanline.
  return jpeg ? 'jpg' : 'png';
}

async function scan() {
  const manifest = existsSync(manifestPath) ? JSON.parse(await readFile(manifestPath, 'utf8')) : null;
  const files = await readdir(source, { withFileTypes: true });
  if (!files.length || files.some(file => !file.isFile())) throw Error('Expected images directly inside ' + source);
  const photos = [];
  const seen = new Set();
  let invalid = 0, duplicates = 0, unmapped = 0;
  for (const { name } of files.sort((a, b) => a.name < b.name ? -1 : a.name > b.name ? 1 : 0)) {
    const path = join(source, name);
    const bytes = await readFile(path);
    let extension;
    try {
      extension = await inspect(bytes);
    } catch (error) {
      console.warn('Excluded:', name, error.message);
      invalid++;
      continue;
    }
    const match = /^([A-Za-z0-9_-]+)_([12])\.(?:jpe?g|png)$/i.exec(name);
    if (!match || (manifest && !manifest[match[1]]?.includes('images/' + name))) {
      console.warn('Not mapped:', name);
      unmapped++;
      continue;
    }
    const [, external, slot] = match;
    const hash = digest(bytes);
    if (seen.has(external + ':' + hash)) {
      duplicates++;
      continue;
    }
    seen.add(external + ':' + hash);
    const filename = external + '_' + slot + '.' + extension;
    photos.push({ path, external, hash, filename, url: '/places_images/' + filename });
  }
  console.log({ scanned: files.length, invalid, duplicates, unmapped });
  return photos;
}

async function stage(photo) {
  const target = join(destination, photo.filename);
  if (!existsSync(target)) {
    const bytes = await readFile(photo.path);
    if (digest(bytes) !== photo.hash) throw Error('Source changed during validation');
    await writeFile(target, bytes, { flag: 'wx' });
  }
  if (digest(await readFile(target)) !== photo.hash) throw Error('Conflicting file: ' + photo.filename);
}

const env = dotenv.parse(await readFile(local('../.env')));
if (env.DB_NAME !== 'dalilak_db') throw Error('Check DB_NAME in .env');
const photos = await scan();
if (!photos.length) throw Error('No valid photos');
const db = await mysql.createConnection({
  host: env.DB_HOST, port: Number(env.DB_PORT || 3306), user: env.DB_USER, password: env.DB_PASSWORD,
  database: env.DB_NAME, supportBigNumbers: true, bigNumberStrings: true,
});
try {
  await db.beginTransaction();
  const [places] = await db.query(
    "SELECT place_id, external_id FROM places WHERE deleted_at IS NULL AND status='approved' AND publication_status='published' AND external_id IS NOT NULL" +
    (checkOnly ? '' : ' FOR UPDATE'));
  const ids = new Map(places.map(p => [p.external_id, p.place_id]));
  const [existing] = await db.query('SELECT place_id, image_url, display_order, is_primary, deleted_at FROM place_images' +
    (checkOnly ? '' : ' FOR UPDATE'));
  const byUrl = new Map(existing.map(row => [row.image_url, row]));
  const primary = new Set();
  const order = new Map();
  for (const row of existing) {
    if (row.deleted_at) continue;
    if (row.is_primary) primary.add(row.place_id);
    order.set(row.place_id, Math.max(order.get(row.place_id) ?? 0, row.display_order + 1));
  }

  const pending = [];
  let unmatched = 0, linked = 0;
  if (!checkOnly) await mkdir(destination, { recursive: true });
  for (const photo of photos) {
    const id = ids.get(photo.external);
    if (!id) {
      console.warn('No matching published place:', photo.filename);
      unmatched++;
      continue;
    }
    const old = byUrl.get(photo.url);
    if (old && old.place_id !== id) throw Error('Conflicting association: ' + photo.filename);
    if (old?.deleted_at) continue; // Respect removals.
    if (!checkOnly) await stage(photo);
    linked++;
    if (old) continue;
    const position = order.get(id) ?? 0;
    pending.push([id, photo.url, position, primary.has(id) ? 0 : 1]);
    order.set(id, position + 1);
    primary.add(id);
    byUrl.set(photo.url, { place_id: id });
  }
  if (!linked) throw Error('No matching published places');
  if (!checkOnly && pending.length) {
    await db.query('INSERT INTO place_images (place_id, image_url, display_order, is_primary) VALUES ?', [pending]);
  }
  if (checkOnly) await db.rollback();
  else await db.commit();
  console.log({ checkOnly, unmatched, linked, additions: pending.length });
} catch (error) {
  await db.rollback();
  throw error;
} finally {
  await db.end();
}
