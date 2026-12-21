import uuid

import pytest

import chatbot


def talk(*messages, location=None):
    session = f"named-{uuid.uuid4().hex}"
    out = None
    for m in messages:
        out = chatbot.ask_chatbot(m, session_id=session, location=location)
    return out


HASHEM = {"مطعم هاشم - خلدا", "مطعم هاشم خليفة", "هاشم - وسط البلد"}


@pytest.mark.parametrize("text", ["اعطيني موقع مطعم هاشم", "مطعم هاشم", "وين مطعم هاشم"])
def test_branch_name_lists_only_its_branches_with_links(llm, text):
    reply, debug = talk(text)
    names = {p["name_ar"] for p in debug["places"]}
    assert names == HASHEM
    assert debug["tool_used"] == "place_choice"
    assert reply.count("📍 https://") == 3
    assert "Falafel" not in reply


def test_route_to_branch_name_gives_route_links(llm):
    reply, debug = talk("اعطيني مسار موقع مطعم هاشم")
    assert debug["tool_used"] == "directions"
    assert reply.count("google.com/maps/dir/") == 3
    assert "لوين بدك تروح" not in reply


@pytest.mark.parametrize("answer, expected", [
    ("وسط البلد", "هاشم - وسط البلد"),
    ("خلدا", "مطعم هاشم - خلدا"),
    ("الثالث", None),
])
def test_choosing_a_branch_after_the_list(llm, answer, expected):
    session = f"named-{uuid.uuid4().hex}"
    _, first = chatbot.ask_chatbot("مطعم هاشم", session_id=session)
    reply, debug = chatbot.ask_chatbot(answer, session_id=session)
    want = expected or first["places"][2]["name_ar"]
    assert debug["places"][0]["name_ar"] == want
    assert len(debug["places"]) == 1


def test_route_to_chosen_branch(llm):
    reply, debug = talk("وين مطعم هاشم", "مسار الاول")
    assert "google.com/maps/dir/" in reply
    assert debug["places"][0]["name_ar"] in HASHEM


def test_full_branch_name_with_area_gives_that_place(llm):
    reply, debug = talk("مطعم هاشم وسط البلد")
    assert [p["name_ar"] for p in debug["places"]] == ["هاشم - وسط البلد"]


@pytest.mark.parametrize("text", ["مطعم جبري", "وين متحف الاردن", "عنوان مطعم جبران"])
def test_unique_names_still_answer_directly(llm, text):
    _, debug = talk(text)
    assert len(debug["places"]) == 1


@pytest.mark.parametrize("text", ["مطاعم وسط البلد", "مطاعم رخيصة في عبدون", "كافيه هادي بخلدا", "مطعم بعبدون"])
def test_area_searches_untouched(llm, text):
    _, debug = talk(text)
    assert len(debug["places"]) > 1
    assert debug["tool_used"] not in ("place_choice", "unknown_area")


def test_unknown_place_says_so_and_offers_alternatives(llm):
    reply, debug = talk("اعطيني موقع مطعم البيك")
    assert "مش موجود عنا بالبيانات" in reply
    assert "مطاعم" in reply and "شارك موقعك" in reply


