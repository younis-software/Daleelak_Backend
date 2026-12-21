import copy
import json
import unittest

from trip_planner import PlannerConfig, plan_trip
from trip_planner.geo import haversine_km

from .helpers import TempDirCase, cache_key, codes, default_row, file_fingerprint, line_rows

P = lambda i: (31.90 + 0.01 * i, 35.90)


def stop_ids(result, day=0):
    return [s["place"]["place_id"] for s in result["days"][day]["stops"]]


class Selection(TempDirCase):
    def test_explicit_ids_are_ordered_along_the_line(self):
        planner = self.make_planner(line_rows(6))
        r = planner.plan({"place_ids": ["P3", "P0", "P2", "P1"]})
        self.assertEqual(r["status"], "ok")
        ids = stop_ids(r)
        self.assertIn(ids, (["P0", "P1", "P2", "P3"], ["P3", "P2", "P1", "P0"]))
        self.assertAlmostEqual(r["summary"]["distance"]["straight_line_fallback_km"], 3 * haversine_km(P(0), P(1)), delta=0.02)

    def test_start_coordinates_fix_direction_and_first_leg(self):
        planner = self.make_planner(line_rows(5))
        r = planner.plan({"place_ids": ["P4", "P2", "P3"], "start": {"latitude": 31.85, "longitude": 35.9, "name": "Hotel"}})
        self.assertEqual(stop_ids(r), ["P2", "P3", "P4"])
        first = r["days"][0]["stops"][0]["leg_from_previous"]
        self.assertEqual(first["from"], "start")
        self.assertEqual(first["distance_type"], "straight_line_fallback")
        self.assertEqual(r["days"][0]["start_point"]["name"], "Hotel")

    def test_start_from_dataset_place(self):
        planner = self.make_planner(line_rows(4))
        r = planner.plan({"place_ids": ["P2", "P3"], "start": {"place_id": "P0"}})
        self.assertEqual(stop_ids(r), ["P2", "P3"])
        self.assertEqual(r["days"][0]["start_point"]["type"], "place")

    def test_filters_rank_by_rating_with_unknown_last(self):
        rows = line_rows(5)
        for r, rating in zip(rows, ("4.5", "", "4.9", "4.1", "4.9")):
            r["rating"], r["rating_count"] = rating, "10"
        rows[4]["rating_count"] = "50"
        r = self.make_planner(rows).plan({"filters": {}, "limit": 4})
        self.assertEqual(r["selection"]["matched_count"], 5)
        self.assertEqual(sorted(stop_ids(r)), ["P0", "P2", "P3", "P4"])
        self.assertNotIn("P1", stop_ids(r))

    def test_filter_by_category_tag_price_rating_with_exclusion_counts(self):
        rows = line_rows(6)
        rows[0].update(category="مطاعم", price_level="1", rating="4.5", tags="هادئ")
        rows[1].update(category="مطاعم", price_level="3", rating="4.5", tags="هادئ")
        rows[2].update(category="مطاعم", price_level="", rating="4.5", tags="هادئ")
        rows[3].update(category="مطاعم", price_level="1", rating="3.0", tags="هادئ")
        rows[4].update(category="مطاعم", price_level="1", rating="4.5", tags="صاخب")
        rows[5].update(category="كافيهات", price_level="1", rating="4.5", tags="هادئ")
        req = {"filters": {"categories": ["مطاعم"], "tags": ["هادئ"], "max_price_level": 2, "min_rating": 4.0}, "limit": 10}
        r = self.make_planner(rows).plan(req)
        self.assertEqual(stop_ids(r), ["P0"])
        self.assertEqual(r["selection"]["excluded_counts"], {
            "category_mismatch": 1, "price_level_above_max": 1, "rating_below_min": 1,
            "tag_mismatch": 1, "unknown_price_level": 1})
        self.assertIn("fewer_places_than_limit", codes(r["warnings"]))
        req["filters"]["include_unknown_values"] = True
        r2 = self.make_planner(rows).plan(req)
        self.assertEqual(sorted(stop_ids(r2)), ["P0", "P2"])

    def test_no_match_is_an_error(self):
        r = self.make_planner(line_rows(2)).plan({"filters": {"categories": ["غير موجود"]}, "limit": 3})
        self.assertEqual((r["status"], codes(r["errors"])), ("error", ["no_places_matched"]))

    def test_duplicate_ids_removed_with_warning(self):
        r = self.make_planner(line_rows(3)).plan({"place_ids": ["P0", "P1", "P0"]})
        self.assertEqual(r["summary"]["num_places"], 2)
        self.assertIn("duplicate_place_ids_removed", codes(r["warnings"]))


