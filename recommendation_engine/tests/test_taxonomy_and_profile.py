import copy
import json

import pytest

from recommendation_engine import ConfigError, Taxonomy, ValidationError
from recommendation_engine.profile import (
    MAX_EVENTS, Constraints, UserProfile, conflicts_in_profile,
)

REQUESTED_INTERESTS = [
    "restaurants", "cafes", "parks", "nature", "entertainment",
    "history", "shopping", "family", "outdoor",
]


@pytest.fixture(scope="module")
def taxonomy():
    return Taxonomy.load()


def place_of(engine, place_id):
    return engine._by_id[place_id]


def test_all_requested_interests_are_supported(taxonomy):
    for interest in REQUESTED_INTERESTS:
        assert interest in taxonomy.interests


def test_every_dataset_category_and_tag_is_mapped_to_some_interest(taxonomy):
    mapped_categories = {c for i in taxonomy.interests.values() for c in i.categories}
    mapped_tags = {t for i in taxonomy.interests.values() for t in i.tags}
    for category in taxonomy._category_labels:
        assert category in mapped_categories, category
    assert "جلسات خارجية" in mapped_tags and "تسوق" in mapped_tags


def test_match_uses_category_and_tag_evidence(engine, taxonomy):
    park = taxonomy.match(place_of(engine, "park_a"))
    assert park["parks"].score == 1.0 and park["parks"].via_type == "category"
    assert park["outdoor"].via_value in ("حدائق", "جلسات خارجية")
    assert park["family"].via_type == "tag" and park["family"].score == 0.8
    museum = taxonomy.match(place_of(engine, "mus_a"))
    assert museum["history"].score == 0.9 and "restaurants" not in museum


def test_weak_tag_match_is_below_default_threshold(engine, taxonomy):
    cafe = taxonomy.match(place_of(engine, "cafe_a"))
    assert cafe["restaurants"].score == 0.3


def test_resolve_interest_accepts_ids_and_arabic_and_english_labels(taxonomy):
    assert taxonomy.resolve_interest("history") == "history"
    assert taxonomy.resolve_interest("History") == "history"
    assert taxonomy.resolve_interest("التاريخ") == "history"
    assert taxonomy.resolve_interest("تاريخ") == "history"
    assert taxonomy.resolve_interest("Family activities") == "family"
    assert taxonomy.resolve_interest("nonsense") is None
    assert taxonomy.resolve_interest(5) is None


def test_resolve_category(taxonomy):
    assert taxonomy.resolve_category("مولات") == "مولات"
    assert taxonomy.resolve_category("Malls") == "مولات"
    assert taxonomy.resolve_category("unknown thing") is None


def test_parse_text_arabic_and_english(taxonomy):
    assert {"cafes", "history", "family"} <= set(taxonomy.parse_text("بدي أروح على كافيه وأماكن أثرية مع العائلة"))
    assert {"parks", "culture", "family"} <= set(taxonomy.parse_text("family trip with museums and parks"))
    assert "shopping" in taxonomy.parse_text("والمولات")
    assert taxonomy.parse_text("") == [] and taxonomy.parse_text(None) == []


def test_parse_text_arabic_museums_and_adjectives(taxonomy):
    assert set(taxonomy.parse_text("بحب القهوة والمتاحف والأماكن التاريخية")) == {"cafes", "culture", "history"}
    assert "culture" in taxonomy.parse_text("متحف")
    assert "history" in taxonomy.parse_text("أماكن تراثية")
    assert "culture" not in taxonomy.parse_text("فندق")


def test_parse_text_has_no_substring_false_positives(taxonomy):
    assert "parks" not in taxonomy.parse_text("parking is hard")
    assert "shopping" not in taxonomy.parse_text("مولود جديد")


def test_invalid_taxonomies_are_rejected(tmp_path):
    with pytest.raises(ConfigError):
        Taxonomy({})
    base = {"interests": {"x": {"label": {"ar": "س", "en": "x"}, "categories": {"c": 1.5}}}}
    with pytest.raises(ConfigError, match="weight"):
        Taxonomy(base)
    base["interests"]["x"]["categories"] = {}
    with pytest.raises(ConfigError, match="no categories or tags"):
        Taxonomy(base)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError):
        Taxonomy.load(str(bad))
    with pytest.raises(ConfigError):
        Taxonomy.load(str(tmp_path / "missing.json"))


