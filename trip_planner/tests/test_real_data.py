import os
import unittest

from trip_planner import PlannerConfig, TripPlanner

from .helpers import codes, file_fingerprint

CSV = os.environ.get("TRIP_PLANNER_CSV")
CACHE = os.environ.get("TRIP_PLANNER_ROAD_CACHE")


@unittest.skipUnless(CSV and os.path.exists(CSV), "TRIP_PLANNER_CSV not set")
class RealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fingerprints = {p: file_fingerprint(p) for p in (CSV, CACHE) if p and os.path.exists(p)}
        cls.planner = TripPlanner(PlannerConfig(csv_path=CSV, road_cache_path=CACHE if CACHE and os.path.exists(CACHE) else None))
        cls.ds = cls.planner.dataset

    @classmethod
    def tearDownClass(cls):
        for path, fp in cls.fingerprints.items():
            assert fp == file_fingerprint(path), f"{path} was modified"

    def by_en(self, name):
        return next(p for p in self.ds if p.name_en == name)

    def test_dataset_loads_cleanly(self):
        r = self.ds.report
        self.assertEqual((r.rows_loaded, len(r.skipped_rows), r.missing_optional_columns), (len(self.ds), 0, []))
        self.assertEqual(r.field_parse_issues, {})

    def test_unknown_hours_places_are_flagged(self):
        unknown = [p for p in self.ds if p.hours.overall_status() == "unknown"]
        self.assertTrue(all("opening_hours" in p.unknown_fields() for p in unknown))

    def test_filters_plan_over_real_data(self):
        r = self.planner.plan({"filters": {"categories": ["كافيهات"]}, "limit": 6, "days": 2,
                               "schedule": {"start_weekday": "sunday"}})
        self.assertEqual((r["status"], r["summary"]["num_places"], r["summary"]["num_days"]), ("ok", 6, 2))
        self.assertIn("no_travel_time_estimates", codes(r["assumptions"]))

    @unittest.skipUnless(CACHE and os.path.exists(CACHE), "TRIP_PLANNER_ROAD_CACHE not set")
    def test_cache_coverage_and_directionality(self):
        diag = self.planner.cache_diagnostics
        self.assertEqual(diag["invalid_entries"], 0)
        self.assertGreaterEqual(diag["entries_matching_dataset_places"], 10)
        citadel = self.by_en("Amman Citadel")
        cached_dests = [p for p in self.ds if self.planner.road_cache.get(citadel.coords, p.coords)]
        self.assertGreaterEqual(len(cached_dests), 10)
        target = cached_dests[0]
        fwd = self.planner.plan({"place_ids": [target.place_id], "start": {"place_id": citadel.place_id}})
        leg = fwd["days"][0]["stops"][0]["leg_from_previous"]
        self.assertEqual((leg["distance_type"], leg["is_road_distance"]), ("road_cached", True))
        self.assertIsNotNone(leg["duration_minutes"])
        rev = self.planner.plan({"place_ids": [citadel.place_id], "start": {"place_id": target.place_id}})
        leg = rev["days"][0]["stops"][0]["leg_from_previous"]
        reverse_cached = self.planner.road_cache.get(target.coords, citadel.coords) is not None
        self.assertEqual(leg["is_road_distance"], reverse_cached)
        self.assertEqual(leg["distance_type"], "road_cached" if reverse_cached else "straight_line_fallback")

    @unittest.skipUnless(CACHE and os.path.exists(CACHE), "TRIP_PLANNER_ROAD_CACHE not set")
    def test_full_cache_orders_by_road_and_gives_times(self):
        ids = [p.place_id for p in list(self.ds)[:5]]
        coords = [self.ds.get(i).coords for i in ids]
        if any(self.planner.road_cache.get(a, b) is None for a in coords for b in coords if a != b):
            self.skipTest("road cache does not cover these places yet (run build_road_cache.py)")
        r = self.planner.plan({"place_ids": ids[1:], "start": {"place_id": ids[0]},
                               "schedule": {"start_weekday": "sunday", "start_time": "10:00", "visit_minutes": 60}})
        self.assertEqual(r["summary"]["ordering_metric"], "road_km")
        stops = r["days"][0]["stops"]
        self.assertTrue(all(s["leg_from_previous"]["is_road_distance"] for s in stops))
        self.assertTrue(all(s["schedule"].get("arrival") for s in stops), [s["schedule"] for s in stops])

    @unittest.skipUnless(CACHE and os.path.exists(CACHE), "TRIP_PLANNER_ROAD_CACHE not set")
    def test_all_pairs_without_cache_are_labelled_straight_line(self):
        ids = [p.place_id for p in list(self.ds)[:12]]
        r = self.planner.plan({"place_ids": ids})
        for s in r["days"][0]["stops"][1:]:
            leg = s["leg_from_previous"]
            self.assertEqual(leg["is_road_distance"], leg["distance_type"] == "road_cached")


if __name__ == "__main__":
    unittest.main()
