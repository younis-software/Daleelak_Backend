import uuid

import pytest

import chatbot


def talk(sid, text, location=None):
    return chatbot.ask_chatbot(text, sid, location)


def new_sid():
    return "dec28-" + uuid.uuid4().hex


def names(debug):
    return [p["name_ar"] for p in debug.get("places") or []]


def lat_of(name):
    return float(chatbot.get_place_summary(name)["latitude"])


def test_city_does_not_stick_after_maan(llm):
    sid = new_sid()
    talk(sid, "مساجد بمعان")
    _, debug = talk(sid, "متاحف بعمّان")
    assert names(debug)
    assert all(lat_of(n) >= 31.0 for n in names(debug))


def test_negation_is_not_a_search(llm):
    sid = new_sid()
    talk(sid, "مساجد بمعان")
    reply, debug = talk(sid, "ما بدي متاحف بمعان")
    assert debug["tool_used"] == "negation"
    assert not names(debug)
    assert "ما رح أعرضلك" in reply


def test_other_city_in_a_session_is_not_carried(llm):
    sid = new_sid()
    talk(sid, "مساجد بمعان")
    reply, debug = talk(sid, "مطاعم بإربد")
    assert not names(debug)


def test_unknown_named_place_is_not_a_weak_match(llm):
    reply, debug = talk(new_sid(), "وين مطعم القمر الأزرق؟")
    assert debug["tool_used"] == "no_answer"
    assert not names(debug)


def test_kafi_means_cafes(llm):
    sid = new_sid()
    talk(sid, "مطاعم بعبدون")
    _, debug = talk(sid, "بدي كافي بعبدون")
    assert names(debug)
    assert all("كافيهات" in chatbot._categories_of(n) for n in names(debug))


def test_singular_suggestion_gives_one_pick(llm):
    reply, debug = talk(new_sid(), "اقترحلي مطعم بجبل عمان")
    assert len(names(debug)) == 1
    assert reply.startswith("بقترحلك")


def test_hidden_gems_has_no_raw_scores(llm):
    reply, debug = talk(new_sid(), "اماكن مش مشهورة بعمان")
    assert debug["tool_used"] == "hidden_gems"
    assert "+0." not in reply
    assert "تقييم" in reply


def test_session_file_is_not_json():
    assert not chatbot.SESSION_FILE.endswith(".json")


def test_ordinal_after_single_result_list(llm):
    sid = new_sid()
    _, debug = talk(sid, "مسابح بخلدا")
    listed = names(debug)
    if len(listed) != 1:
        pytest.skip("list has more than one place")
    _, debug = talk(sid, "الاول")
    assert debug["tool_args"]["place_name"] == listed[0]


def test_ordinal_out_of_range(llm):
    sid = new_sid()
    _, debug = talk(sid, "ملاهي بعبدون")
    count = len(names(debug))
    reply, debug = talk(sid, "العاشر")
    if count >= 10:
        pytest.skip("long list")
    assert debug["tool_used"] == "ordinal_out_of_range"


@pytest.mark.parametrize("text, place", [
    ("مطعم هاشم بالبلد", "هاشم - وسط البلد"),
    ("وين مطعم هاشم بالبلد؟", "هاشم - وسط البلد"),
    ("هاشم بخلدا", "مطعم هاشم - خلدا"),
    ("Abdali Mall opening hours", "العبدلي مول"),
    ("درج الكلحة مفتوح هلأ؟", "درج الكلحة"),
    ("ألموند كوفي هاوس - شارع مكة مفتوح هلأ؟", "ألموند كوفي هاوس - شارع مكة"),
    ("رابط شارع الرينبو عالخريطة", "شارع الرينبو"),
    ("Ward Resaurants", "مطعم ورد"),
    ("Al-Ghamama", "مسجد الغمامة"),
])
def test_full_names_win(llm, text, place):
    _, debug = talk(new_sid(), text)
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == place


