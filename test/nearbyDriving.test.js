import test from 'node:test';
import assert from 'node:assert/strict';
import { rankDriving } from '../routing/drive.mjs';

test('a place outside the first 15 by direct distance can be the closest by road', () => {
    const candidates = Array.from({ length: 20 }, (_, i) =>
        Object.freeze({ place_id: i + 1, direct_distance_meters: i * 10 }));
    const distances = candidates.map((_, i) => 1500 - 50 * i);
    const result = rankDriving(candidates, distances).slice(0, 15);
    assert.equal(result[0].place_id, 20);
    assert.equal(result[0].direct_distance_meters, 190);
    assert.equal(result[0].distance_meters, 550);
    assert.equal(result[0].distance_mode, 'driving');
    assert.equal(result[14].place_id, 6);
});

test('skip unreachable locations, retain zero, break distance ties consistently, refuse a partial matrix', () => {
    const places = [6, 4, 3, 5, 1, 2].map(place_id => ({ place_id }));
    const ranked = rankDriving(places, [0, 100, 100, -1, NaN, null]);
    assert.deepEqual(ranked.map(p => p.place_id), [6, 3, 4]);
    assert.throws(() => rankDriving(places, [150]), /Incomplete/);
});
