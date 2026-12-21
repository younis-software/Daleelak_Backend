import hashlib
import os
from pathlib import Path

import pytest

from helpers import ids
from recommendation_engine import ENV_DATASET_PATH, RecommendationEngine
from recommendation_engine.geo import haversine_km
from recommendation_engine.models import FEE_FREE, FEE_UNKNOWN, FEE_USUALLY_NONE

REAL = os.environ.get(ENV_DATASET_PATH)
pytestmark = pytest.mark.skipif(
    not REAL or not Path(REAL).is_file(),
    reason=f"set {ENV_DATASET_PATH} to the real CSV to run these tests",
)

DOWNTOWN = {"lat": 31.9539, "lon": 35.9106}


@pytest.fixture(scope="module")
def real_engine():
    return RecommendationEngine(dataset_path=REAL)


def test_real_dataset_loads_cleanly(real_engine):
    info = real_engine.dataset_info()
    assert info["loaded"] == info["total_rows"] and info["skipped"] == []
    assert len(info["categories"]) == 14
    assert info["missing_counts"].get("coordinates", 0) == 0


@pytest.mark.parametrize("interest", [
    "restaurants", "cafes", "parks", "nature", "entertainment", "history",
    "shopping", "family", "outdoor",
])
def test_every_requested_interest_works_on_real_data(real_engine, interest):
    result = real_engine.recommend(real_engine.create_profile(interests=[interest]), top_k=10, language="en")
    assert result["status"] == "ok" and result["count"] == 10
    for rec in result["recommendations"]:
        assert rec["matched_interests"][0]["interest"] == interest or any(
            m["interest"] == interest for m in rec["matched_interests"]
        )
        assert rec["explanation"]


def test_real_radius_is_strict(real_engine):
    result = real_engine.recommend(real_engine.create_profile(interests=["cafes"]), top_k=50,
                                   location=DOWNTOWN, radius_km=3)
    assert result["count"] > 0
    for rec in result["recommendations"]:
        assert haversine_km(DOWNTOWN["lat"], DOWNTOWN["lon"], rec["latitude"], rec["longitude"]) <= 3
    empty = real_engine.recommend(None, location={"lat": 0.0, "lon": 0.0}, radius_km=50)
    assert empty["status"] == "no_results"


def test_real_unknown_entry_fee_is_never_free(real_engine):
    result = real_engine.recommend(real_engine.create_profile(constraints={"free_entry_only": True}), top_k=200)
    assert result["count"] > 0
    assert {r["entry_fee"]["status"] for r in result["recommendations"]} <= {FEE_FREE, FEE_USUALLY_NONE}
    everything = real_engine.recommend(None, top_k=200, language="en")
    unknown = [r for r in everything["recommendations"] if r["entry_fee"]["status"] == FEE_UNKNOWN]
    assert unknown
    assert all("free entry" not in r["explanation"].lower() for r in unknown)


def test_real_price_level_one_does_not_imply_free(real_engine):
    tier1_not_free = [
        p for p in real_engine.places
        if p.price_level == 1 and p.entry_fee.status not in (FEE_FREE, FEE_USUALLY_NONE)
    ]
    assert tier1_not_free, "dataset should contain tier-1 places that are not known to be free"
    result = real_engine.recommend(real_engine.create_profile(constraints={"free_entry_only": True}), top_k=200)
    assert not {p.place_id for p in tier1_not_free} & set(ids(result))


def test_real_focus_and_feedback_flow(real_engine):
    profile = real_engine.create_profile(interests={"history": 1.0, "cafes": 0.4})
    first = real_engine.recommend(profile, top_k=5)
    top = first["recommendations"][0]["place_id"]
    profile = real_engine.apply_feedback(profile, top, "dislike")
    second = real_engine.recommend(profile, top_k=5)
    assert top not in ids(second)
    assert all(r["matched_interests"] for r in second["recommendations"])


def test_real_csv_is_unchanged_by_everything_above():
    before = hashlib.sha256(Path(REAL).read_bytes()).hexdigest()
    engine = RecommendationEngine(dataset_path=REAL)
    engine.recommend(engine.create_profile(interests=["parks"]))
    assert hashlib.sha256(Path(REAL).read_bytes()).hexdigest() == before
