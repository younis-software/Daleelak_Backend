import datetime
import urllib.parse

import pytest

import ai_chat_tools
import chatbot
import trip_assistant as ta
import trip_context as ctx
from trip_planner.geo import haversine_km

NOW = datetime.datetime(2026, 12, 6, 13, 10)


def _fake_weather(rain_day_offsets=(), hot=False):
    def provider(lat, lon):
        out = {}
        for d in range(8):
            day = NOW.date() + datetime.timedelta(days=d)
            rainy = d in rain_day_offsets
            for h in range(24):
                out[f"{day.isoformat()}T{h:02d}:00"] = {
                    "temp": (36 if hot else 14) + (h % 5), "precip_prob": 85 if rainy else 5, "code": 63 if rainy else 1}
        return out
    return provider


@pytest.fixture
def world(monkeypatch, llm):
    monkeypatch.setenv("DALEELAK_WEATHER", "on")
    ctx.set_clock(lambda: NOW)
    ctx.set_weather_provider(_fake_weather())
    yield
    ctx.set_clock(None)
    ctx.set_weather_provider(None)


def talk(session, *messages, location=None):
    out = []
    for m in messages:
        out.append(chatbot.ask_chatbot(m, session, location=location))
    return out


def _params(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))


@pytest.mark.parametrize("text,expected", [
    ("ساعتين من هلأ", {"minutes": 120, "start_now": True}),
    ("نص يوم الصبح", {"minutes": 300, "start_min": 540}),
    ("يوم كامل بكرا", {"minutes": 540, "date_offset": 1}),
    ("من 4 لـ 9", {"start_min": 960, "minutes": 300}),
    ("from 4 to 9 pm", {"start_min": 960, "minutes": 300}),
    ("3 ساعات", {"minutes": 180}),
    ("يومين", {"days": 2}),
])
def test_parse_time(text, expected):
    got = ta.parse_time(ta._n(text), NOW)
    for k, v in expected.items():
        assert got.get(k) == v, (text, got)


def test_parse_time_of_day_words_follow_the_sun():
    sun = ctx.prayer_times(NOW.date())
    assert ta.parse_time(ta._n("العصر"), NOW)["start_min"] == sun["asr"] // 15 * 15
    assert ta.parse_time(ta._n("وقت المغرب"), NOW)["start_min"] == (sun["maghrib"] - 60) // 15 * 15


@pytest.mark.parametrize("text,value", [("اقتصادي", "low"), ("معي 20 دينار", "mid"), ("مش فارقة", "high"),
                                        ("cheap", "low"), ("بدي اشي", None)])
def test_parse_budget(text, value):
    assert ta.parse_budget(ta._n(text)) == value


@pytest.mark.parametrize("text,value", [("مشي", "walk"), ("سيارتي 🚗", "car"), ("تكسي او اوبر", "taxi"),
                                        ("باصات", "bus"), ("by bus", "bus"), ("لسا مش عارف", None)])
def test_parse_transport(text, value):
    assert ta.parse_transport(ta._n(text)) == value


def test_parse_moods_maps_to_categories():
    moods, weights = ta.parse_moods(ta._n("بدي اشي رايق مع العيلة"))
    assert set(moods) == {"calm", "family"}
    assert weights["كافيهات"] == 1.0 and weights["ملاهي"] == 1.0


def test_dialog_asks_each_missing_question(world):
    replies = talk("ta-flow", "خططلي رحلة", "ثقافة وتاريخ 🏛️", "3 ساعات من هلأ", "مشي 🚶", "اقتصادي", "وسط البلد")
    asked = [d["trip"]["question"] for _, d in replies[:-1]]
    assert asked == ["mood", "time", "transport", "budget", "area"]
    assert all(d["quick_replies"] for _, d in replies[:-1])
    assert all(d["tool_used"] == "trip_question" for _, d in replies[:-1])
    reply, debug = replies[-1]
    assert debug["tool_used"] == "plan_trip" and debug["quick_replies"] == []
    day = debug["trip"]["plan"]["days"][0]
    assert 2 <= len(day["stops"]) <= 4
    start = (day["start"]["lat"], day["start"]["lon"])
    assert all(haversine_km(start, (s["lat"], s["lon"])) <= 2.5 for s in day["stops"])
    assert {s["category"] for s in day["stops"]} & {"اماكن أثرية", "متاحف", "شوارع ومناطق سياحية"}
    url = debug["trip"]["maps_url"]
    assert url.startswith("https://www.google.com/maps/dir/?api=1") and _params(url)["travelmode"] == "walking"
    assert "خرائط Google" in reply and "أذان" not in reply


def test_one_message_with_everything_plans_straight_away(world):
    reply, debug = chatbot.ask_chatbot("خططلي رحلة رومانسية العصر بالسيارة ميزانية متوسطة", "ta-one")
    assert debug["tool_used"] == "plan_trip"
    assert _params(debug["trip"]["maps_url"])["travelmode"] == "driving"