def test_custom_taxonomy_path_is_used(tmp_path, dataset_path):
    custom = {
        "interests": {
            "coffee_only": {"label": {"ar": "قهوة", "en": "Coffee"}, "categories": {"كافيهات": 1.0}}
        }
    }
    path = tmp_path / "t.json"
    path.write_text(json.dumps(custom, ensure_ascii=False), encoding="utf-8")
    from recommendation_engine import RecommendationEngine
    engine = RecommendationEngine(dataset_path=dataset_path, taxonomy_path=str(path))
    assert engine.taxonomy.interest_ids == ["coffee_only"]
    result = engine.recommend(engine.create_profile(interests=["Coffee"]), top_k=3)
    assert all(r["categories"] == ["كافيهات"] for r in result["recommendations"])


def test_empty_and_none_profiles_are_valid(taxonomy):
    for raw in (None, {}):
        profile, warnings = UserProfile.from_dict(raw, taxonomy)
        assert profile.interests == {} and warnings == []


def test_interests_as_list_or_weighted_dict(taxonomy):
    a, _ = UserProfile.from_dict({"interests": ["History", "cafes"]}, taxonomy)
    assert a.interests == {"history": 1.0, "cafes": 1.0}
    b, _ = UserProfile.from_dict({"interests": {"history": 0.4}}, taxonomy)
    assert b.interests == {"history": 0.4}


def test_unknown_interests_warn_and_are_ignored(taxonomy):
    profile, warnings = UserProfile.from_dict({"interests": ["history", "unicorns"]}, taxonomy)
    assert profile.interests == {"history": 1.0}
    assert warnings == [{"code": "unknown_interest", "value": "unicorns"}]


def test_weights_are_clipped_and_zero_means_absent(taxonomy):
    profile, warnings = UserProfile.from_dict({"interests": {"history": 3, "cafes": 0}}, taxonomy)
    assert profile.interests == {"history": 1.0}
    assert warnings[0]["code"] == "weight_clipped"


@pytest.mark.parametrize("bad", [
    {"interests": 5},
    {"interests": {"history": "high"}},
    {"interests": {"history": float("nan")}},
    {"avoid_interests": "history"},
    {"avoid_categories": [3]},
    {"constraints": []},
    {"constraints": {"max_price_level": 0}},
    {"constraints": {"max_entry_fee_jd": -1}},
    {"constraints": {"free_entry_only": "yes"}},
    {"constraints": {"surprise": 1}},
    {"feedback": {"events": [{"place_id": "a", "action": "love"}]}},
    {"feedback": []},
    {"version": 99},
])
def test_invalid_profiles_raise(taxonomy, bad):
    with pytest.raises(ValidationError):
        UserProfile.from_dict(bad, taxonomy)
    with pytest.raises(ValidationError):
        UserProfile.from_dict("not a dict", taxonomy)


def test_profile_is_not_mutated_and_round_trips_through_json(taxonomy):
    raw = {
        "interests": {"history": 0.8},
        "avoid_interests": ["shopping"],
        "constraints": {"free_entry_only": True},
        "feedback": {"events": [{"place_id": "p1", "action": "like"}]},
    }
    snapshot = copy.deepcopy(raw)
    profile, _ = UserProfile.from_dict(raw, taxonomy)
    assert raw == snapshot
    dumped = json.loads(json.dumps(profile.to_dict()))
    again, _ = UserProfile.from_dict(dumped, taxonomy)
    assert again.to_dict() == profile.to_dict()


def test_latest_feedback_per_place_wins_and_events_are_capped(taxonomy):
    events = [{"place_id": "a", "action": "like"}, {"place_id": "b", "action": "like"}, {"place_id": "a", "action": "dislike"}]
    profile, _ = UserProfile.from_dict({"feedback": {"events": events}}, taxonomy)
    assert profile.events == [{"place_id": "b", "action": "like"}, {"place_id": "a", "action": "dislike"}]
    many = [{"place_id": f"p{i}", "action": "like"} for i in range(MAX_EVENTS + 25)]
    capped, _ = UserProfile.from_dict({"feedback": {"events": many}}, taxonomy)
    assert len(capped.events) == MAX_EVENTS and capped.events[-1]["place_id"] == f"p{MAX_EVENTS + 24}"


def test_constraints_defaults_and_strict_implies_free():
    assert Constraints.from_dict(None).to_dict() == {
        "max_price_level": None, "free_entry_only": False, "strict_free_entry": False,
        "max_entry_fee_jd": None, "include_unknown": False,
    }
    assert Constraints.from_dict({"strict_free_entry": True}).free_entry_only is True


def test_static_conflicts_are_detected(taxonomy):
    profile, _ = UserProfile.from_dict(
        {"interests": ["history", "shopping"], "avoid_interests": ["shopping"],
         "constraints": {"free_entry_only": True, "max_entry_fee_jd": 3}},
        taxonomy,
    )
    codes = {c["code"] for c in conflicts_in_profile(profile, taxonomy)}
    assert codes == {"avoid_wins", "free_overrides_max_fee"}