def test_typo_fixer_keeps_real_names():
    assert chatbot.fix_english_typos("Ward Resaurants") == "Ward Resaurants"
    assert chatbot.fix_english_typos("Al-Ghamama") == "Al-Ghamama"


def test_archaeological_word_is_not_a_place_name(llm):
    _, debug = talk(new_sid(), "وين في اماكن اثرية بجبل عمان")
    assert debug["tool_used"] != "place_info"
    assert all(lat_of(n) >= 31.0 for n in names(debug))


def test_qahwa_in_shobak_is_not_one_cafe(llm):
    _, debug = talk(new_sid(), "قهوة بالشوبك")
    assert debug["tool_used"] != "place_info"


def test_empty_category_in_city_says_so(llm):
    reply, debug = talk(new_sid(), "دلني على نوادي رياضية بمعان")
    assert not names(debug)
    assert "لم يتم العثور" not in reply
    assert "معان" in reply


def test_amusement_parks_are_not_gardens(llm):
    _, debug = talk(new_sid(), "amusement parks in amman")
    assert names(debug)
    assert all("ملاهي" in chatbot._categories_of(n) for n in names(debug))


def test_gardens_and_rides_is_not_an_unknown_name(llm):
    _, debug = talk(new_sid(), "حدائق وملاهي بعمان")
    assert debug["tool_used"] != "no_answer"


def test_question_after_choice_asks_which(llm):
    sid = new_sid()
    talk(sid, "مطعم المسيرة")
    _, debug = talk(sid, "مسجد أبو بكر الصديق")
    assert debug["tool_used"] == "place_choice"
    reply, debug = talk(sid, "وين موقعه؟")
    assert debug["tool_used"] == "place_choice"
    assert "المسيرة" not in reply
    _, debug = talk(sid, "الاول")
    assert debug["tool_used"] == "place_info"
    assert "بكر" in debug["tool_args"]["place_name"]


def test_english_name_with_hint_word_lists_branches(llm):
    _, debug = talk(new_sid(), "where is Galaxy Park")
    assert debug["tool_used"] == "place_choice"
    assert all("ملاهي" in chatbot._categories_of(n) for n in debug["tool_args"]["candidates"])


def test_amenity_word_inside_a_name_is_not_an_amenity_question(llm):
    reply, _ = talk(new_sid(), "tell me about Tea Parlour with waterpipe smoking")
    assert "confirmed information" not in reply


def test_amenity_question_on_mall(llm):
    reply, _ = talk(new_sid(), "في مواقف عند العبدلي مول؟")
    assert "مواقف" in reply


def test_university_word_is_not_a_place(llm):
    reply, debug = talk(new_sid(), "اقترحلي مطعم بالجامعة الاردنية")
    assert debug["tool_used"] != "get_recommendations"
    assert "الزوادة" not in reply


@pytest.mark.parametrize("text, a, b", [
    ("كم المسافة بين حمام الأسد وحديقة النور", "حمام الأسد", "حديقة النور"),
    ("كم المسافة بين كي كوفي وB Lahm", "كي كوفي", "B Lahm"),
    ("قديش بعد روبرتوز عمان عن فن بارك", "روبرتوز عمان", "فن بارك"),
])
def test_distance_between_two_named_places(llm, text, a, b):
    _, debug = talk(new_sid(), text)
    assert debug["tool_used"] == "distance_check"
    assert {debug["tool_args"]["place_name"], debug["tool_args"]["neighborhood"]} == {a, b}


def test_near_me_with_other_wording(llm):
    _, debug = talk(new_sid(), "كافي قريبة علي", [31.95, 35.91])
    assert debug["tool_used"] == "nearby_search"
    assert all(abs(p["latitude"] - 31.95) < 0.1 for p in debug["places"])


def test_near_me_in_petra_stays_in_maan(llm):
    reply, debug = talk(new_sid(), "اسواق شعبية قريب مني", [30.32, 35.48])
    assert not debug.get("places")
    assert "معان" in reply


