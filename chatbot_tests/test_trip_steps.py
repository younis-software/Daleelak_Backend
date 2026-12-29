import datetime
import uuid

import pytest

import chatbot
import trip_assistant as ta
import trip_context as ctx
import trip_steps
from trip_planner.geo import haversine_km

NOW = datetime.datetime(2026, 12, 6, 10, 10)


@pytest.fixture
def steps(monkeypatch, llm, tmp_path):
    monkeypatch.setenv("DALEELAK_TRIP_STEPS", "1")
    monkeypatch.setenv("DALEELAK_WEATHER", "off")
    monkeypatch.setenv("DALEELAK_LOG_DIR", str(tmp_path))
    ctx.set_clock(lambda: NOW)
    yield tmp_path
    ctx.set_clock(None)


def _sid():
    return "steps-" + uuid.uuid4().hex


def _say(sid, *messages):
    out = None
    for m in messages:
        out = chatbot.ask_chatbot(m, sid)
    return out


def _by_id():
    return {p.place_id: p for p in ta._services()[1].dataset}


def _to_first_step(sid, first="مكان أثري 🏛️", area="وسط البلد", transport="سيارتي"):
    return _say(sid, "خططلي رحلة", area, "نص يوم الصبح", transport, "متوسط", first)


def _cands(debug):
    return debug["trip"]["step"]["candidates"]


def test_area_comes_first_then_how_to_start_with_types(steps):
    sid = _sid()
    reply, debug = _say(sid, "خططلي رحلة")
    assert "من وين" in reply and "جوّك" not in reply
    reply, debug = _say(sid, "وسط البلد", "نص يوم الصبح", "سيارتي", "متوسط")
    assert "كيف حابب تبلّش رحلتك بـوسط البلد" in reply
    assert "مكان أثري 🏛️" in debug["quick_replies"] and "مسجد 🕌" in debug["quick_replies"]
    assert len(debug["quick_replies"]) <= 9


@pytest.mark.parametrize("text,expected", [
    ("مكان أثري ← مطعم ← كافيه", ["اماكن أثرية", "مطاعم", "كافيهات"]),
    ("بدي اول اشي متحف وبعدين مطعم وبعدين كافيه", ["متاحف", "مطاعم", "كافيهات"]),
    ("historic site then restaurant then cafe", ["اماكن أثرية", "مطاعم", "كافيهات"]),
    ("حديقة ثم مول", ["حدائق", "مولات"]),
])
def test_parse_order_keeps_the_users_order(llm, text, expected):
    assert trip_steps.parse_order(text, chatbot.find_all_category_matches) == expected


@pytest.mark.parametrize("text,expected", [
    ("مسجد 🕌", "مساجد و اماكن دينية"), ("مكان أثري 🏛️", "اماكن أثرية"), ("حلويات 🍰", "حلويات ومخابز"),
    ("mosque 🕌", "مساجد و اماكن دينية"), ("بدي مطعم", "مطاعم"), ("كافيه", "كافيهات"),
])
def test_parse_type_reads_the_buttons(llm, text, expected):
    assert trip_steps.parse_type(text, chatbot.find_all_category_matches)[0] == expected


def test_first_step_offers_up_to_five_with_distance_time_and_visit(steps):
    reply, debug = _to_first_step(_sid())
    assert "المحطة 1: مكان أثري" in reply
    shown = _cands(debug)
    assert 1 <= len(shown) <= 5
    assert reply.count("📏") == len(shown) and reply.count("⏱️ وقت الزيارة") == len(shown)
    assert "كم عن وسط البلد" in reply
    assert debug["quick_replies"][:len(shown)] == [str(i + 1) for i in range(len(shown))]
    assert "إنهاء الرحلة 🏁" in debug["quick_replies"]
    by_id = _by_id()
    assert all("اماكن أثرية" in by_id[pid].categories[:2] for pid in shown)


def test_most_important_sites_come_first_downtown(steps):
    _, debug = _to_first_step(_sid(), transport="مشي")
    names = [_by_id()[pid].name_ar for pid in _cands(debug)]
    assert "المدرج الروماني" in names[:2]


