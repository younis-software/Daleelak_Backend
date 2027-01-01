import booleanPointInPolygon from '@turf/boolean-point-in-polygon';
import governorates from './governorates.json' with { type: 'json' };
import { locationParams } from './placeFields.js';

// ADM1 keys are stable across catalogues. Auto-incremented city IDs are not.
const boundaries = new Map(governorates.features.map(feature => [
  feature.properties.key, JSON.stringify(feature.geometry),
]));

export function boundaryGeoJSON(key) {
  return boundaries.get(key);
}

export function nearbyLocation(lat, lng) {
  // GeoJSON and ST_SRID(POINT(x, y), 4326) take longitude first.
  const point = locationParams(lat, lng);
  if (!point) return null;
  const match = governorates.features.find(feature => booleanPointInPolygon(point, feature));
  return { point, governorate: match?.properties ?? null };
}