@pytest.mark.parametrize("text", ["cinemas near wadi musa", "gyms near petra"])
def test_nearby_area_does_not_jump_to_amman(llm, text):
    _, debug = talk(new_sid(), text)
    assert all(p["latitude"] < 31 for p in debug.get("places") or [])


def test_area_alias_word_is_not_a_category(llm):
    _, debug = talk(new_sid(), "any mosques in gardens street?")
    assert names(debug)
    assert all("مساجد و اماكن دينية" in chatbot._categories_of(n) for n in names(debug))


def test_popular_markets_are_not_a_popular_cafe(llm):
    _, debug = talk(new_sid(), "افضل اسواق شعبية باللويبدة")
    assert debug["tool_used"] != "place_info"


@pytest.mark.parametrize("text, field", [
    ("شو رقم مسجد نبي الله زكريا عليه السلام؟", "phone"),
    ("رابط Amman Inn Hotel عالخريطة", "maps_link"),
    ("رابط عمان مول عالخريطة", "maps_link"),
])
def test_field_wording(llm, text, field):
    _, debug = talk(new_sid(), text)
    assert debug["tool_used"] == "place_info"
    assert field in (debug["tool_args"].get("fields") or [])


def test_english_name_in_petra_is_not_the_park(llm):
    _, debug = talk(new_sid(), "Petra Guest House opening hours")
    assert debug["tool_used"] == "place_info"


def test_duplicate_name_with_open_now_asks_which(llm):
    _, debug = talk(new_sid(), "مسجد ابو بكر الصديق مفتوح هلأ؟")
    assert debug["tool_used"] == "place_choice"


def test_sixth_item_of_a_list(llm):
    sid = new_sid()
    _, debug = talk(sid, "مولات بخلدا")
    listed = names(debug)
    assert len(listed) >= 6
    _, debug = talk(sid, "السادس")
    assert debug["tool_args"]["place_name"] == listed[5]


def test_archaeological_in_petra_famous_first_via_area(llm):
    _, debug = talk(new_sid(), "اماكن اثرية بالبترا")
    assert names(debug)[:3] == ["الخزنة", "السيق", "الدير"]


def test_ordinal_with_question_is_not_first_circle(llm):
    sid = new_sid()
    _, debug = talk(sid, "بدي مطاعم بعبدون")
    first = names(debug)[0]
    _, debug = talk(sid, "الأول وين موقعه؟")
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == first


def test_and_in_other_city_keeps_category(llm):
    sid = new_sid()
    talk(sid, "مطاعم بمعان")
    _, debug = talk(sid, "وبعمّان؟")
    assert names(debug)
    assert all(lat_of(n) >= 31.0 for n in names(debug))
    assert all("مطاعم" in chatbot._categories_of(n) for n in names(debug))


def test_and_in_maan_area_keeps_category(llm):
    sid = new_sid()
    talk(sid, "مطاعم بعبدون")
    _, debug = talk(sid, "وبوادي موسى؟")
    assert debug["tool_args"]["neighborhood"] == "وادي موسى"
    assert debug["tool_args"]["category"] == "مطاعم"


def test_city_word_does_not_reuse_old_area(llm):
    sid = new_sid()
    talk(sid, "كافيهات بعبدون")
    _, debug = talk(sid, "متاحف بعمان")
    assert (debug.get("tool_args") or {}).get("neighborhood") != "عبدون"


def test_bare_city_asks_for_type(llm):
    reply, debug = talk(new_sid(), "اماكن بعمان")
    assert debug["tool_used"] == "ask_category"
    assert "مطاعم" in reply


def test_distance_from_last_place(llm):
    sid = new_sid()
    talk(sid, "الخزنة")
    _, debug = talk(sid, "كم بعدها عن الدير")
    assert debug["tool_used"] == "distance_check"
    assert debug["tool_args"] == {"place_name": "الخزنة", "neighborhood": "الدير"}


