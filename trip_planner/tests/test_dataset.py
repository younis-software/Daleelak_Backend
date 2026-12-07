import unittest

from trip_planner import ConfigError, DatasetError, PlannerConfig
from trip_planner.config import DEFAULT_COLUMNS
from trip_planner.dataset import load_dataset

from .helpers import TempDirCase, default_row, file_fingerprint, line_rows, write_csv


class LoadDataset(TempDirCase):
    def load(self, rows, **kw):
        return load_dataset(PlannerConfig(csv_path=self.make_csv(rows), **kw))

    def test_loads_rows_and_report(self):
        ds = self.load(line_rows(3))
        self.assertEqual(len(ds), 3)
        self.assertEqual(ds.report.rows_read, 3)
        self.assertEqual(ds.report.rows_skipped if hasattr(ds.report, "rows_skipped") else len(ds.report.skipped_rows), 0)
        self.assertEqual(ds.get("P1").latitude, 31.91)
        self.assertIsNone(ds.get("nope"))

    def test_bom_and_plain_utf8(self):
        for enc in ("utf-8-sig", "utf-8"):
            path = self.tmp / f"{enc}.csv"
            write_csv(path, line_rows(2), encoding=enc)
            self.assertEqual(len(load_dataset(PlannerConfig(csv_path=str(path)))), 2)

    def test_missing_required_column_raises_with_details(self):
        cols = dict(DEFAULT_COLUMNS)
        path = self.tmp / "bad.csv"
        rows = line_rows(1)
        write_csv(path, rows, columns={**cols, "latitude": "Lat"})
        with self.assertRaises(DatasetError) as ctx:
            load_dataset(PlannerConfig(csv_path=str(path)))
        self.assertEqual(ctx.exception.details["reason"], "missing_required_columns")
        self.assertIn("Latitude", ctx.exception.details["missing"])
        self.assertIn("Lat", ctx.exception.details["available"])

    def test_column_override_makes_renamed_header_work(self):
        path = self.tmp / "renamed.csv"
        write_csv(path, line_rows(2), columns={**DEFAULT_COLUMNS, "latitude": "Lat", "longitude": "Lng"})
        ds = load_dataset(PlannerConfig(csv_path=str(path), column_overrides={"latitude": "Lat", "longitude": "Lng"}))
        self.assertEqual(len(ds), 2)

    def test_missing_optional_column_is_reported_not_fatal(self):
        path = self.tmp / "opt.csv"
        write_csv(path, line_rows(1), columns={**DEFAULT_COLUMNS, "phone": "PhoneX"})
        ds = load_dataset(PlannerConfig(csv_path=str(path)))
        self.assertIn("phone", ds.report.missing_optional_columns)
        self.assertIsNone(ds.get("P0").phone)
        self.assertIn("phone", ds.get("P0").unknown_fields())

    def test_bad_rows_are_skipped_with_reasons(self):
        rows = [
            default_row("A"),
            default_row("A"),
            default_row(""),
            default_row("B", latitude="abc"),
            default_row("C", latitude="95"),
            default_row("D", name_ar="", name_en=""),
            default_row("E", longitude=""),
            default_row("F"),
        ]
        ds = self.load(rows)
        self.assertEqual([p.place_id for p in ds], ["A", "F"])
        reasons = sorted(r["reason"] for r in ds.report.skipped_rows)
        self.assertEqual(reasons, sorted(["duplicate_place_id", "missing_place_id", "invalid_coordinates",
                                          "coordinates_out_of_range", "missing_name", "invalid_coordinates"]))

    def test_missing_values_become_none_or_unknown(self):
        ds = self.load([default_row("A")])
        p = ds.get("A")
        self.assertIsNone(p.rating)
        self.assertIsNone(p.price_level)
        self.assertEqual(p.hours.overall_status(), "unknown")
        self.assertEqual(p.entry_fee.status, "unknown")
        self.assertEqual(p.spend.status, "unknown")
        for f in ("rating", "price_level", "opening_hours", "entry_fee", "estimated_spend", "phone", "website", "address"):
            self.assertIn(f, p.unknown_fields())

    def test_invalid_numeric_cells_counted_not_invented(self):
        ds = self.load([default_row("A", rating="9.9", price_level="x", rating_count="-3")])
        p = ds.get("A")
        self.assertEqual((p.rating, p.price_level, p.rating_count), (None, None, None))
        self.assertEqual(ds.report.field_parse_issues, {"price_level": 1, "rating": 1, "rating_count": 1})

    def test_lists_split_on_ascii_and_arabic_commas(self):
        ds = self.load([default_row("A", category="مطاعم, كافيهات", tags="أ، ب,ج")])
        self.assertEqual(ds.get("A").categories, ("مطاعم", "كافيهات"))
        self.assertEqual(ds.get("A").tags, ("أ", "ب", "ج"))

    def test_duplicate_english_names_are_distinct_places(self):
        ds = self.load([default_row("A", name_en="Same"), default_row("B", name_en="Same")])
        self.assertEqual(len(ds), 2)

    def test_file_errors(self):
        with self.assertRaises(DatasetError) as ctx:
            load_dataset(PlannerConfig(csv_path=str(self.tmp / "missing.csv")))
        self.assertEqual(ctx.exception.details["reason"], "csv_not_found")
        empty = self.tmp / "empty.csv"
        empty.write_text("", encoding="utf-8")
        with self.assertRaises(DatasetError):
            load_dataset(PlannerConfig(csv_path=str(empty)))
        bad = self.tmp / "bad.csv"
        bad.write_bytes(b"\xff\xfe\x00bad")
        with self.assertRaises(DatasetError):
            load_dataset(PlannerConfig(csv_path=str(bad), encoding="utf-8"))

    def test_loading_does_not_modify_the_file(self):
        path = self.make_csv(line_rows(3))
        before = file_fingerprint(path)
        load_dataset(PlannerConfig(csv_path=path))
        self.assertEqual(before, file_fingerprint(path))
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["places.csv"])


class Config(unittest.TestCase):
    def test_validation(self):
        for kwargs in ({"csv_path": ""}, {"csv_path": "x", "column_overrides": {"bogus": "A"}},
                       {"csv_path": "x", "max_places_per_trip": 0}, {"csv_path": "x", "exact_ordering_max_stops": 20},
                       {"csv_path": "x", "long_leg_warning_km": -1}):
            with self.assertRaises(ConfigError, msg=kwargs):
                PlannerConfig(**kwargs)

    def test_from_dict_rejects_unknown_keys_and_roundtrips(self):
        with self.assertRaises(ConfigError):
            PlannerConfig.from_dict({"csv_path": "x", "api_key": "secret"})
        cfg = PlannerConfig.from_dict({"csv_path": "x"})
        self.assertEqual(PlannerConfig.from_dict(cfg.to_dict()), cfg)


if __name__ == "__main__":
    unittest.main()
