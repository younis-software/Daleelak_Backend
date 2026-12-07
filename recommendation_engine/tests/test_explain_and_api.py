import json
import os
import re

import pytest

from helpers import ids
from recommendation_engine import ValidationError
from recommendation_engine.__main__ import main


def test_explanation_is_built_from_real_fields(engine):
    rec = engine.recommend(engine.create_profile(interests=["cafes"]), top_k=1, language="en")["recommendations"][0]
    assert rec["place_id"] == "cafe_a"
    text = rec["explanation"]
    assert "Cafes" in text and "category" in text.lower()
    assert "4.8/5" in text and "3,000" in text
    assert "No entry fee usually" in text
    codes = [r["code"] for r in rec["reasons"]]
    assert codes[:3] == ["interest_match", "rating", "entry_fee"]
    assert rec["matched_interests"][0]["via"] == {"type": "category", "value": "كافيهات"}


def test_reasons_never_mention_distance_or_hours_unless_requested(engine, center):
    plain = engine.recommend(engine.create_profile(interests=["cafes"]), top_k=2)
    for rec in plain["recommendations"]:
        assert not {"distance", "open", "open_unknown"} & {r["code"] for r in rec["reasons"]}
        assert rec["distance_km"] is None and "open_at_requested_time" not in rec
    located = engine.recommend(engine.create_profile(interests=["cafes"]), top_k=1, location=center, radius_km=2, language="en")
    reason = next(r for r in located["recommendations"][0]["reasons"] if r["code"] == "distance")
    assert "within your 2 km radius" in reason["text"]


def test_tag_based_match_names_the_tag(engine):
    rec = next(r for r in engine.recommend(engine.create_profile(interests=["family"]), top_k=30, language="en")["recommendations"]
               if r["place_id"] == "mall_a")
    assert "(tag: family)" in rec["explanation"]


def test_cold_start_places_explain_why(engine):
    rec = engine.recommend(None, top_k=1, language="en")["recommendations"][0]
    assert rec["reasons"][0]["code"] == "cold_start"


def test_at_most_three_interest_reasons_per_place(engine):
    rec = engine.recommend(engine.create_profile(interests=["parks", "nature", "outdoor", "family"]), top_k=1)["recommendations"][0]
    assert 1 <= sum(r["code"] == "interest_match" for r in rec["reasons"]) <= 3


WED_2330 = "2026-11-18T23:30"


def test_open_at_is_a_strict_filter(engine):
    result = engine.recommend(None, top_k=30, open_at=WED_2330, language="en")
    assert set(ids(result)) == {"cafe_a", "park_a", "cafe_e"}
    for rec in result["recommendations"]:
        assert rec["open_at_requested_time"] is True
        assert any(r["code"] == "open" for r in rec["reasons"])
    assert result["excluded"]["unknown_hours"] == 1
    assert result["filters"]["open_at"] == WED_2330


def test_unknown_hours_can_be_included_but_are_flagged(engine):
    profile = engine.create_profile(interests=["cafes"], constraints={"include_unknown": True})
    result = engine.recommend(profile, top_k=30, open_at=WED_2330, language="en")
    cafe_d = next(r for r in result["recommendations"] if r["place_id"] == "cafe_d")
    assert cafe_d["open_at_requested_time"] is None
    assert any(r["code"] == "open_unknown" for r in cafe_d["reasons"])


def test_closed_day_is_respected(engine):
    friday = engine.recommend(engine.create_profile(interests=["history"]), top_k=30, open_at="2026-11-20T12:00")
    assert "arch_a" not in ids(friday)
    wednesday = engine.recommend(engine.create_profile(interests=["history"]), top_k=30, open_at="2026-11-18T12:00")
    assert "arch_a" in ids(wednesday)
    rec = next(r for r in wednesday["recommendations"] if r["place_id"] == "arch_a")
    assert rec["hours_that_day"] == "9:00 ص – 5:00 م"


def test_overnight_hours_after_midnight(engine):
    result = engine.recommend(engine.create_profile(interests=["cafes"]), top_k=30, open_at="2026-11-19T01:30")
    assert ids(result) == ["cafe_e"]


def test_timezone_aware_open_at_is_converted_to_amman_time(engine):
    utc = engine.recommend(None, top_k=30, open_at="2026-11-18T20:30:00Z")
    local = engine.recommend(None, top_k=30, open_at=WED_2330)
    assert ids(utc) == ids(local)


def test_open_now_and_bad_open_at(engine):
    assert engine.recommend(None, top_k=3, open_at="now", language="en")["filters"]["open_at"] is not None
    for bad in ("tomorrow", 5, ["x"]):
        with pytest.raises(ValidationError):
            engine.recommend(None, open_at=bad)


