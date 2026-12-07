import json

import pytest

from helpers import categories_of, ids
from recommendation_engine import ValidationError
from recommendation_engine.scoring import interest_component


def profile_of(engine, **kwargs):
    return engine.create_profile(**kwargs)


def test_results_stay_within_requested_interest(engine):
    result = engine.recommend(profile_of(engine, interests=["cafes"]), top_k=10)
    assert result["status"] == "ok" and result["mode"] == "personalized"
    assert set(categories_of(result)) == {("كافيهات",)}
    assert ids(result)[0] == "cafe_a"


def test_weak_tag_matches_are_not_recommended(engine):
    result = engine.recommend(profile_of(engine, interests=["cafes"]), top_k=30)
    assert not any(r["place_id"].startswith("rest") for r in result["recommendations"])


def test_each_requested_interest_returns_matching_places(engine):
    expected = {
        "restaurants": {"مطاعم"}, "cafes": {"كافيهات"}, "parks": {"حدائق"},
        "history": {"اماكن أثرية", "متاحف", "مساجد و اماكن دينية"},
        "shopping": {"مولات"}, "entertainment": {"ملاهي"},
    }
    for interest, allowed in expected.items():
        result = engine.recommend(profile_of(engine, interests=[interest]), top_k=30)
        assert result["count"] > 0, interest
        for rec in result["recommendations"]:
            assert set(rec["categories"]) & allowed, (interest, rec["place_id"])
    for interest in ("nature", "family", "outdoor"):
        result = engine.recommend(profile_of(engine, interests=[interest]), top_k=30)
        assert result["count"] > 0
        assert all(r["matched_interests"] for r in result["recommendations"])


def test_places_matching_several_interests_rank_higher(engine):
    result = engine.recommend(profile_of(engine, interests=["parks", "nature", "outdoor", "family"]), top_k=5)
    assert ids(result)[0] == "park_a"
    assert len(result["recommendations"][0]["matched_interests"]) >= 3


def test_interest_weights_shift_the_order(engine):
    heavy_cafe = engine.recommend(profile_of(engine, interests={"cafes": 1.0, "history": 0.2}), top_k=3)
    heavy_history = engine.recommend(profile_of(engine, interests={"cafes": 0.2, "history": 1.0}), top_k=3)
    assert categories_of(heavy_cafe)[0] == ("كافيهات",)
    assert categories_of(heavy_history)[0] != ("كافيهات",)


def test_free_text_interests(engine):
    profile = engine.create_profile(text="I want coffee and some history")
    assert set(profile["interests"]) == {"cafes", "history"}
    explicit = engine.create_profile(text="coffee", interests={"cafes": 0.5})
    assert explicit["interests"]["cafes"] == 0.5


def test_rating_is_shrunk_by_review_count(engine):
    stats = engine.stats
    cafe_a, cafe_c = engine._by_id["cafe_a"], engine._by_id["cafe_c"]
    assert stats.quality(cafe_a) > stats.quality(cafe_c)
    result = engine.recommend(profile_of(engine, interests=["cafes"]), top_k=10)
    assert ids(result).index("cafe_a") < ids(result).index("cafe_c")


def test_missing_rating_is_reported_not_invented(engine):
    result = engine.recommend(profile_of(engine, interests=["cafes"]), top_k=10, language="en")
    cafe_d = next(r for r in result["recommendations"] if r["place_id"] == "cafe_d")
    assert cafe_d["rating"] is None and cafe_d["review_count"] is None
    assert "rating" in cafe_d["data_gaps"]
    assert "not available" in cafe_d["explanation"]
    assert not any(r["code"] == "rating" for r in cafe_d["reasons"])


def test_score_breakdown_is_exposed(engine):
    rec = engine.recommend(profile_of(engine, interests=["cafes"]), top_k=1)["recommendations"][0]
    breakdown = rec["score_breakdown"]
    assert {"interest", "quality", "popularity", "weights"} <= set(breakdown)
    assert abs(sum(breakdown["weights"].values()) - 1.0) < 1e-3
    assert 0 <= rec["score"] <= 1


def test_interest_component_math():
    assert interest_component({}, 1.0, 0.15) == 0.0
    assert interest_component({"a": 1.0}, 1.0, 0.15) == 1.0
    one = interest_component({"a": 0.6}, 1.0, 0.15)
    two = interest_component({"a": 0.6, "b": 0.5}, 1.0, 0.15)
    assert two > one and two <= 1.0
    assert interest_component({"a": 0.3}, 1.0, 0.15) < interest_component({"a": 1.0}, 1.0, 0.15)


def test_empty_preferences_give_cold_start_results(engine):
    for empty in (None, {}, engine.create_profile()):
        result = engine.recommend(empty, top_k=8)
        assert result["mode"] == "cold_start" and result["status"] == "ok"
        assert result["count"] == 8
        assert any(m["code"] == "cold_start" for m in result["messages"])
        assert all(r["matched_interests"] == [] for r in result["recommendations"])


