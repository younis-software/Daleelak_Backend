import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import index from '../Database/commons_catalog.mjs';

export const commonsRoot = fileURLToPath(new URL('../public/commons_pilot/', import.meta.url));
const allowedFiles = new Set(index.flatMap(entry => entry.photos.map(p => '/' + p.file)));
export const isCatalogPhoto = path => allowedFiles.has(path);
const photos = new Map(index.map(entry => [entry.external_id, entry.photos.map(p=>({
  image_url: '/places_images/commons/' + p.file,
  file: p.file, author: p.author, title: p.title, source: p.source, license: p.license, terms: p.terms,
  ...(p.provider === 'local-reference' ? { provider:p.provider, subject:p.subject } : {}),
  ...(p.capturedAt ? { capturedAt: p.capturedAt } : {}),
}))]));

// A catalog image can also be linked in MySQL. Match by exact URL and
// external ID, keeping other (e.g. owner-supplied) images and their order.
export function withCommons(place) {
  const selection = photos.get(place.external_id);
  const native = place.images?.length ? place.images :
    [place.primary_image || place.image_url].filter(Boolean);
  const managed = url => typeof url === 'string' && url.startsWith('/places_images/commons/');
  if (native.length && !native.some(managed)) return place;
  if (!native.length && !selection) return place;

  const available = (selection || []).filter(p => existsSync(join(commonsRoot, p.file)));
  const byUrl = new Map(available.map(p => [p.image_url, p]));
  if (!native.length && available.length !== selection.length) return place;
  // Local-only references can be absent on other machines or in production.
  const images = native.length
    ? native.filter(url => !managed(url) || byUrl.has(url))
    : available.map(p => p.image_url);
  const primary = [place.primary_image, place.image_url].find(url => images.includes(url)) || images[0] || null;
  return { ...place, primary_image:primary, image_url:primary, images,
    photo_credits:images.map(url => byUrl.get(url)).filter(Boolean) };
}
