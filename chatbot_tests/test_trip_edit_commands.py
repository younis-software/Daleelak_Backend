import datetime
import uuid

import pytest

import chatbot
import trip_context as ctx

NOW = datetime.datetime(2026, 12, 6, 13, 10)
PLAN = "خططلي رحلة اختارلي من 4 لـ 10 بالسيارة متوسط من عبدون"


@pytest.fixture
def world(monkeypatch, llm):
    monkeypatch.setenv("DALEELAK_WEATHER", "off")
    ctx.set_clock(lambda: NOW)
    yield
    ctx.set_clock(None)


def _session():
    sid = "edit-" + uuid.uuid4().hex
    debug = chatbot.ask_chatbot(PLAN, sid)[1]
    assert debug["tool_used"] == "plan_trip"
    return sid, debug["trip"]["plan"]["days"][0]["stops"]


def _stops(debug):
    return debug["trip"]["plan"]["days"][0]["stops"]


@pytest.mark.parametrize("text", ["زيد اماكن", "زيد مكان", "ضيف اماكن", "ضيف كمان مكان", "زيد", "زود محطة",
                                  "add places", "add another stop"])
def test_add_without_category_edits_the_trip(world, text):
    sid, before = _session()
    reply, debug = chatbot.ask_chatbot(text, sid)
    assert debug["tool_used"] == "plan_trip"
    assert "مسجد زيد" not in reply
    assert len(_stops(debug)) > len(before) or "ما لقيت مكان زيادة" in reply or "couldn't find another" in reply


@pytest.mark.parametrize("text,verb", [("شيل", "شيل رقم"), ("شيل مكان", "شيل رقم"), ("احذف مكان", "شيل رقم"),
                                       ("بدّل", "غيّر رقم"), ("بدل مكان", "غيّر رقم"), ("غير مكان", "غيّر رقم"),
                                       ("remove a place", "remove number"), ("change one", "change number")])
def test_bare_remove_or_change_asks_which_stop(world, text, verb):
    sid, before = _session()
    reply, debug = chatbot.ask_chatbot(text, sid)
    assert debug["tool_used"] == "plan_trip"
    assert [s["place_id"] for s in _stops(debug)] == [s["place_id"] for s in before]
    assert debug["quick_replies"] and all(q.startswith(verb) for q in debug["quick_replies"])
    assert before[0]["name"] in reply or (before[0].get("name_en") or "") in reply


def test_answer_to_which_stop_question_removes_it(world):
    sid, before = _session()
    chatbot.ask_chatbot("شيل", sid)
    _, debug = chatbot.ask_chatbot("شيل رقم 2", sid)
    assert before[1]["place_id"] not in [s["place_id"] for s in _stops(debug)]


@pytest.mark.parametrize("text", ["شيل الكافيه", "ما بدي كافيهات", "remove the cafe"])
def test_remove_by_category(world, text):
    sid, before = _session()
    assert any(s["category"] == "كافيهات" for s in before)
    reply, debug = chatbot.ask_chatbot(text, sid)
    assert debug["tool_used"] == "plan_trip"
    assert not any(s["category"] == "كافيهات" for s in _stops(debug))
    assert "زدت" not in reply


def test_negation_is_not_read_as_more_of_that_kind(world):
    sid, before = _session()
    reply, debug = chatbot.ask_chatbot("ما بدي مطاعم", sid)
    assert "ذوقك الجديد" not in reply
    assert not any(s["category"] == "مطاعم" for s in _stops(debug))


def test_swap_by_category_keeps_the_target_right(world):
    sid, before = _session()
    rest = next(s for s in before if s["category"] == "مطاعم")
    cafe = next(s for s in before if s["category"] == "كافيهات")
    _, debug = chatbot.ask_chatbot("بدل المطعم بكافيه", sid)
    ids = [s["place_id"] for s in _stops(debug)]
    assert rest["place_id"] not in ids and cafe["place_id"] in ids


def test_category_not_in_plan_says_so(world):
    sid, before = _session()
    missing = "حدائق" if not any(s["category"] == "حدائق" for s in before) else "مسابح"
    word = {"حدائق": "الحديقة", "مسابح": "المسبح"}[missing]
    reply, debug = chatbot.ask_chatbot(f"شيل {word}", sid)
    assert debug["tool_used"] == "plan_trip"
    assert "بخطتك أصلاً" in reply
    assert [s["place_id"] for s in _stops(debug)] == [s["place_id"] for s in before]


def test_add_category_during_plan_does_not_ask_city(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_ASK_CITY", "1")
    sid, _ = _session()
    _, debug = chatbot.ask_chatbot("زيد كافيه", sid)
    assert debug["tool_used"] == "plan_trip"


def test_fewer_places_wording(world):
    sid, before = _session()
    _, debug = chatbot.ask_chatbot("قلل الاماكن", sid)
    assert len(_stops(debug)) == len(before) - 1
