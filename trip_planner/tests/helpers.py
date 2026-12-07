import csv
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from trip_planner import PlannerConfig, TripPlanner
from trip_planner.config import DEFAULT_COLUMNS


def default_row(pid, **fields):
    row = {k: "" for k in DEFAULT_COLUMNS}
    row.update(
        {"place_id": pid, "name_ar": f"مكان {pid}", "name_en": f"Test {pid}", "category": "كافيهات",
         "latitude": "31.9", "longitude": "35.9"}
    )
    row.update(fields)
    return row


def line_rows(n, **common):
    return [default_row(f"P{i}", latitude=f"{31.90 + 0.01 * i:.5f}", longitude="35.90000", **common) for i in range(n)]


def write_csv(path, rows, columns=None, encoding="utf-8-sig", extra_headers=("Description",)):
    columns = columns or dict(DEFAULT_COLUMNS)
    headers = [columns[k] for k in DEFAULT_COLUMNS] + list(extra_headers)
    with open(path, "w", newline="", encoding=encoding) as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        for r in rows:
            writer.writerow([r.get(k, "") for k in DEFAULT_COLUMNS] + [""] * len(extra_headers))


def file_fingerprint(path):
    with open(path, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    st = os.stat(path)
    return digest, st.st_mtime_ns, st.st_size


def cache_key(a, b):
    return f"{a[0]:.5f},{a[1]:.5f}>{b[0]:.5f},{b[1]:.5f}"


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="trip_planner_test_")
        self.tmp = Path(self._tmp)
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)

    def make_csv(self, rows, name="places.csv", **kw):
        path = self.tmp / name
        write_csv(path, rows, **kw)
        return str(path)

    def make_cache(self, mapping, name="cache.json"):
        path = self.tmp / name
        path.write_text(json.dumps(mapping), encoding="utf-8")
        return str(path)

    def make_planner(self, rows, cache=None, **config_kwargs):
        cfg = dict(csv_path=self.make_csv(rows), **config_kwargs)
        if cache is not None:
            cfg["road_cache_path"] = self.make_cache(cache)
        return TripPlanner(PlannerConfig(**cfg))


def codes(items):
    return [i["code"] for i in items]