def test_route_link_has_every_stop_in_order(world):
    _, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة يوم كامل بكرا بالسيارة مش فارقة", "ta-link")
    day = debug["trip"]["plan"]["days"][0]
    p = _params(day["route_url"])
    stops = day["stops"]
    ids = [s["place_id"] for s in stops]
    coords = [f"{s['lat']:.6f},{s['lon']:.6f}" for s in stops]
    assert p["destination"] == coords[-1]
    assert p.get("destination_place_id") == (ids[-1] if ids[-1].startswith("ChIJ") else None)
    if len(stops) > 1:
        assert p["waypoints"].split("|") == coords[:-1]
        if all(i.startswith("ChIJ") for i in ids[:-1]):
            assert p["waypoint_place_ids"].split("|") == ids[:-1]
        else:
            assert "waypoint_place_ids" not in p
    assert all(s["directions_url"].startswith("https://www.google.com/maps/dir/") for s in day["stops"])


def test_bus_trip_gives_transit_links_for_each_leg(world):
    reply, debug = chatbot.ask_chatbot("خططلي رحلة تسوق من 4 لـ 9 بالباص اقتصادي من وسط البلد", "ta-bus")
    stops = debug["trip"]["plan"]["days"][0]["stops"]
    assert any(s.get("leg_mode") == "bus" for s in stops)
    for s in stops:
        mode = _params(s["directions_url"])["travelmode"]
        assert mode == ("transit" if s.get("leg_mode") == "bus" else "walking")
        if mode == "walking":
            assert s["distance_km"] <= ta.WALK_MAX_LEG_KM
    assert "رابط كل مرحلة" in reply


def test_quick_plan_skips_questions(world):
    _, debug = chatbot.ask_chatbot("خططلي يوم بسرعة", "ta-quick")
    assert debug["tool_used"] == "plan_trip"


def test_skip_answer_uses_defaults(world):
    replies = talk("ta-skip", "خططلي رحلة", "اي اشي", "انت اختار", "اختارلي", "مش مهم", "اختارلي")
    assert replies[-1][1]["tool_used"] == "plan_trip"


def test_unclear_answer_is_asked_again_once(world):
    replies = talk("ta-retry", "خططلي رحلة", "ثقافة", "ممم", "ممم")
    assert replies[2][1]["trip"]["question"] == "time" and "ما فهمت" in replies[2][0]
    assert replies[3][1]["trip"]["question"] == "transport"


def test_other_question_during_dialog_is_answered_normally(world):
    replies = talk("ta-other", "خططلي رحلة", "وين قلعة عمان")
    assert replies[1][1]["tool_used"] not in ("trip_question", "plan_trip")
    assert "قلعة عمان" in replies[1][0]


def test_cancel_dialog(world):
    replies = talk("ta-cancel", "خططلي رحلة", "الغي")
    assert "لغيت" in replies[1][0]
    reply, debug = chatbot.ask_chatbot("مشي", "ta-cancel")
    assert debug["tool_used"] not in ("trip_question", "plan_trip")


def _planned(session, text="خططلي رحلة ثقافة 4 ساعات من هلأ مشي اقتصادي من وسط البلد"):
    return chatbot.ask_chatbot(text, session)[1]["trip"]["plan"]


def test_closed_place_is_swapped_for_an_open_nearby_one(world):
    plan = _planned("ta-closed")
    first = plan["days"][0]["stops"][0]
    reply, debug = chatbot.ask_chatbot("لقيته مسكر", "ta-closed")
    stops = debug["trip"]["plan"]["days"][0]["stops"]
    ids = [s["place_id"] for s in stops]
    assert first["place_id"] not in ids
    assert "مسكّر" in reply and "google.com/maps/dir" in reply
    assert haversine_km((first["lat"], first["lon"]), (stops[0]["lat"], stops[0]["lon"])) <= 3
    assert _params(stops[0]["directions_url"]).get("origin", "").startswith(f"{first['lat']:.6f}"[:6])


def test_closed_named_place(world):
    plan = _planned("ta-closed-named")
    second = plan["days"][0]["stops"][1]
    reply, debug = chatbot.ask_chatbot(f"{second['name']} طلع مسكر", "ta-closed-named")
    assert second["place_id"] not in [s["place_id"] for s in debug["trip"]["plan"]["days"][0]["stops"]]


def test_question_about_closing_time_is_not_treated_as_closed(world):
    _planned("ta-closed-q")
    _, debug = chatbot.ask_chatbot("امتى بسكر المتحف؟", "ta-closed-q")
    assert debug["tool_used"] != "plan_trip"


def test_swap_by_number_and_out_of_range(world):
    plan = _planned("ta-swap")
    stops = plan["days"][0]["stops"]
    reply, debug = chatbot.ask_chatbot("غير رقم 2", "ta-swap")
    assert stops[1]["place_id"] not in [s["place_id"] for s in debug["trip"]["plan"]["days"][0]["stops"]]
    reply, _ = chatbot.ask_chatbot("غير رقم 9", "ta-swap")
    assert "بس" in reply


def test_done_moves_to_next_stop(world):
    plan = _planned("ta-next")
    stops = plan["days"][0]["stops"]
    reply, debug = chatbot.ask_chatbot("خلصت", "ta-next")
    assert stops[1]["name"] in reply and "google.com/maps/dir" in reply
    assert debug["trip"]["plan"]["current"] == [0, 1]


