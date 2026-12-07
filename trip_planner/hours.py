import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

WEEKDAYS = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
WEEKDAY_AR = {
    "sunday": "الأحد",
    "monday": "الاثنين",
    "tuesday": "الثلاثاء",
    "wednesday": "الأربعاء",
    "thursday": "الخميس",
    "friday": "الجمعة",
    "saturday": "السبت",
}

_DIACRITICS = re.compile("[\u064b-\u065f\u0670]")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_SPACES = "\u2009\u202f\u00a0\u2007\u2002\u2003\u200a\u2008\u2006\u2005\u2004"
_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_INVISIBLE = "\u200e\u200f\u061c\u200b\u200c\u200d\ufeff"


def _norm_ar(text):
    text = _DIACRITICS.sub("", text)
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي")):
        text = text.replace(a, b)
    return text.strip()


_AR_LOOKUP = {_norm_ar(v): k for k, v in WEEKDAY_AR.items()}


def normalize_weekday(value) -> Optional[str]:
    if not isinstance(value, str):
        return None
    v = value.strip().lower()
    if v in WEEKDAYS:
        return v
    return _AR_LOOKUP.get(_norm_ar(value))


def _clean(text: str) -> str:
    text = text.translate(_ARABIC_DIGITS)
    for ch in _INVISIBLE:
        text = text.replace(ch, "")
    for ch in _SPACES:
        text = text.replace(ch, " ")
    for ch in _DASHES:
        text = text.replace(ch, "-")
    text = re.sub(r"(?i)(?<![a-z])a\.?m\.?(?![a-z])", "ص", text)
    text = re.sub(r"(?i)(?<![a-z])p\.?m\.?(?![a-z])", "م", text)
    text = _DIACRITICS.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def format_minutes(m: int) -> str:
    m = int(m) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def format_clock(m: int) -> str:
    days = int(m) // 1440
    s = format_minutes(m)
    return f"{s} (+{days}d)" if days else s


@dataclass(frozen=True)
class DayHours:
    status: str
    intervals: Tuple[Tuple[int, int], ...] = ()
    raw: Optional[str] = None
    assumed_shared_meridiem: bool = False

    def to_dict(self):
        return {
            "status": self.status,
            "raw": self.raw,
            "intervals": [
                {"open": format_minutes(s), "close": format_minutes(e), "closes_next_day": e >= 1440}
                for s, e in self.intervals
            ],
            "assumed_shared_meridiem": self.assumed_shared_meridiem,
        }


_RANGE = re.compile(r"^(\d{1,2}):(\d{2}) ?([صم])? ?- ?(\d{1,2}):(\d{2}) ?([صم])$")


def _to_minutes(hour, minute, meridiem):
    if not (1 <= hour <= 12 and 0 <= minute <= 59):
        return None
    return (hour % 12 + (12 if meridiem == "م" else 0)) * 60 + minute


def parse_day_hours(raw) -> DayHours:
    if raw is None:
        return DayHours("unknown")
    original = str(raw)
    text = _clean(original)
    if text == "" or text.lower() == "unknown" or text == "غير معروف":
        return DayHours("unknown", raw=original.strip() or None)
    if text == "مغلق" or text.lower() == "closed":
        return DayHours("closed", raw=original.strip())
    if ("مدار" in text and re.search(r"24 ?ساعة", text)) or text.lower() in ("24 hours", "open 24 hours"):
        return DayHours("open_24h", raw=original.strip())

    intervals: List[Tuple[int, int]] = []
    shared = False
    for part in re.split(r"[,،;؛]", text):
        m = _RANGE.match(part.strip())
        if not m:
            return DayHours("unparsed", raw=original.strip())
        h1, m1, mer1, h2, m2, mer2 = int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4)), int(m.group(5)), m.group(6)
        part_shared = mer1 is None
        s = _to_minutes(h1, m1, mer1 or mer2)
        e = _to_minutes(h2, m2, mer2)
        if s is None or e is None or s == e:
            return DayHours("unparsed", raw=original.strip())
        if e < s:
            if part_shared:
                return DayHours("unparsed", raw=original.strip())
            e += 1440
        shared = shared or part_shared
        intervals.append((s, e))
    intervals.sort()
    return DayHours("open", tuple(intervals), raw=original.strip(), assumed_shared_meridiem=shared)


@dataclass
class PlaceHours:
    days: Dict[str, DayHours]

    def overall_status(self) -> str:
        statuses = {d.status for d in self.days.values()}
        if statuses <= {"unknown"}:
            return "unknown"
        if statuses & {"unknown", "unparsed"}:
            return "partial"
        return "complete"

    def to_dict(self):
        return {"overall_status": self.overall_status(), "days": {k: v.to_dict() for k, v in self.days.items()}}


def parse_place_hours(raw_by_day: Dict[str, Optional[str]]) -> PlaceHours:
    return PlaceHours({d: parse_day_hours(raw_by_day.get(d)) for d in WEEKDAYS})


def check_visit(hours: PlaceHours, weekday: str, start_min: int, end_min: int) -> str:
    idx = WEEKDAYS.index(weekday)
    segments: List[Tuple[int, int]] = []
    unsure = False
    for off in (-1, 0, 1):
        day = hours.days.get(WEEKDAYS[(idx + off) % 7])
        status = day.status if day else "unknown"
        base = off * 1440
        relevant = off in (-1, 0) or end_min > 1440
        if status == "open_24h":
            segments.append((base, base + 1440))
        elif status == "open":
            segments.extend((base + s, base + e) for s, e in day.intervals)
        elif status in ("unknown", "unparsed") and relevant:
            unsure = True
    segments.sort()
    merged: List[List[int]] = []
    for a, b in segments:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if any(a <= start_min and b >= end_min for a, b in merged):
        return "open"
    return "unknown" if unsure else "closed"
