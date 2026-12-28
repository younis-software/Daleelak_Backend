import uuid
from datetime import datetime

import pytest

import chatbot
import trip_context


def talk(sid, text, location=None):
    return chatbot.ask_chatbot(text, sid, location)


def new_sid():
    return "maanq-" + uuid.uuid4().hex


@pytest.mark.parametrize("text, place", [
    ("قلعة الشوبك", "قلعة الشوبك"),
    ("قلعة معان", "قلعة معان العثمانية"),
    ("قصر البنت", "قصر البنت - البتراء"),
    ("المذبح", "المذبح (المكان المرتفع)"),
    ("treasury", "الخزنة"),
    ("monastery petra", "الدير"),
    ("البترا الصغيرة", "البتراء الصغيرة"),
    ("متحف البترا", "متحف البترا"),
])
def test_maan_place_names_open_their_card(llm, text, place):
    reply, debug = talk(new_sid(), text)
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == place


def test_wadi_musa_mosque_is_found(llm):
    _, debug = talk(new_sid(), "مسجد وادي موسى")
    assert "مسجد وادي موسى الكبير" in [p["name_ar"] for p in debug["places"]]


def test_area_words_alone_do_not_pick_a_place(llm):
    _, debug = talk(new_sid(), "وين بقدر اسهر بوادي موسى")
    assert debug["tool_args"] is None or debug["tool_args"].get("place_name") != "مسجد وادي موسى الكبير"


def test_amman_market_not_hidden_by_petra_markets(llm):
    _, debug = talk(new_sid(), "شو رأيك بسوق جارا، منيح؟")
    assert debug["tool_args"]["place_name"] == "سوق جارا"
    _, debug = talk(new_sid(), "بيت البركة")
    assert debug["tool_args"]["place_name"] == "مطعم بيت البركة"


def test_hotel_question_with_filler_words(llm):
    _, debug = talk(new_sid(), "موفنبيك البترا وين")
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == "منتجع موفنبيك البترا"
    assert debug["tool_args"]["fields"] == ["address", "maps_link"]
    _, debug = talk(new_sid(), "رقم فندق موفنبيك البترا")
    assert debug["tool_args"]["place_name"] == "منتجع موفنبيك البترا"


def test_two_movenpick_hotels_ask_which(llm):
    _, debug = talk(new_sid(), "فندق موفنبيك")
    assert debug["tool_used"] == "place_choice"
    assert set(debug["tool_args"]["candidates"]) == {"فندق موفنبيك القلعة النبطية", "منتجع موفنبيك البترا"}


def test_petra_card_shows_description(llm):
    reply, _ = talk(new_sid(), "السيق كم طوله")
    assert "1.2 كم" in reply


def test_bare_where_after_place_card(llm):
    sid = new_sid()
    talk(sid, "الخزنة")
    reply, debug = talk(sid, "وين")
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == "الخزنة"
    assert "query=30.322075,35.451525" in reply


@pytest.mark.parametrize("text", ["شو لازم ازور بالبترا", "بدي اطلع ع البترا شو بتنصحني", "شو في اماكن بمعان",
                                  "what to see in petra"])
def test_must_see_lists_petra_landmarks_first(llm, text):
    reply, debug = talk(new_sid(), text)
    assert debug["tool_used"] == "must_see"
    names = [p["name_ar"] for p in debug["places"]]
    assert names[:3] == ["الخزنة", "السيق", "الدير"]


def test_bare_where_to_go_stays_unanswered(llm):
    _, debug = talk(new_sid(), "وين اروح؟")
    assert debug["tool_used"] != "must_see"


@pytest.mark.parametrize("text", ["البترا", "وين البترا", "where is petra"])
def test_petra_overview(llm, text):
    reply, debug = talk(new_sid(), text)
    assert debug["tool_used"] == "petra_site"
    assert "Petra+Visitor+Center" in reply
    assert "30" in reply and "50" in reply


def test_petra_ticket_prices(llm):
    reply, debug = talk(new_sid(), "كم سعر تذكرة البترا")
    assert debug["tool_used"] == "petra_site"
    for part in ("1 دينار", "30 دينار", "50 دينار", "تحت 12"):
        assert part in reply