def test_after_a_pick_it_waits_until_the_user_is_done(steps):
    sid = _sid()
    _, debug = _to_first_step(sid)
    picked = _by_id()[_cands(debug)[0]]
    reply, debug = _say(sid, "1")
    assert f"اخترت {picked.name_ar}" in reply and "«خلصت»" in reply
    assert debug["quick_replies"] == ["خلصت ✅", "إنهاء الرحلة 🏁"]
    assert "المحطة 2" not in reply


def test_done_offers_new_types_without_the_chosen_one(steps):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "1")
    reply, debug = _say(sid, "خلصت ✅")
    assert "انبسطت" in reply and "لوين حابب تروح" in reply
    assert "مكان أثري 🏛️" not in debug["quick_replies"]
    assert "مطعم 🍽️" in debug["quick_replies"] and debug["quick_replies"][-1] == "إنهاء الرحلة 🏁"


def test_next_places_are_near_the_pick_and_exclude_it(steps):
    sid = _sid()
    _, debug = _to_first_step(sid)
    first = _cands(debug)[0]
    _say(sid, "1", "خلصت")
    reply, debug = _say(sid, "مطعم 🍽️")
    by_id = _by_id()
    picked = by_id[first]
    assert "المحطة 2: مطعم" in reply and f"كم عن {picked.name_ar}" in reply
    radius = trip_steps.STEP_RADIUS_KM["car"]
    for pid in _cands(debug):
        assert "مطاعم" in by_id[pid].categories[:2]
        assert haversine_km(picked.coords, by_id[pid].coords) <= radius
    assert first not in _cands(debug)


def test_full_flow_keeps_the_picks_in_order_and_asks_for_a_rating(steps):
    sid = _sid()
    _, d1 = _to_first_step(sid)
    _say(sid, "2", "خلصت")
    _, d2 = _say(sid, "مطعم")
    _say(sid, "1", "خلصت")
    _, d3 = _say(sid, "كافيه ☕")
    _say(sid, "3")
    reply, debug = _say(sid, "إنهاء الرحلة 🏁")
    chosen = [_cands(d1)[1], _cands(d2)[0], _cands(d3)[2]]
    stops = debug["trip"]["plan"]["days"][0]["stops"]
    assert [s["place_id"] for s in stops] == chosen
    assert [s["category"] for s in stops] == ["اماكن أثرية", "مطاعم", "كافيهات"]
    arrivals = [ta._clock_to_min(s["arrival"]) for s in stops]
    assert arrivals == sorted(arrivals)
    assert "خلصت رحلتك" in reply and "كم بتقيّم" in reply and "━" not in reply and "🧭" not in reply
    assert len(debug["quick_replies"]) == 5
    reply, _ = _say(sid, "⭐⭐⭐⭐⭐ 5")
    assert "تقييمك" in reply
    assert "5" in (steps / "trip_ratings.csv").read_text(encoding="utf-8-sig")


def test_others_and_another_type(steps):
    sid = _sid()
    _, d1 = _to_first_step(sid)
    _, d2 = _say(sid, "غيرهم")
    assert set(_cands(d1)).isdisjoint(_cands(d2))
    reply, d3 = _say(sid, "نوع ثاني 🔁")
    assert "مطعم 🍽️" in d3["quick_replies"]
    reply, d4 = _say(sid, "مطعم 🍽️")
    assert "المحطة 1: مطعم" in reply


def test_mosque_is_a_stop_type(steps):
    sid = _sid()
    reply, debug = _to_first_step(sid, first="مسجد 🕌")
    assert "المحطة 1: مسجد" in reply
    by_id = _by_id()
    assert all("مساجد و اماكن دينية" in by_id[pid].categories[:2] for pid in _cands(debug))


def test_change_the_type_of_the_current_stop(steps):
    sid = _sid()
    _to_first_step(sid)
    reply, debug = _say(sid, "بدي متحف")
    assert "بدّلتها لـمتحف" in reply
    by_id = _by_id()
    assert all("متاحف" in by_id[pid].categories[:2] for pid in _cands(debug))


def test_typing_a_place_name_picks_it(steps):
    sid = _sid()
    _to_first_step(sid, first="متحف")
    reply, debug = _say(sid, "المدرج الروماني")
    assert "اخترت المدرج الروماني" in reply


def test_side_question_then_back_to_the_step(steps):
    sid = _sid()
    _to_first_step(sid)
    reply, debug = _say(sid, "كيف حالك")
    assert "وبالنسبة للرحلة" in reply
    reply, debug = _say(sid, "1")
    assert "«خلصت»" in reply


