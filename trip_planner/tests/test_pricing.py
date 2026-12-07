import unittest

from trip_planner.pricing import parse_entry_fee, parse_estimated_spend


class EntryFee(unittest.TestCase):
    def test_unknown(self):
        for raw in (None, "", "غير معروف", "unknown"):
            self.assertEqual(parse_entry_fee(raw).status, "unknown", raw)

    def test_free(self):
        f = parse_entry_fee("مجاني")
        self.assertEqual((f.status, f.amount_jod), ("free", 0.0))

    def test_usually_none_is_not_zero(self):
        f = parse_entry_fee("لا يوجد عادةً")
        self.assertEqual((f.status, f.amount_jod), ("usually_none", None))

    def test_numeric(self):
        self.assertEqual(parse_entry_fee("2").amount_jod, 2.0)
        self.assertEqual(parse_entry_fee("2.5").amount_jod, 2.5)
        self.assertEqual(parse_entry_fee("٣").amount_jod, 3.0)
        self.assertEqual(parse_entry_fee("2 دينار").amount_jod, 2.0)
        self.assertEqual(parse_entry_fee("2").status, "known")

    def test_unparsed_keeps_raw(self):
        f = parse_entry_fee("يختلف")
        self.assertEqual((f.status, f.amount_jod, f.raw), ("unparsed", None, "يختلف"))


class Spend(unittest.TestCase):
    def test_unknown_and_free(self):
        self.assertEqual(parse_estimated_spend("غير معروف").status, "unknown")
        self.assertEqual(parse_estimated_spend(None).status, "unknown")
        self.assertEqual(parse_estimated_spend("مجاني").status, "free")

    def test_variable(self):
        self.assertEqual(parse_estimated_spend("حسب المشتريات").status, "variable")
        self.assertEqual(parse_estimated_spend("حسب الطلب").amount_jod, None)

    def test_from_amount_per_person(self):
        s = parse_estimated_spend("من حوالي 3 دنانير للشخص")
        self.assertEqual((s.status, s.amount_jod, s.qualifier, s.basis), ("estimated", 3.0, "from", "per_person"))

    def test_approx_per_person(self):
        s = parse_estimated_spend("حوالي 5 دنانير للشخص")
        self.assertEqual((s.amount_jod, s.qualifier, s.basis), (5.0, "approx", "per_person"))

    def test_entry_plus_extras(self):
        s = parse_estimated_spend("حوالي 2 دينار للدخول، إضافة إلى تكلفة الألعاب والمشتريات")
        self.assertEqual((s.amount_jod, s.basis), (2.0, "entry_plus_extras"))

    def test_unparsed(self):
        self.assertEqual(parse_estimated_spend("غالي جدًا").status, "unparsed")


if __name__ == "__main__":
    unittest.main()