def test_unknown_place_then_area_uses_its_category(llm):
    _, debug = talk("وين مطعم البيك", "عبدون")
    assert debug["places"] and all("مطاعم" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_unknown_place_then_yes_gives_same_category(llm):
    _, debug = talk("وين كافيه الكوكب", "اه")
    assert debug["places"] and all("كافيهات" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_unknown_place_then_by_area_asks_for_area(llm):
    reply, debug = talk("وين مطعم البيك", "حسب المنطقة")
    assert debug["tool_used"] == "ask_area"
    assert "المنطقة" in reply


def test_unknown_place_then_landmark_searches_near_it(llm):
    reply, debug = talk("وين مطعم البيك", "سيتي مول")
    assert "سيتي مول" in reply
    assert debug["places"] and all("مطاعم" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


@pytest.mark.parametrize("text, label", [("مطاعم بحي نزال", "حي نزال"), ("مطاعم جنب دوار الداخلية", "دوار الداخلية")])
def test_unknown_area_asks_instead_of_guessing(llm, text, label):
    reply, debug = talk(text)
    assert debug["tool_used"] == "unknown_area"
    assert f"«{label}»" in reply
    assert not debug["places"]
    assert "شارك موقعك" in reply


def test_unknown_area_then_known_area_keeps_category(llm):
    _, debug = talk("مطاعم بحي نزال", "الشميساني")
    assert debug["places"] and all("مطاعم" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_unknown_area_then_landmark(llm):
    reply, debug = talk("كافيهات بحي نزال", "سيتي مول")
    assert "سيتي مول" in reply
    assert debug["places"] and all("كافيهات" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_unknown_area_then_another_unknown_asks_again(llm):
    reply, debug = talk("مطاعم بحي نزال", "دوار الداخلية")
    assert debug["tool_used"] == "unknown_area"


def test_category_in_landmark_searches_near_it(llm):
    reply, debug = talk("مطاعم في سيتي مول")
    assert "سيتي مول" in reply
    assert all("مطاعم" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_city_outside_amman_with_category(llm):
    reply, debug = talk("مطاعم في الزرقاء")
    assert "بس" in reply and "عمّان" in reply and "معان" in reply
    assert not debug["places"]


@pytest.mark.parametrize("text, word", [("وين في بولينغ", "بولينغ"), ("صالة بولينغ بعبدون", "بولينغ"),
                                        ("وين في محل ملابس", "محل ملابس")])
def test_unknown_type_says_so_and_lists_types(llm, text, word):
    reply, debug = talk(text)
    assert f"«{word}» مش موجود عنا بالبيانات" in reply
    assert "مطاعم، كافيهات" in reply
    assert not debug["places"]


@pytest.mark.parametrize("text", ["مطاعم بالليل", "كافيهات بجلسات خارجية", "مطاعم رخيصه بعمان"])
def test_descriptive_words_are_not_areas(text):
    assert chatbot.unknown_area_reply(text, f"x-{uuid.uuid4().hex}", True, {}) is None


@pytest.mark.parametrize("text", ["هات معلومات عن مطعم هاشم", "احكيلي عن مطعم هاشم", "شو بتعرف عن مطعم هاشم",
                                  "تفاصيل مطعم هاشم", "رقم مطعم هاشم", "tell me about hashem restaurant"])
def test_info_phrasings_ask_which_branch(llm, text):
    reply, debug = talk(text)
    names = {p["name_ar"] for p in debug["places"]}
    assert len(names) >= 2 and names <= HASHEM
    assert "نكست روفتوب" not in reply and "مطعم جبران" not in reply


def test_near_a_shared_name_is_not_an_unknown_area(llm):
    _, debug = talk("مطاعم قريبة من هاشم")
    assert debug["tool_used"] != "unknown_area"


@pytest.mark.parametrize("first", [("مطعم هاشم", "الثاني"), ("حدائق الحسين",), ("مطعم جبران",)])
@pytest.mark.parametrize("ask, label", [("هات معلومات عن مطعم سنيوريتا", "مطعم سنيوريتا"),
                                        ("هات معلومات عن حدائق ساروش", "حدائق ساروش"),
                                        ("معلومات عن مطعم سنيوريتا", "مطعم سنيوريتا"),
                                        ("مطعم سنيوريتا", "مطعم سنيوريتا"),
                                        ("كافيه ساروش", "كافيه ساروش")])
def test_unknown_name_never_falls_back_to_last_place(llm, first, ask, label):
    reply, debug = talk(*first, ask)
    assert f"«{label}» مش موجود عنا بالبيانات" in reply
    assert not debug["places"]


def test_known_name_after_unknown_one_is_answered_directly(llm):
    reply, debug = talk("هات معلومات عن حدائق ساروش", "هات معلومات عن مطعم جبران")
    assert [p["name_ar"] for p in debug["places"]] == ["مطعم جبران"]


def test_new_known_name_overrides_last_place(llm):
    _, debug = talk("مطعم هاشم", "الثاني", "هات معلومات عن حديقة الملك عبدالله")
    assert debug["places"][0]["name_ar"] == "حدائق الملك عبدالله الثاني"


def test_pronoun_still_uses_last_place(llm):
    _, debug = talk("هات معلومات عن مطعم جبران", "شو دوامه")
    assert debug["places"][0]["name_ar"] == "مطعم جبران"


@pytest.mark.parametrize("follow", ["بنفس منطقة حدائق الملك عبد الله الثاني", "بنفس منطقة حدائق الملك عبد الله",
                                    "جنب حدائق الملك عبدالله الثاني"])
def test_same_area_as_known_place_after_unknown_one(llm, follow):
    reply, debug = talk("بدي معلومات عن مطعم حايترا", follow)
    assert debug["tool_used"] == "nearby_to_place"
    assert "حدائق الملك عبدالله الثاني" in reply
    assert debug["places"] and all("مطاعم" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_same_area_without_category_asks_then_uses_answer(llm):
    reply, debug = talk("بنفس منطقة حدائق الملك عبد الله")
    assert debug["tool_used"] == "ask_category"
    session = f"named-{uuid.uuid4().hex}"
    chatbot.ask_chatbot("بنفس منطقة حدائق الملك عبد الله", session_id=session)
    reply, debug = chatbot.ask_chatbot("كافيهات", session_id=session)
    assert "حدائق الملك عبدالله الثاني" in reply
    assert all("كافيهات" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_same_area_uses_last_search_category(llm):
    reply, debug = talk("كافيهات بعبدون", "بنفس منطقة متحف الاردن")
    assert "متحف الأردن" in reply
    assert all("كافيهات" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_category_in_same_area_phrase(llm):
    reply, debug = talk("كافيهات بنفس منطقة سيتي مول")
    assert "سيتي مول" in reply
    assert all("كافيهات" in chatbot._categories_of(p["name_ar"]) for p in debug["places"])


def test_roundabout_is_not_fuzzy_matched_to_a_place(llm):
    reply, debug = talk("مطاعم جنب دوار الداخلية")
    assert "مسجد" not in reply
    assert debug["tool_used"] == "unknown_area"


def test_very_close_places_are_shown_as_walking():
    rows = [{"name": "A", "distance_km": 0.25}, {"name": "B", "distance_km": 0.03}]
    out = chatbot._apply_road_distances((31.9457655, 35.9271977), rows)
    assert all(r["distance_type"] == "walk" for r in out)
    assert "مشي" in chatbot._distance_line(out[0], True)
    assert "بالسيارة" not in chatbot._distance_line(out[0], True)
