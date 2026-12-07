import pytest

import ai_chat_tools
import chatbot


@pytest.mark.parametrize("text,tool", [
    ("خططلي يوم بعمان بحب التاريخ والقهوة", "plan_trip"),
    ("خطة يوم بعبدون للعيلة والأطفال", "plan_trip"),
    ("plan my day in amman, I love museums", "plan_trip"),
    ("بدي كافيهات مش معروفة", "hidden_gems"),
    ("hidden gems in amman", "hidden_gems"),
    ("امتى احسن وقت ازور قلعة عمان", "best_time"),
    ("what is the best time to visit Amman Citadel", "best_time"),
])
def test_detect(text, tool):
    finder = lambda t: chatbot.find_place_match(chatbot.tokens_of(t))
    assert ai_chat_tools.detect(text, place_finder=finder, category_finder=chatbot.find_category_match)[0] == tool


@pytest.mark.parametrize("text", ["بدي مطعم رخيص", "وين قلعة عمان", "شو تقييم سيتي مول", "مرحبا", "احسن وقت"])
def test_detect_leaves_other_questions(text):
    finder = lambda t: chatbot.find_place_match(chatbot.tokens_of(t))
    assert ai_chat_tools.detect(text, place_finder=finder) is None


@pytest.mark.parametrize("text,days", [("خططلي يوم", 1), ("خططلي يومين", 2), ("خطة 3 ايام", 3),
                                       ("plan a trip for two days", 2), ("خطة 9 أيام", 4)])
def test_parse_days(text, days):
    assert ai_chat_tools.parse_days(text) == days


def test_chat_plan_trip(llm):
    reply, debug = chatbot.ask_chatbot("خططلي يوم بعمان بحب التاريخ والقهوة بسرعة", "ai-plan")
    assert debug["tool_used"] == "plan_trip" and not llm.calls
    plan = debug["trip"]["plan"]
    assert len(plan["days"]) == 1
    stops = plan["days"][0]["stops"]
    assert 2 <= len(stops) <= 6
    assert len(debug["places"]) == len(stops)
    assert "خطتك" in reply and "1." in reply and "google.com/maps/dir" in reply


def test_chat_plan_two_days_in_compact_areas(llm):
    import trip_assistant
    _, debug = chatbot.ask_chatbot("خططلي يومين بعمان بسرعة", "ai-plan2")
    plan = debug["trip"]["plan"]
    assert len(plan["days"]) == 2
    from trip_planner.geo import haversine_km
    radius = trip_assistant.RADIUS_KM[plan["transport"]]
    for day in plan["days"]:
        pts = [(s["lat"], s["lon"]) for s in day["stops"]]
        assert max(haversine_km(pts[0], p) for p in pts) <= 2 * radius
    first = {s["place_id"] for s in plan["days"][0]["stops"]}
    assert not first & {s["place_id"] for s in plan["days"][1]["stops"]}


def test_chat_hidden_gems(llm):
    reply, debug = chatbot.ask_chatbot("hidden gems in amman", "ai-gems")
    assert debug["tool_used"] == "hidden_gems"
    gems = debug["tool_result"]["hidden_gems"]
    assert gems and all("hidden_gem" in g["labels"] for g in gems)
    assert reply.startswith("Great places")


def test_chat_best_time_uses_last_place(llm):
    chatbot.ask_chatbot("وين قلعة عمان", "ai-time")
    reply, debug = chatbot.ask_chatbot("امتى احسن وقت ازورها", "ai-time")
    assert debug["tool_used"] == "best_time"
    assert "قلعة عمان" in reply and "تقدير" in reply


def test_ai_tools_can_be_switched_off(llm, monkeypatch):
    monkeypatch.setenv("DALEELAK_AI_CHAT_TOOLS", "0")
    _, debug = chatbot.ask_chatbot("hidden gems in amman", "ai-off")
    assert debug["tool_used"] != "hidden_gems"


