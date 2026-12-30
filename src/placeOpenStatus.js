const clock = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Amman', weekday: 'short', hourCycle: 'h23',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
});
const weekdays = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const arabicDays = ['الاثنين', 'الثلاثاء', 'الاربعاء', 'الخميس', 'الجمعة', 'السبت', 'الاحد'];
const yes = value => [1, '1', true, 'true'].includes(value);
const normalize = value => String(value ?? '').trim().toLowerCase()
    .replace(/[أإ]/g, 'ا').replace(/[٠-٩]/g, digit => digit.charCodeAt(0) - 1632);

function weekday(value) {
    if (/^[1-7]$/.test(value)) return Number(value);
    const name = normalize(value);
    return Math.max(weekdays.indexOf(name.slice(0, 3)), arabicDays.indexOf(name)) + 1;
}

export function jordanTime(now = new Date(), { custom_day, custom_time } = {}) {
    const parts = Object.fromEntries(clock.formatToParts(now).map(p => [p.type, p.value]));
    const day = Number(custom_day ?? weekday(parts.weekday));
    const time = custom_time ?? [parts.hour, parts.minute, parts.second].join(':');
    if (!Number.isInteger(day) || day < 1 || day > 7 || typeof time !== 'string' ||
        !/^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$/.test(time)) return null;
    return { day, previous: day === 1 ? 7 : day - 1, time, seconds: seconds(time) };
}

function seconds(value) {
    const match = /^(\d{1,2}):([0-5]\d)(?::([0-5]\d))?\s*(am|pm|ص|م)?$/.exec(normalize(value));
    if (!match) return null;
    let hour = Number(match[1]);
    const rest = Number(match[2]) * 60 + Number(match[3] ?? 0);
    const suffix = match[4];
    if (suffix) {
        if (hour < 1 || hour > 12) return null;
        hour = hour % 12 + (suffix === 'pm' || suffix === 'م' ? 12 : 0);
    }
    if (hour > 24 || (hour === 24 && rest)) return null;
    return hour * 3600 + rest;
}

function periods(hours) {
    if (Array.isArray(hours)) return hours;
    if (typeof hours === 'string') return [hours];
    if (!hours || typeof hours !== 'object') return [];
    if ('opens_at' in hours || 'is_closed' in hours || 'is_24_hours' in hours || 'hours' in hours) return [hours];
    return Object.entries(hours).flatMap(([day, values]) => [values].flat().map(value =>
        typeof value === 'string' ? { day, hours: value } : { day, ...value }));
}

// true = open, false = known closed, null = no reliable hours for this day.
// Lists pass a single Jordan clock snapshot so midnight cannot split a response.
export function getPlaceOpenStatus(place, now = new Date()) {
    if (yes(place.is_closed)) return false;
    const { day, previous, seconds: current } = now instanceof Date ? jordanTime(now) : now;
    const hotel = yes(place.is_hotel) || [place.category, place.category_name_ar, place.category_name_en]
        .some(value => /^(?:hotels?|فنادق|فندق|الفنادق)$/.test(normalize(value)));
    let known = false;
    let explicitlyClosed = false;
    let open = false;
    for (const row of periods(place.opening_hours ?? place.working_hours ?? place.hours)) {
        if (!row) continue;
        const label = row.day_of_week ?? row.day ?? row.day_name ?? row.day_name_ar;
        const index = label == null ? null : weekday(label);
        const today = index === null || index === day;
        const yesterday = index === null || index === previous;
        if (!today && !yesterday) continue;
        const text = normalize(typeof row === 'string' ? row : row.hours ?? row.time);
        if (yes(row.is_closed) || /^(?:closed|مغلق)$/.test(text)) {
            if (today) explicitlyClosed = true;
            continue;
        }
        if (yes(row.is_24_hours) || /^(?:24\s*\/\s*7|(?:open\s+)?24\s*hours|(?:مفتوح\s+)?24\s*ساعة|(?:مفتوح\s+)?على مدار الساعة)$/.test(text)) {
            if (today) open = true;
            continue;
        }
        const range = text.split(/\s*[-–—]\s*/);
        const start = seconds(row.opens_at ?? row.open_time ?? (range.length === 2 ? range[0] : null));
        const end = seconds(row.closes_at ?? row.close_time ?? (range.length === 2 ? range[1] : null));
        if (start === null || start >= 86400 || end === null) continue;
        if (today) known = true;
        const overnight = yes(row.closes_next_day) || end <= start;
        if (today && current >= start && (overnight || current < end || (start === 0 && end === 86340))) open = true;
        if (yesterday && overnight && current < end) open = true;
    }
    // A recorded timetable takes precedence over the hotel default.
    if (open) return true;
    if (known || explicitlyClosed) return false;
    return hotel ? true : null;
}
