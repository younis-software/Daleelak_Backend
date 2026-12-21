import csv
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .errors import DatasetError
from .hours import WEEKDAY_TO_COLUMN, OpeningHours
from .models import (
    FEE_FREE, FEE_PAID, FEE_UNKNOWN, FEE_USUALLY_NONE, EntryFee, Place,
)
from .textutil import clean_text, normalize_digits, strip_diacritics

ENV_DATASET_PATH = "RECOMMENDATION_DATASET_PATH"

COL_ID = "Place ID"
COL_NAME_AR = "الاسم بالعربي"
COL_NAME_EN = "الاسم بالإنجليزي"
COL_CATEGORY = "التصنيف"
COL_LAT = "Latitude"
COL_LON = "Longitude"
COL_PRICE_LEVEL = "مستوى السعر"
COL_TAGS = "Tags"
COL_DESCRIPTION = "Description"
COL_RATING = "التقييم"
COL_REVIEWS = "عدد التقييمات"
COL_ADDRESS = "العنوان"
COL_MAPS = "رابط خرائط جوجل"
COL_PHONE = "رقم الهاتف"
COL_WEBSITE = "الموقع الإلكتروني"
COL_FEE = "رسوم الدخول (دينار)"
COL_SPEND = "الإنفاق التقديري"
COL_PRICE_NOTES = "ملاحظات السعر"

REQUIRED_COLUMNS = (COL_ID, COL_CATEGORY)

_FREE_VALUES = {"مجاني", "مجانا", "free"}
_USUALLY_NONE_VALUES = {"لا يوجد عادة", "لا يوجد عادةً", "لا يوجد"}
_AMOUNT = re.compile(r"^(\d+(?:\.\d+)?)(?:\s*(?:دينار|دنانير|د\.أ|jd|jod))?$", re.IGNORECASE)


@dataclass
class LoadReport:
    path: str
    total_rows: int = 0
    loaded: int = 0
    skipped: List[Dict[str, str]] = field(default_factory=list)
    duplicate_ids: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    missing_counts: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "total_rows": self.total_rows,
            "loaded": self.loaded,
            "skipped": list(self.skipped),
            "duplicate_ids": list(self.duplicate_ids),
            "warnings": list(self.warnings),
            "missing_counts": dict(self.missing_counts),
        }


def resolve_dataset_path(path: Optional[str] = None) -> Path:
    chosen = path or os.environ.get(ENV_DATASET_PATH)
    if not chosen:
        raise DatasetError(
            "No dataset path given. Pass dataset_path=... or set the "
            f"{ENV_DATASET_PATH} environment variable."
        )
    resolved = Path(chosen).expanduser()
    if not resolved.is_file():
        raise DatasetError(f"Dataset file not found: {resolved}")
    return resolved


def parse_entry_fee(raw) -> EntryFee:
    text = clean_text(raw)
    if text is None:
        return EntryFee(FEE_UNKNOWN, None, None)
    norm = strip_diacritics(normalize_digits(text)).strip().lower()
    if norm in {strip_diacritics(v) for v in _FREE_VALUES}:
        return EntryFee(FEE_FREE, 0.0, text)
    if norm in {strip_diacritics(v) for v in _USUALLY_NONE_VALUES}:
        return EntryFee(FEE_USUALLY_NONE, None, text)
    match = _AMOUNT.match(norm)
    if match:
        amount = float(match.group(1))
        if amount == 0:
            return EntryFee(FEE_FREE, 0.0, text)
        return EntryFee(FEE_PAID, amount, text)
    return EntryFee(FEE_UNKNOWN, None, text)


def _split_list(value: Optional[str]) -> Tuple[str, ...]:
    if not value:
        return ()
    parts = [p.strip() for p in re.split(r"[،,]", value)]
    seen, out = set(), []
    for part in parts:
        if part and part not in seen:
            seen.add(part)
            out.append(part)
    return tuple(out)


def _parse_float(value) -> Optional[float]:
    text = clean_text(value)
    if text is None:
        return None
    try:
        number = float(normalize_digits(text))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _parse_int(value) -> Optional[int]:
    number = _parse_float(value)
    if number is None or number < 0 or number != int(number):
        return None
    return int(number)