class Validation(TempDirCase):
    def setUp(self):
        super().setUp()
        self.planner = self.make_planner(line_rows(4), max_places_per_trip=3)

    def errors(self, request):
        r = self.planner.plan(request)
        self.assertEqual(r["status"], "error", request)
        return codes(r["errors"])

    def test_bad_shapes(self):
        self.assertEqual(self.errors([]), ["invalid_request_type"])
        self.assertEqual(self.errors({}), ["selection_missing"])
        self.assertIn("unknown_request_key", self.errors({"place_ids": ["P0"], "colour": 1}))
        self.assertEqual(self.errors({"place_ids": ["P0"], "filters": {}}), ["selection_conflict"])
        self.assertEqual(self.errors({"place_ids": ["P0"], "limit": 2}), ["selection_conflict"])
        self.assertEqual(self.errors({"filters": {}}), ["limit_required"])

    def test_bad_values_are_all_reported_together(self):
        errs = self.errors({"place_ids": [], "days": 0, "max_stops_per_day": "2", "start": {"latitude": 1}})
        self.assertEqual(errs.count("invalid_value"), 4)

    def test_filter_value_validation(self):
        for f in ({"min_rating": 6}, {"max_price_level": 0}, {"categories": "x"}, {"bogus": 1}, {"include_unknown_values": "yes"}):
            self.assertEqual(self.errors({"filters": f, "limit": 1}), ["invalid_value"], f)
        for lim in (0, 4, True, "2"):
            self.assertEqual(self.errors({"filters": {}, "limit": lim}), ["invalid_value"], lim)

    def test_unknown_place_ids_listed(self):
        r = self.planner.plan({"place_ids": ["P0", "X1", "X2"]})
        self.assertEqual([e["params"]["place_id"] for e in r["errors"]], ["X1", "X2"])

    def test_too_many_places(self):
        self.assertEqual(self.errors({"place_ids": ["P0", "P1", "P2", "P3"]}), ["too_many_places"])

    def test_capacity_exceeded(self):
        self.assertEqual(self.errors({"place_ids": ["P0", "P1", "P2"], "days": 1, "max_stops_per_day": 2}), ["capacity_exceeded"])

    def test_start_validation(self):
        self.assertEqual(self.errors({"place_ids": ["P0"], "start": {"place_id": "nope"}}), ["start_place_unknown"])
        self.assertEqual(self.errors({"place_ids": ["P0"], "start": {"place_id": "P0"}}), ["start_place_also_stop"])
        self.assertEqual(self.errors({"place_ids": ["P0"], "start": {"place_id": "P1", "latitude": 1, "longitude": 1}}), ["invalid_value"])
        self.assertEqual(self.errors({"place_ids": ["P0"], "start": {"latitude": 95, "longitude": 1}}), ["invalid_value"])

    def test_error_messages_are_bilingual(self):
        r = self.planner.plan({})
        self.assertTrue(r["errors"][0]["message"] and r["errors"][0]["message_ar"])

    def test_request_is_not_mutated(self):
        req = {"place_ids": ["P2", "P0"], "start": {"latitude": 31.8, "longitude": 35.9}, "schedule": {"start_weekday": "sunday"}}
        snapshot = copy.deepcopy(req)
        self.planner.plan(req)
        self.assertEqual(req, snapshot)


