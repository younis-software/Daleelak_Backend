import shutil

import pandas as pd

from search_engine.repository import CsvPlacesRepository


def test_loads_real_data_without_modifying_it(repo, csv_path):
    df = repo.as_dataframe()
    raw = pd.read_csv(csv_path)
    assert len(df) == len(raw) == 219
    assert df["Place ID"].is_unique
    assert list(df["الاسم بالعربي"]) == list(raw["الاسم بالعربي"])


def test_get_and_list(repo):
    pid = repo.as_dataframe().at[0, "Place ID"]
    place = repo.get(pid)
    assert place["Place ID"] == pid and isinstance(place["categories"], list)
    assert repo.get("does-not-exist") is None
    gardens = repo.list({"categories": ["حدائق"]})
    assert gardens and all("حدائق" in p["categories"] for p in gardens)


def test_summary_matches_legacy_keys(repo):
    s = repo.summary(0)
    assert set(s) == {"place_id", "name_ar", "name_en", "category", "latitude", "longitude",
                      "rating", "rating_count", "price_level", "maps_link"}
    assert isinstance(s["price_level"], int) and isinstance(s["latitude"], float)


def test_version_changes_when_content_changes(tmp_path, csv_path):
    p = tmp_path / "p.csv"
    shutil.copy(csv_path, p)
    r = CsvPlacesRepository(p)
    v1 = r.version()
    r.reload()
    assert r.version() == v1
    pd.read_csv(p).iloc[:-1].to_csv(p, index=False)
    r.reload()
    assert r.version() != v1 and len(r.as_dataframe()) == 218