def _row_to_place(row: Dict[str, str], warnings: List[str]) -> Place:
    place_id = clean_text(row.get(COL_ID))
    lat, lon = _parse_float(row.get(COL_LAT)), _parse_float(row.get(COL_LON))
    if lat is not None and lon is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
        warnings.append(f"{place_id}: coordinates out of range, treated as missing")
        lat = lon = None
    elif (lat is None) != (lon is None):
        lat = lon = None

    rating = _parse_float(row.get(COL_RATING))
    if rating is not None and not (0 <= rating <= 5):
        warnings.append(f"{place_id}: rating {rating} outside 0-5, treated as missing")
        rating = None

    price_level = _parse_int(row.get(COL_PRICE_LEVEL))
    if price_level is not None and not (1 <= price_level <= 5):
        price_level = None

    spend = clean_text(row.get(COL_SPEND))
    hours = OpeningHours.from_cells(
        [clean_text(row.get(column)) if clean_text(row.get(column)) is not None else None
         for column in WEEKDAY_TO_COLUMN]
    )
    return Place(
        place_id=place_id,
        name_ar=clean_text(row.get(COL_NAME_AR)),
        name_en=clean_text(row.get(COL_NAME_EN)),
        categories=_split_list(clean_text(row.get(COL_CATEGORY))),
        tags=_split_list(clean_text(row.get(COL_TAGS))),
        latitude=lat,
        longitude=lon,
        price_level=price_level,
        description=clean_text(row.get(COL_DESCRIPTION)),
        rating=rating,
        review_count=_parse_int(row.get(COL_REVIEWS)),
        address=clean_text(row.get(COL_ADDRESS)),
        maps_url=clean_text(row.get(COL_MAPS)),
        phone=clean_text(row.get(COL_PHONE)),
        website=clean_text(row.get(COL_WEBSITE)),
        hours=hours,
        entry_fee=parse_entry_fee(row.get(COL_FEE)),
        estimated_spend=spend,
        price_notes=clean_text(row.get(COL_PRICE_NOTES)),
    )


def load_places(dataset_path: Optional[str] = None) -> Tuple[List[Place], LoadReport]:
    path = resolve_dataset_path(dataset_path)
    report = LoadReport(path=str(path))
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise DatasetError(f"Dataset is empty: {path}")
            reader.fieldnames = [(name or "").strip() for name in reader.fieldnames]
            missing = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
            if missing:
                raise DatasetError(f"Dataset is missing required columns: {missing}")
            rows = list(reader)
    except UnicodeDecodeError as exc:
        raise DatasetError(f"Dataset must be UTF-8 encoded: {exc}") from exc
    except OSError as exc:
        raise DatasetError(f"Could not read dataset: {exc}") from exc

    places: List[Place] = []
    seen = set()
    missing_counts: Dict[str, int] = {}
    report.total_rows = len(rows)
    for index, row in enumerate(rows, start=2):
        place_id = clean_text(row.get(COL_ID))
        if place_id is None:
            report.skipped.append({"line": str(index), "reason": "missing Place ID"})
            continue
        if clean_text(row.get(COL_NAME_AR)) is None and clean_text(row.get(COL_NAME_EN)) is None:
            report.skipped.append({"line": str(index), "reason": "missing both names"})
            continue
        if place_id in seen:
            report.duplicate_ids.append(place_id)
            report.skipped.append({"line": str(index), "reason": "duplicate Place ID"})
            continue
        seen.add(place_id)
        place = _row_to_place(row, report.warnings)
        places.append(place)
        for name, empty in (
            ("rating", place.rating is None),
            ("review_count", place.review_count is None),
            ("coordinates", not place.has_coordinates),
            ("categories", not place.categories),
            ("hours", not place.hours.any_known),
            ("entry_fee", place.entry_fee.status == FEE_UNKNOWN),
            ("price_level", place.price_level is None),
        ):
            if empty:
                missing_counts[name] = missing_counts.get(name, 0) + 1
    report.loaded = len(places)
    report.missing_counts = missing_counts
    if not places:
        raise DatasetError("Dataset contains no usable rows.")
    return places, report
