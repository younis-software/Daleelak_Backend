import unittest

from trip_planner.geo import haversine_km
from trip_planner.ordering import order_stops

from .helpers import TempDirCase, cache_key, codes, line_rows

P = lambda i: (31.90 + 0.01 * i, 35.90)
START = (31.85, 35.90)


def full_cache(points, start=None, detour=()):
    data = {}
    origins = list(points) + ([start] if start else [])
    for a in origins:
        for b in points:
            if a == b:
                continue
            km = round(1.3 * haversine_km(a, b), 3)
            if (a, b) in detour or (b, a) in detour:
                km = 40.0
            data[cache_key(a, b)] = {"km": km, "minutes": round(km * 2, 1)}
    return data


def ids(r, day=0):
    return [s["place"]["place_id"] for s in r["days"][day]["stops"]]


class OrderStopsMetric(unittest.TestCase):
    def test_custom_metric_changes_the_order(self):
        coords = [P(0), P(1), P(2), P(3)]
        penalty = {(P(1), P(2)), (P(2), P(1))}
        metric = lambda a, b: 40.0 if (a, b) in penalty else haversine_km(a, b)
        order = order_stops(coords, START, 10, metric)
        pairs = {(coords[a], coords[b]) for a, b in zip(order, order[1:])}
        self.assertFalse(pairs & penalty)
        self.assertEqual(order_stops(coords, START, 10), [0, 1, 2, 3])

    def test_asymmetric_metric_is_respected(self):
        coords = [P(0), P(1), P(2)]
        metric = lambda a, b: 1.0 if a[0] > b[0] else 10.0
        self.assertEqual(order_stops(coords, None, 10, metric), [2, 1, 0])

    def test_heuristic_path_uses_metric_too(self):
        coords = [P(i) for i in range(12)]
        penalty = {(P(5), P(6)), (P(6), P(5))}
        metric = lambda a, b: 500.0 if (a, b) in penalty else haversine_km(a, b)
        order = order_stops(coords, START, 4, metric)
        self.assertEqual(sorted(order), list(range(12)))
        pairs = {(coords[a], coords[b]) for a, b in zip(order, order[1:])}
        self.assertFalse(pairs & penalty)


class PlannerRoadOrdering(TempDirCase):
    def test_full_cache_orders_by_road_km(self):
        pts = [P(i) for i in range(4)]
        cache = full_cache(pts, START, detour={(P(1), P(2))})
        r = self.make_planner(line_rows(4), cache=cache).plan(
            {"place_ids": ["P0", "P1", "P2", "P3"], "start": {"latitude": START[0], "longitude": START[1]}})
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["summary"]["ordering_metric"], "road_km")
        self.assertIn("ordering_metric_road", codes(r["assumptions"]))
        self.assertNotIn("ordering_metric_straight_line", codes(r["assumptions"]))
        order = ids(r)
        self.assertNotIn(("P1", "P2"), list(zip(order, order[1:])))
        self.assertNotIn(("P2", "P1"), list(zip(order, order[1:])))
        for s in r["days"][0]["stops"]:
            self.assertTrue(s["leg_from_previous"]["is_road_distance"])
        self.assertNotIn("straight_line_legs_present", codes(r["warnings"]))

    def test_full_cache_gives_clock_times(self):
        pts = [P(i) for i in range(3)]
        r = self.make_planner(line_rows(3), cache=full_cache(pts, START)).plan(
            {"place_ids": ["P0", "P1", "P2"], "start": {"latitude": START[0], "longitude": START[1]},
             "schedule": {"start_time": "09:00", "visit_minutes": 60}})
        self.assertEqual(r["summary"]["ordering_metric"], "road_km")
        for s in r["days"][0]["stops"]:
            self.assertIsNotNone(s["schedule"].get("arrival"), s["schedule"])

    def test_one_missing_pair_falls_back_to_straight_line(self):
        pts = [P(i) for i in range(4)]
        cache = full_cache(pts, START)
        cache.pop(cache_key(P(2), P(3)))
        r = self.make_planner(line_rows(4), cache=cache).plan(
            {"place_ids": ["P0", "P1", "P2", "P3"], "start": {"latitude": START[0], "longitude": START[1]}})
        self.assertEqual(r["summary"]["ordering_metric"], "straight_line_km")
        self.assertIn("ordering_metric_straight_line", codes(r["assumptions"]))


if __name__ == "__main__":
    unittest.main()


