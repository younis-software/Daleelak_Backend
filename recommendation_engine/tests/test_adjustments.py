import hashlib
from pathlib import Path

import pytest

from helpers import categories_of, ids
from recommendation_engine import RecommendationEngine, ValidationError
from recommendation_engine.geo import haversine_km
from recommendation_engine.models import FEE_FREE, FEE_UNKNOWN, FEE_USUALLY_NONE
from helpers import CENTER

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


class TestConfigurableDatasetPath:
    def test_no_csv_is_bundled_inside_the_component(self):
        csvs = [p for p in PACKAGE_ROOT.rglob("*.csv") if "__pycache__" not in p.parts and ".pytest_cache" not in p.parts]
        assert csvs == []

    def test_engine_works_with_any_path_and_leaves_csv_untouched(self, tmp_path, dataset_path):
        moved = tmp_path / "elsewhere" / "my_places.csv"
        moved.parent.mkdir()
        moved.write_bytes(Path(dataset_path).read_bytes())
        before = hashlib.sha256(moved.read_bytes()).hexdigest()
        engine = RecommendationEngine(dataset_path=str(moved))
        engine.recommend(engine.create_profile(interests=["parks"]), top_k=3)
        assert hashlib.sha256(moved.read_bytes()).hexdigest() == before
        assert sorted(p.name for p in moved.parent.iterdir()) == ["my_places.csv"]

    def test_missing_path_fails_with_clear_error(self, monkeypatch):
        from recommendation_engine import DatasetError, ENV_DATASET_PATH
        monkeypatch.delenv(ENV_DATASET_PATH, raising=False)
        with pytest.raises(DatasetError, match=ENV_DATASET_PATH):
            RecommendationEngine()

    def test_environment_variable_configures_the_path(self, monkeypatch, dataset_path):
        from recommendation_engine import ENV_DATASET_PATH
        monkeypatch.setenv(ENV_DATASET_PATH, dataset_path)
        assert RecommendationEngine().places


class TestDiversityNeverOverridesInterests:
    @pytest.mark.parametrize("strength", [0.0, 0.35, 1.0])
    def test_single_interest_stays_focused_at_any_diversity(self, engine, strength):
        result = engine.recommend(engine.create_profile(interests=["cafes"]), top_k=10, diversity=strength)
        assert set(categories_of(result)) == {("كافيهات",)}

    def test_single_interest_order_is_identical_with_and_without_diversity(self, engine):
        profile = engine.create_profile(interests=["history"])
        off = ids(engine.recommend(profile, top_k=10, diversity=0.0))
        on = ids(engine.recommend(profile, top_k=10, diversity=1.0))
        assert off == on

    def test_results_only_contain_places_matching_the_users_interests(self, engine):
        profile = engine.create_profile(interests={"cafes": 1.0, "parks": 0.5})
        result = engine.recommend(profile, top_k=30, diversity=1.0)
        assert {c[0] for c in categories_of(result)} <= {"كافيهات", "حدائق"}
        for rec in result["recommendations"]:
            assert rec["matched_interests"], rec["place_id"]

    def test_diversity_cannot_add_places_that_failed_the_filters(self, engine):
        profile = engine.create_profile(interests=["cafes"], avoid_categories=["كافيهات"])
        result = engine.recommend(profile, top_k=10, diversity=1.0)
        assert result["status"] == "no_results" and result["recommendations"] == []
        assert result["messages"][-1]["code"] == "no_match"
        assert result["mode"] == "personalized"

    def test_candidate_set_is_the_same_with_any_diversity(self, engine):
        profile = engine.create_profile(interests={"cafes": 1.0, "history": 0.3})
        pool_off = set(ids(engine.recommend(profile, top_k=100, diversity=0.0)))
        pool_on = set(ids(engine.recommend(profile, top_k=100, diversity=1.0)))
        assert pool_off == pool_on

    def test_a_dominant_interest_keeps_the_dominant_share(self, engine):
        profile = engine.create_profile(interests={"cafes": 1.0, "history": 0.1})
        top5 = engine.recommend(profile, top_k=5, diversity=1.0)
        assert categories_of(top5).count(("كافيهات",)) >= 4
        assert categories_of(top5)[0] == ("كافيهات",)

    def test_equal_interests_are_interleaved(self, engine):
        profile = engine.create_profile(interests={"cafes": 1.0, "parks": 1.0, "history": 1.0})
        result = engine.recommend(profile, top_k=9)
        first6 = {c[0] for c in categories_of(result)[:6]}
        assert {"كافيهات", "حدائق"} <= first6 and len(first6) >= 3

    def test_diversity_off_is_pure_score_order(self, engine):
        profile = engine.create_profile(interests={"cafes": 1.0, "parks": 1.0})
        result = engine.recommend(profile, top_k=10, diversity=0.0)
        scores = [r["score"] for r in result["recommendations"]]
        assert scores == sorted(scores, reverse=True)

    def test_invalid_diversity_value_is_rejected(self, engine):
        for bad in (-0.1, 1.5, "high", True):
            with pytest.raises(ValidationError):
                engine.recommend(None, diversity=bad)


