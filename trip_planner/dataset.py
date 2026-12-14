import csv
import math
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .config import REQUIRED_COLUMNS, PlannerConfig
from .errors import DatasetError
from .geo import coord_key, valid_coordinates
from .hours import WEEKDAYS, PlaceHours, parse_place_hours
from .pricing import FeeInfo, SpendInfo, parse_entry_fee, parse_estimated_spend


@dataclass
class Place:
    place_id: str
    name_ar: Optional[str]
    name_en: Optional[str]
    categories: Tuple[str, ...]
    latitude: float
    longitude: float
    price_level: Optional[int]
    tags: Tuple[str, ...]
    rating: Optional[float]
    rating_count: Optional[int]
    address: Optional[str]
    maps_url: Optional[str]
    phone: Optional[str]
    website: Optional[str]
    hours: PlaceHours
    entry_fee: FeeInfo
    spend: SpendInfo
    price_notes: Optional[str]

    @property
    def coords(self):
        return (self.latitude, self.longitude)

    def display_name(self):
        return self.name_en or self.name_ar or self.place_id

    def unknown_fields(self) -> List[str]:
        out = []
        if not self.categories:
            out.append("category")
        if self.rating is None:
            out.append("rating")
        if self.price_level is None:
            out.append("price_level")
        if not self.tags:
            out.append("tags")
        for name in ("address", "maps_url", "phone", "website"):
            if getattr(self, name) is None:
                out.append(name)
        status = self.hours.overall_status()
        if status == "unknown":
            out.append("opening_hours")
        elif status == "partial":
            out.append("opening_hours_partial")
        if self.entry_fee.status == "unknown":
            out.append("entry_fee")
        if self.spend.status == "unknown":
            out.append("estimated_spend")
        return out


@dataclass
class DatasetReport:
    csv_file_name: str
    rows_read: int = 0
    rows_loaded: int = 0
    skipped_rows: List[dict] = field(default_factory=list)
    missing_optional_columns: List[str] = field(default_factory=list)
    field_parse_issues: Dict[str, int] = field(default_factory=dict)

    def to_dict(self, max_skipped=50):
        return {
            "csv_file_name": self.csv_file_name,
            "rows_read": self.rows_read,
            "rows_loaded": self.rows_loaded,
            "rows_skipped": len(self.skipped_rows),
            "skipped_rows": self.skipped_rows[:max_skipped],
            "missing_optional_columns": list(self.missing_optional_columns),
            "field_parse_issues": dict(self.field_parse_issues),
        }


class Dataset:
    def __init__(self, places: List[Place], report: DatasetReport):
        self._by_id: "OrderedDict[str, Place]" = OrderedDict((p.place_id, p) for p in places)
        self.report = report

    def get(self, place_id) -> Optional[Place]:
        return self._by_id.get(place_id)

    def __iter__(self):
        return iter(self._by_id.values())

    def __len__(self):
        return len(self._by_id)

    def coordinate_keys(self):
        return {coord_key(p.latitude, p.longitude) for p in self}


NO_RATING_MARKERS = ("لا يوجد تقييم", "no rating", "not rated")


def _is_no_rating(value: str) -> bool:
    v = value.strip().lower()
    return any(m in v for m in NO_RATING_MARKERS)


def _text(value) -> Optional[str]:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _split_list(value) -> Tuple[str, ...]:
    text = _text(value)
    if not text:
        return ()
    return tuple(part.strip() for part in re.split(r"[,،]", text) if part.strip())