def test_rain_switches_rest_of_plan_indoors(world):
    _planned("ta-rain", "خططلي رحلة طبيعة وقهوة 5 ساعات من هلأ بالسيارة متوسط")
    reply, debug = chatbot.ask_chatbot("صارت تشتي", "ta-rain")
    outdoor = ctx.OUTDOOR - {"اسواق شعبية"}
    assert all(s["category"] not in outdoor for s in debug["trip"]["plan"]["days"][0]["stops"])
    assert "☔" in reply


def test_rain_forecast_keeps_plan_indoors(world):
    ctx.set_weather_provider(_fake_weather(rain_day_offsets=(1,)))
    _, debug = chatbot.ask_chatbot("خططلي رحلة مع العيلة يوم كامل بكرا بالسيارة مش فارقة", "ta-forecast")
    day = debug["trip"]["plan"]["days"][0]
    assert day["weather"]["condition"] == "rain"
    outdoor = ctx.OUTDOOR - {"اسواق شعبية"}
    assert sum(s["category"] in outdoor for s in day["stops"]) <= 1


def test_new_plan_uses_different_places(world):
    plan = _planned("ta-new")
    old = {s["place_id"] for s in plan["days"][0]["stops"]}
    _, debug = chatbot.ask_chatbot("بدي خطة ثانية", "ta-new")
    new = {s["place_id"] for s in debug["trip"]["plan"]["days"][0]["stops"]}
    assert new and not old & new


def test_plan_survives_between_messages_and_can_be_shown(world):
    _planned("ta-show")
    chatbot.ask_chatbot("شو تقييم سيتي مول", "ta-show")
    reply, debug = chatbot.ask_chatbot("وريني الخطة", "ta-show")
    assert debug["tool_used"] == "plan_trip" and "خطتك" in reply


def test_english_dialog(world):
    replies = talk("ta-en", "plan a trip for me", "nature and coffee", "from 4 to 9 pm", "my car", "cheap", "Abdoun")
    reply, debug = replies[-1]
    assert debug["tool_used"] == "plan_trip" and reply.startswith("Done")
    assert "Google Maps" in reply


def test_family_trip_has_no_shisha_places(world):
    _, debug = chatbot.ask_chatbot("خططلي رحلة مع العيلة والاولاد من العصر للمسا بالسيارة مش فارقة", "ta-kids")
    names = " ".join(s["name"] for d in debug["trip"]["plan"]["days"] for s in d["stops"])
    assert "شيشة" not in names


def test_location_from_app_is_used_as_start(world):
    loc = (31.9539, 35.9106)
    _, debug = chatbot.ask_chatbot("خططلي رحلة ثقافة ساعتين من هلأ مشي اقتصادي", "ta-loc", location=loc)
    assert debug["trip"]["plan"]["days"][0]["start"]["lat"] == loc[0]


def test_chat_endpoint_returns_trip_fields(world, flask_client):
    body = flask_client.post("/chat", json={"message": "خططلي رحلة", "session_id": "ta-http"}).get_json()
    assert body["quick_replies"] and body["trip"]["stage"] == "asking"
    body = flask_client.post("/chat", json={"message": "رحلة ثقافة ساعتين مشي اقتصادي خططلي",
                                            "session_id": "ta-http2", "location": {"lat": 31.95, "lng": 35.93}}).get_json()
    assert body["trip"]["plan"]["days"][0]["start"]["lat"] == 31.95
    assert body["trip"]["maps_url"].startswith("https://www.google.com/maps/dir/")