def test_lookup_helpers(engine):
    assert engine.get_place("cafe_a", "en")["name_en"] == "Place cafe_a"
    with pytest.raises(ValidationError):
        engine.get_place("nope")
    interests = {i["id"] for i in engine.list_interests("en")}
    assert {"restaurants", "cafes", "parks", "nature", "entertainment", "history", "shopping", "family", "outdoor"} <= interests
    assert engine.list_interests("ar")[0]["label"]


def test_every_public_result_is_json_serialisable(engine, center):
    profile = engine.apply_feedback(engine.create_profile(interests=["history", "cafes"]), "mus_a", "like")
    outputs = [
        engine.recommend(profile, top_k=5, location=center, radius_km=5, open_at=WED_2330),
        engine.recommend(None),
        engine.summarize_profile(profile),
        engine.dataset_info(),
        engine.get_place("park_a"),
        profile,
    ]
    for value in outputs:
        json.dumps(value, allow_nan=False)


def test_result_contract(engine):
    result = engine.recommend(engine.create_profile(interests=["parks"]), top_k=2)
    assert {"status", "mode", "language", "requested", "count", "recommendations", "messages", "conflicts",
            "warnings", "filters", "excluded", "candidates_considered", "profile_summary"} <= set(result)
    rec = result["recommendations"][0]
    assert {"rank", "place_id", "name", "categories", "tags", "score", "score_breakdown", "matched_interests",
            "rating", "review_count", "price_level", "entry_fee", "latitude", "longitude", "maps_url",
            "reasons", "explanation", "data_gaps"} <= set(rec)
    assert [r["rank"] for r in result["recommendations"]] == [1, 2]


def test_engine_writes_no_files(engine, tmp_path, monkeypatch, dataset_path):
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    before = sorted(os.listdir(tmp_path))
    profile = engine.apply_feedback(engine.create_profile(interests=["history"]), "mus_a", "like")
    engine.recommend(profile, top_k=5)
    engine.update_preferences(profile, add_interests=["cafes"])
    assert os.listdir(work) == [] and sorted(os.listdir(tmp_path)) == before


def test_source_has_no_network_or_database_dependencies():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "recommendation_engine"
    banned = re.compile(r"^\s*(?:import|from)\s+(requests|urllib|http|socket|sqlite3|mysql|flask|django|fastapi|pymysql|sqlalchemy|numpy|pandas)\b", re.M)
    for path in root.glob("*.py"):
        assert not banned.search(path.read_text(encoding="utf-8")), path.name


def run_cli(capsys, monkeypatch, dataset_path, *args):
    monkeypatch.setenv("RECOMMENDATION_DATASET_PATH", dataset_path)
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_cli_text_output(capsys, monkeypatch, dataset_path):
    code, out, _ = run_cli(capsys, monkeypatch, dataset_path, "--interests", "cafes", "--top", "2", "--lang", "en")
    assert code == 0 and "1. Place cafe_a" in out and "Matches your interest in Cafes" in out


def test_cli_json_output_and_profile_round_trip(capsys, monkeypatch, dataset_path, tmp_path):
    saved = tmp_path / "profile.json"
    code, out, _ = run_cli(capsys, monkeypatch, dataset_path, "--interests", "history", "--like", "mus_a",
                           "--json", "--save-profile", str(saved), "--top", "3")
    assert code == 0 and json.loads(out)["status"] == "ok"
    profile = json.loads(saved.read_text(encoding="utf-8"))
    assert profile["feedback"]["events"][0]["place_id"] == "mus_a"
    code, out, _ = run_cli(capsys, monkeypatch, dataset_path, "--profile", str(saved), "--json")
    assert code == 0 and "mus_a" not in ids(json.loads(out))


def test_cli_radius_and_no_results_exit_code(capsys, monkeypatch, dataset_path):
    code, out, _ = run_cli(capsys, monkeypatch, dataset_path, "--lat", "29.5", "--lon", "35", "--radius", "5", "--lang", "en")
    assert code == 1 and "no places in the dataset within 5 km" in out.lower().replace("there are ", "")


def test_cli_errors(capsys, monkeypatch, dataset_path):
    code, _, err = run_cli(capsys, monkeypatch, dataset_path, "--radius", "5")
    assert code == 2 and "requires a location" in err
    code, _, err = run_cli(capsys, monkeypatch, dataset_path, "--lat", "31.9")
    assert code == 2
    code, _, err = run_cli(capsys, monkeypatch, dataset_path, "--interests", "nonsense")
    assert code == 2 and "Unknown interest" in err
    monkeypatch.delenv("RECOMMENDATION_DATASET_PATH")
    assert main(["--interests", "cafes"]) == 2


def test_cli_list_interests(capsys, monkeypatch, dataset_path):
    code, out, _ = run_cli(capsys, monkeypatch, dataset_path, "--list-interests", "--lang", "en")
    assert code == 0 and "history" in out and "Archaeological sites" in out
