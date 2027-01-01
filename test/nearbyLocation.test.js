import assert from 'node:assert/strict';
import test from 'node:test';
import { nearbyLocation } from '../src/nearbyLocation.js';

test('resolves GPS polygons and binds longitude before latitude for MySQL', () => {
  for (const [lat, lng, expected] of [
    [31.9539, 35.9106, 'amman'],
    [30.1927, 35.7342, 'maan'],
    [32.556, 35.85, 'irbid'],
    [32.07, 36.09, 'zarqa'],
    [29.53, 35.01, 'aqaba'],
    [31.72, 35.79, 'madaba'],
    [32.332, 35.751, 'ajloun'],
    [32.04, 35.73, 'balqa'],
    [31.18, 35.7, 'karak'],
    [32.34, 36.2, 'mafraq'],
    [30.834, 35.605, 'tafilah'],
    [32.276, 35.89, 'jerash'],
    [31.7226, 35.9932, 'amman'], [30.3285, 35.4444, 'maan'],
    [35.9106, 31.9539, null], [0, 0, null],
  ]) {
    const { point, governorate } = nearbyLocation(String(lat), String(lng));
    assert.deepEqual(point, [lng, lat]);
    assert.equal(governorate?.key ?? null, expected);
  }
});

test('invalid or missing GPS inputs cannot fall back to a city', () => {
  for (const pair of [[null, 35], [' ', 35], [30], [91, 0], [0, 181], ['bad', 35], [[31], 35]]) {
    assert.equal(nearbyLocation(...pair), null);
  }
});
