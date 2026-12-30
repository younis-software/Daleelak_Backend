const minute = value => {
  if (typeof value !== 'string' || !/^(?:[01]\d|2[0-3]):[0-5]\d(?::00)?$/.test(value)) {
    throw new Error('أدخل وقت فتح وإغلاق صالحًا لكل فترة.');
  }
  return Number(value.slice(0, 2)) * 60 + Number(value.slice(3, 5));
};

function flag(value) {
  if (value === true || value === 1) return true;
  if (value == null || value === false || value === 0) return false;
  throw new Error('حالة الدوام غير صالحة.');
}

// The server derives period numbers and rollover instead of trusting client flags.
export function normalizeHours(input, required = false) {
  if (typeof input === 'string') {
    try { input = JSON.parse(input); } catch { throw new Error('صيغة ساعات العمل غير صالحة.'); }
  }
  if (!Array.isArray(input) || input.length > 168) throw new Error('أدخل جدول ساعات العمل.');
  const days = new Map();
  const ranges = [];
  const result = [];
  for (const row of input) {
    const day = row?.day_of_week;
    if (!Number.isInteger(day) || day < 1 || day > 7) throw new Error('يوم الدوام غير صالح.');
    const closed = flag(row.is_closed);
    const full = flag(row.is_24_hours);
    const special = closed || full;
    const prev = days.get(day);
    if ((closed && full) || (special && (row.opens_at || row.closes_at)) || (prev && (special || prev.special))) {
      throw new Error('اختر حالة واحدة لليوم أو حدّد فترات دوام منفصلة.');
    }
    const number = (prev?.number ?? 0) + 1;
    days.set(day, { number, special });
    const start = special ? 0 : minute(row.opens_at);
    const end = special ? 1440 : minute(row.closes_at);
    if (start === end) throw new Error('وقت الفتح والإغلاق متطابقان. اختر 24 ساعة للدوام الكامل.');
    const allDay = full || (start === 0 && end === 1439);
    const next = end < start;
    if (!closed) {
      const base = (day - 1) * 1440;
      ranges.push([base + start, base + (allDay ? 1440 : end) + (next ? 1440 : 0)]);
    }
    result.push([day, number, closed || allDay ? null : row.opens_at, closed || allDay ? null : row.closes_at,
      Number(next), Number(closed), Number(allDay)]);
  }
  if (required && days.size !== 7) throw new Error('حدّد الدوام أو الإغلاق لكل يوم من أيام الأسبوع.');
  ranges.sort((a, b) => a[0] - b[0]);
  for (let i = 0; i < ranges.length; i++) {
    const next = ranges[i + 1]?.[0] ?? ranges[0][0] + 7 * 1440;
    if (ranges[i][1] > next) throw new Error('فترات الدوام متداخلة. راجع أوقات الإغلاق في اليوم التالي.');
  }
  return result;
}

export function validateHours(required = false) {
  return (req, res, next) => {
    const input = req.body?.opening_hours;
    if (!required && input === undefined) return next();
    try {
      req.hours = normalizeHours(input, required);
    } catch (error) {
      return res.status(400).json({ success: false, message: error.message });
    }
    next();
  };
}

// Called inside the same transaction as the parent place write.
export async function saveHours(connection, id, rows, replace = false) {
  if (!rows) return;
  if (replace) await connection.query('DELETE FROM opening_hours WHERE place_id = ?', [id]);
  if (rows.length) await connection.query(
    'INSERT INTO opening_hours (place_id, day_of_week, period_number, opens_at, closes_at, closes_next_day, is_closed, is_24_hours) VALUES ?',
    [rows.map(row => [id, ...row])]
  );
}

export async function attachHours(db, places) {
  if (!places.length) return;
  const index = new Map(places.map(place => {
    place.opening_hours = [];
    return [place.place_id, place];
  }));
  const [hours] = await db.query(
    'SELECT place_id, day_of_week, period_number, opens_at, closes_at, closes_next_day, is_closed, is_24_hours FROM opening_hours WHERE place_id IN (?) ORDER BY day_of_week, period_number',
    [[...index.keys()]]
  );
  for (const row of hours) index.get(row.place_id).opening_hours.push(row);
}