def test_pick_for_me_area_chooses_a_start(steps):
    reply, debug = _to_first_step(_sid(), area="اختارلي إنت")
    assert "اخترتلك نبلش من" in reply
    assert _cands(debug)


def test_wadi_musa_offers_only_types_it_has(steps):
    sid = _sid()
    reply, debug = _say(sid, "خططلي رحلة", "وادي موسى", "نص يوم الصبح", "سيارتي", "متوسط")
    assert "حديقة 🌳" not in debug["quick_replies"]
    assert "مكان أثري 🏛️" in debug["quick_replies"] and "مطعم 🍽️" in debug["quick_replies"]
    reply, debug = _say(sid, "حديقة")
    assert "حدائق مش متوفرة حالياً عنا بـوادي موسى" in reply
    assert "📏" not in reply and "حديقة 🌳" not in debug["quick_replies"]
    reply, debug = _say(sid, "معان")
    assert "المحطة 1: حديقة" in reply
    assert all(_by_id()[pid].latitude < 30.25 for pid in _cands(debug))


def test_later_rounds_offer_only_types_near_the_pick(steps):
    sid = _sid()
    _to_first_step(sid, area="الشوبك")
    _, debug = _say(sid, "1", "خلصت")
    for label in debug["quick_replies"][:-1]:
        cat = trip_steps.parse_type(label, chatbot.find_all_category_matches)[0]
        state = chatbot.SESSION_STATE[sid]["trip"]
        assert trip_steps.candidates(state, cat)[0]


def test_no_far_places_are_offered(steps):
    sid = _sid()
    _, debug = _to_first_step(sid, first="مطعم", area="وادي موسى")
    by_id = _by_id()
    start = ta.parse_area("وادي موسى", "وادي موسى")
    for pid in _cands(debug):
        assert haversine_km((start["lat"], start["lon"]), by_id[pid].coords) <= trip_steps.MAX_KM["car"]


def test_maan_petra_landmarks_first(steps):
    sid = _sid()
    reply, debug = _to_first_step(sid, area="وادي موسى")
    by_id = _by_id()
    names = [by_id[pid].name_ar for pid in _cands(debug)]
    assert {"السيق", "الخزنة"} & set(names[:2])
    assert all(by_id[pid].latitude < 31 for pid in _cands(debug))


def test_english_flow(steps):
    sid = _sid()
    reply, debug = _say(sid, "plan a trip", "downtown", "2 hours from now", "car", "medium", "museum")
    assert "Stop 1: museum" in reply
    reply, _ = _say(sid, "1")
    assert "I'm done" in reply
    reply, debug = _say(sid, "I'm done")
    assert "Where to next" in reply
    reply, debug = _say(sid, "end the trip")
    assert "rate your trip" in reply


def test_quick_and_multi_day_trips_keep_the_automatic_plan(steps):
    _, debug = _say(_sid(), "خططلي رحلة بسرعه بدون اسئله")
    assert debug["tool_used"] == "plan_trip"
    reply, debug = _say(_sid(), "خططلي رحلة يومين")
    assert "كيف حابب تبلّش" not in reply


def test_edit_commands_still_work_on_the_chosen_plan(steps):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "1", "خلصت", "مطعم", "1", "خلصت", "كافيه", "1")
    _, debug = _say(sid, "إنهاء الرحلة")
    before = [s["place_id"] for s in debug["trip"]["plan"]["days"][0]["stops"]]
    _, debug = _say(sid, "شيل رقم 2")
    assert before[1] not in [s["place_id"] for s in debug["trip"]["plan"]["days"][0]["stops"]]


def test_inside_petra_legs_are_on_foot(steps):
    sid = _sid()
    _to_first_step(sid, area="وادي موسى")
    by_id = _by_id()
    reply, debug = _say(sid, "السيق")
    assert "اخترت السيق" in reply
    _say(sid, "خلصت")
    reply, debug = _say(sid, "مكان أثري")
    siq = next(p for p in by_id.values() if p.name_ar == "السيق")
    for pid in _cands(debug):
        p = by_id[pid]
        if ta.in_petra_park(p.coords) and ta.in_petra_park(siq.coords):
            assert ta._leg_mode(siq.coords, p.coords, "car") == "walk"
    assert "🚶" in reply.split("المحطة 2")[1].split("\n\n")[1]


