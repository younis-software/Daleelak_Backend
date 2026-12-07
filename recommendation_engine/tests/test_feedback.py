import copy
import json

import pytest

from helpers import ids
from recommendation_engine import ValidationError
from recommendation_engine.feedback import derive_learned


def rank_of(result, place_id):
    order = ids(result)
    return order.index(place_id) if place_id in order else None


def test_like_returns_a_new_json_serialisable_profile(engine):
    profile = engine.create_profile(interests=["history"])
    snapshot = copy.deepcopy(profile)
    updated = engine.apply_feedback(profile, "mus_a", "like")
    assert profile == snapshot
    assert updated is not profile
    assert json.loads(json.dumps(updated)) == updated
    assert updated["feedback"]["events"] == [{"place_id": "mus_a", "action": "like"}]
    assert updated["learned"]["interests"]["history"] > 0
    assert updated["learned"]["categories"]["متاحف"] > 0


def test_feedback_works_from_an_empty_profile_without_any_database(engine):
    for start in (None, {}):
        updated = engine.apply_feedback(start, "cafe_a", "like")
        assert updated["feedback"]["events"][0]["place_id"] == "cafe_a"
    restored = json.loads(json.dumps(updated))
    assert engine.recommend(restored, top_k=3)["count"] == 3


def test_like_raises_similar_places(engine):
    base = engine.create_profile(interests=["cafes", "history"])
    before = engine.recommend(base, top_k=10)
    after = engine.recommend(engine.apply_feedback(base, "mus_a", "like"), top_k=10)
    assert rank_of(after, "mus_c") < rank_of(before, "mus_c")
    assert any(r["code"] == "feedback_boost" for rec in after["recommendations"] if rec["place_id"] == "mus_c" for r in rec["reasons"])


def test_dislike_lowers_similar_places_and_hides_the_place(engine):
    base = engine.create_profile(interests=["cafes", "history"])
    before = engine.recommend(base, top_k=10)
    disliked = engine.apply_feedback(base, "cafe_a", "dislike")
    after = engine.recommend(disliked, top_k=10)
    assert "cafe_a" not in ids(after)
    assert rank_of(after, "cafe_d") > rank_of(before, "cafe_d") - 1
    top3_categories = [tuple(r["categories"]) for r in after["recommendations"][:3]]
    assert ("كافيهات",) not in top3_categories
    assert any(r["code"] == "feedback_penalty" for rec in after["recommendations"] if rec["place_id"] == "cafe_d" for r in rec["reasons"])
    assert after["excluded"]["disliked"] == 1


def test_liked_places_are_not_repeated_unless_requested(engine):
    profile = engine.apply_feedback(engine.create_profile(interests=["parks"]), "park_a", "like")
    assert "park_a" not in ids(engine.recommend(profile, top_k=10))
    assert "park_a" in ids(engine.recommend(profile, top_k=10, include_liked=True))


def test_same_feedback_twice_is_idempotent(engine):
    once = engine.apply_feedback(None, "park_a", "like")
    twice = engine.apply_feedback(once, "park_a", "like")
    assert once == twice


def test_latest_action_on_a_place_wins(engine):
    profile = engine.apply_feedback(None, "park_a", "like")
    profile = engine.apply_feedback(profile, "park_a", "dislike")
    assert profile["feedback"]["events"] == [{"place_id": "park_a", "action": "dislike"}]
    assert profile["learned"]["categories"]["حدائق"] < 0
    assert "park_a" not in ids(engine.recommend(profile, top_k=50))


def test_clear_undoes_feedback_exactly(engine):
    base = engine.create_profile(interests=["history"])
    liked = engine.apply_feedback(base, "mus_a", "like")
    cleared = engine.apply_feedback(liked, "mus_a", "clear")
    assert cleared == base
    assert engine.apply_feedback(base, "never_seen", "clear") == base


def test_invalid_feedback_is_rejected(engine):
    with pytest.raises(ValidationError, match="Unknown place_id"):
        engine.apply_feedback(None, "does-not-exist", "like")
    for action in ("love", "", None, 5):
        with pytest.raises(ValidationError):
            engine.apply_feedback(None, "park_a", action)
    with pytest.raises(ValidationError):
        engine.apply_feedback(None, "", "like")


