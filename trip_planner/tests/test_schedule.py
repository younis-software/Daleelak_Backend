import unittest

from .helpers import TempDirCase, cache_key, codes, default_row, line_rows

P = lambda i: (31.90 + 0.01 * i, 35.90)
START = {"latitude": 31.85, "longitude": 35.9}


def stops(r, day=0):
    return r["days"][day]["stops"]


class Timing(TempDirCase):
    def test_no_schedule_means_no_times(self):
        r = self.make_planner(line_rows(2)).plan({"place_ids": ["P0", "P1"]})
        self.assertEqual(stops(r)[0]["schedule"], {"status": "not_requested"})

    def test_first_stop_known_then_unknown_without_travel_times(self):
        r = self.make_planner(line_rows(3)).plan(
            {"place_ids": ["P0", "P1", "P2"], "schedule": {"start_time": "09:00", "visit_minutes": 60, "start_weekday": "sunday"}})
        first, second, third = (s["schedule"] for s in stops(r))
        self.assertEqual((first["status"], first["arrival"], first["departure"]), ("computed", "09:00", "10:00"))
        self.assertEqual((second["status"], second["arrival"], second["reason"]), ("unknown", None, "travel_time_unknown"))
        self.assertEqual((third["status"], third["reason"]), ("unknown", "previous_time_unknown"))
        self.assertIn("schedule_partially_unknown", codes(r["warnings"]))
        self.assertEqual([w["params"]["count"] for w in r["warnings"] if w["code"] == "schedule_partially_unknown"], [2])

    def test_user_supplied_travel_minutes_complete_the_timeline(self):
        r = self.make_planner(line_rows(3)).plan(
            {"place_ids": ["P0", "P1", "P2"], "start": START,
             "schedule": {"start_time": "09:00", "visit_minutes": 60,
                          "travel_minutes_overrides": {"start>P0": 5, "P0>P1": 10, "P1>P2": 15}}})
        s = stops(r)
        self.assertEqual([x["schedule"]["arrival"] for x in s], ["09:05", "10:15", "11:30"])
        self.assertEqual([x["schedule"]["departure"] for x in s], ["10:05", "11:15", "12:30"])
        self.assertEqual(s[1]["leg_from_previous"]["duration_source"], "user_supplied")
        self.assertEqual(s[1]["leg_from_previous"]["distance_type"], "straight_line_fallback")
        self.assertNotIn("schedule_partially_unknown", codes(r["warnings"]))
        self.assertEqual(r["summary"]["distance"]["travel_minutes_known_total"], 30)

    def test_cached_road_minutes_are_used(self):
        r = self.make_planner(line_rows(2), cache={cache_key(P(0), P(1)): {"km": 1.5, "minutes": 3}}).plan(
            {"place_ids": ["P0", "P1"], "start": START,
             "schedule": {"start_time": "09:00", "visit_minutes": 30, "travel_minutes_overrides": {"start>P0": 10}}})
        s = stops(r)
        self.assertEqual((s[0]["schedule"]["departure"], s[1]["schedule"]["arrival"]), ("09:40", "09:43"))
        self.assertEqual(s[1]["leg_from_previous"]["duration_source"], "road_cached")

    def test_per_place_visit_minutes_and_missing_duration(self):
        r = self.make_planner(line_rows(2)).plan(
            {"place_ids": ["P0", "P1"], "start": START,
             "schedule": {"start_time": "10:00", "visit_minutes": {"P0": 45},
                          "travel_minutes_overrides": {"start>P0": 0, "P0>P1": 5}}})
        a, b = (s["schedule"] for s in stops(r))
        self.assertEqual((a["arrival"], a["departure"], a["visit_minutes"]), ("10:00", "10:45", 45))
        self.assertEqual((b["status"], b["arrival"], b["reason"]), ("unknown", "10:50", "visit_duration_unknown"))

    def test_times_past_midnight_are_marked(self):
        r = self.make_planner(line_rows(1)).plan({"place_ids": ["P0"], "schedule": {"start_time": "23:30", "visit_minutes": 60}})
        self.assertEqual(stops(r)[0]["schedule"]["departure"], "00:30 (+1d)")

    def test_unused_schedule_entries_are_reported(self):
        r = self.make_planner(line_rows(2)).plan(
            {"place_ids": ["P0"], "schedule": {"start_time": "09:00", "visit_minutes": {"P0": 30, "ZZZ": 5},
                                               "travel_minutes_overrides": {"P0>P1": 5}}})
        unused = sorted(w["params"]["entry"] for w in r["warnings"] if w["code"] == "schedule_entry_unused")
        self.assertEqual(unused, ["P0>P1", "ZZZ"])

    def test_schedule_validation(self):
        planner = self.make_planner(line_rows(2))
        cases = [
            ({"start_time": "09:00"}, "schedule_incomplete"),
            ({"visit_minutes": 30}, "schedule_incomplete"),
            ({"travel_minutes_overrides": {"a>b": 1}}, "schedule_incomplete"),
            ({"start_time": "25:00", "visit_minutes": 30}, "invalid_value"),
            ({"start_time": "9am", "visit_minutes": 30}, "invalid_value"),
            ({"start_time": "09:00", "visit_minutes": 0}, "invalid_value"),
            ({"start_time": "09:00", "visit_minutes": {}}, "invalid_value"),
            ({"start_weekday": "someday"}, "invalid_value"),
            ({"start_time": "09:00", "visit_minutes": 30, "travel_minutes_overrides": {"bad": 1}}, "invalid_value"),
            ({"start_time": "09:00", "visit_minutes": 30, "travel_minutes_overrides": {"a>b": -1}}, "invalid_value"),
            ({"colour": 1}, "invalid_value"),
        ]
        for sched, code in cases:
            r = planner.plan({"place_ids": ["P0"], "schedule": sched})
            self.assertEqual((r["status"], code in codes(r.get("errors", []))), ("error", True), sched)
        self.assertEqual(planner.plan({"place_ids": ["P0"], "schedule": "x"})["status"], "error")