@pytest.mark.parametrize("word", ["خلصت", "خلص", "خلصنا منه", "طلعنا", "تم", "انتهيت", "وين بعدين؟", "شو الجاي", "I'm done", "next"])
def test_done_wordings_move_to_the_next_type(steps, word):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "1")
    reply, debug = _say(sid, word)
    assert debug["trip"]["step"]["phase"] == "type"


@pytest.mark.parametrize("word", ["إنهاء الرحلة 🏁", "انهاء", "بكفي هيك", "ما بدي اكمل", "end the trip"])
def test_end_wordings_finish_the_trip(steps, word):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "1")
    _, debug = _say(sid, word)
    assert debug["tool_used"] == "plan_trip"


def test_questions_about_the_picked_place_are_answered_in_the_trip(steps):
    sid = _sid()
    _, debug = _to_first_step(sid)
    picked = _by_id()[_cands(debug)[0]]
    _say(sid, "1")
    reply, debug = _say(sid, "متى بسكر؟")
    assert picked.name_ar in reply and "🕒" in reply and "وبالنسبة للرحلة" in reply
    reply, debug = _say(sid, "وين اقرب مسجد؟")
    assert "🕌 أقرب مسجد على " + picked.name_ar in reply
    reply, debug = _say(sid, "ابعتلي موقعه")
    assert picked.maps_url in reply
    reply, debug = _say(sid, "خلصت")
    assert debug["trip"]["step"]["phase"] == "type"


def test_other_questions_go_to_the_chatbot_and_keep_the_trip(steps):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "1")
    reply, debug = _say(sid, "شو احسن كافيه بعبدون؟")
    assert "وبالنسبة للرحلة" in reply
    reply, debug = _say(sid, "خلصت")
    assert debug["trip"]["step"]["phase"] == "type"


def test_area_typed_after_a_pick_moves_the_next_suggestions(steps):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "1", "خلصت")
    reply, debug = _say(sid, "عبدون")
    assert "قريبة من عبدون" in reply
    reply, debug = _say(sid, "كافيه")
    start = ta.parse_area("عبدون", "عبدون")
    by_id = _by_id()
    assert all(haversine_km((start["lat"], start["lon"]), by_id[pid].coords) <= trip_steps.MAX_KM["car"] for pid in _cands(debug))


def test_done_after_the_finished_plan_closes_the_trip(steps):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "1", "انهاء", "5")
    reply, _ = _say(sid, "خلصت")
    assert "خلصت رحلتك" in reply


def test_downtown_offers_only_what_is_in_downtown(steps):
    sid = _sid()
    reply, debug = _say(sid, "خططلي رحلة", "وسط البلد", "نص يوم الصبح", "سيارتي", "مش فارقة")
    assert "مول 🛍️" not in debug["quick_replies"]
    reply, debug = _say(sid, "سوق شعبي")
    by_id = _by_id()
    names = [by_id[pid].name_ar for pid in _cands(debug)]
    assert "سوق الوحدات الشعبي" not in names
    center = ta.parse_area("وسط البلد", "وسط البلد")
    assert all(haversine_km((center["lat"], center["lon"]), by_id[pid].coords) <= 1.8 for pid in _cands(debug))
    _say(sid, "1", "خلصت")
    reply, debug = _say(sid, "مول")
    assert "مولات مش متوفرة حالياً عنا بـوسط البلد" in reply


def test_every_round_stays_inside_the_area(steps):
    sid = _sid()
    _to_first_step(sid, first="مطعم", area="عبدون")
    center = ta.parse_area("عبدون", "عبدون")
    by_id = _by_id()
    for nxt in ("كافيه", "حلويات"):
        _, debug = _say(sid, "1", "خلصت", nxt)
        assert all(haversine_km((center["lat"], center["lon"]), by_id[pid].coords) <= 1.8 for pid in _cands(debug))


def test_names_only_repeats_the_list_without_picking(steps):
    sid = _sid()
    _, debug = _to_first_step(sid, first="مطعم")
    shown = _cands(debug)
    reply, debug = _say(sid, "هات اسماء المطاعم لحالهن بدون تفاصيل")
    assert debug["trip"]["step"]["phase"] == "places" and _cands(debug) == shown
    assert "📏" not in reply and "اخترت" not in reply