def test_recency_newer_feedback_weighs_more(engine, taxonomy_and_config=None):
    cfg, tax = engine.config, engine.taxonomy
    like_then_dislike = [{"place_id": "park_a", "action": "like"}, {"place_id": "park_b", "action": "dislike"}]
    dislike_then_like = [{"place_id": "park_b", "action": "dislike"}, {"place_id": "park_a", "action": "like"}]
    _, c1 = derive_learned(like_then_dislike, engine._by_id, tax, cfg)
    _, c2 = derive_learned(dislike_then_like, engine._by_id, tax, cfg)
    assert c1["حدائق"] < 0 < c2["حدائق"]


def test_feedback_for_places_missing_from_the_dataset_has_no_effect_and_warns(engine):
    profile = {"feedback": {"events": [{"place_id": "ghost", "action": "like"}]}}
    result = engine.recommend(profile, top_k=3)
    assert result["status"] == "ok"
    assert result["warnings"][0]["code"] == "feedback_unknown_place"
    assert result["profile_summary"]["interests"] == {}


def test_two_likes_promote_a_learned_interest_one_like_only_boosts(engine):
    one = engine.apply_feedback(None, "park_a", "like")
    r1 = engine.recommend(one, top_k=5)
    assert r1["mode"] == "cold_start"
    assert {v["role"] for v in r1["profile_summary"]["interests"].values()} == {"boost"}
    assert len({tuple(r["categories"]) for r in r1["recommendations"]}) > 1
    two = engine.apply_feedback(one, "park_b", "like")
    r2 = engine.recommend(two, top_k=5)
    assert r2["mode"] == "personalized"
    assert r2["profile_summary"]["interests"]["parks"]["role"] == "promoted"


def test_feedback_can_lower_but_never_remove_a_stated_interest(engine):
    profile = engine.create_profile(interests={"cafes": 0.4})
    for pid in ("cafe_a", "cafe_b", "cafe_c"):
        profile = engine.apply_feedback(profile, pid, "dislike")
    result = engine.recommend(profile, top_k=10)
    summary = result["profile_summary"]["interests"]["cafes"]
    assert summary["role"] == "stated" and summary["effective"] > 0
    assert any(c["code"] == "feedback_vs_interest" for c in result["conflicts"])
    assert set(ids(result)) == {"cafe_d", "cafe_e"}


def test_dislike_of_a_whole_interest_pushes_it_down_in_cold_start(engine):
    profile = None
    for pid in ("mall_a", "mall_b"):
        profile = engine.apply_feedback(profile, pid, "dislike")
    result = engine.recommend(profile, top_k=30)
    assert not any(r["place_id"].startswith("mall") for r in result["recommendations"])
    assert result["profile_summary"]["interests"]["shopping"]["role"] == "negative"


def test_summarize_profile(engine):
    profile = engine.apply_feedback(engine.create_profile(interests=["history"]), "mus_a", "like")
    summary = engine.summarize_profile(profile, language="en")
    assert summary["interests"]["history"]["role"] == "stated"
    assert summary["liked_count"] == 1 and summary["disliked_count"] == 0


def test_update_preferences_adds_removes_and_merges_constraints(engine):
    profile = engine.create_profile(interests={"history": 1.0}, constraints={"max_price_level": 2})
    snapshot = copy.deepcopy(profile)
    profile2 = engine.update_preferences(
        profile, add_interests={"cafes": 0.5}, remove_interests=["history"],
        add_avoid_categories=["Malls"], constraints={"max_price_level": None, "free_entry_only": True},
    )
    assert profile == snapshot
    assert profile2["interests"] == {"cafes": 0.5}
    assert profile2["avoid_categories"] == ["مولات"]
    assert profile2["constraints"]["max_price_level"] is None
    assert profile2["constraints"]["free_entry_only"] is True
    restored = engine.update_preferences(profile2, remove_avoid_categories=["مولات"])
    assert restored["avoid_categories"] == []


def test_update_preferences_validates_names(engine):
    with pytest.raises(ValidationError):
        engine.update_preferences(None, add_interests=["nope"])
    with pytest.raises(ValidationError):
        engine.update_preferences(None, add_avoid_categories=["nope"])
    with pytest.raises(ValidationError):
        engine.update_preferences(None, constraints="cheap")


def test_updates_keep_feedback_history(engine):
    profile = engine.apply_feedback(engine.create_profile(interests=["history"]), "mus_a", "like")
    profile = engine.update_preferences(profile, add_interests=["cafes"])
    assert profile["feedback"]["events"] == [{"place_id": "mus_a", "action": "like"}]
    assert profile["learned"]["interests"]["history"] > 0
