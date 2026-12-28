import pytest
import uuid
import chatbot
import city_context
import trip_assistant as ta


def ask(text, sid, location=None):
    return chatbot.ask_chatbot(text, sid, location)


def _south(places):
    return [p for p in places if p["latitude"] < city_context.MAAN_LAT_MAX]


def test_mentioned_city():
    assert city_context.mentioned_city("مطاعم بمعان") == city_context.MAAN
    assert city_context.mentioned_city("فنادق بوادي موسى") == city_context.MAAN
    assert city_context.mentioned_city("restaurants in petra") == city_context.MAAN
    assert city_context.mentioned_city("مطاعم بعمان") == city_context.AMMAN
    assert city_context.mentioned_city("مطاعم") is None


def test_maan_area_search_returns_only_maan(llm):
    _, debug = ask("فنادق بالبتراء", "maan-1")
    assert debug["places"] and len(_south(debug["places"])) == len(debug["places"])


def test_plain_search_stays_in_amman(llm):
    _, debug = ask("مطاعم", "maan-2")
    assert debug["places"] and not _south(debug["places"])


def test_city_sticks_then_switches_back(llm):
    _, d1 = ask("مطاعم بوادي موسى", "maan-3")
    assert d1["places"] and len(_south(d1["places"])) == len(d1["places"])
    _, d2 = ask("وكافيهات؟", "maan-3")
    assert d2["places"] and len(_south(d2["places"])) == len(d2["places"])
    _, d3 = ask("مطاعم بخلدا", "maan-3")
    assert d3["places"] and not _south(d3["places"])


def test_location_in_maan_sets_city(llm):
    _, debug = ask("مطاعم قريبة مني", "maan-4", (30.322, 35.478))
    assert debug["places"] and len(_south(debug["places"])) == len(debug["places"])


def test_petra_site_by_arabic_name(llm):
    reply, debug = ask("وين الدير بالبترا", "maan-5")
    assert debug["places"] and debug["places"][0]["name_ar"].startswith("الدير")


def test_must_see_in_maan_lists_petra(llm):
    reply, _ = ask("شو ازور بمعان", "maan-6")
    assert "معان" in reply and "الخزنة" in reply


def test_jerash_still_out_of_scope(llm):
    reply, _ = ask("شو في اماكن بجرش", "maan-7")
    assert "عمّان" in reply and "معان" in reply


def test_trip_in_petra_stays_in_maan(llm):
    sid = "maan-trip"
    for msg in ("خططلي رحلة بالبتراء", "ثقافة وتاريخ", "يوم كامل بكرا", "مشي", "اقتصادي"):
        reply, debug = ask(msg, sid)
    stops = debug["trip"]["plan"]["days"][0]["stops"]
    assert len(stops) >= 3
    assert all(s["lat"] < city_context.MAAN_LAT_MAX for s in stops)
    assert sum(1 for s in stops if s["category"] == "اماكن أثرية") >= 2


def test_trip_area_options_follow_city():
    token = city_context.set_city(city_context.MAAN)
    try:
        assert "وادي موسى" in ta._questions(True)["area"][1]
    finally:
        city_context.reset_city(token)
    assert "وادي موسى" not in ta._questions(True)["area"][1]


@pytest.fixture
def ask_city(monkeypatch):
    monkeypatch.setenv("DALEELAK_ASK_CITY", "1")


def _talk(*messages):
    session = f"city-{uuid.uuid4().hex}"
    out = None
    for m in messages:
        out = chatbot.ask_chatbot(m, session_id=session)
    return out


@pytest.mark.parametrize("text", ["اقترح لي مطعمًا", "بدي مطعم", "اقترحلي كافيه", "recommend a restaurant"])
def test_generic_request_asks_which_city(llm, ask_city, text):
    reply, debug = _talk(text)
    assert debug["tool_used"] == "ask_city"
    assert not debug["places"]
    assert len(debug["quick_replies"]) == 2


@pytest.mark.parametrize("answer, maan", [("بمعان", True), ("معان", True), ("عمان", False), ("بعمّان", False)])
def test_city_answer_runs_the_original_request(llm, ask_city, answer, maan):
    _, debug = _talk("اقترح لي مطعمًا", answer)
    assert debug["places"]
    assert all((p["latitude"] < 31.0) == maan for p in debug["places"])
    assert all("مطاعم" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_city_is_remembered_after_answer(llm, ask_city):
    _, debug = _talk("بدي مطعم", "بمعان", "بدي كافيه")
    assert debug["tool_used"] != "ask_city"
    assert debug["places"] and all(p["latitude"] < 31.0 for p in debug["places"])


@pytest.mark.parametrize("text", ["اقترحلي مطعم في معان", "اقترحلي مطعم في عمان", "مطاعم بعبدون", "مطعم جبران",
                                  "خططلي رحلة", "كافيهات قريبة مني", "مرحبا", "وين مطعم البيك"])
def test_no_city_question_when_city_is_clear_or_not_a_search(llm, ask_city, text):
    _, debug = _talk(text)
    assert debug.get("tool_used") != "ask_city"


def test_maan_and_tanween_requests_skip_the_llm(llm):
    for text in ["اقترح لي مطعمًا", "اقترحلي مطعم في معان", "اقترحلي كافيه"]:
        llm.calls.clear()
        _, debug = _talk(text)
        assert debug["places"] and not llm.calls
