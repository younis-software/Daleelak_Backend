import io
import json
import unittest

from trip_planner.cli import main

from .helpers import TempDirCase, cache_key, file_fingerprint, line_rows


class Cli(TempDirCase):
    def setUp(self):
        super().setUp()
        self.csv = self.make_csv(line_rows(4))
        self.req = self.tmp / "req.json"
        self.req.write_text(json.dumps({"place_ids": ["P0", "P1"]}), encoding="utf-8")

    def run_cli(self, *args, stdin=None):
        out = io.StringIO()
        code = main(list(args), stdin=io.StringIO(stdin) if stdin is not None else None, stdout=out)
        return code, out.getvalue()

    def test_plan_to_stdout(self):
        code, text = self.run_cli("--csv", self.csv, "--request", str(self.req))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text)["status"], "ok")

    def test_plan_from_stdin_and_out_file(self):
        out = self.tmp / "result.json"
        code, text = self.run_cli("--csv", self.csv, "--request", "-", "--out", str(out), stdin='{"place_ids": ["P1"]}')
        self.assertEqual((code, text), (0, ""))
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["summary"]["num_places"], 1)

    def test_invalid_request_returns_exit_code_2_with_json_error(self):
        code, text = self.run_cli("--csv", self.csv, "--request", "-", stdin="{}")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(text)["status"], "error")

    def test_validate_mode_reports_dataset_and_cache(self):
        cache = self.make_cache({cache_key((31.90, 35.90), (31.91, 35.90)): {"km": 1.5, "minutes": 3}})
        before = file_fingerprint(cache)
        code, text = self.run_cli("--csv", self.csv, "--road-cache", cache, "--validate")
        data = json.loads(text)
        self.assertEqual((code, data["dataset"]["rows_loaded"], data["road_cache"]["entries_matching_dataset_places"]), (0, 4, 1))
        self.assertEqual(before, file_fingerprint(cache))

    def test_validate_with_bad_csv(self):
        code, text = self.run_cli("--csv", str(self.tmp / "nope.csv"), "--validate")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(text)["errors"][0]["code"], "dataset_error")

    def test_missing_request_argument_and_unreadable_request(self):
        self.assertEqual(self.run_cli("--csv", self.csv)[0], 2)
        self.assertEqual(self.run_cli("--csv", self.csv, "--request", str(self.tmp / "none.json"))[0], 2)

    def test_arabic_is_not_escaped(self):
        self.req.write_text(json.dumps({"filters": {"categories": ["كافيهات"]}, "limit": 1}), encoding="utf-8")
        _, text = self.run_cli("--csv", self.csv, "--request", str(self.req))
        self.assertIn("مكان", text)


if __name__ == "__main__":
    unittest.main()
