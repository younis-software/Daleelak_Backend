// Reviewed catalog photos and optional local references. No database writes and no use of the OneDrive sync path.
import { createHash } from 'node:crypto';
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { setTimeout as sleep } from 'node:timers/promises';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';
import sharp from 'sharp';
import baseCatalog from './commons_catalog.mjs';
import {imageBytes} from './mapillary_api.mjs';

const local = path => fileURLToPath(new URL(path, import.meta.url));
const mode = process.argv[2];
assert(['fetch','validate','report'].includes(mode));
const root = local('../public/commons_pilot/');
const catalog = mode === 'fetch' && (process.env.MAPILLARY_PENDING === '1' || process.env.LOCAL_PHOTO_PENDING === '1')
  ? [...baseCatalog, ...JSON.parse(await readFile(join(process.env.COMMONS_REVIEW_CACHE || local('../.image-review/'),'pending.json'),'utf8'))]
  : baseCatalog;
const photos = catalog.flatMap(r => r.photos);
const hash = b => createHash('sha256').update(b).digest('hex');
const env = dotenv.parse(await readFile(local('../.env')));
assert.equal(env.DB_NAME, 'dalilak_db');
const db = await mysql.createConnection({ host: env.DB_HOST, port: Number(env.DB_PORT || 3306),
  user: env.DB_USER, password: env.DB_PASSWORD, database: env.DB_NAME });
