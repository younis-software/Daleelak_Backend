import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import index from '../Database/commons_catalog.mjs';

export const commonsRoot = fileURLToPath(new URL('../public/commons_pilot/', import.meta.url));
const photos = new Map(index.map(entry => [entry.external_id, entry.photos.map(p=>({
  image_url: '/places_images/commons/' + p.file,
  file: p.file, author: p.author, title: p.title, source: p.source, license: p.license, terms: p.terms,
  ...(p.capturedAt ? { capturedAt: p.capturedAt } : {}),
}))]));

// Fallback only: never replace a photo supplied by MySQL or mix the two sets.
export function withCommons(place) {
  const selection = photos.get(place.external_id);
  if (!selection || place.primary_image || place.image_url || place.images?.length ||
      !selection.every(photo=>existsSync(join(commonsRoot, photo.file)))) return place;
  const images = selection.map(p=>p.image_url);
  return { ...place, primary_image:images[0], image_url:images[0], images, photo_credits:selection };
}