def load_dataset(config: PlannerConfig) -> Dataset:
    path = config.csv_path
    columns = config.columns()
    report = DatasetReport(csv_file_name=path.replace("\\", "/").split("/")[-1])
    try:
        handle = open(path, "r", encoding=config.encoding, newline="")
    except FileNotFoundError:
        raise DatasetError(f"CSV file not found: {path}", {"reason": "csv_not_found"})
    except OSError as exc:
        raise DatasetError(f"CSV file could not be opened: {exc}", {"reason": "csv_unreadable"})
    with handle:
        try:
            reader = csv.DictReader(handle)
            headers = [h.strip().lstrip("\ufeff") for h in (reader.fieldnames or [])]
            if not headers:
                raise DatasetError("CSV file is empty or has no header row", {"reason": "csv_empty"})
            reader.fieldnames = headers
            missing_required = [columns[k] for k in REQUIRED_COLUMNS if columns[k] not in headers]
            if missing_required:
                raise DatasetError(
                    "CSV is missing required columns: " + ", ".join(missing_required),
                    {"reason": "missing_required_columns", "missing": missing_required, "available": headers},
                )
            report.missing_optional_columns = sorted(
                k for k in columns if k not in REQUIRED_COLUMNS and columns[k] not in headers
            )
            places = _read_rows(reader, columns, headers, report)
        except UnicodeDecodeError as exc:
            raise DatasetError(f"CSV could not be decoded as {config.encoding}: {exc}", {"reason": "csv_decode_error"})
        except csv.Error as exc:
            raise DatasetError(f"CSV is malformed: {exc}", {"reason": "csv_malformed"})
    report.rows_loaded = len(places)
    return Dataset(places, report)


def _read_rows(reader, columns, headers, report) -> List[Place]:
    def cell(row, key):
        header = columns[key]
        return row.get(header) if header in headers else None

    def bump(name):
        report.field_parse_issues[name] = report.field_parse_issues.get(name, 0) + 1

    places: List[Place] = []
    seen = set()
    for row in reader:
        report.rows_read += 1
        line = reader.line_num
        pid = _text(cell(row, "place_id"))

        def skip(reason):
            report.skipped_rows.append({"line": line, "place_id": pid, "reason": reason})

        if not pid:
            skip("missing_place_id")
            continue
        if pid in seen:
            skip("duplicate_place_id")
            continue
        name_ar, name_en = _text(cell(row, "name_ar")), _text(cell(row, "name_en"))
        if name_en:
            name_en = re.sub(r"\s*%+\s*$", "", name_en) or None
        if not name_ar and not name_en:
            skip("missing_name")
            continue
        try:
            lat, lon = float(cell(row, "latitude")), float(cell(row, "longitude"))
        except (TypeError, ValueError):
            skip("invalid_coordinates")
            continue
        if not valid_coordinates(lat, lon):
            skip("coordinates_out_of_range")
            continue

        price_level = None
        raw_pl = _text(cell(row, "price_level"))
        if raw_pl is not None:
            try:
                price_level = int(float(raw_pl))
                if price_level < 1:
                    raise ValueError
            except ValueError:
                price_level = None
                bump("price_level")
        rating = None
        raw_r = _text(cell(row, "rating"))
        if raw_r is not None and _is_no_rating(raw_r):
            raw_r = None
        if raw_r is not None:
            try:
                rating = float(raw_r)
                if not (math.isfinite(rating) and 0 <= rating <= 5):
                    raise ValueError
            except ValueError:
                rating = None
                bump("rating")
        rating_count = None
        raw_rc = _text(cell(row, "rating_count"))
        if rating is None and raw_rc is not None and raw_rc.strip() in ("0", "0.0"):
            raw_rc = None
        if raw_rc is not None:
            try:
                rating_count = int(float(raw_rc))
                if rating_count < 0:
                    raise ValueError
            except ValueError:
                rating_count = None
                bump("rating_count")

        hours = parse_place_hours({d: cell(row, f"hours_{d}") for d in WEEKDAYS})
        for d, dh in hours.days.items():
            if dh.status == "unparsed":
                bump("opening_hours_unparsed")
        fee = parse_entry_fee(cell(row, "entry_fee"))
        spend = parse_estimated_spend(cell(row, "estimated_spend"))
        if fee.status == "unparsed":
            bump("entry_fee_unparsed")
        if spend.status == "unparsed":
            bump("estimated_spend_unparsed")

        seen.add(pid)
        places.append(
            Place(
                place_id=pid,
                name_ar=name_ar,
                name_en=name_en,
                categories=_split_list(cell(row, "category")),
                latitude=lat,
                longitude=lon,
                price_level=price_level,
                tags=_split_list(cell(row, "tags")),
                rating=rating,
                rating_count=rating_count,
                address=_text(cell(row, "address")),
                maps_url=_text(cell(row, "maps_url")),
                phone=_text(cell(row, "phone")),
                website=_text(cell(row, "website")),
                hours=hours,
                entry_fee=fee,
                spend=spend,
                price_notes=_text(cell(row, "price_notes")),
            )
        )
    return places
