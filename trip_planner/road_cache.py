import json
import math
import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from .geo import coord_key, haversine_km, valid_coordinates

_NUM = r"-?\d{1,3}\.\d{5}"
KEY_RE = re.compile(rf"^({_NUM}),({_NUM})>({_NUM}),({_NUM})$")
SANITY_RATIO = 0.9
SANITY_SLACK_KM = 0.1


@dataclass(frozen=True)
class RoadEntry:
    km: float
    minutes: float


def make_key(origin, dest) -> str:
    return f"{coord_key(*origin)}>{coord_key(*dest)}"


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


class RoadCache:
    def __init__(self, entries: Dict[str, RoadEntry], issues: List[dict], total: int, source_name=None, load_error=None):
        self._entries = entries
        self.issues = issues
        self.total_entries = total
        self.source_name = source_name
        self.load_error = load_error

    @classmethod
    def empty(cls):
        return cls({}, [], 0)

    @classmethod
    def from_file(cls, path: str) -> "RoadCache":
        name = path.replace("\\", "/").split("/")[-1]
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return cls({}, [], 0, name, "file_not_found")
        except (OSError, UnicodeDecodeError):
            return cls({}, [], 0, name, "file_unreadable")
        except ValueError:
            return cls({}, [], 0, name, "invalid_json")
        if not isinstance(data, dict):
            return cls({}, [], 0, name, "not_a_json_object")
        return cls.from_mapping(data, name)

    @classmethod
    def from_mapping(cls, data: dict, source_name=None) -> "RoadCache":
        entries: Dict[str, RoadEntry] = {}
        issues: List[dict] = []
        for key, value in data.items():
            reason = None
            m = KEY_RE.match(key) if isinstance(key, str) else None
            if not m:
                reason = "bad_key_format"
            elif not isinstance(value, dict) or not _is_number(value.get("km")) or not _is_number(value.get("minutes")):
                reason = "bad_value_type"
            elif value["km"] < 0 or value["minutes"] < 0:
                reason = "negative_value"
            else:
                lat1, lon1, lat2, lon2 = (float(g) for g in m.groups())
                if not (valid_coordinates(lat1, lon1) and valid_coordinates(lat2, lon2)):
                    reason = "coordinates_out_of_range"
                elif value["km"] + SANITY_SLACK_KM < SANITY_RATIO * haversine_km((lat1, lon1), (lat2, lon2)):
                    reason = "shorter_than_straight_line"
            if reason:
                issues.append({"key": key if isinstance(key, str) else repr(key), "reason": reason})
                continue
            minutes = value["minutes"]
            entries[key] = RoadEntry(float(value["km"]), int(minutes) if float(minutes).is_integer() else float(minutes))
        return cls(entries, issues, len(data), source_name)

    def add_mapping(self, data: dict) -> int:
        extra = RoadCache.from_mapping(data)
        added = sum(1 for k in extra._entries if k not in self._entries)
        self._entries.update(extra._entries)
        return added

    def get(self, origin, dest) -> Optional[RoadEntry]:
        return self._entries.get(make_key(origin, dest))

    def __len__(self):
        return len(self._entries)

    def diagnostics(self, dataset_coordinate_keys=None, dataset_size=None) -> dict:
        reasons: Dict[str, int] = {}
        for issue in self.issues:
            reasons[issue["reason"]] = reasons.get(issue["reason"], 0) + 1
        diag = {
            "source_file_name": self.source_name,
            "loaded": self.source_name is not None and self.load_error is None,
            "load_error": self.load_error,
            "total_entries": self.total_entries,
            "valid_entries": len(self._entries),
            "invalid_entries": len(self.issues),
            "invalid_reasons": reasons,
        }
        if dataset_coordinate_keys is not None:
            matched, unmatched = 0, []
            for key in self._entries:
                o, d = key.split(">")
                if o in dataset_coordinate_keys and d in dataset_coordinate_keys:
                    matched += 1
                else:
                    unmatched.append(key)
            diag["entries_matching_dataset_places"] = matched
            diag["entries_not_matching_dataset_places"] = len(unmatched)
            diag["unmatched_examples"] = unmatched[:5]
            if dataset_size and dataset_size > 1:
                possible = dataset_size * (dataset_size - 1)
                diag["possible_ordered_pairs"] = possible
                diag["coverage_fraction"] = round(matched / possible, 6)
        return diag