def test_without_word_still_excludes_in_search(llm):
    _, debug = talk(new_sid(), "بدي مكان بدون مطاعم")
    assert not any("مطاعم" in chatbot._categories_of(n) for n in names(debug))


def test_where_is_full_name(llm):
    _, debug = talk(new_sid(), "وين the best cafe")
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == "the best cafe"


GROQ_MISSES = [
    ("مليت من البيت", "ideas"),
    ("زهقانة، شو أعمل اليوم؟", "ideas"),
    ("وين اطلع بالعيد", "ideas"),
    ("بدي إشي يغيّر جو", "ideas"),
    ("وين الناس بتطلع بالعادة", "ideas"),
    ("where do locals hang out", "ideas"),
    ("cheap date ideas", "cheap"),
    ("ارخص اماكن", "cheap"),
    ("ارخص اماكن بعمان", "cheap"),
    ("أرخص أماكن بعبدون", "cheap"),
    ("اماكن رخيصة بمعان", "cheap"),
    ("cheapest places", "cheap"),
    ("اماكن بسعر قليل", "cheap"),
    ("اعطيني فكرة لطلعة رخيصة", "ideas"),
    ("وين اروح بالشتا", "ideas"),
    ("بدي اشتري هدية", "gift"),
    ("بدي اروح عالبحر", "sea"),
    ("شو الاكلات المشهورة بالاردن", "dishes"),
    ("بدي مكان فيه شيشة", "shisha"),
    ("مكان فيه نت سريع", "amenity"),
    ("مكان مكيف", "amenity"),
    ("مكان مناسب لكبار السن", "elderly"),
    ("بدي اطلع برا عمان", "outside_amman"),
]


@pytest.mark.parametrize("question,rule", GROQ_MISSES)
def test_general_questions_do_not_depend_on_groq(llm, question, rule):
    llm.action = "off_topic"
    _, debug = talk(new_sid(), question)
    assert debug["tool_used"] == "search_by_text"
    assert debug["tool_args"]["user_query"] == rule
    assert names(debug)
    assert not llm.calls


def test_outing_ideas_have_no_mosques_and_offer_a_trip(llm):
    reply, debug = talk(new_sid(), "مليت من البيت")
    assert not any("مساجد و اماكن دينية" in chatbot._categories_of(n) for n in names(debug))
    assert "خططلي رحلة" in reply


def test_cheap_outing_lists_free_places_of_several_kinds(llm):
    _, debug = talk(new_sid(), "اعطيني فكرة لطلعة رخيصة")
    kinds = {chatbot._categories_of(n)[0] for n in names(debug)}
    assert len(kinds) >= 3
    assert "مساجد و اماكن دينية" not in kinds


def test_free_question_is_not_only_malls(llm):
    _, debug = talk(new_sid(), "في اشي مجاني؟")
    assert debug["tool_used"] == "free_places"
    assert {chatbot._categories_of(n)[0] for n in names(debug)} - {"مولات"}


def test_winter_ideas_are_indoor(llm):
    _, debug = talk(new_sid(), "وين اروح بالشتا")
    indoor = {"متاحف", "مولات", "سينما ومسارح", "مراكز ثقافية ومعارض", "كافيهات"}
    assert all(set(chatbot._categories_of(n)) & indoor for n in names(debug))


def test_sea_says_there_is_no_sea(llm):
    reply, _ = talk(new_sid(), "بدي اروح عالبحر")
    assert "ما في بحر" in reply


def test_elderly_gets_no_amusement_parks(llm):
    _, debug = talk(new_sid(), "مكان مناسب لكبار السن")
    assert not any("ملاهي" in chatbot._categories_of(n) for n in names(debug))


def test_friday_prayer_lists_mosques(llm):
    llm.action = "off_topic"
    _, debug = talk(new_sid(), "بدي اصلي الجمعة")
    assert names(debug)
    assert all("مساجد و اماكن دينية" in chatbot._categories_of(n) for n in names(debug))


