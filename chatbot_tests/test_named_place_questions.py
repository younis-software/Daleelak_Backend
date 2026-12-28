import uuid

import pytest

import chatbot

HASHEM = {"مطعم هاشم - خلدا", "مطعم هاشم خليفة", "هاشم - وسط البلد"}


def _talk(*messages):
    sid = "named-" + uuid.uuid4().hex
    out = None
    for m in messages:
        out = chatbot.ask_chatbot(m, sid)
    return out


@pytest.mark.parametrize("text", ["مطعم هاشم وين موقعه؟", "مطعم هاشم وين مكانه", "وين موقع مطعم هاشم",
                                  "متى بفتح مطعم هاشم", "كم تقييم مطعم هاشم", "رقم تلفون مطعم هاشم",
                                  "امتى بسكر مطعم هاشم", "مطعم هاشم"])
def test_question_words_are_not_read_as_part_of_the_name(llm, text):
    reply, debug = _talk(text)
    assert debug["tool_used"] == "place_choice"
    assert {p["name_ar"] for p in debug["places"]} == HASHEM
    assert "مش موجود" not in reply


@pytest.mark.parametrize("text", ["مطعم جبران وين موقعه", "متى بفتح مطعم جبران", "كم تقييم مطعم جبران"])
def test_unique_place_with_question_after_or_before_name(llm, text):
    _, debug = _talk(text)
    assert debug["tool_used"] == "place_info"
    assert [p["name_ar"] for p in debug["places"]] == ["مطعم جبران"]


def test_picking_a_branch_gives_its_details(llm):
    sid = "named-" + uuid.uuid4().hex
    chatbot.ask_chatbot("كم تقييم مطعم هاشم", sid)
    _, debug = chatbot.ask_chatbot("الثاني", sid)
    assert debug["tool_used"] == "place_info" and len(debug["places"]) == 1
    assert debug["places"][0]["name_ar"] in HASHEM


def test_place_in_other_city_is_found_and_city_is_named(llm, monkeypatch):
    monkeypatch.setenv("DALEELAK_ASK_CITY", "1")
    reply, debug = _talk("بدي مطعم", "بمعان", "مطعم هاشم وين موقعه؟")
    assert debug["tool_used"] == "place_choice"
    assert {p["name_ar"] for p in debug["places"]} == HASHEM
    assert "بعمّان، مش بمعان" in reply


def test_no_city_note_when_city_matches(llm, monkeypatch):
    monkeypatch.setenv("DALEELAK_ASK_CITY", "1")
    reply, _ = _talk("بدي مطعم", "بعمّان", "مطعم هاشم وين موقعه؟")
    assert "للعلم" not in reply
