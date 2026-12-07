from dataclasses import dataclass
from typing import Optional, Tuple

from .hours import OpeningHours

FEE_FREE = "free"
FEE_USUALLY_NONE = "usually_none"
FEE_PAID = "paid"
FEE_UNKNOWN = "unknown"


@dataclass(frozen=True)
class EntryFee:
    status: str = FEE_UNKNOWN
    amount_jd: Optional[float] = None
    raw: Optional[str] = None


@dataclass(frozen=True)
class Place:
    place_id: str
    name_ar: Optional[str]
    name_en: Optional[str]
    categories: Tuple[str, ...]
    tags: Tuple[str, ...]
    latitude: Optional[float]
    longitude: Optional[float]
    price_level: Optional[int]
    description: Optional[str]
    rating: Optional[float]
    review_count: Optional[int]
    address: Optional[str]
    maps_url: Optional[str]
    phone: Optional[str]
    website: Optional[str]
    hours: OpeningHours
    entry_fee: EntryFee
    estimated_spend: Optional[str]
    price_notes: Optional[str]

    @property
    def has_coordinates(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    def display_name(self, language: str = "ar") -> str:
        first, second = (self.name_ar, self.name_en) if language == "ar" else (self.name_en, self.name_ar)
        return first or second or self.place_id
