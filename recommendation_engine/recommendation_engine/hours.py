import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple

from .textutil import collapse_spaces, normalize_digits

WEEKDAY_TO_COLUMN = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")

_RANGE = re.compile(
    r"^(\d{1,2}):(\d{2})\s*([صم])?\s*-\s*(\d{1,2}):(\d{2})\s*([صم])?$"
)
_DAY = 1440


@dataclass(frozen=True)
class DayHours:

    kind: str
    ranges: Tuple[Tuple[int, int], ...] = ()


UNKNOWN_DAY = DayHours("unknown")


def _to_minutes(hour: int, minute: int, period: str) -> int:
    base = (hour % 12) * 60 + minute
    return base + 720 if period == "م" else base


def parse_day_cell(raw: Optional[str]) -> DayHours:
    if raw is None:
        return UNKNOWN_DAY
    text = collapse_spaces(normalize_digits(str(raw)))
    if not text:
        return UNKNOWN_DAY
    if "24 ساعة" in text or "24 ساعه" in text:
        return DayHours("open_24h", ((0, _DAY),))
    if text.startswith("مغلق"):
        return DayHours("closed")

    text = text.replace("–", "-").replace("—", "-")
    ranges = []
    for part in re.split(r"[,،]", text):
        match = _RANGE.match(part.strip())
        if not match:
            return UNKNOWN_DAY
        sh, sm, sp, eh, em, ep = match.groups()
        sh, sm, eh, em = int(sh), int(sm), int(eh), int(em)
        if sm > 59 or em > 59:
            return UNKNOWN_DAY

        if sp is None and ep is None:
            if max(sh, eh) <= 12 or sh > 23 or eh > 23:
                return UNKNOWN_DAY
            start, end = sh * 60 + sm, eh * 60 + em
        else:
            if not (1 <= eh <= 12) or not (1 <= sh <= 12 or (sh == 0 and sp)):
                return UNKNOWN_DAY
            if ep is None:
                return UNKNOWN_DAY
            end = _to_minutes(eh, em, ep)
            if sp is not None:
                start = _to_minutes(sh, sm, sp)
            else:
                start = _to_minutes(sh, sm, ep)
                end_eff = end if end > 0 else _DAY
                if start >= end_eff:
                    start = _to_minutes(sh, sm, "ص" if ep == "م" else "م")
        if end <= start:
            end += _DAY
        ranges.append((start, end))
    return DayHours("ranges", tuple(ranges))


@dataclass(frozen=True)
class OpeningHours:

    raw: Tuple[Optional[str], ...]
    days: Tuple[DayHours, ...]

    @classmethod
    def from_cells(cls, cells_by_weekday) -> "OpeningHours":
        raw = tuple(cells_by_weekday)
        return cls(raw=raw, days=tuple(parse_day_cell(c) for c in raw))

    @classmethod
    def unknown(cls) -> "OpeningHours":
        return cls(raw=(None,) * 7, days=(UNKNOWN_DAY,) * 7)

    @property
    def any_known(self) -> bool:
        return any(d.kind != "unknown" for d in self.days)

    def raw_for(self, when: datetime) -> Optional[str]:
        return self.raw[when.weekday()]

    def is_open_at(self, when: datetime) -> Optional[bool]:
        weekday = when.weekday()
        minute = when.hour * 60 + when.minute
        today = self.days[weekday]
        yesterday = self.days[(weekday - 1) % 7]

        if yesterday.kind == "ranges":
            for _start, end in yesterday.ranges:
                if end > _DAY and minute < end - _DAY:
                    return True

        if today.kind == "open_24h":
            return True
        if today.kind == "ranges":
            if any(start <= minute < end for start, end in today.ranges):
                return True
        elif today.kind == "unknown":
            return None

        if yesterday.kind == "unknown" and minute < 360:
            return None
        return False