class Days(TempDirCase):
    def test_balanced_split_and_per_day_totals(self):
        r = self.make_planner(line_rows(6)).plan({"place_ids": [f"P{i}" for i in range(6)], "days": 2})
        self.assertEqual([len(d["stops"]) for d in r["days"]], [3, 3])
        self.assertEqual(sorted(stop_ids(r, 0) + stop_ids(r, 1)), [f"P{i}" for i in range(6)])
        self.assertEqual([d["totals"]["legs"] for d in r["days"]], [2, 2])
        self.assertIsNone(r["days"][0]["stops"][0]["leg_from_previous"])

    def test_uneven_split_puts_extra_on_earlier_days(self):
        r = self.make_planner(line_rows(5)).plan({"place_ids": [f"P{i}" for i in range(5)], "days": 2})
        self.assertEqual([len(d["stops"]) for d in r["days"]], [3, 2])

    def test_max_stops_per_day_derives_days(self):
        r = self.make_planner(line_rows(5)).plan({"place_ids": [f"P{i}" for i in range(5)], "max_stops_per_day": 2})
        self.assertEqual(r["summary"]["num_days"], 3)
        self.assertTrue(all(len(d["stops"]) <= 2 for d in r["days"]))

    def test_days_reduced_when_more_days_than_places(self):
        r = self.make_planner(line_rows(2)).plan({"place_ids": ["P0", "P1"], "days": 5})
        self.assertEqual(r["summary"]["num_days"], 2)
        self.assertIn("days_reduced", codes(r["warnings"]))

    def test_start_point_decides_which_places_fall_on_day_one(self):
        ids = ["P0", "P1", "P2", "P3"]
        north = self.make_planner(line_rows(4)).plan({"place_ids": ids, "days": 2, "start": {"latitude": 32.10, "longitude": 35.9}})
        self.assertEqual(sorted(stop_ids(north, 0)), ["P2", "P3"])
        self.assertEqual(stop_ids(north, 0), ["P3", "P2"])
        south = self.make_planner(line_rows(4)).plan({"place_ids": ids, "days": 2, "start": {"latitude": 31.80, "longitude": 35.9}})
        self.assertEqual(sorted(stop_ids(south, 0)), ["P0", "P1"])

    def test_each_day_starts_from_the_start_point(self):
        r = self.make_planner(line_rows(4)).plan(
            {"place_ids": ["P0", "P1", "P2", "P3"], "days": 2, "start": {"latitude": 31.85, "longitude": 35.9}})
        for d in r["days"]:
            self.assertEqual(d["stops"][0]["leg_from_previous"]["from"], "start")
            self.assertEqual(d["totals"]["legs"], 2)