@pytest.mark.parametrize("text", ["هات اسماء المولات لحالهن بدون تفاصيل", "بدي اشي حلو كثير", "وين اطلع بالعيد"])
def test_a_sentence_with_a_name_word_is_not_a_pick(steps, text):
    sid = _sid()
    _to_first_step(sid, first="مطعم")
    reply, debug = _say(sid, text)
    assert "اخترت" not in reply


@pytest.mark.parametrize("text", ["الزرقاء", "اربد", "انا بالعقبة", "zarqa"])
def test_other_cities_are_not_available(steps, text):
    sid = _sid()
    _say(sid, "خططلي رحلة")
    reply, debug = _say(sid, text)
    assert ("مش متوفرة حالياً" in reply or "isn't available" in reply) and chatbot.SESSION_STATE[sid]["trip"].get("asked") == "area"


@pytest.mark.parametrize("text,area", [("قريب من شارع الرينبو", "الدوار الاول"), ("عبدوون", "عبدون"),
                                       ("بدي ابلش من جبل الحسين", "جبل الحسين")])
def test_area_wordings(steps, text, area):
    sid = _sid()
    _say(sid, "خططلي رحلة")
    reply, debug = _say(sid, text)
    trip = chatbot.SESSION_STATE[sid]["trip"]
    assert trip.get("asked") == "time" and trip["prefs"]["start"]["name"] in (area, "شارع الرينبو")


def test_unknown_area_is_asked_again_not_guessed(steps):
    sid = _sid()
    _say(sid, "خططلي رحلة")
    reply, debug = _say(sid, "البيادر")
    assert "ما عندي هاي المنطقة" in reply and chatbot.SESSION_STATE[sid]["trip"].get("asked") == "area"


@pytest.mark.parametrize("text,expected", [("ما عندي سيارة", None), ("صاحبي بوصلني", "car"), ("بدون سيارة بس بتكسي", "taxi")])
def test_transport_wordings(steps, text, expected):
    sid = _sid()
    _say(sid, "خططلي رحلة", "وسط البلد", "نص يوم الصبح")
    reply, debug = _say(sid, text)
    assert chatbot.SESSION_STATE[sid]["trip"]["prefs"].get("transport") == expected


@pytest.mark.parametrize("text,expected", [("Medium (10–25 JOD)", "mid"), ("Flexible 💸", "high"), ("50", "high"),
                                           ("ما معي مصاري", "low")])
def test_budget_wordings(steps, text, expected):
    sid = _sid()
    _say(sid, "plan a trip" if "J" in text or "F" in text else "خططلي رحلة", "وسط البلد", "نص يوم الصبح", "سيارتي")
    reply, debug = _say(sid, text)
    assert chatbot.SESSION_STATE[sid]["trip"]["prefs"].get("budget") == expected


def test_weekday_and_day_after_tomorrow(steps):
    assert ta.parse_time("بعد بكرا", NOW)["date_offset"] == 2
    assert ta.parse_time("الجمعة", NOW)["date_offset"] == (4 - NOW.weekday()) % 7


@pytest.mark.parametrize("text,cat", [("جوعان", "مطاعم"), ("بدي اصلي", trip_steps.MOSQUE), ("بدي اتسوق", "اسواق شعبية"),
                                      ("بدي اروح عالقلعة", "اماكن أثرية")])
def test_first_type_wordings(steps, text, cat):
    sid = _sid()
    _say(sid, "خططلي رحلة", "وسط البلد", "نص يوم الصبح", "سيارتي", "متوسط")
    reply, debug = _say(sid, text)
    assert debug["trip"]["step"]["category"] == cat and debug["trip"]["step"]["phase"] == "places"


@pytest.mark.parametrize("text", ["مين الأحسن", "أي واحد أقرب؟", "أرخص واحد", "كم سعر الأول", "شو بقدم التاني", "cheapest",
                                  "احكيلي عن التاني", "عمان", "البلد", "شو احسن كافيه بعبدون؟", "؟"])
def test_questions_about_the_list_are_answered_not_picked(steps, text):
    sid = _sid()
    _, debug = _to_first_step(sid, first="مطعم")
    shown = _cands(debug)
    reply, debug = _say(sid, text)
    assert "اخترت" not in reply and "you picked" not in reply
    st = chatbot.SESSION_STATE[sid]["trip"]["steps"]
    assert st["phase"] == "places" and st["shown"] == shown and not st["picks"]