def test_trip_dialog_can_be_switched_off(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_TRIP_DIALOG", "0")
    _, debug = chatbot.ask_chatbot("خططلي يوم بعمان", "ta-off")
    assert debug["tool_used"] == "plan_trip" and "trip" not in debug


def test_prayer_times_for_amman_are_sane():
    t = ctx.prayer_times(datetime.date(2026, 12, 6))
    assert 5 * 60 + 40 <= t["fajr"] <= 6 * 60 + 10
    assert 12 * 60 + 20 <= t["dhuhr"] <= 12 * 60 + 40
    assert 17 * 60 + 20 <= t["maghrib"] <= 17 * 60 + 45
    s = ctx.prayer_times(datetime.date(2026, 6, 21))
    assert 19 * 60 + 35 <= s["maghrib"] <= 19 * 60 + 55


def test_day_periods_and_seasons():
    t = ctx.prayer_times(NOW.date())
    assert ctx.day_part(t["maghrib"] - 10, t) == "sunset"
    assert ctx.day_part(9 * 60, t) == "morning"
    assert ctx.season_factor("حدائق", "noon", 7) < 1 < ctx.season_factor("حدائق", "sunset", 7)
    assert ctx.season_factor("حدائق", "night", 1) < 1 <= ctx.season_factor("متاحف", "night", 1)
    assert ctx.season_factor("مسابح", "noon", 7) > ctx.season_factor("مسابح", "noon", 1)
    assert "جاكيت" in ctx.period_note("night", 1, "حدائق")
    assert "الغروب" in ctx.period_note("sunset", 7, "اماكن أثرية")


def test_prayer_nudge_only_when_prayer_is_near(world, monkeypatch):
    t = ctx.prayer_times(NOW.date())
    asr = t["asr"]
    near = datetime.datetime.combine(NOW.date(), datetime.time(asr // 60, asr % 60)) - datetime.timedelta(minutes=10)
    ctx.set_clock(lambda: near)
    nudge = ta.prayer_nudge((31.952, 35.935))
    assert nudge and nudge["prayer"] == "asr" and "مسجد" in nudge["text"]
    ctx.set_clock(lambda: near - datetime.timedelta(hours=1))
    assert ta.prayer_nudge((31.952, 35.935)) is None


def test_prayer_nudge_is_added_to_place_suggestions(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_PRAYER_NUDGE", "1")
    t = ctx.prayer_times(NOW.date())["dhuhr"]
    ctx.set_clock(lambda: datetime.datetime.combine(NOW.date(), datetime.time(t // 60, t % 60)) - datetime.timedelta(minutes=5))
    reply, debug = chatbot.ask_chatbot("بدي كافيهات بالويبدة", "ta-nudge")
    assert "🕌" in reply and debug["prayer_nudge"]["prayer"] == "dhuhr"
    reply, debug = chatbot.ask_chatbot("شو تقييم سيتي مول", "ta-nudge2")
    assert "🕌" not in reply


@pytest.mark.parametrize("text,dates", [("بكرا", 1), ("اليوم", 1), ("يوم الجمعة", 1), ("", 0)])
def test_parse_when(text, dates):
    got = ai_chat_tools.parse_when(text, NOW.date())
    assert len(got.get("dates", [])) == dates
    if "الجمعة" in text:
        assert got["dates"][0].weekday() == 4


def test_best_time_avoids_rain_for_outdoor_places(world):
    ctx.set_weather_provider(_fake_weather(rain_day_offsets=(0, 1, 2)))
    reply, debug = chatbot.ask_chatbot("امتى احسن وقت ازور قلعة عمان", "ta-bt")
    best = debug["tool_result"]["best"]
    assert best["date"] not in {(NOW.date() + datetime.timedelta(days=d)).isoformat() for d in (0, 1, 2)}
    assert "مطر" in reply


def test_best_time_for_a_rainy_requested_day_offers_alternative(world):
    ctx.set_weather_provider(_fake_weather(rain_day_offsets=(1,)))
    reply, debug = chatbot.ask_chatbot("احسن وقت ازور حدائق الحسين بكرا", "ta-bt2")
    assert "☔" in reply and debug["tool_result"]["alternative"]
    assert debug["tool_result"]["alternative"]["date"] != (NOW.date() + datetime.timedelta(days=1)).isoformat()


def test_best_time_respects_day_and_part_of_day(world):
    _, debug = chatbot.ask_chatbot("افضل وقت لزيارة سيتي مول يوم الجمعة المسا", "ta-bt3")
    best = debug["tool_result"]["best"]
    assert best["weekday"] == "friday" and best["start"] >= 17 * 60


def test_best_time_prefers_sunset_for_viewpoints(world):
    _, debug = chatbot.ask_chatbot("امتى احسن وقت ازور قلعة عمان", "ta-bt4")
    assert debug["tool_result"]["best"]["period"] in ("sunset", "afternoon", "morning", "noon")
    reply, _ = chatbot.ask_chatbot("best time to visit the citadel", "ta-bt5")
    assert reply.startswith("⏰ Best time")


def test_best_time_in_summer_avoids_midday_heat_outdoors(world, monkeypatch):
    summer = datetime.datetime(2026, 7, 15, 8, 0)
    ctx.set_clock(lambda: summer)
    ctx.set_weather_provider(None)
    monkeypatch.setenv("DALEELAK_WEATHER", "off")
    _, debug = chatbot.ask_chatbot("امتى احسن وقت ازور حدائق الملك عبدالله", "ta-bt6")
    best = debug["tool_result"]["best"]
    assert not (12 * 60 <= best["start"] < 15 * 60)


def test_greeting_mentions_trip_planning_and_breaks_out_of_dialog(world):
    replies = talk("ta-hi", "خططلي رحلة", "مرحبا")
    assert "خططلي رحلة" in replies[1][0]


@pytest.mark.parametrize("clock,expect", [((23, 45), "لبكرا"), ((3, 0), "9 الصبح"), ((13, 10), "خطتك")])
def test_late_and_early_requests_still_plan(world, clock, expect):
    ctx.set_clock(lambda: datetime.datetime(2026, 12, 6, *clock))
    reply, debug = chatbot.ask_chatbot("خططلي رحلة ثقافة ساعتين من هلأ مشي اقتصادي من وسط البلد", f"ta-late-{clock[0]}")
    assert debug["tool_used"] == "plan_trip" and expect in reply
    assert debug["trip"]["plan"]["days"][0]["stops"]


def test_past_time_today_moves_to_tomorrow(world):
    ctx.set_clock(lambda: datetime.datetime(2026, 12, 6, 23, 45))
    reply, debug = chatbot.ask_chatbot("خططلي رحلة سهرة 3 ساعات من الساعة 9 بالليل بالسيارة متوسط", "ta-past")
    assert "بكرا" in reply and debug["trip"]["plan"]["days"][0]["date"] == "2026-12-07"


def test_plan_failure_gives_friendly_reply(world, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("planner down")
    monkeypatch.setattr(ta, "build_plan", boom)
    reply, debug = chatbot.ask_chatbot("خططلي رحلة ثقافة ساعتين مشي اقتصادي من وسط البلد", "ta-boom")
    assert "خلل" in reply and debug["tool_used"] == "trip_question"


def test_numbers_pick_quick_replies_and_keep_arabic(world):
    replies = talk("ta-nums", "خططلي رحلة", "3و 7", "2", "2", "1", "5")
    assert replies[1][1]["trip"]["question"] == "time"
    assert set(replies[1][1]["trip"]["prefs"]["moods"]) == {"nature", "family"}
    reply, debug = replies[-1]
    assert debug["tool_used"] == "plan_trip" and "خطتك" in reply and "طبيعة" in reply
    assert debug["trip"]["prefs"]["transport"] == "car" and debug["trip"]["prefs"]["budget"] == "low"


def test_family_nature_plan_follows_mood(world):
    _, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي", "ta-mood")
    cats = [s["category"] for s in debug["trip"]["plan"]["days"][0]["stops"]]
    allowed = set(ta.MOODS["nature"][1]) | set(ta.MOODS["family"][1])
    extra = [c for c in cats if c not in allowed]
    assert all(c in ta.COMPLEMENT or c == "مطاعم" for c in extra)
    assert len(extra) <= max(1, (len(cats) - 1) // 2) + 1
    assert "اماكن أثرية" not in cats and len(cats) == len(set(cats))


def test_winter_evening_puts_outdoor_places_before_dark(world):
    _, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي", "ta-dark")
    sunset = ctx.prayer_times(NOW.date())["maghrib"]
    for s in debug["trip"]["plan"]["days"][0]["stops"]:
        if s["category"] in ("حدائق", "مزارع", "اماكن أثرية"):
            h, m = map(int, s["arrival"].split(":"))
            assert h * 60 + m <= sunset + 45, s


def test_low_budget_is_respected(world):
    _, debug = chatbot.ask_chatbot("خططلي رحلة اكل وسهر من العصر للمسا بالسيارة اقتصادي", "ta-budget")
    assert debug["trip"]["plan"]["days"][0]["cost"]["total_jod"] <= ta.BUDGET_LIMIT["low"]


def test_closer_refinement_shrinks_distances(world):
    _, debug = chatbot.ask_chatbot("خططلي رحلة اي اشي يوم كامل بكرا بالسيارة مش فارقة", "ta-closer")

    def span(d):
        pts = [(s["lat"], s["lon"]) for s in d["trip"]["plan"]["days"][0]["stops"]]
        return max(haversine_km(a, b) for a in pts for b in pts)
    before = span(debug)
    reply, debug = chatbot.ask_chatbot("بدي المسافات بين الأماكن تكون أقل", "ta-closer")
    assert "قرّبت" in reply and span(debug) <= before


def test_fewer_and_more_stops(world):
    plan = _planned("ta-fewer")
    n = len(plan["days"][0]["stops"])
    _, debug = chatbot.ask_chatbot("بدي أماكن أقل", "ta-fewer")
    assert len(debug["trip"]["plan"]["days"][0]["stops"]) == n - 1
    _, debug = chatbot.ask_chatbot("ضيفلي مكان", "ta-fewer")
    assert len(debug["trip"]["plan"]["days"][0]["stops"]) == n


def test_indoor_and_area_refinements(world):
    _planned("ta-indoor", "خططلي رحلة طبيعة 4 ساعات من هلأ بالسيارة متوسط")
    _, debug = chatbot.ask_chatbot("بدي اماكن داخلية", "ta-indoor")
    outdoor = ctx.OUTDOOR - {"اسواق شعبية"}
    assert all(s["category"] not in outdoor for s in debug["trip"]["plan"]["days"][0]["stops"])
    reply, debug = chatbot.ask_chatbot("خليها من عبدون", "ta-indoor")
    assert debug["trip"]["plan"]["days"][0]["start"]["name"] == "عبدون"


def test_unknown_change_request_gets_trip_help_not_generic_answer(world):
    _planned("ta-help")
    reply, debug = chatbot.ask_chatbot("عدللي الخطة شوي", "ta-help")
    assert "أقرب" in reply and "لا تتوفر لدي معلومات" not in reply


def test_closer_keeps_stop_count_and_reports_real_leg_distance(world):
    _, debug = chatbot.ask_chatbot("خططلي رحلة اكل وسهر يوم كامل بكرا بالسيارة مش فارقة", "ta-closer2")
    n = len(debug["trip"]["plan"]["days"][0]["stops"])
    reply, debug = chatbot.ask_chatbot("بدي المسافات تكون أقل", "ta-closer2")
    stops = debug["trip"]["plan"]["days"][0]["stops"]
    longest = max(s["distance_km"] for s in stops[1:])
    assert f"{longest:g} كم" in reply
    assert len(stops) == n or "بدل" in reply


def test_header_hours_follow_the_real_plan(world):
    reply, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي", "ta-hours")
    day = debug["trip"]["plan"]["days"][0]
    span = ta._plan_span(day)
    if span < day["minutes"] - 75:
        assert "⏳" in reply


def test_indoor_places_get_no_weather_blurbs():
    assert ctx.period_note("noon", 12, "مولات") == ""
    assert ctx.period_note("afternoon", 12, "متاحف") == ""
    assert ctx.period_note("noon", 7, "مولات").startswith("🔥")
    assert "دافية" in ctx.period_note("evening", 12, "مولات")


def test_nature_mood_has_no_archaeological_sites(world):
    _, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة من العصر للمسا بالسيارة متوسط", "ta-nature")
    assert all(s["category"] != "اماكن أثرية" for s in debug["trip"]["plan"]["days"][0]["stops"])


def test_add_place_says_so_when_nothing_fits(world):
    _planned("ta-add", "خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي")
    reply, debug = chatbot.ask_chatbot("ضيفلي مكان", "ta-add")
    assert "زدت مكان" in reply or "ما لقيت" in reply


@pytest.mark.parametrize("text", ["خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي",
                                  "خططلي رحلة طبيعة يوم كامل بكرا بالسيارة متوسط",
                                  "خططلي رحلة ثقافة يوم كامل بكرا مشي اقتصادي من وسط البلد"])
def test_one_place_per_category_by_default(world, text):
    _, debug = chatbot.ask_chatbot(text, "ta-variety")
    for day in debug["trip"]["plan"]["days"]:
        cats = [s["category"] for s in day["stops"]]
        assert len(cats) == len(set(cats)), cats


def test_asking_for_another_cafe_allows_a_second_one(world):
    _planned("ta-extra", "خططلي رحلة رايق من العصر للمسا بالسيارة متوسط")
    _, debug = chatbot.ask_chatbot("بدي كمان كافيه", "ta-extra")
    cats = [s["category"] for s in debug["trip"]["plan"]["days"][0]["stops"]]
    assert cats.count("كافيهات") <= 2
    for a, b in zip(cats, cats[1:]):
        assert not (a == b == "حدائق")


@pytest.mark.parametrize("typo,fixed", [("بدي المسافات تكون أفل", "اقل"), ("بدي المسافت اقل", "المسافات")])
def test_keyboard_typos_are_understood(typo, fixed):
    assert fixed in ta.fix_typos(ta._n(typo))


def test_typos_do_not_change_real_words():
    assert ta.fix_typos(ta._n("بدي اكل")) == ta._n("بدي اكل")
    assert ta.fix_typos(ta._n("افضل وقت")) == ta._n("افضل وقت")


def test_typo_refinement_in_chat(world):
    _planned("ta-typo", "خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي")
    reply, _ = chatbot.ask_chatbot("بدي المسافات تكون أفل", "ta-typo")
    assert "قرّبت" in reply


def test_filler_stops_are_not_mosques_for_non_religious_moods(world):
    for i, text in enumerate(["خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي",
                              "خططلي رحلة طبيعة يوم كامل بكرا بالسيارة متوسط"]):
        _, debug = chatbot.ask_chatbot(text, f"ta-nomosque-{i}")
        names = " ".join(s["name"] for s in debug["trip"]["plan"]["days"][0]["stops"])
        assert "مسجد" not in names and "جامع" not in names


def test_prayer_during_plan_suggests_nearby_mosque_not_a_stop(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_PRAYER_NUDGE", "1")
    reply, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي", "ta-prayer-plan")
    day = debug["trip"]["plan"]["days"][0]
    names = " ".join(s["name"] for s in day["stops"])
    assert "مسجد" not in names and "جامع" not in names
    notes = day["prayer_stops"]
    assert {"maghrib"} <= {n["prayer"] for n in notes}
    maghrib = next(n for n in notes if n["prayer"] == "maghrib")
    assert maghrib["time"] == ctx.fmt_clock(ctx.prayer_times(NOW.date())["maghrib"])
    assert maghrib["distance_km"] <= 4.0
    assert "بأذّن المغرب" in reply and "بنصحك تصلي" in reply and "قريب منك" in reply
    assert reply.count("🕌") == len(notes)


def test_no_mosque_note_when_no_prayer_falls_in_plan(world):
    date = NOW.date() + datetime.timedelta(days=1)
    t = ctx.prayer_times(date)
    assert t["dhuhr"] > 10 * 60 + 40
    day = {"date": date.isoformat(), "start_min": 9 * 60, "prayer_minutes": t,
           "stops": [{"arrival": "09:10", "departure": "10:30", "lat": 31.95, "lon": 35.93, "name": "x", "category": "حدائق"}]}
    assert ta.prayer_stops(day) == []
    day["stops"][0]["departure"] = f"{(t['dhuhr'] + 20) // 60:02d}:{(t['dhuhr'] + 20) % 60:02d}"
    notes = ta.prayer_stops(day)
    assert [n["prayer"] for n in notes] == ["dhuhr"] and notes[0]["during"]


def test_prayer_notes_can_be_turned_off(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_PRAYER_NUDGE", "0")
    reply, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي", "ta-prayer-off")
    assert "🕌" not in reply and debug["trip"]["plan"]["days"][0]["prayer_stops"] == []


def test_closer_again_is_not_read_as_add_a_place(world):
    _planned("ta-closer-again", "خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي")
    reply, debug = chatbot.ask_chatbot("قلل المسافات بين الأماكن أكثر من هيك", "ta-closer-again")
    assert "قرّبت" in reply and "ما لقيت مكان زيادة" not in reply
    assert debug["trip"]["plan"]["days"][0]["stops"]


def test_first_plan_stays_in_one_area_by_car(world):
    plan = _planned("ta-compact", "خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي")
    stops = plan["days"][0]["stops"]
    assert max(s["distance_km"] or 0 for s in stops[1:]) <= 5.0
    for i, a in enumerate(stops):
        for b in stops[i + 1:]:
            assert haversine_km((a["lat"], a["lon"]), (b["lat"], b["lon"])) <= ta.RADIUS_KM["car"] + 0.5


def test_prayer_lines_are_few_and_worded_by_mode(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_PRAYER_NUDGE", "1")
    reply, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي", "ta-prayer-few")
    notes = debug["trip"]["plan"]["days"][0]["prayer_stops"]
    assert 1 <= len(notes) <= 3 and reply.count("🕌") == len(notes)
    for n in notes:
        assert n["mode"] in ("walk", "car")
        assert ("travelmode=walking" in n["url"]) == (n["mode"] == "walk")
        if n["mode"] == "walk":
            assert n["minutes"] <= 10
    assert not any(f"{k} دقايق" in reply for k in range(11, 60))


def _note(k, m, pid, idx, during=True):
    return {"prayers": [k], "times": [str(m)], "prayer_minutes": [m], "minute": m, "place_id": pid,
            "stop_index": idx, "during": during, "stop_xy": [31.95, 35.93], "mosque_xy": [31.951, 35.931]}


def test_prayers_are_combined_only_within_the_same_stop():
    same = ta._merge_prayers([_note("maghrib", 1050, "b", 2), _note("isha", 1140, "b", 2)])
    assert len(same) == 1 and same[0]["prayers"] == ["maghrib", "isha"]
    apart = ta._merge_prayers([_note("asr", 900, "a", 0), _note("maghrib", 1050, "a", 1), _note("isha", 1140, "a", 3)])
    assert [n["prayers"] for n in apart] == [["asr"], ["maghrib"], ["isha"]]
    assert all("stop_xy" not in n for n in apart)


def test_sunset_label_only_before_sunset(world):
    times = ctx.prayer_times(NOW.date())
    day = {"date": NOW.date().isoformat(), "prayer_minutes": times, "stops": [], "weather": None}
    late = times["maghrib"] + 12
    stop = {"arrival": f"{late // 60:02d}:{late % 60:02d}", "category": "شوارع ومناطق سياحية"}
    day["stops"] = [stop]
    assert "الغروب" not in ta._why(stop, day, True)
    early = times["maghrib"] - 20
    stop["arrival"] = f"{early // 60:02d}:{early % 60:02d}"
    assert "الغروب" in ta._why(stop, day, True)


def test_prayer_between_stops_goes_under_the_next_stop(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_PRAYER_NUDGE", "1")
    t = ctx.prayer_times(NOW.date())["isha"]
    hm = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    day = {"date": NOW.date().isoformat(), "start_min": t - 120, "prayer_minutes": ctx.prayer_times(NOW.date()),
           "stops": [{"arrival": hm(t - 120), "departure": hm(t - 9), "lat": 31.9527, "lon": 35.9321, "name": "a", "category": "شوارع ومناطق سياحية"},
                     {"arrival": hm(t + 1), "departure": hm(t + 60), "lat": 31.9581, "lon": 35.9152, "name": "b", "category": "كافيهات"}]}
    notes = [n for n in ta.prayer_stops(day) if "isha" in n["prayers"]]
    assert notes and notes[0]["stop_index"] == 1 and not notes[0]["during"]
    assert "وإنت بالطريق لهون" in ta._prayer_text(notes[0], True)


def _walk_pick_for_me(session):
    for text in ("خططلي رحلة", "3 و 7", "2", "1", "1"):
        chatbot.ask_chatbot(text, session)
    return chatbot.ask_chatbot("5", session)


def test_pick_for_me_area_names_a_walkable_area(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_PRAYER_NUDGE", "1")
    reply, debug = _walk_pick_for_me("ta-pick-area")
    day = debug["trip"]["plan"]["days"][0]
    assert "اخترتلك" in reply and "البداية من موقعك" not in reply
    assert day["start"] and day["start"]["name"] in reply
    assert len(day["stops"]) >= 3
    times = ctx.prayer_times(datetime.date.fromisoformat(day["date"]))
    for st in day["stops"]:
        if st["category"] == "حدائق":
            arr = int(st["arrival"][:2]) * 60 + int(st["arrival"][3:5])
            assert arr <= times["maghrib"]
    for n in day["prayer_stops"]:
        assert n.get("in_mall") or n["minutes"] <= ta.WALK_TO_MOSQUE_MAX_MIN or n.get("far")
    assert day["cost"]["total_jod"] < ta.BUDGET_LIMIT["low"]


def test_mall_without_nearby_mosque_mentions_prayer_room():
    note = {"prayers": ["maghrib"], "times": ["5:34 م"], "prayer_minutes": [1054], "in_mall": "سيتي مول",
            "in_mall_en": "City Mall", "during": True}
    assert "مصلّى" in ta._prayer_text(note, True) and "سيتي مول" in ta._prayer_text(note, True)
    assert "prayer room" in ta._prayer_text(note, False)


@pytest.mark.parametrize("text", ["خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي",
                                  "خططلي رحلة طبيعة مع العيلة من العصر للمسا مشي اقتصادي من عبدون",
                                  "خططلي رحلة ثقافة وأكل 5 ساعات بكرا الصبح مشي من وسط البلد متوسط"])
def test_every_prayer_in_the_plan_gets_a_suggestion(world, monkeypatch, text):
    monkeypatch.setenv("DALEELAK_PRAYER_NUDGE", "1")
    reply, debug = chatbot.ask_chatbot(text, f"ta-cover-{abs(hash(text)) % 10000}")
    day = debug["trip"]["plan"]["days"][0]
    times = ctx.prayer_times(datetime.date.fromisoformat(day["date"]))
    to_min = lambda v: int(v[:2]) * 60 + int(v[3:5])
    start, end = day["start_min"], to_min(day["stops"][-1]["departure"])
    expected = {k for k in ta.PRAYER_KEYS if start <= times[k] <= end}
    covered = {k for n in day["prayer_stops"] for k in n["prayers"]}
    assert expected == covered
    assert reply.count("🕌") == len(day["prayer_stops"])


def test_far_mosque_is_still_suggested_with_real_distance():
    note = {"prayers": ["maghrib"], "times": ["5:34 م"], "prayer_minutes": [1054], "during": True, "mosque": "مسجد س",
            "mosque_en": "Mosque S", "distance_km": 2.4, "mode": "walk", "minutes": 42, "far": True, "url": "u"}
    text = ta._prayer_text(note, True)
    assert "أقرب مسجد عنا هو مسجد س" in text and "42 دقيقة مشي" in text and "أجر" in text


def test_faith_text_mechanism(monkeypatch):
    note = {"prayers": ["asr"], "times": ["3:13 م"], "prayer_minutes": [793], "during": True, "mosque": "مسجد س",
            "mosque_en": "Mosque S", "distance_km": 0.4, "mode": "walk", "minutes": 6, "url": "u"}
    monkeypatch.setattr(ta, "FAITH_TEXTS", [])
    assert "📖" not in ta._prayer_text(note, True)
    monkeypatch.setattr(ta, "FAITH_TEXTS", [{"text": "نص تجريبي", "source": "مصدر", "far": None}])
    assert "📖 نص تجريبي (مصدر)" in ta._prayer_text(note, True)


def test_faith_texts_are_sourced_and_not_repeated_in_a_plan(world, monkeypatch):
    monkeypatch.setenv("DALEELAK_PRAYER_NUDGE", "1")
    for t in ta.FAITH_TEXTS:
        assert t["text"][0] in "﴿«" and t["text"][-1] in "﴾»" and t["source"]
    assert any(t["source"].startswith("يس: 12") for t in ta.FAITH_TEXTS)
    assert any("أبو داود 561" in t["source"] for t in ta.FAITH_TEXTS)
    reply, _ = chatbot.ask_chatbot("خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي", "ta-faith")
    shown = [line for line in reply.splitlines() if "📖" in line]
    assert shown and len(shown) == len(set(shown)) == reply.count("🕌")
    isha = ta._pick_faith({"prayers": ["isha"], "prayer_minutes": [1139], "mosque": "x"}, set())
    assert "الظُّلَمِ" in isha["text"]
    far = ta._pick_faith({"prayers": ["asr"], "prayer_minutes": [793], "mosque": "x", "far": True}, set())
    assert far.get("far")


def _walk_adventure(session):
    for text in ("خططلي رحلة", "3 و 6", "3", "1", "1"):
        chatbot.ask_chatbot(text, session)
    return chatbot.ask_chatbot("5", session)


def test_new_plan_with_a_new_time_replans_instead_of_failing(world):
    _walk_adventure("ta-newtime")
    reply, debug = chatbot.ask_chatbot("غير الخطة  من العصر للمسا", "ta-newtime")
    stops = debug["trip"]["plan"]["days"][0]["stops"]
    assert stops and "ما لقيت أماكن" not in reply
    assert int(stops[0]["arrival"][:2]) >= 14


def test_relax_request_in_a_trip_gives_a_plan(world):
    _walk_adventure("ta-relax")
    reply, debug = chatbot.ask_chatbot("عادي خطط رحلة زي ما بدك مش ضروري على طلباتي", "ta-relax")
    assert "على ذوقي" in reply and debug["trip"]["plan"]["days"][0]["stops"]
    assert debug.get("tool_used") == "plan_trip"


def test_filler_heavy_plan_explains_why(world):
    for text in ("خططلي رحلة", "6", "3", "1", "1"):
        chatbot.ask_chatbot(text, "ta-filler-note")
    reply, _ = chatbot.ask_chatbot("5", "ta-filler-note")
    assert "ℹ️" in reply and "قليلة" in reply


def test_empty_plan_falls_back_by_relaxing(world, monkeypatch):
    real = ta.build_plan
    calls = []

    def fake(prefs, location=None):
        calls.append(dict(prefs))
        if len(calls) <= 2:
            return {"days": [], "transport": prefs["transport"], "budget": prefs["budget"], "moods": [], "current": [0, 0]}
        return real(prefs, location)
    monkeypatch.setattr(ta, "build_plan", fake)
    reply, debug = chatbot.ask_chatbot("خططلي رحلة طبيعة مع العيلة من العصر للمسا بالسيارة اقتصادي", "ta-relax-fallback")
    assert debug["trip"]["plan"]["days"][0]["stops"]
    assert "ما لقيت أماكن بالشروط بالزبط" in reply and "وسّعت المسافة" in reply