class Distances(TempDirCase):
    def cache(self):
        return {cache_key(P(0), P(1)): {"km": 1.5, "minutes": 3}}

    def test_cached_leg_is_road_cached_and_reverse_is_straight_line(self):
        planner = self.make_planner(line_rows(3), cache=self.cache())
        fwd = planner.plan({"place_ids": ["P1"], "start": {"place_id": "P0"}})
        leg = fwd["days"][0]["stops"][0]["leg_from_previous"]
        self.assertEqual((leg["distance_type"], leg["distance_km"], leg["duration_minutes"], leg["duration_source"]),
                         ("road_cached", 1.5, 3, "road_cached"))
        self.assertTrue(leg["is_road_distance"])
        rev = planner.plan({"place_ids": ["P0"], "start": {"place_id": "P1"}})
        leg = rev["days"][0]["stops"][0]["leg_from_previous"]
        self.assertEqual((leg["distance_type"], leg["is_road_distance"], leg["duration_minutes"]),
                         ("straight_line_fallback", False, None))

    def test_summary_keeps_road_and_straight_line_separate(self):
        planner = self.make_planner(line_rows(3), cache=self.cache())
        r = planner.plan({"place_ids": ["P1", "P2"], "start": {"place_id": "P0"}})
        dist = r["summary"]["distance"]
        self.assertEqual((dist["legs_road_cached"], dist["legs_straight_line_fallback"]), (1, 1))
        self.assertEqual(dist["road_cached_km"], 1.5)
        self.assertAlmostEqual(dist["straight_line_fallback_km"], haversine_km(P(1), P(2)), delta=0.01)
        self.assertEqual(dist["legs_with_unknown_minutes"], 1)
        self.assertEqual(dist["travel_minutes_known_total"], 3)
        self.assertIn("straight_line_legs_present", codes(r["warnings"]))

    def test_every_leg_has_exactly_one_known_label(self):
        planner = self.make_planner(line_rows(6), cache=self.cache())
        r = planner.plan({"place_ids": [f"P{i}" for i in range(6)], "days": 2, "start": {"place_id": "P0"} if False else {"latitude": 31.85, "longitude": 35.9}})
        for d in r["days"]:
            for s in d["stops"]:
                leg = s["leg_from_previous"]
                self.assertIn(leg["distance_type"], ("road_cached", "straight_line_fallback"))
                self.assertEqual(leg["is_road_distance"], leg["distance_type"] == "road_cached")
                if leg["distance_type"] == "straight_line_fallback":
                    self.assertIsNone(leg["duration_minutes"])

    def test_cache_does_not_change_the_order(self):
        rows = line_rows(5)
        ids = ["P3", "P1", "P4", "P0", "P2"]
        a = self.make_planner(rows).plan({"place_ids": ids, "start": {"latitude": 31.85, "longitude": 35.9}})
        b = self.make_planner(rows, cache={cache_key(P(0), P(4)): {"km": 6.0, "minutes": 9}}).plan(
            {"place_ids": ids, "start": {"latitude": 31.85, "longitude": 35.9}})
        self.assertEqual(stop_ids(a), stop_ids(b))
        self.assertEqual(a["summary"]["ordering_metric"], "straight_line_km")
        self.assertIn("ordering_metric_straight_line", codes(a["assumptions"]))

    def test_cache_entries_not_matching_the_dataset_are_ignored(self):
        planner = self.make_planner(line_rows(3), cache={cache_key((31.5, 35.5), (31.6, 35.5)): {"km": 20.0, "minutes": 30}})
        diag = planner.plan({"place_ids": ["P0"]})["sources"]["road_cache"]
        self.assertEqual((diag["valid_entries"], diag["entries_matching_dataset_places"], diag["entries_not_matching_dataset_places"]), (1, 0, 1))

    def test_missing_cache_file_degrades_to_straight_line_with_warning(self):
        planner = self.make_planner(line_rows(2), road_cache_path=str(self.tmp / "absent.json"))
        r = planner.plan({"place_ids": ["P0", "P1"]})
        self.assertEqual(r["status"], "ok")
        self.assertIn("road_cache_unavailable", codes(r["warnings"]))
        self.assertEqual(r["summary"]["distance"]["legs_road_cached"], 0)

    def test_invalid_cache_entries_warned(self):
        planner = self.make_planner(line_rows(2), cache={"garbage": {"km": 1, "minutes": 1}})
        self.assertIn("road_cache_invalid_entries", codes(planner.plan({"place_ids": ["P0"]})["warnings"]))

    def test_long_leg_warning_uses_configurable_threshold(self):
        rows = line_rows(1) + [default_row("FAR", latitude="32.5", longitude="35.9")]
        r = self.make_planner(rows).plan({"place_ids": ["P0", "FAR"]})
        self.assertIn("long_leg", codes(r["warnings"]))
        r2 = self.make_planner(rows, long_leg_warning_km=500).plan({"place_ids": ["P0", "FAR"]})
        self.assertNotIn("long_leg", codes(r2["warnings"]))

    def test_original_cache_never_modified(self):
        path = self.make_cache(self.cache())
        before = file_fingerprint(path)
        planner = self.make_planner(line_rows(3), road_cache_path=path)
        planner.plan({"place_ids": ["P0", "P1", "P2"]})
        self.assertEqual(before, file_fingerprint(path))


