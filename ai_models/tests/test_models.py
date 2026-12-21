import math
import os
from types import SimpleNamespace

import pytest

from ai_models import PlaceCategoryClassifier, QualityScorer, VisitAdvisor, ZoneModel, load_places
from ai_models.insights import build_insights
from trip_planner.hours import parse_place_hours

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CSV = os.path.join(ROOT, "amman_places_final_v3.csv")


def fake(pid, cat, rating=4.0, count=100, lat=31.95, lon=35.93, name_ar=None, name_en=None, tags=(), hours=None, address=None):
    p = SimpleNamespace(place_id=pid, categories=(cat,), rating=rating, rating_count=count, latitude=lat, longitude=lon,
                        name_ar=name_ar or pid, name_en=name_en, tags=tuple(tags), address=address,
                        hours=parse_place_hours(hours or {}))
    p.coords = (lat, lon)
    return p


@pytest.fixture(scope="module")
def places():
    return load_places(CSV)


@pytest.fixture(scope="module")
def classifier(places):
    return PlaceCategoryClassifier(places)


def test_classifier_cross_validation_beats_baseline(classifier):
    m = classifier.evaluate()
    assert m["accuracy"] >= 0.75 and m["macro_f1"] >= 0.7
    assert m["accuracy"] > 5 * m["majority_baseline_accuracy"]
    assert "no leakage" in m["method"]


@pytest.mark.parametrize("name_ar,name_en,expected", [
    ("مطعم بيت جدي", None, "مطاعم"),
    (None, "Blue Fig Restaurant", "مطاعم"),
    ("مسجد الهدى", None, "مساجد و اماكن دينية"),
    ("حديقة الياسمين", None, "حدائق"),
    (None, "Taj Mall", "مولات"),
    ("متحف الطفل", None, "متاحف"),
    ("كافيه الريحان", None, "كافيهات"),
])
def test_classifier_predicts_unseen_names(classifier, name_ar, name_en, expected):
    r = classifier.predict(name_ar, name_en)
    assert r["category"] == expected
    assert 0 < r["confidence"] <= 1
    assert r["alternatives"][0]["category"] == expected
    assert isinstance(r["suggested_tags"], list) and r["suggested_tags"]


def test_classifier_rejects_empty_name(classifier):
    with pytest.raises(ValueError):
        classifier.predict("", "  ")


def test_classifier_handles_diacritics_and_hamza(classifier):
    assert classifier.predict("مَسْجِد الإيمان")["category"] == "مساجد و اماكن دينية"


def test_bayesian_score_shrinks_small_samples():
    items = [fake("A", "c", 5.0, 3), fake("B", "c", 4.6, 5000), fake("C", "c", 4.0, 200), fake("D", "c", 4.2, 400)]
    q = QualityScorer(items)
    a, b = q.score("A"), q.score("B")
    assert a["fair_score"] < b["fair_score"]
    assert a["evidence_confidence"] < b["evidence_confidence"]
    assert q.ranking(top_k=1)[0]["place_id"] == "B"


def test_hidden_gem_needs_evidence_and_low_popularity():
    items = [fake(f"P{i}", "c", 4.0, 1000 + i * 100) for i in range(8)]
    items += [fake("GEM", "c", 4.7, 60), fake("TINY", "c", 5.0, 4)]
    q = QualityScorer(items)
    assert "hidden_gem" in q.score("GEM")["labels"]
    assert "hidden_gem" not in q.score("TINY")["labels"]
    assert [g["place_id"] for g in q.hidden_gems(tourist_only=False)] == ["GEM"]
    assert q.hidden_gems() == []
    assert [g["place_id"] for g in q.hidden_gems(category="c")] == ["GEM"]


def test_quality_on_real_data(places):
    q = QualityScorer(places)
    gems = q.hidden_gems(top_k=50)
    assert gems and all(g["rating"] > g["category_mean"] for g in gems)
    assert all(0 <= s["score_100"] <= 100 for s in q.scores.values())
    assert q.score("does-not-exist") is None


