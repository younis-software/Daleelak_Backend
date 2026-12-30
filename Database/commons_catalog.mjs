import { readFileSync, existsSync } from 'node:fs';
import 'dotenv/config';

const read = file => JSON.parse(readFileSync(new URL(file, import.meta.url), 'utf8'));
const catalog = [...read('commons_pilot.json'), ...read('commons_expansion.json'), ...read('flickr_places.json'),
  ...read('reviewed_singles.json'), ...read('mapillary_places.json')];
// Local review only. Never ship unverified references with the shared catalog.
const localIndex = 'local_place_photos.json';
if (process.env.NODE_ENV !== 'production' && existsSync(new URL(localIndex, import.meta.url))) {
  for (const item of read(localIndex)) {
    if (!item.photos.every(p => p.provider === 'local-reference')) throw Error('Invalid local provider');
    catalog.push(item);
  }
}
const ids = new Set();
for (const entry of catalog) {
  if (ids.has(entry.external_id) || !Array.isArray(entry.photos) || ![1, 2].includes(entry.photos.length)) {
    throw new Error('Invalid photos or repeated place: ' + entry.external_id);
  }
  ids.add(entry.external_id);
}
export default catalog;