class ClosedDaySwap(TempDirCase):

    def rows(self):
        from .helpers import default_row
        days = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
        open_all = {f"hours_{d}": "9:00 ص – 9:00 م" for d in days}
        closed_fri = dict(open_all, hours_friday="مغلق")
        return [default_row("P0", latitude="31.90000", longitude="35.90000", **open_all),
                default_row("P1", latitude="31.91000", longitude="35.90000", **open_all),
                default_row("P2", latitude="31.92000", longitude="35.90000", **open_all),
                default_row("P3", latitude="31.93000", longitude="35.90000", **closed_fri)]

    def test_closed_place_moves_to_an_open_day(self):
        r = self.make_planner(self.rows()).plan({"place_ids": ["P0", "P1", "P2", "P3"], "days": 2,
                                                 "schedule": {"start_weekday": "thursday"}})
        self.assertEqual(r["status"], "ok")
        by_day = {d["weekday"]: [s["place"]["place_id"] for s in d["stops"]] for d in r["days"]}
        self.assertNotIn("P3", by_day["friday"])
        self.assertIn("P3", by_day["thursday"])
        self.assertNotIn("closed_on_day", codes(r["warnings"]))

    def test_without_weekday_nothing_moves(self):
        r = self.make_planner(self.rows()).plan({"place_ids": ["P0", "P1", "P2", "P3"], "days": 2})
        self.assertEqual(sorted(sum(([s["place"]["place_id"] for s in d["stops"]] for d in r["days"]), [])),
                         ["P0", "P1", "P2", "P3"])


class LiveLegs(TempDirCase):
    def test_add_road_legs_enables_road_ordering_and_times(self):
        pts = [P(i) for i in range(3)]
        cache = full_cache(pts)
        planner = self.make_planner(line_rows(3), cache=cache)
        req = {"place_ids": ["P0", "P1", "P2"], "start": {"latitude": START[0], "longitude": START[1]},
               "schedule": {"start_weekday": "sunday", "start_time": "09:00", "visit_minutes": 60}}
        self.assertEqual(planner.plan(req)["summary"]["ordering_metric"], "straight_line_km")
        legs = {cache_key(START, p): {"km": round(1.3 * haversine_km(START, p), 3), "minutes": 7} for p in pts}
        legs["bad"] = {"km": 1}
        self.assertEqual(planner.add_road_legs(legs), 3)
        r = planner.plan(req)
        self.assertEqual(r["summary"]["ordering_metric"], "road_km")
        stops = r["days"][0]["stops"]
        self.assertTrue(all(s["leg_from_previous"]["is_road_distance"] for s in stops))
        self.assertTrue(all(s["schedule"].get("arrival") for s in stops))


class OpeningHoursFit(TempDirCase):

    def rows(self):
        from .helpers import default_row
        days = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
        hrs = lambda v: {f"hours_{d}": v for d in days}
        return [default_row("EARLY", latitude="31.90000", longitude="35.90000", **hrs("9:00 ص – 11:30 ص")),
                default_row("MID", latitude="31.91000", longitude="35.90000", **hrs("9:00 ص – 9:00 م")),
                default_row("LATE", latitude="31.92000", longitude="35.90000", **hrs("1:00 م – 9:00 م")),
                default_row("ANY", latitude="31.93000", longitude="35.90000", **hrs("9:00 ص – 9:00 م"))]

    def cache(self):
        pts = [P(i) for i in range(4)]
        return full_cache(pts, (31.89, 35.90))

    def plan(self, ids, days=1):
        return self.make_planner(self.rows(), cache=self.cache()).plan(
            {"place_ids": ids, "days": days, "start": {"latitude": 31.89, "longitude": 35.90},
             "schedule": {"start_weekday": "sunday", "start_time": "10:00", "visit_minutes": 60}})

    def test_late_opening_place_goes_last_and_early_closing_first(self):
        r = self.plan(["LATE", "EARLY", "MID", "ANY"])
        order = [s["place"]["place_id"] for s in r["days"][0]["stops"]]
        self.assertEqual(order[0], "EARLY")
        self.assertTrue(all(s["hours"]["visit_fits_opening_hours"] for s in r["days"][0]["stops"]), order)
        self.assertNotIn("visit_outside_hours", codes(r["warnings"]))

    def test_shortest_order_is_kept_when_it_already_fits(self):
        r = self.plan(["MID", "ANY"])
        self.assertEqual([s["place"]["place_id"] for s in r["days"][0]["stops"]], ["MID", "ANY"])