def test_ai_tool_failure_falls_back_to_rules(llm, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("model down")
    monkeypatch.setattr(ai_chat_tools, "run", boom)
    reply, debug = chatbot.ask_chatbot("hidden gems in amman", "ai-fail")
    assert reply and debug["tool_used"] != "hidden_gems"


def test_v2_models_list(flask_client):
    body = flask_client.get("/v2/models").get_json()
    ids = {m["id"]: m for m in body["models"]}
    assert set(ids) == {"place_classifier", "quality_scorer", "zone_model", "visit_advisor"}
    assert all(m["status"] == "ok" for m in ids.values())
    assert ids["place_classifier"]["metrics"]["accuracy"] >= 0.75


def test_v2_classify_place(flask_client):
    r = flask_client.post("/v2/models/classify-place", json={"name_ar": "مطعم بيت جدي"})
    assert r.status_code == 200 and r.get_json()["category"] == "مطاعم"
    assert flask_client.post("/v2/models/classify-place", json={}).status_code == 400


def test_v2_quality_and_lists(flask_client):
    gems = flask_client.get("/v2/models/hidden-gems?top_k=3").get_json()
    assert 1 <= gems["count"] <= 3
    pid = gems["places"][0]["place_id"]
    assert flask_client.get(f"/v2/models/quality/{pid}").get_json()["place_id"] == pid
    assert flask_client.get("/v2/models/quality/none").status_code == 404
    top = flask_client.get("/v2/models/top-rated?category=متاحف&top_k=2").get_json()
    assert top["count"] == 2 and all(p["category"] == "متاحف" for p in top["places"])
    assert flask_client.get("/v2/models/top-rated?top_k=abc").status_code == 400


def test_v2_zones(flask_client):
    body = flask_client.get("/v2/models/zones").get_json()
    assert body["zones"] and body["zones"][0]["place_ids"]
    loc = flask_client.get("/v2/models/zones/locate?lat=31.952&lon=35.935").get_json()
    assert loc["zone"]["name"] == "وسط البلد"
    assert flask_client.get("/v2/models/zones/locate?lat=x").status_code == 400


def test_v2_best_time(flask_client):
    pid = chatbot.get_place_summary("قلعة عمان")["place_id"]
    body = flask_client.get(f"/v2/models/best-time/{pid}?weekday=الجمعة&month=7").get_json()
    assert body["is_estimate"] and [d["weekday"] for d in body["days"]] == ["friday"]
    assert flask_client.get(f"/v2/models/best-time/{pid}?weekday=xx").status_code == 400
    assert flask_client.get(f"/v2/models/best-time/{pid}?month=13").status_code == 400
    assert flask_client.get("/v2/models/best-time/nope").status_code == 404


def test_v2_insights(flask_client):
    flask_client.post("/chat", json={"message": "بدي قائمة بكل المتاحف", "session_id": "insights"})
    body = flask_client.get("/v2/insights").get_json()
    assert body["messages"] >= 1 and body["tools"]
    assert flask_client.get("/v2/insights?top_k=0").status_code == 400


def test_hidden_gems_are_tourist_places_by_default(flask_client):
    from ai_models.quality import TOURIST_CATEGORIES
    gems = flask_client.get("/v2/models/hidden-gems?top_k=20").get_json()["places"]
    assert gems and all(g["category"] in TOURIST_CATEGORIES for g in gems)
    every = flask_client.get("/v2/models/hidden-gems?top_k=50&all=1").get_json()["places"]
    assert len(every) >= len(gems)


@pytest.mark.parametrize("place,must_have,must_not", [
    ("شارع الرينبو", {"درج الكلحة", "سوق جارا"}, {"مسجد الملك عبد الله", "متنزه عمّان القومي"}),
    ("سيتي مول", {"تاج مول"}, set()),
    ("قلعة عمان", {"المدرج الروماني"}, set()),
])
def test_similar_places_match_the_kind_of_place(place, must_have, must_not):
    import recommendations
    similar = set(recommendations.get_recommendations(place, top_n=10))
    assert must_have <= similar and not (must_not & similar)
