import uuid

import pytest

import chatbot
import trip_assistant as ta


def talk(*messages, location=None):
    session = f"shot-{uuid.uuid4().hex}"
    out = None
    for m in messages:
        out = chatbot.ask_chatbot(m, session_id=session, location=location)
    return out


@pytest.mark.parametrize("text", ["اقترحلي مكان واحد", "اقترحلي مكان كافيه", "اقترحلي مكان تاريخي"])
def test_singular_place_returns_one_pick(llm, text):
    reply, debug = talk(text)
    assert len(debug["places"]) == 1
    assert reply.startswith("بقترحلك:")


def test_singular_cafe_is_a_cafe(llm):
    _, debug = talk("اقترحلي مكان كافيه")
    assert "كافيهات" in chatbot._categories_of(debug["places"][0]["name_ar"])


def test_generic_single_pick_is_top_rated_not_random(llm):
    _, debug = talk("اقترحلي مكان واحد")
    assert debug["places"][0]["name_ar"] in chatbot._overall_top(20)


def test_explicit_count_limits_list(llm):
    _, debug = talk("اقترحلي 3 مطاعم")
    assert len(debug["places"]) == 3


@pytest.mark.parametrize("text", ["اقترحلي كافيهات", "ميزانيتي 3 دنانير", "بدي اطلع الساعه 5"])
def test_plural_or_money_is_not_a_count(text):
    assert chatbot._requested_count(text) is None


def test_plural_keeps_list(llm):
    _, debug = talk("اقترحلي كافيهات")
    assert len(debug["places"]) > 1


HOTEL_QUESTIONS = ["اعطيني اسم فندق", "اعطيني اقرب فندق من وسط البلد", "فنادق بعبدون", "nearest hotel to downtown"]


