import unittest

from trip_planner.hours import (WEEKDAYS, PlaceHours, check_visit, format_clock, normalize_weekday,
                                parse_day_hours, parse_place_hours)


def ph(**by_day):
    return parse_place_hours({d: by_day.get(d) for d in WEEKDAYS})


class ParseDayHours(unittest.TestCase):
    def test_explicit_meridiem_with_thin_spaces(self):
        d = parse_day_hours("6:00\u2009ص – 11:00\u2009م")
        self.assertEqual((d.status, d.intervals, d.assumed_shared_meridiem), ("open", ((360, 1380),), False))

    def test_shared_meridiem_is_flagged(self):
        d = parse_day_hours("12:00–10:00 م")
        self.assertEqual(d.intervals, ((720, 1320),))
        self.assertTrue(d.assumed_shared_meridiem)

    def test_shared_morning(self):
        self.assertEqual(parse_day_hours("9:00–11:30 ص").intervals, ((540, 690),))

    def test_overnight_closing_after_midnight(self):
        self.assertEqual(parse_day_hours("4:00 م – 1:00 ص").intervals, ((960, 1500),))

    def test_closing_at_midnight(self):
        self.assertEqual(parse_day_hours("4:00 م – 12:00 ص").intervals, ((960, 1440),))

    def test_split_shifts(self):
        d = parse_day_hours("11:00 ص – 3:00 م, 8:00–10:00 م")
        self.assertEqual(d.intervals, ((660, 900), (1200, 1320)))

    def test_arabic_comma_split(self):
        self.assertEqual(len(parse_day_hours("9:00 ص – 12:00 م، 4:00 م – 9:00 م").intervals), 2)

    def test_24h(self):
        self.assertEqual(parse_day_hours("نعمل على مدار 24 ساعة").status, "open_24h")

    def test_closed(self):
        self.assertEqual(parse_day_hours("مغلق").status, "closed")

    def test_unknown_variants(self):
        for raw in (None, "", "   ", "غير معروف", "unknown"):
            self.assertEqual(parse_day_hours(raw).status, "unknown", raw)

    def test_garbage_is_unparsed_and_keeps_raw(self):
        d = parse_day_hours("حسب المواسم")
        self.assertEqual((d.status, d.raw), ("unparsed", "حسب المواسم"))

    def test_ambiguous_shared_meridiem_not_guessed(self):
        self.assertEqual(parse_day_hours("11:00–2:00 م").status, "unparsed")

    def test_invalid_numbers_unparsed(self):
        for raw in ("13:00 ص – 2:00 م", "9:75 ص – 2:00 م", "0:30 ص – 2:00 م", "9:00 ص – 9:00 ص"):
            self.assertEqual(parse_day_hours(raw).status, "unparsed", raw)

    def test_arabic_indic_digits_and_dashes(self):
        self.assertEqual(parse_day_hours("٩:٠٠ ص — ٥:٠٠ م").intervals, ((540, 1020),))

    def test_english_meridiem(self):
        self.assertEqual(parse_day_hours("9:00 AM - 5:00 PM").intervals, ((540, 1020),))

    def test_to_dict_is_json_friendly(self):
        d = parse_day_hours("4:00 م – 1:00 ص").to_dict()
        self.assertEqual(d["intervals"], [{"open": "16:00", "close": "01:00", "closes_next_day": True}])


class PlaceLevel(unittest.TestCase):
    def test_overall_status(self):
        self.assertEqual(ph().overall_status(), "unknown")
        full = {d: "9:00 ص – 5:00 م" for d in WEEKDAYS}
        self.assertEqual(ph(**full).overall_status(), "complete")
        full["friday"] = None
        self.assertEqual(ph(**full).overall_status(), "partial")
        full["friday"] = "???"
        self.assertEqual(ph(**full).overall_status(), "partial")


class CheckVisit(unittest.TestCase):
    def setUp(self):
        self.h = ph(sunday="9:00 ص – 5:00 م", monday="مغلق", tuesday="نعمل على مدار 24 ساعة",
                    wednesday="4:00 م – 1:00 ص", thursday=None, friday="???", saturday="9:00 ص – 5:00 م")

    def test_inside_and_boundaries(self):
        self.assertEqual(check_visit(self.h, "sunday", 9 * 60, 10 * 60), "open")
        self.assertEqual(check_visit(self.h, "sunday", 16 * 60, 17 * 60), "open")

    def test_outside(self):
        self.assertEqual(check_visit(self.h, "sunday", 8 * 60, 9 * 60), "closed")
        self.assertEqual(check_visit(self.h, "sunday", 16 * 60 + 30, 17 * 60 + 30), "closed")

    def test_closed_day(self):
        self.assertEqual(check_visit(self.h, "monday", 10 * 60, 11 * 60), "closed")

    def test_24h(self):
        self.assertEqual(check_visit(self.h, "tuesday", 0, 1440), "open")

    def test_overnight_spill_into_next_day(self):
        self.assertEqual(check_visit(self.h, "wednesday", 23 * 60, 24 * 60 + 30), "open")
        self.assertEqual(check_visit(self.h, "thursday", 10, 50), "open")
        self.assertEqual(check_visit(self.h, "thursday", 120, 180), "unknown")

    def test_unknown_and_unparsed_days(self):
        self.assertEqual(check_visit(self.h, "thursday", 10 * 60, 11 * 60), "unknown")
        self.assertEqual(check_visit(self.h, "friday", 10 * 60, 11 * 60), "unknown")

    def test_visit_crossing_midnight_into_unknown_day(self):
        self.assertEqual(check_visit(self.h, "wednesday", 23 * 60, 25 * 60), "open")
        self.assertEqual(check_visit(self.h, "wednesday", 23 * 60, 26 * 60), "unknown")

    def test_contiguous_days_merge(self):
        h = ph(sunday="نعمل على مدار 24 ساعة", monday="نعمل على مدار 24 ساعة")
        self.assertEqual(check_visit(h, "sunday", 23 * 60, 25 * 60), "open")


class Weekdays(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_weekday("Sunday"), "sunday")
        self.assertEqual(normalize_weekday(" FRIDAY "), "friday")
        self.assertEqual(normalize_weekday("الأحد"), "sunday")
        self.assertEqual(normalize_weekday("الاحد"), "sunday")
        self.assertEqual(normalize_weekday("الأربعاء"), "wednesday")
        self.assertEqual(normalize_weekday("الاربعاء"), "wednesday")
        for bad in ("", "someday", None, 3):
            self.assertIsNone(normalize_weekday(bad))

    def test_format_clock(self):
        self.assertEqual(format_clock(9 * 60 + 5), "09:05")
        self.assertEqual(format_clock(1440 + 30), "00:30 (+1d)")


if __name__ == "__main__":
    unittest.main()
