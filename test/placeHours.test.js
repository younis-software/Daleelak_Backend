import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeHours, saveHours } from '../src/placeHours.js';
import { getPlaceOpenStatus } from '../src/placeOpenStatus.js';
import { inTransaction } from '../src/transaction.js';

const week = Array.from({ length: 7 }, (_, i) => ({ day_of_week: i + 1, is_closed: true }));
const shift = (day_of_week, opens_at, closes_at) => ({ day_of_week, opens_at, closes_at });

test('owner submissions require all seven days, including closed days', () => {
  for (const value of [undefined, '', '{}', [], week.slice(1), [...week.slice(1), week[1]]]) {
    assert.throws(() => normalizeHours(value, true));
  }
  const rows = normalizeHours(JSON.stringify([{ day_of_week: 1, is_24_hours: true }, ...week.slice(1)]), true);
  assert.deepEqual(rows[0], [1, 1, null, null, 0, 0, 1]);
  assert.deepEqual(rows[1], [2, 1, null, null, 0, 1, 0]);
});

test('split shifts and overnight hours are numbered and normalized on the server', () => {
  const rows = normalizeHours([shift(7, '08:00', '13:00'), shift(7, '18:00', '02:00'), ...week.slice(0, 6)], true);
  assert.deepEqual(rows[1], [7, 2, '18:00', '02:00', 1, 0, 0]);
  assert.deepEqual(normalizeHours([]), []);
  assert.equal(normalizeHours([{ ...shift(2, '08:00:00', '17:00:00'), closes_next_day: 1 }])[0][4], 0);
});

test('invalid, overlapping and contradictory intervals are rejected, including Sunday to Monday', () => {
  for (const invalid of [
    [shift(0, '08:00', '12:00')], [shift(1, '25:00', '11:00')], [shift(1, '10:00', '10:00')],
    [week[0], shift(1, '08:00', '12:00')], [{ ...week[1], is_24_hours: true }],
    [shift(7, '17:00', '02:00'), shift(1, '01:30', '05:00')],
    [shift(1, '08:00', '12:00'), shift(1, '11:00', '14:00')],
  ]) assert.throws(() => normalizeHours(invalid));
});

test('hotel default yields to recorded hours and previous-night shifts', () => {
  const hotel = { category: 'hotel', opening_hours: [shift(7, '18:00', '02:00'), shift(1, '09:00', '17:00')] };
  const at = time => getPlaceOpenStatus(hotel, new Date('2026-12-28T' + time + ':00+03:00'));
  assert.equal(at('01:00'), true);
  assert.equal(at('02:00'), false);
  assert.equal(at('12:00'), true);
  assert.equal(at('17:00'), false);
});

test('a failed replacement rolls back deletion and releases the transaction', async () => {
  const calls = [];
  const connection = {
    beginTransaction: () => calls.push('begin'), release: () => calls.push('release'),
    rollback: () => calls.push('rollback'), commit: () => calls.push('commit'),
    query(sql) {
      calls.push(sql.split(' ')[0]);
      if (sql.startsWith('INSERT')) throw new Error('write failed');
    },
  };
  await assert.rejects(inTransaction({ getConnection: () => connection },
    conn => saveHours(conn, 123, normalizeHours(week), true)), /write failed/);
  assert.deepEqual(calls, ['begin', 'DELETE', 'INSERT', 'rollback', 'release']);
});