@pytest.mark.parametrize("hour, word", [(10, "مفتوحة"), (20, "مسكرة")])
def test_petra_open_now(llm, monkeypatch, hour, word):
    monkeypatch.setattr(trip_context, "now", lambda: datetime(2026, 12, 24, hour, 0))
    reply, debug = talk(new_sid(), "البترا مفتوحة هلأ")
    assert debug["tool_used"] == "petra_site"
    assert word in reply.splitlines()[0]


@pytest.mark.parametrize("text", ["بترا بالليل", "petra by night"])
def test_petra_by_night_is_honest(llm, text):
    reply, debug = talk(new_sid(), text)
    assert debug["tool_used"] == "petra_site"
    assert "visitpetra.jo" in reply


def test_free_places_are_marked_free(llm):
    reply, _ = talk(new_sid(), "متحف البترا مجاني؟")
    assert "مجاني" in reply


def test_city_to_city_distance(llm):
    reply, debug = talk(new_sid(), "كم بعد البترا عن عمان")
    assert debug["tool_used"] == "area_distance"
    assert "186 كم" in reply and "google.com/maps/dir/" in reply
    _, debug = talk(new_sid(), "كم بعد وادي موسى عن الشوبك")
    assert debug["tool_used"] == "area_distance"


def test_distance_inside_petra_is_walking(llm):
    reply, debug = talk(new_sid(), "كم بعد الخزنة عن المدرج")
    assert debug["tool_used"] == "distance_check"
    assert debug["tool_args"]["neighborhood"] == "المدرج النبطي"
    assert "مشي" in reply
    reply, _ = talk(new_sid(), "how far is the treasury from the monastery")
    assert "on foot" in reply


def test_nearby_from_inside_petra_is_walking(llm):
    sid = new_sid()
    talk(sid, "الدير")
    reply, debug = talk(sid, "شو في قريب منه")
    assert debug["tool_used"] == "nearby_to_place"
    assert "مشي" in reply and "بالطريق" not in reply


def test_bare_maan_area_shows_highlights_and_carries_over(llm):
    sid = new_sid()
    reply, debug = talk(sid, "وادي موسى")
    assert debug["tool_used"] == "ask_category"
    assert "الخزنة" in reply
    reply, debug = talk(sid, "مطاعم")
    assert debug["tool_args"]["neighborhood"] == "وادي موسى"
    assert all(p["latitude"] < 31 for p in debug["places"])


def test_archaeological_places_in_petra_put_famous_first(llm):
    _, debug = talk(new_sid(), "اماكن اثرية بالبترا")
    names = [p["name_ar"] for p in debug["places"]]
    assert names[:3] == ["الخزنة", "السيق", "الدير"]


def test_restaurants_in_maan_label_the_town(llm):
    reply, debug = talk(new_sid(), "مطاعم بمعان")
    assert "بمحافظة معان" in reply
    assert "(وادي موسى)" in reply
    _, debug2 = talk(new_sid(), "مطاعم بمدينة معان")
    assert debug2["tool_args"]["neighborhood"] == "معان"


def test_area_carry_over_with_double_prefix(llm):
    sid = new_sid()
    talk(sid, "مطاعم بعبدون")
    _, debug = talk(sid, "ووادي موسى؟")
    assert debug["tool_args"]["neighborhood"] == "وادي موسى"


def test_english_card_translates_maan_address(llm):
    reply, _ = talk(new_sid(), "where is shobak castle")
    assert "Shobak, Ma'an Governorate" in reply
    reply, _ = talk(new_sid(), "treasury")
    assert "About 1 JOD for Jordanians" in reply and "Unknown" not in reply


def test_maan_landmark_switches_city():
    assert chatbot._names_maan_landmark("كم بعد الخزنة عن المدرج")
    assert not chatbot._names_maan_landmark("المدرج الروماني وين")
    assert not chatbot._names_maan_landmark("مطاعم بعبدون")