class TestStrictRadius:
    PROFILE = {"interests": ["cafes"]}

    def test_every_result_is_inside_the_radius(self, engine, center):
        result = engine.recommend(self.PROFILE, top_k=30, location=center, radius_km=5)
        assert ids(result) == ["cafe_a", "cafe_d", "cafe_b", "cafe_e"]
        for rec in result["recommendations"]:
            place = engine._by_id[rec["place_id"]]
            assert haversine_km(*CENTER, place.latitude, place.longitude) <= 5
            assert rec["distance_km"] <= 5

    def test_place_outside_is_never_included_even_when_it_is_the_best_match(self, engine, center):
        result = engine.recommend(self.PROFILE, top_k=30, location=center, radius_km=5, diversity=1.0)
        assert "cafe_c" not in ids(result)
        assert result["excluded"]["outside_radius"] == 1

    def test_radius_boundary_is_exact(self, engine, center):
        inside = engine.recommend(self.PROFILE, top_k=30, location=center, radius_km=3.05)
        outside = engine.recommend(self.PROFILE, top_k=30, location=center, radius_km=2.95)
        assert "cafe_b" in ids(inside) and "cafe_b" not in ids(outside)

    def test_fewer_results_are_not_padded_with_outside_places(self, engine, center):
        result = engine.recommend(self.PROFILE, top_k=10, location=center, radius_km=5)
        assert result["count"] == 4
        assert any(m["code"] == "fewer_than_requested" for m in result["messages"])

    def test_nothing_in_radius_is_reported_explicitly(self, engine):
        far = {"lat": 29.5, "lon": 35.0}
        result = engine.recommend(self.PROFILE, top_k=5, location=far, radius_km=10, language="en")
        assert result["status"] == "no_results" and result["recommendations"] == []
        message = next(m for m in result["messages"] if m["code"] == "no_places_in_radius")
        assert "10" in message["text"]

    def test_places_in_radius_but_none_matching_is_reported_with_distance_hint(self, engine, center):
        result = engine.recommend({"interests": ["entertainment"]}, top_k=5, location=center, radius_km=4)
        assert result["status"] == "no_results" and result["count"] == 0
        codes = [m["code"] for m in result["messages"]]
        assert "no_match_in_radius" in codes
        hint = next(m for m in result["messages"] if m["code"] == "nearest_outside_radius")
        assert abs(float(hint["data"]["distance"]) - 5.0) < 0.1

    def test_arabic_no_results_message(self, engine):
        result = engine.recommend(None, location={"lat": 29.5, "lon": 35.0}, radius_km=1, language="ar")
        assert "لا توجد أماكن" in next(m["text"] for m in result["messages"] if m["code"] == "no_places_in_radius")

    def test_places_without_coordinates_are_excluded_when_a_radius_is_requested(self, engine, center):
        result = engine.recommend(None, top_k=100, location=center, radius_km=100)
        assert "misc_a" not in ids(result)
        assert result["excluded"]["missing_coordinates"] == 1

    def test_without_a_radius_a_location_only_affects_ranking(self, engine, center):
        near_first = engine.recommend(self.PROFILE, top_k=30, location=center)
        assert "cafe_c" in ids(near_first)
        assert ids(near_first).index("cafe_a") < ids(near_first).index("cafe_c")
        assert near_first["recommendations"][0]["distance_km"] is not None

    def test_reported_distance_matches_haversine(self, engine, center):
        rec = engine.recommend(self.PROFILE, top_k=1, location=center, radius_km=1)["recommendations"][0]
        assert rec["place_id"] == "cafe_a" and abs(rec["distance_km"] - 0.5) < 0.01

    def test_radius_filter_applies_in_cold_start_and_with_other_constraints(self, engine, center):
        profile = engine.create_profile(constraints={"free_entry_only": True})
        result = engine.recommend(profile, top_k=50, location=center, radius_km=3.5)
        assert result["count"] > 0
        assert all(r["distance_km"] <= 3.5 for r in result["recommendations"])

    @pytest.mark.parametrize("radius", [0, -3, float("nan"), float("inf"), "5", True])
    def test_invalid_radius_values_are_rejected(self, engine, center, radius):
        with pytest.raises(ValidationError):
            engine.recommend(None, location=center, radius_km=radius)

    def test_radius_without_location_is_an_error_not_silently_ignored(self, engine):
        with pytest.raises(ValidationError, match="requires a location"):
            engine.recommend(None, radius_km=5)

    @pytest.mark.parametrize("location", [{"lat": 100, "lon": 35}, {"lat": 31}, (1, 2, 3), "Amman", {"lat": "x", "lon": 1}])
    def test_invalid_locations_are_rejected(self, engine, location):
        with pytest.raises(ValidationError):
            engine.recommend(None, location=location)

    def test_location_accepts_pair_and_alternative_keys(self, engine):
        a = engine.recommend(None, top_k=3, location=CENTER, radius_km=5)
        b = engine.recommend(None, top_k=3, location={"latitude": CENTER[0], "longitude": CENTER[1]}, radius_km=5)
        assert ids(a) == ids(b)