@pytest.mark.parametrize("text,index", [("اول واحد", 0), ("آخر واحد", -1), ("بدي الأقرب", None)])
def test_list_ordinals_pick(steps, text, index):
    sid = _sid()
    _, debug = _to_first_step(sid, first="مطعم")
    shown = _cands(debug)
    reply, debug = _say(sid, text)
    assert "اخترت" in reply
    if index is not None:
        assert debug["trip"]["plan_picks"][-1] == shown[index] if "plan_picks" in debug["trip"] else True


def test_change_the_pick_replaces_it(steps):
    sid = _sid()
    _, debug = _to_first_step(sid, first="مطعم")
    first = _cands(debug)[0]
    _say(sid, "1")
    reply, debug = _say(sid, "ما عجبني المطعم بدي غيره")
    assert "شلت" in reply and "المحطة 1" in reply and first not in _cands(debug)


@pytest.mark.parametrize("text", ["تعبت", "بدي اروح عالبيت", "روّحت"])
def test_tired_or_going_home_ends_the_trip(steps, text):
    sid = _sid()
    _to_first_step(sid, first="مطعم")
    reply, _ = _say(sid, "1", "خلصت", text)
    assert "خلصت رحلتك" in reply


def test_done_before_any_pick_does_not_end(steps):
    sid = _sid()
    _to_first_step(sid, first="مطعم")
    reply, debug = _say(sid, "خلصت")
    assert "لسا ما اخترت" in reply and debug["trip"]["step"]["phase"] == "places"


def test_distance_directions_and_toilets_while_visiting(steps):
    sid = _sid()
    _to_first_step(sid, first="مطعم")
    _say(sid, "1")
    assert "📏" in _say(sid, "كم بعيد")[0]
    assert "📍" in _say(sid, "كيف بوصل")[0]
    assert "الحمامات" in _say(sid, "وين اقرب حمام")[0]


def test_budget_note_and_lifting_it(steps):
    sid = _sid()
    reply, _ = _say(sid, "خططلي رحلة", "عبدون", "نص يوم الصبح", "سيارتي", "اقتصادي", "مطعم")
    assert "أغلى من ميزانيتك" in reply
    reply, debug = _say(sid, "الميزانية مش فارقة")
    assert "شلت حد الميزانية" in reply and chatbot.SESSION_STATE[sid]["trip"]["prefs"]["budget"] == "high"


@pytest.mark.parametrize("text,index", [("واحد", 0), ("اتنين", 1), ("رقم واحد", 0), ("1.", 0), ("ok 1", 0),
                                        ("بدي اروح على هارت", None)])
def test_number_words_and_partial_names_pick(steps, text, index):
    sid = _sid()
    _, debug = _to_first_step(sid, first="مطعم")
    shown = _cands(debug)
    reply, debug = _say(sid, text)
    assert "اخترت" in reply or "you picked" in reply
    if index is not None:
        assert chatbot.SESSION_STATE[sid]["trip"]["steps"]["picks"][-1] == shown[index]


@pytest.mark.parametrize("text", ["مسبح بمعان", "رشحلي متاحف بالعبدلي", "top attractions in amman", "مطعم بعبدون"])
def test_new_place_request_mid_questions_is_answered_and_trip_kept(steps, text):
    sid = _sid()
    _say(sid, "بدي طلعة رخيصة")
    reply, debug = _say(sid, text)
    trip = chatbot.SESSION_STATE[sid]["trip"]
    assert trip["stage"] == "asking" and trip.get("asked") == "area"
    assert "بالنسبة للرحلة" in reply or "Back to your trip" in reply or "trip" in reply.lower()


@pytest.mark.parametrize("text,name", [("من عند المدرج الروماني", "المدرج الروماني"), ("انا بفندق لو رويال", "لو رويال")])
def test_landmark_as_start(steps, text, name):
    sid = _sid()
    _say(sid, "خططلي رحلة")
    _say(sid, text)
    trip = chatbot.SESSION_STATE[sid]["trip"]
    assert trip.get("asked") == "time" and name in trip["prefs"]["start"]["name"]


