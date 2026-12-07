from dataclasses import dataclass, field
from typing import Dict, Optional

from .errors import ConfigError

DEFAULT_COLUMNS = {
    "place_id": "Place ID",
    "name_ar": "الاسم بالعربي",
    "name_en": "الاسم بالإنجليزي",
    "category": "التصنيف",
    "latitude": "Latitude",
    "longitude": "Longitude",
    "price_level": "مستوى السعر",
    "tags": "Tags",
    "rating": "التقييم",
    "rating_count": "عدد التقييمات",
    "address": "العنوان",
    "maps_url": "رابط خرائط جوجل",
    "phone": "رقم الهاتف",
    "website": "الموقع الإلكتروني",
    "hours_sunday": "الأحد",
    "hours_monday": "الاثنين",
    "hours_tuesday": "الثلاثاء",
    "hours_wednesday": "الأربعاء",
    "hours_thursday": "الخميس",
    "hours_friday": "الجمعة",
    "hours_saturday": "السبت",
    "entry_fee": "رسوم الدخول (دينار)",
    "estimated_spend": "الإنفاق التقديري",
    "price_notes": "ملاحظات السعر",
}

REQUIRED_COLUMNS = ("place_id", "name_ar", "name_en", "category", "latitude", "longitude")


@dataclass
class PlannerConfig:
    csv_path: str
    road_cache_path: Optional[str] = None
    encoding: str = "utf-8-sig"
    column_overrides: Dict[str, str] = field(default_factory=dict)
    max_places_per_trip: int = 40
    long_leg_warning_km: float = 15.0
    exact_ordering_max_stops: int = 10

    def __post_init__(self):
        if not isinstance(self.csv_path, str) or not self.csv_path.strip():
            raise ConfigError("csv_path must be a non-empty string", {"field": "csv_path"})
        if self.road_cache_path is not None and not isinstance(self.road_cache_path, str):
            raise ConfigError("road_cache_path must be a string or None", {"field": "road_cache_path"})
        if not isinstance(self.column_overrides, dict):
            raise ConfigError("column_overrides must be an object", {"field": "column_overrides"})
        for key, header in self.column_overrides.items():
            if key not in DEFAULT_COLUMNS:
                raise ConfigError(
                    f"unknown column key '{key}' in column_overrides", {"allowed": sorted(DEFAULT_COLUMNS)}
                )
            if not isinstance(header, str) or not header.strip():
                raise ConfigError(f"header for '{key}' must be a non-empty string")
        if not (isinstance(self.max_places_per_trip, int) and 1 <= self.max_places_per_trip <= 200):
            raise ConfigError("max_places_per_trip must be an integer in 1..200")
        if not (isinstance(self.exact_ordering_max_stops, int) and 0 <= self.exact_ordering_max_stops <= 12):
            raise ConfigError("exact_ordering_max_stops must be an integer in 0..12")
        if not isinstance(self.long_leg_warning_km, (int, float)) or self.long_leg_warning_km <= 0:
            raise ConfigError("long_leg_warning_km must be a positive number")

    def columns(self):
        merged = dict(DEFAULT_COLUMNS)
        merged.update(self.column_overrides)
        return merged

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ConfigError("config must be an object")
        allowed = set(cls.__dataclass_fields__)
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise ConfigError(f"unknown config keys: {unknown}", {"allowed": sorted(allowed)})
        return cls(**data)

    def to_dict(self):
        return {
            "csv_path": self.csv_path,
            "road_cache_path": self.road_cache_path,
            "encoding": self.encoding,
            "column_overrides": dict(self.column_overrides),
            "max_places_per_trip": self.max_places_per_trip,
            "long_leg_warning_km": self.long_leg_warning_km,
            "exact_ordering_max_stops": self.exact_ordering_max_stops,
        }