class OpeningHours(TempDirCase):
    def hours_rows(self):
        day = lambda v: {f"hours_{d}": v for d in ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")}
        return [
            default_row("OPEN", latitude="31.90", longitude="35.9", **day("9:00 ص – 5:00 م")),
            default_row("EARLY", latitude="31.91", longitude="35.9", **day("6:00 ص – 8:00 ص")),
            default_row("CLOSED", latitude="31.92", longitude="35.9", **day("مغلق")),
            default_row("NIGHT", latitude="31.93", longitude="35.9", **day("4:00 م – 1:00 ص")),
            default_row("TWENTYFOUR", latitude="31.94", longitude="35.9", **day("نعمل على مدار 24 ساعة")),
            default_row("WEIRD", latitude="31.95", longitude="35.9", **day("حسب المواسم")),
        ]

    def plan(self, ids, sched, **extra):
        return self.make_planner(self.hours_rows()).plan({"place_ids": ids, "schedule": sched, **extra})

    def test_weekday_without_times_reports_day_status_only(self):
        r = self.plan(["OPEN", "CLOSED", "WEIRD"], {"start_weekday": "الأحد"})
        by = {s["place"]["place_id"]: s["hours"] for s in stops(r)}
        self.assertEqual((by["OPEN"]["open_on_weekday"], by["CLOSED"]["open_on_weekday"], by["WEIRD"]["open_on_weekday"]), (True, False, None))
        self.assertEqual(by["WEIRD"]["day"]["status"], "unparsed")
        self.assertEqual(by["OPEN"]["day"]["intervals"], [{"open": "09:00", "close": "17:00", "closes_next_day": False}])
        self.assertTrue(all(h["visit_fits_opening_hours"] is None for h in by.values()))
        self.assertEqual(sorted(w["code"] for w in r["warnings"] if w["code"] in ("closed_on_day", "hours_unknown")),
                         ["closed_on_day", "hours_unknown"])
        self.assertEqual(r["days"][0]["weekday_ar"], "الأحد")

    def test_no_weekday_means_no_hours_judgement(self):
        r = self.plan(["OPEN"], {})
        h = stops(r)[0]["hours"]
        self.assertEqual((h["weekday"], h["day"], h["open_on_weekday"], h["overall_status"]), (None, None, None, "complete"))

    def test_visit_inside_and_outside_hours_with_full_timeline(self):
        ov = {"start>OPEN": 0, "OPEN>EARLY": 0, "EARLY>CLOSED": 0}
        r = self.plan(["OPEN", "EARLY", "CLOSED"], {"start_weekday": "sunday", "start_time": "09:00", "visit_minutes": 60,
                                                    "travel_minutes_overrides": ov}, start=START)
        by = {s["place"]["place_id"]: s["hours"] for s in stops(r)}
        self.assertTrue(by["OPEN"]["visit_fits_opening_hours"])
        self.assertFalse(by["EARLY"]["visit_fits_opening_hours"])
        self.assertFalse(by["CLOSED"]["visit_fits_opening_hours"])
        self.assertIn("visit_outside_hours", codes(r["warnings"]))
        self.assertIn("closed_on_day", codes(r["warnings"]))

    def test_overnight_and_24h_places(self):
        r = self.plan(["NIGHT"], {"start_weekday": "friday", "start_time": "23:30", "visit_minutes": 30})
        self.assertTrue(stops(r)[0]["hours"]["visit_fits_opening_hours"])
        r = self.plan(["NIGHT"], {"start_weekday": "friday", "start_time": "23:30", "visit_minutes": 120})
        self.assertFalse(stops(r)[0]["hours"]["visit_fits_opening_hours"])
        r = self.plan(["TWENTYFOUR"], {"start_weekday": "friday", "start_time": "03:00", "visit_minutes": 600})
        self.assertTrue(stops(r)[0]["hours"]["visit_fits_opening_hours"])

    def test_unparsed_hours_yield_unknown_verdict_not_false(self):
        r = self.plan(["WEIRD"], {"start_weekday": "sunday", "start_time": "10:00", "visit_minutes": 30})
        self.assertIsNone(stops(r)[0]["hours"]["visit_fits_opening_hours"])

    def test_weekday_advances_per_day_and_wraps(self):
        r = self.plan(["OPEN", "EARLY", "CLOSED", "NIGHT"], {"start_weekday": "السبت"}, days=2)
        self.assertEqual([d["weekday"] for d in r["days"]], ["saturday", "sunday"])
        r = self.plan(["OPEN", "EARLY"], {"start_weekday": "Friday"}, days=2)
        self.assertEqual([d["weekday"] for d in r["days"]], ["friday", "saturday"])


if __name__ == "__main__":
    unittest.main()