class TestEntryFeeUsesTheFeeColumn:
    PRICE_LEVEL_1_WITHOUT_KNOWN_FREE_ENTRY = {"park_c", "park_d", "arch_a", "arch_c", "mosque_a"}

    def test_price_level_1_is_not_treated_as_free(self, engine):
        result = engine.recommend(engine.create_profile(constraints={"free_entry_only": True}), top_k=50)
        returned = set(ids(result))
        assert returned.isdisjoint(self.PRICE_LEVEL_1_WITHOUT_KNOWN_FREE_ENTRY)
        for pid in self.PRICE_LEVEL_1_WITHOUT_KNOWN_FREE_ENTRY:
            assert engine._by_id[pid].price_level == 1

    def test_free_entry_only_returns_only_places_the_fee_column_calls_free(self, engine):
        result = engine.recommend(engine.create_profile(constraints={"free_entry_only": True}), top_k=50)
        statuses = {r["entry_fee"]["status"] for r in result["recommendations"]}
        assert statuses <= {FEE_FREE, FEE_USUALLY_NONE}
        assert "park_a" in ids(result) and "mus_b" in ids(result)

    def test_strict_free_entry_requires_an_explicit_free_value(self, engine):
        result = engine.recommend(engine.create_profile(constraints={"strict_free_entry": True}), top_k=50)
        assert {r["entry_fee"]["status"] for r in result["recommendations"]} == {FEE_FREE}
        assert "cafe_a" not in ids(result)

    def test_unknown_fee_is_reported_as_unknown_in_output(self, engine):
        result = engine.recommend(engine.create_profile(interests=["parks"]), top_k=10, language="en")
        park_c = next(r for r in result["recommendations"] if r["place_id"] == "park_c")
        assert park_c["price_level"] == 1
        assert park_c["entry_fee"]["status"] == FEE_UNKNOWN and park_c["entry_fee"]["amount_jd"] is None
        assert "unknown" in park_c["entry_fee"]["text"].lower()
        assert "free" not in park_c["explanation"].lower()
        assert "entry_fee" in park_c["data_gaps"]
        ar = engine.recommend(engine.create_profile(interests=["parks"]), top_k=10, language="ar")
        ar_park_c = next(r for r in ar["recommendations"] if r["place_id"] == "park_c")
        assert "غير معروفة" in ar_park_c["explanation"] and "مجاني" not in ar_park_c["explanation"]

    def test_free_entry_wording_only_appears_for_free_status(self, engine):
        result = engine.recommend(None, top_k=100, language="en")
        for rec in result["recommendations"]:
            says_free = "free entry" in rec["explanation"].lower()
            assert says_free == (rec["entry_fee"]["status"] == FEE_FREE), rec["place_id"]

    def test_excluded_unknown_fees_are_counted_and_explained(self, engine):
        result = engine.recommend(engine.create_profile(constraints={"free_entry_only": True}), top_k=50)
        assert result["excluded"]["unknown_entry_fee"] == 10
        message = next(m for m in result["messages"] if m["code"] == "unknown_excluded")
        assert message["data"]["count"] == 10 and message["data"]["field_key"] == "entry_fee"

    def test_include_unknown_keeps_them_but_still_labels_them_unknown(self, engine):
        profile = engine.create_profile(constraints={"free_entry_only": True, "include_unknown": True})
        result = engine.recommend(profile, top_k=50)
        by_id = {r["place_id"]: r for r in result["recommendations"]}
        assert by_id["park_c"]["entry_fee"]["status"] == FEE_UNKNOWN
        assert "arch_c" not in by_id
        assert "unknown_entry_fee" not in result["excluded"]

    def test_max_entry_fee_uses_known_amounts_only(self, engine):
        result = engine.recommend(engine.create_profile(constraints={"max_entry_fee_jd": 2}), top_k=50)
        returned = set(ids(result))
        assert {"fun_a", "mus_a", "park_a"} <= returned
        assert "arch_c" not in returned
        assert "park_c" not in returned
        for rec in result["recommendations"]:
            amount = rec["entry_fee"]["amount_jd"]
            assert amount is None or amount <= 2

    def test_price_level_constraint_filters_by_tier_and_makes_no_fee_claims(self, engine):
        result = engine.recommend(engine.create_profile(constraints={"max_price_level": 1}), top_k=50, language="en")
        assert result["count"] > 0
        assert all(r["price_level"] == 1 for r in result["recommendations"])
        unknown = [r for r in result["recommendations"] if r["entry_fee"]["status"] == FEE_UNKNOWN]
        assert unknown, "tier-1 places with unknown fee must still be shown as unknown"
        assert all("free" not in r["explanation"].lower() for r in unknown)

    def test_fee_status_comes_from_get_place_too(self, engine):
        assert engine.get_place("park_d")["entry_fee"]["status"] == FEE_UNKNOWN
        assert engine.get_place("park_a")["entry_fee"]["status"] == FEE_FREE