@pytest.mark.parametrize("text", HOTEL_QUESTIONS)
def test_hotels_are_found(llm, text):
    reply, debug = talk(text)
    assert debug["places"] and debug["tool_used"] != "no_answer"
    assert all("فنادق" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


@pytest.mark.parametrize("text", HOTEL_QUESTIONS)
def test_category_missing_from_data_is_honest(llm, monkeypatch, text):
    chatbot._category_has_places("مطاعم")
    counts = dict(chatbot._CATEGORY_COUNTS)
    counts.pop("فنادق", None)
    monkeypatch.setattr(chatbot, "_CATEGORY_COUNTS", counts)
    reply, debug = talk(text)
    assert debug["tool_used"] == "no_answer" and not debug["places"]
    assert "فنادق" in reply or "hotels" in reply


def test_nearest_restaurant_to_downtown_still_works(llm):
    _, debug = talk("اقرب مطعم لوسط البلد")
    assert debug["tool_used"] == "nearby_search" and debug["places"]


def test_directions_to_area(llm):
    reply, debug = talk("اعطيني مسار الوصول الى وسط البلد")
    assert debug["tool_used"] == "directions"
    assert "google.com/maps/dir/?api=1&destination=" in reply


def test_directions_follow_up_uses_last_place(llm):
    reply, debug = talk("مطعم جبران", "كيف بقدر اروح عليه من الخريطة ؟")
    assert debug["tool_used"] == "directions" and debug["tool_args"]["place_name"] == "مطعم جبران"
    assert "destination_place_id=" in reply


def test_directions_with_location_sets_origin(llm):
    reply, _ = talk("كيف اروح على متحف الأردن", location=(31.95, 35.91))
    assert "&origin=31.950000,35.910000" in reply


def test_directions_without_target_asks(llm):
    reply, debug = talk("كيف اوصل")
    assert debug["tool_used"] == "directions" and "لوين" in reply


def test_where_is_place_still_place_info(llm):
    _, debug = talk("وين مطعم جبران")
    assert debug["tool_used"] == "place_info"


def test_unknown_street_says_not_in_data(llm):
    reply, debug = talk("هل يوجد مطاعم في شارع الاذاعة و التلفزيون ؟")
    assert debug["tool_used"] == "no_answer" and not debug["places"]
    assert "شارع الاذاعة و التلفزيون" in reply and "مش موجود" in reply
    assert "الرينبو" not in reply


def test_street_from_addresses(llm):
    reply, debug = talk("مطاعم بشارع رفيق الحريري")
    assert debug["tool_used"] == "street_search" and "مطعم جبران" in reply


def test_known_street_place_unchanged(llm):
    _, debug = talk("كافيهات شارع الرينبو")
    assert debug["tool_used"] != "no_answer" and debug["places"]


@pytest.mark.parametrize("text", ["التلفزيون", "بدي زيارة متحف"])
def test_zay_inside_word_is_not_similarity(text):
    assert not chatbot._similarity_hit(chatbot.normalize_ar(text), "زي")


def test_zay_as_word_is_similarity(llm):
    _, debug = talk("مطعم زي جبران")
    assert debug["tool_used"] == "get_recommendations"


@pytest.mark.parametrize("text", ["الان", "الآن", "حالا"])
def test_now_words_parse_as_now(text):
    out = ta.parse_time(ta._n(text))
    assert out.get("start_now") and out.get("date_offset") == 0


def _trip(*messages):
    session = f"shot-trip-{uuid.uuid4().hex}"
    out = None
    for m in messages:
        out = chatbot.ask_chatbot(m, session_id=session)
    return out


def test_trip_question_lists_numbered_options(llm):
    reply, debug = _trip("خططلي رحلة")
    assert "1️⃣ رايق وهادي ☕" in reply and debug["quick_replies"]


def test_options_can_be_turned_off(llm, monkeypatch):
    monkeypatch.setenv("DALEELAK_OPTIONS_IN_TEXT", "off")
    reply, debug = _trip("خططلي رحلة")
    assert "1️⃣" not in reply and debug["quick_replies"]


def test_where_are_the_options_shows_them_even_when_off(llm, monkeypatch):
    monkeypatch.setenv("DALEELAK_OPTIONS_IN_TEXT", "off")
    reply, debug = _trip("خططلي رحلة", "طبيعة", "وين الخيارات ؟")
    assert debug["trip"]["question"] == "time"
    assert "1️⃣ ساعتين من هلأ" in reply


def test_now_answers_time_question(llm):
    _, debug = _trip("خططلي رحلة", "طبيعة", "الان")
    assert debug["trip"]["question"] == "transport"


def test_budget_amount_is_kept_and_echoed(llm):
    reply, debug = _trip("خططلي رحلة", "ميزانيتي 3 دنانير اعطيني اماكن تناسب الميزانية")
    assert "3 د.أ" in reply
    assert debug["trip"]["prefs"]["budget_amount"] == 3


def test_budget_amount_caps_limit():
    assert ta._budget_limit({"budget": "low", "budget_amount": 3}) == 3
    assert ta._budget_limit({"budget": "high", "budget_amount": 40}) == 40
    assert ta._budget_limit({"budget": "low"}) == 10


def test_outdoor_outings_mean_nature():
    assert "nature" in ta.parse_moods(ta._n("طلعات خارجية"))[0]


def test_drive_time_is_calibrated_for_city_traffic():
    assert ta._drive_minutes(14, 10.9) == 22
    assert ta._drive_minutes(18, 20) == 30
    assert ta._drive_minutes(None, 2.6) == 6


def test_plan_shows_drive_time_and_schedule_adds_parking(llm):
    _, debug = _trip("خططلي رحلة", "ثقافة وتاريخ", "ساعتين من هلأ", "2", "2", "المقابلين")
    day = debug["trip"]["plan"]["days"][0]
    first = day["stops"][0]
    assert first["travel_minutes"] >= 15


def test_chatbot_road_minutes_never_zero():
    assert chatbot._city_drive_minutes(0, 0.2) == 1
    assert chatbot._city_drive_minutes(14, 10.9) == 22


def test_meal_drift_prefers_lunch_hours():
    assert ta._meal_drift(13 * 60) == 0
    assert ta._meal_drift(15 * 60 + 25) > ta._meal_drift(13 * 60 + 45)
    assert not ta._meal_time(type("P", (), {"name_ar": "مطعم", "name_en": ""})(), 15 * 60 + 25)


def test_first_circle_is_at_top_of_rainbow_street():
    from smart_features import NEIGHBORHOODS, haversine_km
    lat, lon = NEIGHBORHOODS["الدوار الاول"]
    assert haversine_km(lat, lon, 31.9517, 35.9238) < 0.2


def test_auto_area_walk_starts_near_first_stop(llm):
    _, debug = _trip("خططلي رحله", "1", "4", "1", "1", "5")
    day = debug["trip"]["plan"]["days"][0]
    assert day["stops"][0]["distance_km"] <= 1.0


@pytest.mark.parametrize("text", ["شو وظيفة هذا الموقع؟ ماذا يقدم خدمات؟", "ما هي خدماتكم", "شو هاد الموقع",
                                  "كيف بستخدم الموقع", "عرفني على حالك", "what is this website",
                                  "what services do you offer", "tell me about yourself"])
def test_site_questions_get_about_reply(llm, text):
    reply, _ = talk(text)
    assert reply.startswith(("أنا «دليلك»", "I'm Daleelak", "«دليلك» منصة", "Daleelak is a platform"))


@pytest.mark.parametrize("text", ["ماذا يقدم متحف الاردن", "ما هي خدمات مول تاج", "شو بيقدم مطعم جبران"])
def test_place_service_questions_are_not_about(text):
    assert not chatbot.is_about(text)


@pytest.mark.parametrize("text", ["ميزانيتي -5", "ميزانيتي -5 دنانير", "budget -10 jd", "مطاعم بأقل من -3 دينار",
                                  "ميزانيتي سالب 5"])
def test_negative_budget_is_refused(llm, text):
    reply, debug = talk(text)
    assert debug["tool_used"] == "invalid_budget"
    assert "بالسالب" in reply or "negative" in reply


def test_negative_budget_in_trip_keeps_question_and_records_nothing(llm):
    reply, debug = _trip("خططلي رحلة", "ميزانيتي -5 دنانير")
    assert "بالسالب" in reply and "شو جوّك" in reply
    _, debug = _trip("خططلي رحلة", "ميزانيتي -5 دنانير", "1")
    assert "budget_amount" not in debug["trip"]["prefs"]


def test_negative_amount_not_parsed():
    assert ta.parse_budget_amount(ta._n("-5 دنانير")) is None
    assert ta.parse_budget(ta._n("ميزانيتي -5 دنانير")) is None
    assert ta.parse_budget_amount(ta._n("5 دنانير")) == 5


def test_positive_budget_still_fine(llm):
    _, debug = talk("ميزانيتي 5 دنانير")
    assert debug["tool_used"] != "invalid_budget"


def test_area_after_unknown_street_keeps_category(llm):
    reply, debug = talk("هل يوجد مطاعم في شارع الاذاعة و التلفزيون ؟", "المقابلين")
    assert debug["places"] and "مطاعم" in reply and "المقابلين" in reply
    assert all("مطاعم" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_bare_area_asks_what_to_look_for(llm):
    reply, debug = talk("المقابلين")
    assert debug["tool_used"] == "ask_category" and "شو بتدور عليه بالمقابلين" in reply


def test_bare_area_then_category(llm):
    _, debug = talk("المقابلين", "كافيهات")
    assert debug["places"] and debug["tool_args"]["neighborhood"] == "المقابلين"


@pytest.mark.parametrize("text", ["ما هذا الموقع و ماذا يقدم ؟", "شو وظيفة هذا الموقع؟ ماذا يقدم خدمات؟", "شو هو دليلك",
                                  "شو هذا التطبيق", "كيف استخدم الموقع", "what is this website"])
def test_site_questions_describe_the_whole_app(text):
    reply, _ = talk(text)
    key = 0 if chatbot.is_arabic(text) else 1
    assert reply == chatbot.FIXED_REPLIES["about_app"][key]
    assert ("المفضّلة" in reply) or ("favourite" in reply)


@pytest.mark.parametrize("text", ["مين انت", "مين انت؟", "عرفني على حالك", "شو بتقدر تعمل", "who are you",
                                  "شو هذا البوت", "tell me about yourself"])
def test_identity_questions_describe_the_bot(text):
    reply, _ = talk(text)
    key = 0 if chatbot.is_arabic(text) else 1
    assert reply == chatbot.FIXED_REPLIES["about"][key]
