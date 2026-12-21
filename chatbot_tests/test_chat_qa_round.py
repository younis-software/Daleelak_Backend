import pytest

import chatbot
import trip_assistant as ta


def talk(session, *messages):
    out = None
    for m in messages:
        out = chatbot.ask_chatbot(m, session_id=session)
    return out


def test_anything_near_last_place(llm):
    reply, debug = talk("qa-near-any", "معلومات عن متحف الأردن", "في اشي قريب منه؟")
    assert debug["tool_used"] == "nearby_to_place" and "متحف الأردن" in reply


def test_around_it_is_nearby(llm):
    _, debug = talk("qa-around", "معلومات عن متحف الأردن", "شو في حوله")
    assert debug["tool_used"] == "nearby_to_place"


def test_restaurants_near_it_with_wa_fi(llm):
    reply, debug = talk("qa-wafi", "معلومات عن متحف الأردن", "وفي مطاعم قريبة منه؟")
    assert debug["tool_used"] == "nearby_to_place" and debug["tool_result"]["results"]
    assert all("مطاعم" in chatbot._categories_of(r["name"]) for r in debug["tool_result"]["results"])


@pytest.mark.parametrize("text", ["وفي مطاعم قريبة", "وفي حدائق"])
def test_wa_fi_is_not_coffee(text):
    assert "كافيهات" not in chatbot.find_all_category_matches(chatbot.normalize_ar(text))


def test_unknown_named_place_does_not_reuse_last_place(llm):
    reply, debug = talk("qa-unknown", "معلومات عن متحف الأردن", "رقم تلفون مطعم القدس")
    assert debug["tool_used"] == "no_answer" and "مطعم القدس" in reply and "متحف الأردن" not in reply


def test_dish_in_area_says_dishes_are_unknown(llm):
    reply, _ = talk("qa-burger", "برجر بعبدون")
    assert "الأطباق" in reply


def test_cuisine_outside_area_is_honest(llm):
    reply, debug = talk("qa-pizza", "بيتزا بدابوق")
    assert "لا يوجد ضمن «دابوق»" in reply
    lat0, lon0 = chatbot.NEIGHBORHOODS["دابوق"]
    first = debug["places"][0]
    assert chatbot.haversine_km(lat0, lon0, first["latitude"], first["longitude"]) < 6


def test_prices_in_area_list(llm):
    reply, debug = talk("qa-prices", "اسعار المطاعم بالرينبو")
    assert debug["tool_used"] == "combined_search" and "مستوى السعر" in reply
    assert "الدخول: لا يوجد عادةً" not in reply


def test_ordinal_follow_up(llm):
    _, debug = talk("qa-ordinal", "مطاعم بالشميساني")
    first = debug["places"][0]["name_ar"]
    second = debug["places"][1]["name_ar"]
    reply, debug = talk("qa-ordinal", "اول واحد شو تقييمه")
    assert debug["tool_used"] == "place_info" and first in reply
    reply, debug = talk("qa-ordinal", "وين التاني")
    assert debug["tool_used"] == "place_info" and second in reply


def test_best_museum_is_top_rated(llm):
    reply, debug = talk("qa-best", "افضل متحف بعمان")
    assert debug["tool_used"] == "top_rated" and "/5" in reply


def test_best_phone_is_not_top_rated(llm):
    _, debug = talk("qa-phone", "شو أحسن جوال بالسوق هالفترة؟")
    assert debug["tool_used"] != "top_rated"


def test_english_open_on_day(llm):
    reply, debug = talk("qa-open", "is the citadel open on friday")
    assert debug["tool_used"] == "place_info" and "Friday" in reply and "AM" in reply and "ص" not in reply


def test_friday_is_not_friday_market(llm):
    _, debug = talk("qa-friday", "Something chill for a Friday evening with friends")
    assert debug["tool_used"] != "place_info"


def test_mawa3eed_means_hours(llm):
    reply, debug = talk("qa-hours", "مواعيد متحف الاطفال")
    assert debug["tool_used"] == "place_info" and "أوقات الدوام" in reply


def test_where_are_amusement_parks_is_a_search(llm):
    _, debug = talk("qa-rides", "وين في ملاهي للاطفال")
    assert debug["tool_used"] != "place_info"


@pytest.mark.parametrize("text,must", [
    ("شو بتنصحني ازور بعمان", True), ("what should i visit in amman", True),
    ("Any recommendations for a first date spot?", False), ("انصحني بمكان للعيلة", False),
])
def test_must_see_only_for_plain_asks(text, must):
    assert bool(chatbot.must_see_reply(text)) is must


def test_bank_account_question_is_not_a_place_type(llm):
    _, debug = talk("qa-bank", "كيف اسوي حساب بنكي بالأردن؟")
    assert debug["tool_used"] != "no_answer"


def test_outside_amman(llm):
    reply, _ = talk("qa-jerash", "شو في اماكن بجرش")
    assert "عمّان" in reply and "معان" in reply


def test_petra_is_covered(llm):
    reply, debug = talk("qa-petra", "شو في اماكن بالبترا")
    assert debug["places"] and all(p["latitude"] < 31 for p in debug["places"])


@pytest.mark.parametrize("text", ["كيفك", "باي"])
def test_small_talk(llm, text):
    reply, _ = talk("qa-small-" + text, text)
    assert reply and "لا تتوفر لدي معلومات" not in reply


def test_mosque_word_picks_the_mosque():
    q = "وين مسجد الملك عبدالله"
    assert "مسجد" in chatbot.find_place_match(chatbot.tokens_of(q), q)