def test_cold_start_is_spread_across_categories(engine):
    result = engine.recommend(None, top_k=8)
    assert len({c[0] for c in categories_of(result)}) >= 5


def test_cold_start_can_include_unmapped_categories_but_focus_never_does(engine):
    everything = engine.recommend(None, top_k=30)
    assert "misc_a" in ids(everything)
    focused = engine.recommend(engine.create_profile(interests=["parks"]), top_k=30)
    assert "misc_a" not in ids(focused)


def test_avoid_interest_and_category_are_hard_exclusions(engine):
    result = engine.recommend(engine.create_profile(avoid_interests=["shopping"]), top_k=30)
    assert not any(r["place_id"].startswith("mall") for r in result["recommendations"])
    result = engine.recommend(engine.create_profile(avoid_categories=["Parks"]), top_k=30)
    assert not any(r["place_id"].startswith("park") for r in result["recommendations"])
    assert result["excluded"]["avoided_category"] == 4


def test_interest_in_both_lists_avoid_wins(engine):
    profile = {"interests": ["shopping", "history"], "avoid_interests": ["shopping"]}
    result = engine.recommend(profile, top_k=30)
    assert not any(r["place_id"].startswith("mall") for r in result["recommendations"])
    assert any(c["code"] == "avoid_wins" for c in result["conflicts"])
    assert "shopping" not in result["profile_summary"]["interests"]
    assert result["mode"] == "personalized"


def test_update_preferences_latest_instruction_wins(engine):
    profile = engine.create_profile(interests=["shopping"])
    profile = engine.update_preferences(profile, add_avoid_interests=["shopping"])
    assert profile["interests"] == {} and profile["avoid_interests"] == ["shopping"]
    profile = engine.update_preferences(profile, add_interests=["shopping"])
    assert profile["interests"] == {"shopping": 1.0} and profile["avoid_interests"] == []


def test_conflict_between_interest_and_constraints_is_reported(engine):
    profile = engine.create_profile(
        interests=["history", "entertainment"], constraints={"strict_free_entry": True}
    )
    result = engine.recommend(profile, top_k=10)
    assert result["status"] == "ok"
    unsatisfied = [c for c in result["conflicts"] if c["code"] == "interest_unsatisfied"]
    assert [c["data"]["interest"] for c in unsatisfied] == ["entertainment"]
    assert all(r["place_id"] in {"mus_b", "arch_b"} for r in result["recommendations"])


def test_no_match_returns_clear_empty_result(engine):
    profile = engine.create_profile(interests=["entertainment"], constraints={"strict_free_entry": True})
    result = engine.recommend(profile, top_k=5, language="en")
    assert result["status"] == "no_results" and result["recommendations"] == []
    assert result["messages"][-1]["code"] == "no_match"


def test_unknown_interest_in_stored_profile_is_a_warning(engine):
    result = engine.recommend({"interests": ["history", "unicorns"]}, top_k=3)
    assert result["status"] == "ok"
    assert result["warnings"][0]["code"] == "unknown_interest"


def test_create_profile_rejects_unknown_interest_names(engine):
    with pytest.raises(ValidationError, match="Unknown interest"):
        engine.create_profile(interests=["histroy"])
    with pytest.raises(ValidationError):
        engine.create_profile(avoid_interests=["nope"])


def test_results_are_deterministic_and_json_serialisable(engine):
    profile = engine.create_profile(interests={"history": 1, "cafes": 0.5})
    first = engine.recommend(profile, top_k=8)
    second = engine.recommend(profile, top_k=8)
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_engine_is_stateless_between_users(engine):
    alice = engine.create_profile(interests=["history"])
    before = engine.recommend(alice, top_k=8)
    bob = engine.apply_feedback(engine.create_profile(interests=["cafes"]), "cafe_a", "dislike")
    engine.recommend(bob, top_k=8)
    after = engine.recommend(alice, top_k=8)
    assert before == after


def test_recommend_does_not_modify_the_profile(engine):
    import copy
    profile = engine.apply_feedback(engine.create_profile(interests=["history"]), "mus_a", "like")
    snapshot = copy.deepcopy(profile)
    engine.recommend(profile, top_k=5)
    assert profile == snapshot


def test_top_k_is_respected_and_validated(engine):
    assert engine.recommend(None, top_k=3)["count"] == 3
    for bad in (0, -1, 10_000, "5", 2.5, True):
        with pytest.raises(ValidationError):
            engine.recommend(None, top_k=bad)


def test_language_is_validated_and_applied(engine):
    ar = engine.recommend(engine.create_profile(interests=["cafes"]), top_k=1, language="ar")
    en = engine.recommend(engine.create_profile(interests=["cafes"]), top_k=1, language="en")
    assert "يتوافق" in ar["recommendations"][0]["explanation"]
    assert "Matches your interest" in en["recommendations"][0]["explanation"]
    assert ar["recommendations"][0]["name"] == "مكان cafe_a"
    assert en["recommendations"][0]["name"] == "Place cafe_a"
    with pytest.raises(ValidationError):
        engine.recommend(None, language="fr")
