import { randomUUID } from 'node:crypto';

export function placeSlug(name) {
  const base = String(name).toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 218).replace(/^-|-$/g, '');
  return (base || 'place') + '-' + randomUUID();
}

// Return in the order expected by ST_SRID(POINT(?, ?), 4326).
// Never substitute a location in Amman for a missing coordinate pair.
export function locationParams(latitude, longitude) {
  const valid = value => typeof value === 'number' ||
    (typeof value === 'string' && value.trim() !== '');
  if (!valid(latitude) || !valid(longitude)) return null;
  const lat = Number(latitude);
  const lng = Number(longitude);
  return Math.abs(lat) <= 90 && lng > -180 && lng <= 180 ? [lng, lat] : null;
}
