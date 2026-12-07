from dataclasses import dataclass
from typing import Optional

from .geo import haversine_km
from .road_cache import RoadCache

ROAD_CACHED = "road_cached"
STRAIGHT_LINE = "straight_line_fallback"


@dataclass(frozen=True)
class Leg:
    distance_km: float
    distance_type: str
    duration_minutes: Optional[float] = None
    duration_source: str = "unknown"

    @property
    def is_road_distance(self):
        return self.distance_type == ROAD_CACHED

    def to_dict(self):
        return {
            "distance_km": round(self.distance_km, 2) if self.distance_type == STRAIGHT_LINE else self.distance_km,
            "distance_type": self.distance_type,
            "is_road_distance": self.is_road_distance,
            "duration_minutes": self.duration_minutes,
            "duration_source": self.duration_source,
        }


class DistanceResolver:
    def __init__(self, road_cache: Optional[RoadCache] = None):
        self.road_cache = road_cache or RoadCache.empty()

    def leg(self, origin, dest) -> Leg:
        entry = self.road_cache.get(origin, dest)
        if entry is not None:
            return Leg(entry.km, ROAD_CACHED, entry.minutes, "road_cached")
        return Leg(haversine_km(origin, dest), STRAIGHT_LINE, None, "unknown")
