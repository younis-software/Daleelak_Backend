import assert from 'node:assert/strict';
import test from 'node:test';
import { nearbyLocation } from '../src/nearbyLocation.js';
import { drivingMetres, stopRouting } from '../routing/drive.mjs';
import { after } from 'node:test';

after(stopRouting);

// Set NEARBY_TEST_BASE_URL to a running API with the Jordan catalogue.
const base = process.env.NEARBY_TEST_BASE_URL;
const radians = degrees => degrees * Math.PI / 180;

function haversine(lat, lng, place) {
  const a = Math.sin(radians(place.latitude - lat) / 2) ** 2 +
    Math.cos(radians(lat)) * Math.cos(radians(place.latitude)) *
    Math.sin(radians(place.longitude - lng) / 2) ** 2;
  return 2 * 6371008.8 * Math.asin(Math.sqrt(a));
}

async function places(path) {
  const response = await fetch(base + '/api/places' + path);
  assert.equal(response.status, 200);
  return (await response.json()).data;
}

for (const [city, lat, lng] of [[1, 31.9539, 35.9106], [2, 30.1927, 35.7342]]) {
  test('nearby returns the nearest 15 by car in city ' + city + ' despite a stale city filter', { skip: !base }, async () => {
    const catalogue = await places('?city_id=' + city);
    const origin = '/nearby?lat=' + lat + '&lng=' + lng + '&city_id=' + (3 - city);
    const expectedKey = city === 1 ? 'amman' : 'maan';
    const covered = catalogue.filter(p => nearbyLocation(p.latitude, p.longitude)?.governorate?.key === expectedKey);
    // Route the complete catalogue independently from the HTTP server.
    const drives = await drivingMetres([lng, lat], covered);
    const expected = covered.map((place, i) => ({
      id: place.place_id, distance: drives[i], direct: haversine(lat, lng, place),
    })).filter(p => p.distance >= 0).sort((a, b) => a.distance - b.distance || a.id - b.id);
    assert.ok(expected.length >= 15);
    const rows = await places(origin);
    assert.deepEqual(rows.map(p => p.place_id), expected.slice(0, 15).map(p => p.id));
    rows.forEach((row, i) => {
      assert.equal(row.city_id, city);
      assert.equal(row.distance_mode, 'driving');
      assert.ok(Math.abs(row.direct_distance_meters - expected[i].direct) < 0.1);
      assert.ok(Math.abs(row.distance_meters - expected[i].distance) < 0.1);
    });
    assert.ok(rows.some((p, i) => i && p.direct_distance_meters < rows[i - 1].direct_distance_meters));
    const candidates = await places(origin + '&scope=city');
    assert.deepEqual(candidates.map(p => p.place_id), expected.map(p => p.id));
    assert.ok(candidates.every(p => p.city_id === city));
    const open = await places(origin + '&open=1');
    assert.deepEqual(open.map(p => p.place_id),
      candidates.filter(p => p.is_open === 1).slice(0, 15).map(p => p.place_id));
  });
}

test('missing, swapped and out-of-country coordinates never return fallback places', { skip: !base }, async () => {
  assert.equal((await fetch(base + '/api/places/nearby?lat=31.9539')).status, 400);
  assert.deepEqual(await places('/nearby?lat=35.9106&lng=31.9539'), []);
  assert.deepEqual(await places('/nearby?lat=0&lng=0&city_id=2'), []);
});

test('the API identifies the governorate independently of catalogue availability', { skip: !base }, async () => {
  const response = await fetch(base + '/api/places/nearby?lat=32.556&lng=35.85&city_id=2');
  assert.equal(response.status, 200);
  const { governorate, data } = await response.json();
  assert.equal(governorate.key, 'irbid');
  assert.equal(governorate.name, 'إربد');
  assert.ok(data.every(p => nearbyLocation(p.latitude, p.longitude).governorate?.key === 'irbid'));
});