def test_best_thing_in_petra_is_must_see(llm):
    llm.action = "opinion"
    reply, debug = talk(new_sid(), "شو احسن اشي بالبتراء")
    assert debug["tool_used"] == "must_see"
    assert "الخزنة" in reply


def test_plain_ok_is_a_short_ack(llm):
    llm.action = "greeting"
    reply, debug = talk(new_sid(), "طيب")
    assert reply.startswith("تمام")
    assert not llm.calls


def test_directions_to_petra(llm):
    reply, debug = talk(new_sid(), "كيف اروح عالبتراء")
    assert debug["tool_used"] == "directions"
    assert "maps/dir" in reply and "30.3224" in reply


def test_buses_to_petra_are_honest_with_route(llm):
    reply, debug = talk(new_sid(), "في باصات للبتراء؟")
    assert "ما عندي معلومات عن الباصات" in reply
    assert "travelmode=transit" in reply


def test_history_of_a_place_is_place_info(llm):
    _, debug = talk(new_sid(), "شو تاريخ المدرج الروماني")
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == "المدرج الروماني"


def test_going_to_petra_with_ticket_question(llm):
    _, debug = talk(new_sid(), "بدي اروح عالبتراء كم التذكرة")
    assert debug["tool_used"] == "petra_site"


@pytest.mark.parametrize("question", ["وين اروح؟", "بدي اشي حلو"])
def test_vague_questions_stay_unanswered(llm, question):
    _, debug = talk(new_sid(), question)
    assert debug["tool_used"] == "no_answer"


@pytest.mark.parametrize("question", ["ارخص اماكن", "أرخص أماكن بعمان", "اماكن رخيصة بالبلد", "ارخص اماكن بمعان",
                                      "cheapest places", "اماكن ببلاش", "في اشي مجاني؟", "اعطيني فكرة لطلعة رخيصة"])
def test_cheap_or_free_places_have_no_mosques(llm, question):
    _, debug = talk(new_sid(), question)
    assert names(debug)
    assert not any("مساجد و اماكن دينية" in chatbot._categories_of(n) for n in names(debug))


def test_cheapest_mosques_still_lists_mosques(llm):
    _, debug = talk(new_sid(), "ارخص مساجد")
    assert names(debug)
    assert all("مساجد و اماكن دينية" in chatbot._categories_of(n) for n in names(debug))


@pytest.mark.parametrize("question", ["بدي مكان فيه جو حلو", "شو في اشي جديد", "بدي مكان فيه اسماء حلوة", "مكان فيه ورد"])
def test_common_word_does_not_pick_a_place_by_name(llm, question):
    _, debug = talk(new_sid(), question)
    assert debug["tool_used"] == "no_answer"


@pytest.mark.parametrize("question,place", [("تراكس جو", "تراكس جو"), ("معرض اسماء", "معرض اسماء"), ("مطعم ورد", "مطعم ورد")])
def test_names_with_common_words_still_found(llm, question, place):
    _, debug = talk(new_sid(), question)
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == place


def test_place_name_with_city_like_word_is_not_another_city(llm):
    _, debug = talk(new_sid(), "كم المسافة بين منتزه يعقوب السلطي ووونكالاند")
    assert debug["tool_used"] == "distance_check"
    assert debug["tool_args"] == {"place_name": "منتزه يعقوب السلطي", "neighborhood": "وونكالاند"}


def test_hours_question_after_duplicate_name_asks_which(llm):
    sid = new_sid()
    talk(sid, "مسجد ابو بكر الصديق")
    _, debug = talk(sid, "متى بيفتح؟")
    assert debug["tool_used"] == "place_choice"


@pytest.mark.parametrize("question", ["Gaith opening hours", "when does Gaith open"])
def test_english_hours_words_keep_the_name(llm, question):
    _, debug = talk(new_sid(), question)
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == "غيث"


