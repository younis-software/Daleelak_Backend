import test from 'node:test';
import assert from 'node:assert/strict';
import { getPlaceOpenStatus, jordanTime } from '../src/placeOpenStatus.js';

// Monday in Jordan. At 01:00 in Amman it is still Sunday in UTC.
const at = time => new Date('2026-12-28T' + time + ':00+03:00');
const status = (hours, time) => getPlaceOpenStatus({ opening_hours: hours }, at(time));

test('hotel category defaults to 24/7 except explicit closure', () => {
    for (const category of ['Hotels', 'hotel', 'فنادق']) {
        for (const time of ['21:47', '03:00']) {
            assert.equal(getPlaceOpenStatus({ category, opening_hours: [] }, at(time)), true);
            assert.equal(getPlaceOpenStatus({ category, is_closed: 1 }, at(time)), false);
            assert.equal(getPlaceOpenStatus({ category, opening_hours: [{ day_of_week: 1, is_closed: true }] }, at(time)), false);
        }
    }
});

test('full-day formats remain open through the last minute', () => {
    for (const hours of ['24/7', '24 hours', 'OPEN 24 Hours', 'مفتوح 24 ساعة', '24 ساعة',
        'على مدار الساعة', '00:00 - 24:00', '00:00-23:59', '00:00 - 00:00', [{ day_of_week: 1, is_24_hours: 1 }]]) {
        assert.equal(status(hours, '23:59'), true);
        assert.equal(status(hours, '03:00'), true);
    }
});

test('overnight hours include the evening and exclude the closing instant', () => {
    for (const hours of ['09:00 - 02:00', '10:00 AM - 02:00 AM', '٩:٠٠ ص – ٢:٠٠ ص']) {
        assert.equal(status(hours, '21:47'), true);
        assert.equal(status(hours, '01:00'), true);
        assert.equal(status(hours, '02:00'), false);
        assert.equal(status(hours, '04:00'), false);
    }
});

test('ordinary schedules follow Jordan time in 24-hour and 12-hour formats', () => {
    for (const hours of ['09:00 - 22:00', '9:00 AM - 10:00 PM', '9:00 ص - 10:00 م']) {
        assert.equal(status(hours, '21:47'), true);
        assert.equal(status(hours, '22:30'), false);
    }
    assert.equal(getPlaceOpenStatus({ working_hours: '12:00 PM - 12:00 AM' }, at('12:00')), true);
});

test('Sunday shift carries into Monday, with distinct Monday periods', () => {
    const rows = [
        { day_of_week: 7, opens_at: '18:00:00', closes_at: '03:00:00', closes_next_day: 1 },
        { day_of_week: 1, opens_at: '08:00:00', closes_at: '12:00:00' },
        { day_of_week: 1, opens_at: '18:00:00', closes_at: '23:00:00' },
    ];
    assert.equal(status(rows, '01:00'), true);
    assert.equal(status(rows, '03:00'), false);
    assert.equal(status(rows, '13:00'), false);
    assert.equal(status(rows, '21:47'), true);
    assert.equal(status({ Monday: '18:00 - 03:00', Sunday: 'closed' }, '01:00'), false);
    assert.equal(status({ الاثنين: '18:00 - 03:00' }, '21:47'), true);
    assert.equal(jordanTime(at('01:00')).day, 1);
});

test('missing, invalid and unrelated hours remain unknown', () => {
    for (const hours of [null, '', ' ', [], 'unknown', '27:00 - 09:00', { Tuesday: '24/7' }]) {
        assert.equal(status(hours, '21:47'), null);
    }
    assert.equal(status([{ day_of_week: 1, is_closed: 1 }], '21:47'), false);
});
