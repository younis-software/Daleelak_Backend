import itertools
import random
import unittest

from trip_planner.ordering import _nearest_neighbour, order_stops, path_length_km
from trip_planner.geo import haversine_km


def random_points(n, seed):
    rnd = random.Random(seed)
    return [(31.8 + rnd.random() * 0.3, 35.8 + rnd.random() * 0.3) for _ in range(n)]


class Ordering(unittest.TestCase):
    def test_trivial_sizes(self):
        self.assertEqual(order_stops([]), [])
        self.assertEqual(order_stops([(31.9, 35.9)]), [0])
        self.assertEqual(sorted(order_stops([(31.9, 35.9), (31.95, 35.9)])), [0, 1])

    def test_exact_matches_brute_force_without_start(self):
        for seed in range(5):
            pts = random_points(6, seed)
            got = path_length_km(pts, order_stops(pts))
            best = min(path_length_km(pts, p) for p in itertools.permutations(range(6)))
            self.assertAlmostEqual(got, best, places=9)

    def test_exact_matches_brute_force_with_start(self):
        for seed in range(5):
            pts, start = random_points(6, seed + 10), (31.75, 35.75)
            got = path_length_km(pts, order_stops(pts, start), start)
            best = min(path_length_km(pts, p, start) for p in itertools.permutations(range(6)))
            self.assertAlmostEqual(got, best, places=9)

    def test_collinear_points_are_visited_monotonically(self):
        pts = [(31.90 + 0.01 * i, 35.9) for i in (3, 0, 4, 1, 2)]
        order = order_stops(pts, start=(31.89, 35.9))
        self.assertEqual([pts[i][0] for i in order], sorted(p[0] for p in pts))

    def test_start_decides_direction(self):
        pts = [(31.90 + 0.01 * i, 35.9) for i in range(4)]
        self.assertEqual(order_stops(pts, (31.80, 35.9)), [0, 1, 2, 3])
        self.assertEqual(order_stops(pts, (32.10, 35.9)), [3, 2, 1, 0])

    def test_heuristic_is_a_valid_permutation_and_beats_nearest_neighbour(self):
        for seed in range(3):
            pts = random_points(15, seed)
            order = order_stops(pts, exact_max=0)
            self.assertEqual(sorted(order), list(range(15)))
            dist = [[haversine_km(a, b) for b in pts] for a in pts]
            nn = min((_nearest_neighbour(dist, None, f) for f in range(15)), key=lambda o: path_length_km(pts, o))
            self.assertLessEqual(path_length_km(pts, order), path_length_km(pts, nn) + 1e-9)

    def test_heuristic_with_start(self):
        pts, start = random_points(14, 3), (31.8, 35.8)
        order = order_stops(pts, start, exact_max=0)
        self.assertEqual(sorted(order), list(range(14)))

    def test_deterministic(self):
        pts = random_points(14, 7)
        self.assertEqual(order_stops(pts), order_stops(pts))
        self.assertEqual(order_stops(pts[:7]), order_stops(pts[:7]))

    def test_duplicate_coordinates_do_not_crash(self):
        pts = [(31.9, 35.9)] * 4
        self.assertEqual(sorted(order_stops(pts)), [0, 1, 2, 3])


if __name__ == "__main__":
    unittest.main()