@pytest.mark.parametrize("question", ["كم متوسط تكلفة مطعم هاشم", "average cost at Hashem restaurant", "مطعم هاشم مفتوح هلأ؟"])
def test_cost_of_a_branch_name_asks_which_branch(llm, question):
    _, debug = talk(new_sid(), question)
    assert debug["tool_used"] == "place_choice"


@pytest.mark.parametrize("question", ["كم متوسط تكلفة مطعم جبران", "قديش بكلف مطعم جبران", "بكم الاكل بمطعم جبران",
                                      "مطعم جبران للشخص قديش", "مطعم جبران لعيلة قديش بيكلف", "مطعم جبران رخيص؟",
                                      "مطعم جبران غالي", "how much does Jubran restaurant cost"])
def test_cost_questions_about_a_place_answer_that_place(llm, question):
    _, debug = talk(new_sid(), question)
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == "مطعم جبران"
    assert debug["tool_args"]["fields"] == ["price_level"]


@pytest.mark.parametrize("follow", ["كم متوسط التكلفة", "قديش بكلف للشخص", "غالي؟"])
def test_cost_follow_up_uses_the_last_place(llm, follow):
    sid = new_sid()
    talk(sid, "مطعم جبران")
    _, debug = talk(sid, follow)
    assert debug["tool_used"] == "place_info"
    assert debug["tool_args"]["place_name"] == "مطعم جبران"


def test_average_cost_of_area_restaurants_is_not_a_price_filter(llm):
    _, debug = talk(new_sid(), "كم متوسط تكلفة مطاعم عبدون")
    assert debug["tool_args"]["price_level"] is None


@pytest.mark.parametrize("question,expected", [
    ("لو سمحت اهم الاماكن السياحية بعمان", "must_see"), ("شو بنزور بالبتراء", "must_see"),
    ("اخوي معالم البترا", "must_see"), ("what should i visit in amman ضروري", "must_see"),
    ("طيب شكرا", None), ("بدي اطلع بس مش عارف وين", "search_by_text"), ("اماكن مش غالية", "search_by_text"),
    ("شو الاماكن المجانية", "free_places"), ("قديش المسافة من مطعم جبران للمدرج الروماني", "distance_check"),
    ("مطعم جبران بعيد عن قلعة عمان؟", "distance_check"), ("بدي اروح على مطعم جبران", "directions"),
    ("بدي اروح على مطعم القمر الازرق", "no_answer"), ("كم تقييم مطعم الفيروز العتيق", "no_answer"),
])
def test_new_question_styles(llm, question, expected):
    _, debug = talk(new_sid(), question)
    assert debug["tool_used"] == expected


def test_near_me_trailing_word(llm):
    _, debug = talk(new_sid(), "في مقهى قريب؟", (31.95, 35.91))
    assert debug["tool_used"] == "nearby_search"


@pytest.mark.parametrize("follow,idx", [("طيب والخامس؟", 4), ("والتالت؟", 2)])
def test_ordinal_with_and_prefix(llm, follow, idx):
    sid = new_sid()
    _, first = talk(sid, "كافيهات بعبدون")
    _, debug = talk(sid, follow)
    assert debug["tool_args"]["place_name"] == names(first)[idx]


@pytest.mark.parametrize("follow,tool", [("كيف بوصله", "directions"), ("ابعتلي اللوكيشن", "place_info")])
def test_pronoun_follow_ups(llm, follow, tool):
    sid = new_sid()
    talk(sid, "مطعم جبران")
    _, debug = talk(sid, follow)
    assert debug["tool_used"] == tool
    assert debug["tool_args"]["place_name"] == "مطعم جبران"


def test_park_word_means_gardens(llm):
    _, debug = talk(new_sid(), "بارك بالصويفية")
    assert names(debug)
    assert all("حدائق" in chatbot._categories_of(n) for n in names(debug))
