import unittest

from trip_planner.messages import make


class ArabicMessages(unittest.TestCase):
    def test_place_name_and_weekday_in_arabic(self):
        m = make("closed_on_day", place_id="ChIJ123", place_name="متحف الأردن", weekday="friday")
        self.assertEqual(m["message_ar"], "«متحف الأردن» مسجّل كمغلق يوم الجمعة.")
        self.assertIn("'ChIJ123'", m["message"])
        self.assertEqual(m["params"]["place_id"], "ChIJ123")
        self.assertEqual(m["params"]["weekday"], "friday")

    def test_falls_back_to_id_without_name(self):
        m = make("hours_unknown", place_id="ChIJ123", weekday="sunday")
        self.assertIn("«ChIJ123»", m["message_ar"])
        self.assertIn("الأحد", m["message_ar"])

    def test_all_weekdays(self):
        for en, ar in [("monday", "الاثنين"), ("tuesday", "الثلاثاء"), ("wednesday", "الأربعاء"),
                       ("thursday", "الخميس"), ("saturday", "السبت")]:
            self.assertIn(ar, make("visit_outside_hours", place_id="x", weekday=en)["message_ar"])


if __name__ == "__main__":
    unittest.main()
