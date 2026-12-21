import datetime
import math

from trip_planner.hours import WEEKDAY_AR, WEEKDAYS, check_visit, format_clock

from .data import place_label, primary_category

_PATTERNS = {
    "كافيهات": [(8, 12, 0.25), (12, 17, 0.4), (17, 20, 0.6), (20, 24, 0.9)],
    "مطاعم": [(8, 12, 0.2), (12, 13, 0.45), (13, 16, 0.85), (16, 19, 0.4), (19, 23, 0.9)],
    "مولات": [(10, 13, 0.2), (13, 17, 0.45), (17, 20, 0.75), (20, 23, 0.95)],
    "اماكن كرة قدم (رياضة)": [(8, 16, 0.2), (16, 18, 0.5), (18, 24, 0.95)],
    "حدائق": [(6, 9, 0.2), (9, 15, 0.35), (15, 17, 0.6), (17, 22, 0.9)],
    "مساجد و اماكن دينية": [(5, 11, 0.15), (11, 14, 0.7), (14, 18, 0.3), (18, 21, 0.55)],
    "مسابح": [(8, 11, 0.3), (11, 17, 0.9), (17, 21, 0.5)],
    "متاحف": [(8, 10, 0.25), (10, 13, 0.7), (13, 15, 0.5), (15, 18, 0.3)],
    "اسواق شعبية": [(8, 11, 0.3), (11, 15, 0.55), (15, 18, 0.65), (18, 23, 0.9)],
    "ملاهي": [(9, 14, 0.25), (14, 17, 0.55), (17, 23, 0.95)],
    "مزارع": [(8, 12, 0.35), (12, 18, 0.8), (18, 24, 0.6)],
    "اماكن أثرية": [(7, 9, 0.2), (9, 12, 0.7), (12, 15, 0.5), (15, 18, 0.55)],
    "شوارع ومناطق سياحية": [(8, 12, 0.25), (12, 17, 0.4), (17, 20, 0.7), (20, 24, 0.95)],
    "الأماكن المائية": [(8, 11, 0.3), (11, 17, 0.9), (17, 21, 0.5)],
}
_OUTDOOR = {"حدائق", "اماكن أثرية", "شوارع ومناطق سياحية", "مزارع", "ملاهي", "اماكن كرة قدم (رياضة)"}
_VISIT_MINUTES = {
    "كافيهات": 75, "مطاعم": 75, "مولات": 120, "اماكن كرة قدم (رياضة)": 90, "حدائق": 90,
    "مساجد و اماكن دينية": 30, "مسابح": 180, "متاحف": 90, "اسواق شعبية": 75, "ملاهي": 150,
    "مزارع": 240, "اماكن أثرية": 90, "شوارع ومناطق سياحية": 90, "الأماكن المائية": 180,
}
_DAY_FACTOR = {"friday": 1.3, "saturday": 1.2}
_EARLIEST, _LATEST, _STEP = 7 * 60, 24 * 60, 30
LEVELS = ((0.35, "quiet", "هادئ"), (0.65, "moderate", "متوسط"), (9.9, "busy", "مزدحم"))


def _level(value):
    for limit, en, ar in LEVELS:
        if value < limit:
            return en, ar


class VisitAdvisor:
    def __init__(self, places):
        self._places = {p.place_id: p for p in places}
        counts = sorted(math.log1p(p.rating_count or 0) for p in places)
        self._counts = counts

    def _popularity(self, place):
        v = math.log1p(place.rating_count or 0)
        below = sum(1 for c in self._counts if c < v)
        return below / max(1, len(self._counts) - 1)

    def crowd(self, place, weekday, minute, month):
        cat = primary_category(place)
        hour = (minute // 60) % 24
        base = 0.2
        for s, e, lvl in _PATTERNS.get(cat, []):
            if s <= hour < e:
                base = lvl
        factor = _DAY_FACTOR.get(weekday, 1.0)
        if weekday == "thursday" and hour >= 18:
            factor = 1.2
        if cat == "مساجد و اماكن دينية" and weekday == "friday" and 11 <= hour < 14:
            factor = 1.6
        value = base * factor * (0.75 + 0.5 * self._popularity(place))
        if cat in _OUTDOOR and month in (6, 7, 8, 9) and 12 <= hour < 16:
            value += 0.25
        return min(1.0, value)

    def advise(self, place_id, weekday=None, visit_minutes=None, month=None, top_k=3):
        place = self._places.get(place_id)
        if place is None:
            return None
        cat = primary_category(place)
        duration = int(visit_minutes or _VISIT_MINUTES.get(cat, 90))
        month = month or datetime.date.today().month
        days = [weekday] if weekday else list(WEEKDAYS)
        per_day, candidates = [], []
        for day in days:
            hours = place.hours.days.get(day)
            options = []
            for start in range(_EARLIEST, _LATEST - duration + 1, _STEP):
                status = check_visit(place.hours, day, start, start + duration)
                if status == "closed":
                    continue
                pts = range(start, start + duration, 15)
                value = sum(self.crowd(place, day, m, month) for m in pts) / len(pts)
                options.append((round(value, 3), start, status))
            options.sort(key=lambda o: (o[0], o[2] != "open", o[1]))
            info = {"weekday": day, "weekday_ar": WEEKDAY_AR[day],
                    "hours_status": hours.status if hours else "unknown",
                    "opening_hours": hours.raw if hours else None}
            if not options:
                info.update(open=False, best_windows=[])
            else:
                info.update(open=True, best_windows=[self._window(o, duration) for o in options[:top_k]],
                            busiest_window=self._window(max(options, key=lambda o: (o[0], -o[1])), duration))
                candidates.extend((o, day) for o in options[:1])
            per_day.append(info)
        best = None
        if candidates:
            (value, start, status), day = min(candidates, key=lambda c: (c[0][0], c[0][2] != "open", WEEKDAYS.index(c[1]), c[0][1]))
            best = {"weekday": day, "weekday_ar": WEEKDAY_AR[day], **self._window((value, start, status), duration)}
        return {
            "place_id": place.place_id,
            "name": place_label(place),
            "category": cat,
            "visit_minutes": duration,
            "month": month,
            "best": best,
            "days": per_day,
            "is_estimate": True,
            "method": "rule-based: opening hours + category activity pattern + weekend + popularity + summer heat",
            "note_ar": "مستوى الازدحام تقديري مبني على قواعد (ساعات الدوام، نمط التصنيف، عطلة نهاية الأسبوع، شهرة المكان)، وليس بيانات حيّة.",
        }

    @staticmethod
    def _window(option, duration):
        value, start, status = option
        en, ar = _level(value)
        return {"start": format_clock(start), "end": format_clock(start + duration), "expected_crowd": value,
                "crowd_level": en, "crowd_level_ar": ar, "hours_check": status}