try {
  await db.query('START TRANSACTION READ ONLY');
  const [rows] = await db.query(
    'SELECT p.external_id,p.city_name_en,i.image_id,i.image_url,i.display_order,i.is_primary,i.deleted_at ' +
    'FROM v_active_places p LEFT JOIN place_images i ON i.place_id=p.place_id WHERE p.external_id IN (?)',
    [catalog.map(item => item.external_id)]);
  // Permit the exact catalog associations also stored in MySQL. Reject
  // conflicts, deleted links and any attempt to publish over a dashboard photo.
  const existing = new Map();
  for (const r of rows) {
    if (r.image_id == null) continue;
    assert.equal(r.deleted_at, null, 'Removed photo: ' + r.external_id);
    if (!existing.has(r.external_id)) existing.set(r.external_id, []);
    existing.get(r.external_id).push([r.image_url, r.display_order, Number(r.is_primary)]);
  }
  const cities = new Map(rows.map(r => [r.external_id,r.city_name_en]));
  assert.equal(cities.size, catalog.length, 'Recheck missing, repeated or already photographed places');
  for (const item of catalog) {
    assert.equal(cities.get(item.external_id), item.city);
    const linked = existing.get(item.external_id);
    if (linked) {
      assert.deepEqual(linked.sort((a,b) => a[1]-b[1]), item.photos.map((p,i) =>
        ['/places_images/commons/' + p.file, i, Number(i === 0)]), 'Photo conflict: ' + item.external_id);
    }
    assert.match(item.external_id, /^osm_(node|way|relation)_\d+$/);
    assert([1, 2].includes(item.photos.length));
    item.photos.forEach((p,i) => {
      assert.equal(p.file, item.external_id + '_' + (i + 1) + '.' + p.file.split('.').pop());
      if (p.provider === 'local-reference') {
        assert.notEqual(process.env.NODE_ENV, 'production');
        assert.match(p.file, /^[a-z0-9_]+\.(jpg|png|webp)$/);
        assert.match(p.sha256, /^[a-f0-9]{64}$/);
        assert.equal(p.page, 'web:' + p.sha256);
        assert.equal(p.license, null);
        assert.equal(p.terms, null);
        assert(p.title && ['venue','product','activity','brand'].includes(p.subject));
        for (const link of [p.source, p.url]) {
          const u = new URL(link);
          assert(u.protocol === 'https:' && !u.username && !u.password);
        }
        assert.equal(p.author, new URL(p.source).hostname);
        return;
      }
      assert.match(p.file, /^[a-z0-9_]+\.(jpg|png)$/);
      if (typeof p.page==='string') {
        assert.match(p.page,/^[0-9]+$/);
        assert.equal(p.source,'https://www.mapillary.com/app/?pKey='+p.page);
        assert.equal(p.license,'CC BY-SA 4.0');
        assert.equal(p.terms,'https://creativecommons.org/licenses/by-sa/4.0/');
      } else if (p.source.startsWith('https://www.flickr.com/photos/')) {
        const source = new URL(p.source);
        assert.match(source.pathname, /^\/photos\/[^/]+\/\d+\/?$/);
        assert.equal(source.pathname.split('/')[3], String(p.page));
        assert.equal(new URL(p.url).origin, 'https://live.staticflickr.com');
        assert.equal(new URL(p.url).pathname.split('/').pop().split('_')[0], String(p.page));
        const [kind, version] = p.license.slice(3).toLowerCase().split(' ');
        assert.equal(p.terms, 'https://creativecommons.org/licenses/' + kind + '/' + version + '/');
      } else {
        assert.match(p.source, /^https:\/\/commons\.wikimedia\.org\/wiki\/File:/);
      }
      assert.match(p.terms, /^https:\/\/creativecommons\.org\//);
      assert.match(p.license, /^(CC BY(-NC)?(-SA|-ND)? [\d.]+( de)?|CC0|Public domain)$/);
      assert(p.author && p.title && (Number.isSafeInteger(p.page) || typeof p.page==='string'));
    });
  }
} finally { await db.end(); }

for (const key of ['page','file','sha256']) {
  assert.equal(new Set(photos.map(p=>String(p[key]))).size, photos.length, 'Duplicate ' + key);
}
const cosine = Array.from({length:8}, (_,k) =>
  Array.from({length:32}, (_,n) => Math.cos((2*n+1)*k*Math.PI/64)));

// 63 low frequency DCT coefficients, excluding DC, for near-duplicate detection.
async function fingerprint(bytes) {
  const gray = await sharp(bytes, {failOn:'warning', limitInputPixels: 25000000})
    .rotate().resize(32,32,{fit:'fill'}).grayscale().removeAlpha().raw().toBuffer();
  const dct = [];
  for (const cx of cosine) for (const cy of cosine) {
    let sum=0;
    for (let y=0;y<32;y++) for (let x=0;x<32;x++) sum+=gray[32*y+x]*cx[x]*cy[y];
    dct.push(sum);
  }
  dct.shift();
  const median = [...dct].sort((a,b)=>a-b)[31];
  return dct.map(x => x>median);
}

async function obtain(photo) {
  const target = join(root,photo.file);
  if (existsSync(target) || mode !== 'fetch') return readFile(target);
  const cache = process.env.COMMONS_REVIEW_CACHE;
  if (photo.provider === 'local-reference') {
    assert(cache && process.env.LOCAL_PHOTO_PENDING === '1', 'Missing local reference: ' + photo.file);
    return readFile(join(cache, photo.file));
  }
  const candidate = cache && join(cache,photo.page + '.jpg');
  if (candidate && existsSync(candidate)) return readFile(candidate);
  if (typeof photo.page==='string') {
    const result=await imageBytes(photo.page,process.env.MAPILLARY_ACCESS_TOKEN||env.MAPILLARY_ACCESS_TOKEN);
    assert(result && result.author===photo.author,'Verify Mapillary credit and availability');
    return result.b;
  }
  assert.match(photo.url, /^https:\/\/((thumb|upload)\.wikimedia\.org|live\.staticflickr\.com)\//);
  for (let i=0;i<3;i++) {
    await sleep(1100);
    const res = await fetch(photo.url, {headers:{'User-Agent':'DaleelakPhotoPilot/1.0 (Jordan catalogue; Commons photo selection)'},
      signal:AbortSignal.timeout(30000)});
    if (res.status===429 || res.status===503) {
      await sleep(1000*(Number(res.headers.get('retry-after')) || 60));
      continue;
    }
    assert(res.ok && /^image\/(jpeg|png)/.test(res.headers.get('content-type')), 'Image unavailable: '+photo.title);
    return Buffer.from(await res.arrayBuffer());
  }
  throw Error('Source unavailable. Try again later.');
}

const seen = [];
const pending = [];
if (mode !== 'report') {
  const old = local('../public/places_images/');
  if (existsSync(old)) for (const name of await readdir(old)) {
    if (!/\.(jpe?g|png)$/i.test(name)) continue;
    const bytes = await readFile(join(old,name));
    seen.push({file:name,sha:hash(bytes),bits:await fingerprint(bytes)});
  }
}
for (const photo of photos) {
  const b = await obtain(photo);
  assert.equal(hash(b),photo.sha256,'Unreviewed or damaged file: '+photo.file);
  if (mode === 'report') continue;
  const img = sharp(b,{failOn:'warning',limitInputPixels:25000000});
  const info = await img.metadata();
  assert.equal(info.format, photo.file.endsWith('.jpg') ? 'jpeg' : photo.file.split('.').pop());
  // The SHA-verified second view of Segafredo is a native, uncropped panorama.
  const panorama = photo.page === 147264354 && info.width === 640 && info.height === 186;
  // Original portrait menu photos must meet the same dimensions in reverse.
  const portrait = photo.provider === 'local-reference' && photo.subject === 'product' &&
    info.width >= 220 && info.height >= 250;
  assert(panorama || portrait || (info.width>=250 && info.height>=220), 'Low resolution: '+photo.file);
  await img.raw().toBuffer();
  const bits = await fingerprint(b);
  for (const old of seen) {
    const distance = bits.reduce((s,bit,i)=>s+Number(old.bits[i]!==bit),0);
    assert(old.sha!==photo.sha256 && distance>7, 'Review visual match: '+photo.file+' / '+old.file+' distance '+distance);
  }
  seen.push({file:photo.file,sha:photo.sha256,bits});
  if (mode==='fetch' && !existsSync(join(root,photo.file))) pending.push([photo.file,b]);
}
if (pending.length) {
  await mkdir(root,{recursive:true});
  for (const [name,bytes] of pending) await writeFile(join(root,name),bytes,{flag:'wx'});
}
console.log({mode,places:catalog.length,Amman:catalog.filter(r=>r.city==='Amman').length,
  Maan:catalog.filter(r=>r.city==='Maan').length,photos:photos.length,added:pending.length,
  ...(mode==='report'?{}:{existingPhotosCompared:seen.length-photos.length})});