def test_zones_find_dense_groups_and_isolated_places():
    group_a = [fake(f"A{i}", "c", lat=31.95 + 0.001 * i, lon=35.93) for i in range(6)]
    group_b = [fake(f"B{i}", "c", lat=32.05 + 0.001 * i, lon=35.85) for i in range(6)]
    lonely = [fake("L", "c", lat=31.70, lon=36.10)]
    z = ZoneModel(group_a + group_b + lonely, neighbourhoods=[])
    assert len(z.zones) == 2
    assert z.zone_of("A0") != z.zone_of("B0")
    assert z.zone_of("L") is None and [p.place_id for p in z.standalone] == ["L"]
    loc = z.locate(31.952, 35.93)
    assert loc["inside"] and loc["zone"]["zone_id"] == z.zone_of("A0")


def test_zones_on_real_data_are_named_and_cover_downtown(places):
    z = ZoneModel(places, quality=QualityScorer(places))
    s = z.summary()
    assert s["zones"] >= 5 and s["places_in_zones"] + s["standalone_places"] == len(places)
    names = [zone["name"] for zone in z.zones]
    assert len(set(names)) == len(names)
    assert z.locate(31.952, 35.935)["zone"]["name"] == "وسط البلد"


def test_best_time_stays_inside_opening_hours():
    hours = {d: "9:00 ص – 5:00 م" for d in ("sunday", "monday", "tuesday", "wednesday", "thursday", "saturday")}
    hours["friday"] = "مغلق"
    p = fake("M", "متاحف", hours=hours)
    r = VisitAdvisor([p]).advise("M", month=1)
    assert r["is_estimate"] is True
    friday = next(d for d in r["days"] if d["weekday"] == "friday")
    assert friday["open"] is False
    best = r["best"]
    assert best["weekday"] != "friday" and best["hours_check"] == "open"
    assert "09:00" <= best["start"] and best["end"] <= "17:00"


def test_friday_prayer_is_busiest_for_mosques():
    hours = {d: "مفتوح على مدار 24 ساعة" for d in ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")}
    r = VisitAdvisor([fake("Q", "مساجد و اماكن دينية", hours=hours)]).advise("Q", visit_minutes=30, month=1)
    busiest = max(r["days"], key=lambda d: d["busiest_window"]["expected_crowd"])
    assert busiest["weekday"] == "friday" and "11:00" <= busiest["busiest_window"]["start"] < "14:00"


def test_summer_heat_moves_outdoor_visits_out_of_midday():
    hours = {d: "6:00 ص – 11:00 م" for d in ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")}
    p = fake("G", "حدائق", hours=hours)
    adv = VisitAdvisor([p])
    assert adv.crowd(p, "sunday", 13 * 60, 7) > adv.crowd(p, "sunday", 13 * 60, 1)


def test_unknown_place_returns_none(places):
    assert VisitAdvisor(places).advise("nope") is None


def test_insights_aggregate_logs(tmp_path):
    a = tmp_path / "a.csv"
    a.write_text("timestamp,session_id,user_message,tool_used,response_time_s,had_error\n"
                 "2026-12-01T10:00:00,s1,بدي مطعم,search_by_text,1.0,False\n"
                 "2026-12-01T10:01:00,s1,مطعم رخيص,filter_by_price,0.2,False\n"
                 "2026-12-02T10:00:00,s2,شو اخبارك,,3.0,True\n"
                 "2026-12-02T10:00:00,test-1,ignored,search_by_text,9.0,False\n", encoding="utf-8")
    u = tmp_path / "u.csv"
    u.write_text("timestamp,session_id,question\nt,s,وين بعمان؟\nt,s,وين بعمّان\nt,s,ok\n", encoding="utf-8")
    r = build_insights(str(a), str(u))
    assert r["messages"] == 3 and r["sessions"] == 2
    assert math.isclose(r["error_rate"], 1 / 3, abs_tol=1e-3)
    assert r["tools"][0]["count"] == 1 and {t["tool"] for t in r["tools"]} == {"search_by_text", "filter_by_price", "llm_or_fixed_reply"}
    assert r["top_unanswered"][0] == {"question": "وين بعمان؟", "count": 2}
    assert build_insights(str(a), str(u), include_tests=True)["messages"] == 4


def test_insights_missing_files(tmp_path):
    r = build_insights(str(tmp_path / "x.csv"), str(tmp_path / "y.csv"))
    assert r["messages"] == 0 and r["top_unanswered"] == []