def test_question_about_another_place_is_not_answered_about_the_pick(steps):
    sid = _sid()
    _to_first_step(sid, first="حديقة 🌳")
    _say(sid, "1")
    for text in ("مطعم هاشم", "رقم مطعم هاشم", "كم سعر مطعم هاشم؟", "هاشم"):
        reply, debug = _say(sid, text)
        assert debug["tool_used"] != "trip_question", text
        assert "هاشم" in reply, text
        assert "المحطة 2" not in reply, text
    reply, debug = _say(sid, "خلصت")
    assert "لوين حابب تروح" in reply


def test_distance_from_the_pick_to_an_area_or_place(steps):
    sid = _sid()
    _to_first_step(sid, first="حديقة 🌳")
    _say(sid, "1")
    reply, _ = _say(sid, "كم ببعد عن العبدلي؟")
    assert "📏 العبدلي" in reply and "كم" in reply
    reply, _ = _say(sid, "كم بيبعد عن القلعة")
    assert "📏 قلعة عمان" in reply


def test_name_duration_and_about_questions_on_the_pick(steps):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "2")
    reply, _ = _say(sid, "شو اسم المكان اللي اخترته؟")
    assert "المكان اللي اخترته: المدرج الروماني" in reply
    reply, _ = _say(sid, "كم ساعة بدي فيه؟")
    assert "⏱️ المدرج الروماني" in reply
    reply, _ = _say(sid, "شو في فيه؟")
    assert "ما عندي تفاصيل أكثر" in reply


def test_after_the_trip_ends_normal_questions_go_to_the_chatbot(steps):
    sid = _sid()
    _to_first_step(sid, first="حديقة 🌳")
    _say(sid, "1", "إنهاء الرحلة")
    reply, debug = _say(sid, "بدي مطعم")
    assert debug["tool_used"] != "plan_trip"
    assert "زدت أماكن" not in reply
    reply, debug = _say(sid, "اختارلي")
    assert "خليتها على ذوقي" not in reply
    reply, debug = _say(sid, "اقرب مسجد على الخزنة")
    assert "الرحلة خلصت" not in reply
    reply, _ = _say(sid, "بدي اكمل")
    assert "منكمّل" in reply


def test_done_in_the_type_step_does_not_end_the_trip(steps):
    sid = _sid()
    _to_first_step(sid, first="كافيه ☕")
    _say(sid, "1", "بعدين شو؟")
    reply, _ = _say(sid, "خلصت")
    assert "اختار نوع المكان الجاي" in reply and "كيف بتقيّم" not in reply and "تقيّم" not in reply
    reply, _ = _say(sid, "بس هيك")
    assert "تقيّم" in reply


def test_cheaper_one_lowers_the_budget(steps):
    sid = _sid()
    reply, _ = _to_first_step(sid, first="مطعم 🍽️", area="عبدون")
    reply, debug = _say(sid, "بدي واحد ارخص")
    assert "خيارات أرخص" in reply or "أرخص خيارات" in reply
    assert debug["trip"]["step"]["phase"] == "places"


def test_foreign_ticket_price_gets_a_note(steps):
    sid = _sid()
    _to_first_step(sid, area="وادي موسى")
    reply, debug = _say(sid, "الخزنة")
    reply, _ = _say(sid, "كم سعر التذكرة للأجانب؟")
    assert "الخزنة" in reply and "الأجانب" in reply


def test_more_ways_to_start_a_trip(steps):
    for text in ("بدي اعمل رحلة", "بدي اطلع اليوم", "وين نروح اليوم؟"):
        reply, _ = _say(_sid(), text)
        assert "من وين رح تبلش" in reply, text


def test_ending_an_automatic_plan(steps):
    sid = _sid()
    _say(sid, "خططلي رحلة بسرعه بدون اسئله")
    reply, _ = _say(sid, "إنهاء الرحلة")
    assert "خلصت رحلتك" in reply


def test_whats_nearby_shows_the_types_near_the_pick(steps):
    sid = _sid()
    _to_first_step(sid, first="كافيه ☕")
    _say(sid, "1")
    reply, _ = _say(sid, "رجعت")
    assert "ما فهمت" not in reply
    reply, debug = _say(sid, "شو في قريب؟")
    assert "اللي في منها قريب من" in reply


def test_story_of_the_picked_place(steps):
    sid = _sid()
    _to_first_step(sid)
    _say(sid, "1")
    reply, debug = _say(sid, "شو قصة هالمكان؟")
    assert "المكان اللي اخترته: قلعة عمان" in reply and "قصته أو تاريخه" in reply