class MissingData(TempDirCase):
    def rows(self):
        full = default_row("FULL", latitude="31.9", longitude="35.9", rating="4.5", rating_count="100", price_level="2",
                           tags="هادئ", address="addr", maps_url="http://m", phone="1", website="http://w",
                           entry_fee="2", estimated_spend="حوالي 5 دنانير للشخص", price_notes="note",
                           **{f"hours_{d}": "9:00 ص – 5:00 م" for d in ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")})
        bare = default_row("BARE", latitude="31.91", longitude="35.9")
        return [full, bare]

    def test_bare_place_reports_unknown_not_invented_values(self):
        r = self.make_planner(self.rows()).plan({"place_ids": ["FULL", "BARE"], "schedule": {"start_weekday": "sunday"}})
        by = {s["place"]["place_id"]: s for d in r["days"] for s in d["stops"]}
        bare, full = by["BARE"], by["FULL"]
        self.assertEqual(full["unknown_fields"], [])
        for f in ("rating", "price_level", "opening_hours", "entry_fee", "estimated_spend", "phone", "website", "address", "maps_url"):
            self.assertIn(f, bare["unknown_fields"])
        self.assertIsNone(bare["place"]["rating"])
        self.assertEqual(bare["cost"]["entry_fee"]["status"], "unknown")
        self.assertIsNone(bare["cost"]["entry_fee"]["amount_jod"])
        self.assertEqual(bare["cost"]["estimated_spend"]["status"], "unknown")
        self.assertEqual(bare["hours"]["overall_status"], "unknown")
        self.assertIsNone(bare["hours"]["open_on_weekday"])
        self.assertIn("hours_unknown", codes(r["warnings"]))

    def test_cost_summary_counts_unknowns_and_does_not_total_them_as_zero(self):
        r = self.make_planner(self.rows()).plan({"place_ids": ["FULL", "BARE"]})
        cost = r["summary"]["cost"]
        self.assertEqual((cost["entry_fee_known_total_jod"], cost["entry_fee_known_count"], cost["entry_fee_unknown_count"]), (2.0, 1, 1))
        self.assertFalse(cost["entry_fee_total_is_complete"])

    def test_cost_summary_all_unknown_total_is_none(self):
        r = self.make_planner([default_row("A"), default_row("B", latitude="31.91")]).plan({"place_ids": ["A", "B"]})
        self.assertIsNone(r["summary"]["cost"]["entry_fee_known_total_jod"])

    def test_free_and_usually_none_handling(self):
        rows = [default_row("A", entry_fee="مجاني"), default_row("B", latitude="31.91", entry_fee="لا يوجد عادةً")]
        cost = self.make_planner(rows).plan({"place_ids": ["A", "B"]})["summary"]["cost"]
        self.assertEqual((cost["entry_fee_known_total_jod"], cost["entry_fee_usually_none_count"]), (0.0, 1))
        self.assertFalse(cost["entry_fee_total_is_complete"])

    def test_price_level_filter_never_treats_unknown_as_cheap(self):
        rows = [default_row("A", price_level="1"), default_row("B", latitude="31.91")]
        r = self.make_planner(rows).plan({"filters": {"max_price_level": 1}, "limit": 5})
        self.assertEqual(stop_ids(r), ["A"])


class Output(TempDirCase):
    def test_json_roundtrip_is_lossless(self):
        rows = line_rows(4)
        planner = self.make_planner(rows, cache={cache_key(P(0), P(1)): {"km": 1.5, "minutes": 3}})
        r = planner.plan({"place_ids": ["P0", "P1", "P2", "P3"], "days": 2, "start": {"latitude": 31.85, "longitude": 35.9},
                          "schedule": {"start_weekday": "السبت", "start_time": "09:00", "visit_minutes": 30}})
        self.assertEqual(json.loads(json.dumps(r, ensure_ascii=False)), r)

    def test_error_responses_roundtrip(self):
        r = self.make_planner(line_rows(1)).plan({})
        self.assertEqual(json.loads(json.dumps(r, ensure_ascii=False)), r)

    def test_assumptions_always_state_no_travel_time_estimates(self):
        r = self.make_planner(line_rows(2)).plan({"place_ids": ["P0", "P1"]})
        self.assertIn("no_travel_time_estimates", codes(r["assumptions"]))
        self.assertIn("dataset_hours_unverified", codes(r["assumptions"]))
        self.assertTrue(all(a["message_ar"] for a in r["assumptions"]))

    def test_dataset_report_included(self):
        r = self.make_planner(line_rows(2)).plan({"place_ids": ["P0"]})
        self.assertEqual(r["sources"]["dataset"]["rows_loaded"], 2)


class PlanTripFunction(TempDirCase):
    def test_accepts_dict_config(self):
        r = plan_trip({"place_ids": ["P0"]}, {"csv_path": self.make_csv(line_rows(1))})
        self.assertEqual(r["status"], "ok")

    def test_dataset_and_config_errors_are_returned_not_raised(self):
        r = plan_trip({"place_ids": ["P0"]}, {"csv_path": str(self.tmp / "missing.csv")})
        self.assertEqual(codes(r["errors"]), ["dataset_error"])
        r = plan_trip({"place_ids": ["P0"]}, {"csv_path": "x", "api_key": "k"})
        self.assertEqual(codes(r["errors"]), ["config_error"])

    def test_csv_path_is_configurable(self):
        for name in ("a.csv", "b.csv"):
            rows = line_rows(2 if name == "a.csv" else 3)
            r = plan_trip({"filters": {}, "limit": 10}, PlannerConfig(csv_path=self.make_csv(rows, name=name)))
            self.assertEqual(r["summary"]["num_places"], len(rows))


if __name__ == "__main__":
    unittest.main()
