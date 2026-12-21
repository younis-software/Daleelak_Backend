import json
import unittest

from trip_planner.geo import coord_key, haversine_km, valid_coordinates
from trip_planner.resolver import ROAD_CACHED, STRAIGHT_LINE, DistanceResolver
from trip_planner.road_cache import RoadCache, make_key

from .helpers import TempDirCase, cache_key, file_fingerprint

A, B, C = (31.90, 35.90), (31.91, 35.90), (31.95, 35.95)


class Geo(unittest.TestCase):
    def test_haversine(self):
        self.assertAlmostEqual(haversine_km((0, 0), (1, 0)), 111.195, places=2)
        self.assertEqual(haversine_km(A, A), 0.0)
        self.assertAlmostEqual(haversine_km(A, C), haversine_km(C, A), places=9)

    def test_coord_key_matches_legacy_format(self):
        self.assertEqual(coord_key(31.954320, 35.9365), "31.95432,35.93650")
        self.assertEqual(make_key((31.95432, 35.9365), (31.95228, 35.93107)), "31.95432,35.93650>31.95228,35.93107")

    def test_valid_coordinates(self):
        self.assertTrue(valid_coordinates(31.9, 35.9))
        for bad in ((91, 0), (0, 181), (float("nan"), 0), (None, 1)):
            self.assertFalse(valid_coordinates(*bad))


class CacheReader(TempDirCase):
    def test_valid_entry_and_directionality(self):
        cache = RoadCache.from_mapping({cache_key(A, B): {"km": 1.5, "minutes": 3}})
        e = cache.get(A, B)
        self.assertEqual((e.km, e.minutes), (1.5, 3))
        self.assertIsNone(cache.get(B, A))
        self.assertIsNone(cache.get(A, C))

    def test_lookup_rounds_to_five_decimals(self):
        cache = RoadCache.from_mapping({cache_key(A, B): {"km": 1.5, "minutes": 3}})
        self.assertIsNotNone(cache.get((31.900001, 35.900002), (31.910004, 35.899996)))

    def test_invalid_entries_are_rejected_with_reasons(self):
        good = cache_key(A, B)
        data = {
            "garbage": {"km": 1, "minutes": 1},
            cache_key(A, C): {"km": -1, "minutes": 3},
            cache_key(B, A): {"km": "1.5", "minutes": 3},
            cache_key(B, C): {"km": True, "minutes": 3},
            cache_key(C, A): {"km": 0.2, "minutes": 3},
            cache_key(C, B): {"km": float("nan"), "minutes": 3},
            cache_key(A, (31.92, 35.9)): [1, 2],
            good: {"km": 1.5, "minutes": 3},
        }
        cache = RoadCache.from_mapping(data)
        self.assertEqual(len(cache), 1)
        reasons = {i["reason"] for i in cache.issues}
        self.assertEqual(reasons, {"bad_key_format", "negative_value", "bad_value_type", "shorter_than_straight_line"})
        self.assertEqual(cache.diagnostics()["invalid_entries"], 7)

    def test_small_rounding_slack_is_accepted(self):
        key = cache_key(A, (31.90001, 35.9))
        self.assertEqual(len(RoadCache.from_mapping({key: {"km": 0.0, "minutes": 0}})), 1)

    def test_missing_and_broken_files_degrade_gracefully(self):
        self.assertEqual(RoadCache.from_file(str(self.tmp / "nope.json")).load_error, "file_not_found")
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertEqual(RoadCache.from_file(str(bad)).load_error, "invalid_json")
        lst = self.tmp / "list.json"
        lst.write_text("[1,2]", encoding="utf-8")
        self.assertEqual(RoadCache.from_file(str(lst)).load_error, "not_a_json_object")

    def test_reading_never_modifies_or_creates_files(self):
        path = self.make_cache({cache_key(A, B): {"km": 1.5, "minutes": 3}})
        before = file_fingerprint(path)
        cache = RoadCache.from_file(path)
        cache.get(A, B)
        cache.diagnostics({coord_key(*A), coord_key(*B)}, 2)
        after = file_fingerprint(path)
        self.assertEqual(before, after)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["cache.json"])

    def test_diagnostics_match_against_dataset_coordinates(self):
        data = {cache_key(A, B): {"km": 1.5, "minutes": 3}, cache_key(A, C): {"km": 9.9, "minutes": 20}}
        cache = RoadCache.from_mapping(data, "c.json")
        diag = cache.diagnostics({coord_key(*A), coord_key(*B)}, 2)
        self.assertEqual(diag["entries_matching_dataset_places"], 1)
        self.assertEqual(diag["entries_not_matching_dataset_places"], 1)
        self.assertEqual(diag["possible_ordered_pairs"], 2)
        self.assertEqual(diag["unmatched_examples"], [cache_key(A, C)])

    def test_float_minutes_preserved_integers_normalised(self):
        cache = RoadCache.from_mapping({cache_key(A, B): {"km": 1.5, "minutes": 3.0}, cache_key(B, A): {"km": 1.5, "minutes": 3.5}})
        self.assertIsInstance(cache.get(A, B).minutes, int)
        self.assertEqual(cache.get(B, A).minutes, 3.5)

    def test_legacy_file_format_sample(self):
        sample = json.loads('{"31.95432,35.93650>31.95228,35.93107": {"km": 2.7, "minutes": 4}}')
        cache = RoadCache.from_mapping(sample)
        self.assertEqual(cache.get((31.95432, 35.93650), (31.95228, 35.93107)).km, 2.7)


class Resolver(unittest.TestCase):
    def test_labels_road_vs_straight_line(self):
        r = DistanceResolver(RoadCache.from_mapping({cache_key(A, B): {"km": 1.5, "minutes": 3}}))
        road = r.leg(A, B)
        self.assertEqual((road.distance_type, road.distance_km, road.duration_minutes, road.duration_source),
                         (ROAD_CACHED, 1.5, 3, "road_cached"))
        self.assertTrue(road.to_dict()["is_road_distance"])
        straight = r.leg(B, A)
        self.assertEqual(straight.distance_type, STRAIGHT_LINE)
        self.assertFalse(straight.is_road_distance)
        self.assertIsNone(straight.duration_minutes)
        self.assertEqual(straight.duration_source, "unknown")
        self.assertAlmostEqual(straight.distance_km, haversine_km(B, A))

    def test_without_cache_everything_is_straight_line(self):
        leg = DistanceResolver().leg(A, C)
        self.assertEqual(leg.distance_type, STRAIGHT_LINE)
        self.assertIsNone(leg.duration_minutes)


if __name__ == "__main__":
    unittest.main()