def test_parks_word_picks_the_park():
    q = "حدائق الملك عبدالله"
    assert "حدائق" in chatbot.find_place_match(chatbot.tokens_of(q), q)


@pytest.mark.parametrize("text", ["بدي المسافات بين الأماكن تكون أقل", "قلل المسافات"])
def test_distances_word_is_not_evening(text):
    assert "start_min" not in ta.parse_time(ta.fix_typos(ta._n(text)))


@pytest.mark.parametrize("text", ["شو بتقدر تعمل", "مين انت؟", "شو اسمك", "what can you do"])
def test_about_reply(llm, text):
    reply, _ = talk("qa-about-" + text, text)
    assert "دليلك" in reply or "Daleelak" in reply


def test_free_places(llm):
    reply, debug = talk("qa-free", "اماكن مجانية")
    assert debug["tool_used"] == "free_places" and "مجاني" in reply


def test_free_parks_without_confirmed_fee_is_honest(llm):
    reply, _ = talk("qa-free-parks", "حدائق مجانية بعبدون")
    assert "مؤكد" in reply and "حديقة" in reply


def test_open_now_list(llm):
    reply, debug = talk("qa-open-now", "مطعم مفتوح هلا")
    assert debug["tool_used"] == "open_now"


def test_place_open_now_status(llm):
    reply, _ = talk("qa-place-now", "المتحف الاردني مفتوح هلا؟")
    assert "هلأ" in reply


def test_partial_unique_name(llm):
    reply, debug = talk("qa-partial", "متحف السيارات")
    assert debug["tool_used"] == "place_info" and "متحف السيارات الملكي" in reply


@pytest.mark.parametrize("text", ["مطاعم بالعبدلي", "كافيهات باللويبدة", "cafes in weibdeh", "كافيهات بالشمساني"])
def test_new_areas(llm, text):
    _, debug = talk("qa-area-" + text, text)
    assert debug["tool_used"] == "combined_search"


def test_mall_named_after_area_is_the_mall(llm):
    reply, debug = talk("qa-abdali-mall", "وين العبدلي مول")
    assert debug["tool_used"] == "place_info" and "خرائط" in reply


def test_two_categories_one_area(llm):
    reply, _ = talk("qa-two-cats", "مطاعم وكافيهات بعبدون")
    assert "تصنيف مطاعم" in reply and "تصنيف كافيهات" in reply


def test_two_areas_compound(llm):
    reply, debug = talk("qa-two-areas", "مطعم بالبلد وكافيه بجبل عمان")
    assert debug["tool_used"] == "compound_query"


def test_best_of_previous_list(llm):
    talk("qa-best-of", "مطاعم بعبدون")
    reply, debug = talk("qa-best-of", "مين افضلهم")
    assert debug["tool_used"] == "results_best"


def test_amenity_question_is_honest(llm):
    talk("qa-parking", "المدرج الروماني")
    reply, _ = talk("qa-parking", "هل في مواقف")
    assert "ما عندي معلومات مؤكدة" in reply


def test_place_to_place_distance(llm):
    reply, debug = talk("qa-p2p", "قديش بين متحف الاردن ودرج الكلحة")
    assert debug["tool_used"] == "distance_check" and "درج الكلحة" in reply


@pytest.mark.parametrize("typo,fixed", [("resturants in abdoun", "restaurants"), ("musuem near downtown", "museum")])
def test_english_typos(typo, fixed):
    assert fixed in chatbot.fix_english_typos(typo)


def test_english_typos_keep_real_words():
    assert chatbot.fix_english_typos("closest mall to Khalda") == "closest mall to Khalda"


def test_name_question_is_not_fish(llm):
    _, debug = talk("qa-fish", "شو اسمك")
    assert debug["tool_used"] != "search_by_text"


def test_percent_sign_not_in_english_names(llm):
    reply, _ = talk("qa-percent", "cafes open now")
    assert "%" not in reply


def test_near_me_without_location_asks_for_it(llm):
    reply, _ = talk("qa-near-me", "مسجد قريب مني")
    assert "شاركوا موقعكم" in reply


def test_near_me_with_location(llm):
    reply, debug = chatbot.ask_chatbot("كافيهات قريبة مني", session_id="qa-near-me-loc", location=(31.962, 35.904))
    assert debug["tool_used"] == "nearby_search" and "لموقعكم" in reply


def test_prayer_time_question_is_redirected(llm):
    reply, _ = talk("qa-prayer-time", "وقت صلاة الظهر")
    assert "مسجد" in reply and "مش ضمن خدماتي" in reply


def test_question_about_trip_question_explains_it(llm):
    talk("qa-trip-help", "خططلي رحلة")
    reply, debug = talk("qa-trip-help", "شو يعني؟")
    assert debug["tool_used"] == "trip_question" and "بسألك" in reply


def test_follow_up_area_keeps_category(llm):
    talk("qa-carry", "مطاعم بالشميساني")
    reply, debug = talk("qa-carry", "طيب وبعبدون؟")
    assert debug["tool_used"] == "combined_search" and "مطاعم" in reply and "عبدون" in reply


def test_follow_up_category_keeps_area(llm):
    talk("qa-carry2", "مطاعم بالشميساني")
    reply, debug = talk("qa-carry2", "والكافيهات؟")
    assert debug["tool_used"] == "combined_search" and "كافيهات" in reply and "الشميساني" in reply
