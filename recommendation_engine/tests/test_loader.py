import hashlib

import pytest

from helpers import COLUMNS, make_row, standard_rows, write_csv
from recommendation_engine.errors import DatasetError
from recommendation_engine.loader import (
    ENV_DATASET_PATH, load_places, parse_entry_fee, resolve_dataset_path,
)
from recommendation_engine.models import FEE_FREE, FEE_PAID, FEE_UNKNOWN, FEE_USUALLY_NONE


def by_id(places):
    return {p.place_id: p for p in places}


def test_loads_all_rows_and_fields(dataset_path):
    places, report = load_places(dataset_path)
    assert report.total_rows == report.loaded == len(places) == len(standard_rows())
    cafe = by_id(places)["cafe_a"]
    assert cafe.categories == ("كافيهات",)
    assert cafe.tags == ("سهرة", "جلسات شبابية وعائلية", "أكل وشرب")
    assert cafe.rating == 4.8 and cafe.review_count == 3000
    assert cafe.has_coordinates


def test_missing_values_stay_missing_not_invented(dataset_path):
    places = by_id(load_places(dataset_path)[0])
    cafe_d = places["cafe_d"]
    assert cafe_d.rating is None and cafe_d.review_count is None
    assert cafe_d.hours.any_known is False
    misc = places["misc_a"]
    assert misc.latitude is None and misc.longitude is None and misc.tags == ()


def test_entry_fee_statuses():
    assert parse_entry_fee("مجاني").status == FEE_FREE
    assert parse_entry_fee("لا يوجد عادةً").status == FEE_USUALLY_NONE
    assert parse_entry_fee("لا يوجد عادة").status == FEE_USUALLY_NONE
    paid = parse_entry_fee("2")
    assert paid.status == FEE_PAID and paid.amount_jd == 2.0
    assert parse_entry_fee("2.5 دينار").amount_jd == 2.5
    assert parse_entry_fee("٣").amount_jd == 3.0


@pytest.mark.parametrize("raw", ["غير معروف", "", None, "   ", "nan", "something odd"])
def test_unknown_or_unrecognised_fee_is_never_free(raw):
    fee = parse_entry_fee(raw)
    assert fee.status == FEE_UNKNOWN
    assert fee.amount_jd is None


def test_price_level_is_kept_separately_from_entry_fee(dataset_path):
    places = by_id(load_places(dataset_path)[0])
    assert places["park_c"].price_level == 1
    assert places["park_c"].entry_fee.status == FEE_UNKNOWN
    assert places["arch_c"].price_level == 1
    assert places["arch_c"].entry_fee.status == FEE_PAID


def test_duplicate_place_ids_are_skipped_and_reported(tmp_path):
    rows = [make_row("x", "حدائق"), make_row("x", "كافيهات"), make_row("y", "حدائق")]
    places, report = load_places(str(write_csv(tmp_path / "d.csv", rows)))
    assert [p.place_id for p in places] == ["x", "y"]
    assert report.duplicate_ids == ["x"]
    assert places[0].categories == ("حدائق",)


def test_rows_without_id_or_names_are_skipped(tmp_path):
    no_id = make_row("", "حدائق")
    no_name = make_row("z", "حدائق", name_ar="", name_en="")
    ok = make_row("ok", "حدائق")
    places, report = load_places(str(write_csv(tmp_path / "d.csv", [no_id, no_name, ok])))
    assert [p.place_id for p in places] == ["ok"]
    assert {s["reason"] for s in report.skipped} == {"missing Place ID", "missing both names"}


def test_invalid_numbers_become_missing(tmp_path):
    row = make_row("bad", "حدائق", rating="9.5", reviews="-4")
    row["Latitude"], row["Longitude"] = "95", "35"
    place = load_places(str(write_csv(tmp_path / "d.csv", [row])))[0][0]
    assert place.rating is None and place.review_count is None
    assert not place.has_coordinates


def test_utf8_bom_and_arabic_digits(tmp_path):
    row = make_row("a", "حدائق", rating="٤٫٥".replace("٫", "."), reviews="١٢٠٠")
    path = write_csv(tmp_path / "bom.csv", [row], bom=True)
    place = load_places(str(path))[0][0]
    assert place.rating == 4.5 and place.review_count == 1200


def test_multi_category_places(tmp_path):
    row = make_row("m", "اماكن أثرية, شوارع ومناطق سياحية")
    place = load_places(str(write_csv(tmp_path / "m.csv", [row])))[0][0]
    assert place.categories == ("اماكن أثرية", "شوارع ومناطق سياحية")


def test_missing_required_columns_raise(tmp_path):
    columns = [c for c in COLUMNS if c != "التصنيف"]
    path = write_csv(tmp_path / "x.csv", [make_row("a", "حدائق")], columns=columns)
    with pytest.raises(DatasetError, match="required columns"):
        load_places(str(path))


def test_empty_dataset_raises(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text(",".join(COLUMNS) + "\n", encoding="utf-8")
    with pytest.raises(DatasetError):
        load_places(str(path))


def test_missing_file_and_no_path(monkeypatch):
    monkeypatch.delenv(ENV_DATASET_PATH, raising=False)
    with pytest.raises(DatasetError, match="No dataset path"):
        resolve_dataset_path(None)
    with pytest.raises(DatasetError, match="not found"):
        resolve_dataset_path("/definitely/not/here.csv")


def test_path_can_come_from_environment(monkeypatch, dataset_path):
    monkeypatch.setenv(ENV_DATASET_PATH, dataset_path)
    places, _ = load_places(None)
    assert places


def test_explicit_argument_beats_environment(monkeypatch, dataset_path):
    monkeypatch.setenv(ENV_DATASET_PATH, "/nonexistent.csv")
    assert load_places(dataset_path)[0]


def test_loading_never_modifies_the_csv(dataset_path):
    def digest():
        with open(dataset_path, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()

    before = digest()
    load_places(dataset_path)
    from recommendation_engine import RecommendationEngine
    engine = RecommendationEngine(dataset_path=dataset_path)
    engine.recommend(engine.create_profile(interests=["history"]), top_k=3)
    assert digest() == before


def test_dataset_info_reports_gaps(engine):
    info = engine.dataset_info()
    assert info["loaded"] == len(standard_rows())
    assert info["missing_counts"]["coordinates"] == 1
    assert "كافيهات" in info["categories"]
