import hashlib
import math
import os
from pathlib import Path

import pandas as pd

from .text_utils import normalize_ar

COL_ID = "Place ID"
COL_NAME_AR = "الاسم بالعربي"
COL_NAME_EN = "الاسم بالإنجليزي"
COL_CATEGORY = "التصنيف"
COL_TAGS = "Tags"
COL_ADDRESS = "العنوان"
COL_LAT, COL_LON = "Latitude", "Longitude"
COL_PRICE = "مستوى السعر"
COL_RATING = "التقييم"
COL_RATING_COUNT = "عدد التقييمات"
COL_MAPS = "رابط خرائط جوجل"
REQUIRED_COLUMNS = [COL_ID, COL_NAME_AR, COL_CATEGORY]
DEFAULT_CSV_NAMES = ("amman_places_final_v4.csv", "amman_places_final_v3.csv")
DEFAULT_CSV_NAME = DEFAULT_CSV_NAMES[-1]


def default_csv_path():
    env = os.environ.get("DALEELAK_PLACES_CSV")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent
    for name in DEFAULT_CSV_NAMES:
        for base in (here.parent / "data", here.parent, Path.cwd() / "data", Path.cwd()):
            candidate = base / name
            if candidate.exists():
                return candidate
    raise FileNotFoundError(
        f"{DEFAULT_CSV_NAME} not found. Set DALEELAK_PLACES_CSV or pass a path to CsvPlacesRepository."
    )


def _clean(val):
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    if hasattr(val, "item") and not isinstance(val, str):
        try:
            return val.item()
        except Exception:
            pass
    return val


def _split(value, seps):
    if not isinstance(value, str):
        return []
    for s in seps[1:]:
        value = value.replace(s, seps[0])
    return [p.strip() for p in value.split(seps[0]) if p.strip()]


class CsvPlacesRepository:
    def __init__(self, path=None):
        self.path = Path(path) if path else default_csv_path()
        self._df = None
        self._version = None
        self.reload()

    def reload(self):
        raw = self.path.read_bytes()
        df = pd.read_csv(self.path)
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"places file is missing required columns: {missing}")
        df = df.dropna(subset=[COL_ID]).drop_duplicates(subset=[COL_ID], keep="first").reset_index(drop=True)
        for col in (COL_NAME_EN, COL_TAGS, COL_ADDRESS, COL_CATEGORY):
            if col not in df.columns:
                df[col] = ""
            df[col] = df[col].fillna("")
        df["categories"] = df[COL_CATEGORY].apply(lambda x: _split(x, [",", "،"]))
        df["tag_list"] = df[COL_TAGS].apply(lambda x: _split(x, ["،", ","]))
        df["lat"] = pd.to_numeric(df.get(COL_LAT), errors="coerce")
        df["lon"] = pd.to_numeric(df.get(COL_LON), errors="coerce")
        df["price"] = pd.to_numeric(df.get(COL_PRICE), errors="coerce")
        df["rating"] = pd.to_numeric(df.get(COL_RATING), errors="coerce")
        df["rating_count"] = pd.to_numeric(df.get(COL_RATING_COUNT), errors="coerce")
        df["name_norm"] = df[COL_NAME_AR].astype(str).apply(normalize_ar)
        self._df = df
        self._version = hashlib.sha1(raw).hexdigest()[:12]

    def version(self):
        return self._version

    def as_dataframe(self):
        return self._df

    def get(self, place_id):
        m = self._df[self._df[COL_ID] == place_id]
        return None if m.empty else self._row_to_place(m.iloc[0])

    def list(self, filters=None):
        df = self._df
        filters = filters or {}
        if filters.get("categories"):
            wanted = set(filters["categories"])
            df = df[df["categories"].apply(lambda c: bool(wanted & set(c)))]
        if filters.get("price_level"):
            df = df[df["price"] == filters["price_level"]]
        return [self._row_to_place(r) for _, r in df.iterrows()]

    def index_of(self, place_id):
        m = self._df.index[self._df[COL_ID] == place_id]
        return int(m[0]) if len(m) else None

    def summary(self, idx_or_row):
        row = self._df.iloc[idx_or_row] if isinstance(idx_or_row, int) else idx_or_row
        lat, lon = _clean(row["lat"]), _clean(row["lon"])
        return {
            "place_id": row[COL_ID],
            "name_ar": row[COL_NAME_AR],
            "name_en": _clean(row[COL_NAME_EN]) or None,
            "category": _clean(row[COL_CATEGORY]),
            "latitude": lat, "longitude": lon,
            "rating": _clean(row["rating"]),
            "rating_count": _clean(row["rating_count"]),
            "price_level": None if _clean(row["price"]) is None else int(row["price"]),
            "maps_link": _clean(row.get(COL_MAPS)),
        }

    @staticmethod
    def _row_to_place(row):
        return {k: _clean(v) for k, v in row.items() if k not in ("categories", "tag_list", "name_norm")} | {
            "categories": list(row["categories"]), "tags": list(row["tag_list"]),
        }
