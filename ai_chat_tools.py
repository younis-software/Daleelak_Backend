import re

from smart_features import find_neighborhood, normalize_ar

PLAN_TRIGGERS = ["خططلي", "خطط لي", "خططي", "خطة رحلة", "خطة يوم", "خطه رحله", "خطه يوم", "رتبلي يوم",
                 "رتب لي يوم", "رتبلي رحلة", "برنامج رحلة", "برنامج يوم", "برنامج سياحي", "جدول رحلة",
                 "plan my", "plan a trip", "plan a day", "plan me", "itinerary", "day trip plan"]
GEM_TRIGGERS = ["جواهر مخفية", "جوهرة مخفية", "اماكن مخفية", "مكان مخفي", "مش معروفة", "مش معروف",
                "مش مشهورة", "مش مشهور", "غير معروفة", "غير مشهورة", "محدا بعرفها", "ما حدا بعرفها", "محدا بعرفه", "ما حدا بعرفه", "ما بعرفه الناس", "ما بعرفها الناس",
                "ما بعرفوه الناس", "ما بعرفوها الناس", "الناس ما بتعرفه", "الناس ما بتعرفها",
                "hidden gem", "underrated", "not well known", "lesser known", "off the beaten"]
TIME_TRIGGERS = ["احسن وقت", "أحسن وقت", "افضل وقت", "أفضل وقت", "انسب وقت", "أنسب وقت", "امتى بكون فاضي",
                 "امتى اروح", "امتى ازور", "متى ازور", "متى اروح", "وقت الزحمة", "وقت زحمة", "امتى بكون مزدحم",
                 "best time", "when to visit", "when should i visit", "when is it busy", "least crowded"]

_DAYS_WORDS = {"يوم": 1, "يومين": 2, "ثلاث": 3, "تلات": 3, "ثلاثة": 3, "تلاتة": 3, "اربع": 4, "أربع": 4,
               "one": 1, "two": 2, "three": 3, "four": 4}
STOPS_PER_DAY = 4
DAY_RADIUS_KM = 5.0
MAX_SAME_CATEGORY = 2


def pick_compact_days(items, days, per_day=STOPS_PER_DAY, radius_km=DAY_RADIUS_KM):
    from trip_planner.geo import haversine_km

    pool = [r for r in items if r.get("latitude") is not None and r.get("longitude") is not None]
    chosen = []
    for _ in range(days):
        if not pool:
            break
        anchor = pool.pop(0)
        day = [anchor]
        cats = {}
        def ok(r):
            cat = (r.get("categories") or [None])[0]
            return cats.get(cat, 0) < MAX_SAME_CATEGORY
        cats[(anchor.get("categories") or [None])[0]] = 1
        near = [r for r in pool if haversine_km((anchor["latitude"], anchor["longitude"]), (r["latitude"], r["longitude"])) <= radius_km]
        for group in (near, pool):
            for r in list(group):
                if len(day) >= per_day:
                    break
                if r in day or not ok(r):
                    continue
                day.append(r)
                cat = (r.get("categories") or [None])[0]
                cats[cat] = cats.get(cat, 0) + 1
        for r in day[1:]:
            pool.remove(r)
        chosen.extend(day)
    return chosen


def _has(norm, triggers):
    return any(normalize_ar(t) in norm for t in triggers)


def parse_days(text):
    norm = normalize_ar(text)
    m = re.search(r"(\d+)\s*(?:ايام|يوم|days?)", norm)
    if m:
        return max(1, min(4, int(m.group(1))))
    for word, n in _DAYS_WORDS.items():
        if re.search(r"(?<!\w)" + re.escape(normalize_ar(word)) + r"(?:\s*(?:ايام|days?))?(?!\w)", norm) and (
                word in ("يومين",) or re.search(re.escape(normalize_ar(word)) + r"\s*(?:ايام|days?)", norm)):
            return n
    return 1


def detect(user_message, last_place=None, place_finder=None, category_finder=None):
    norm = normalize_ar(user_message or "")
    if not norm:
        return None
    if _has(norm, PLAN_TRIGGERS):
        return "plan_trip", {"text": user_message, "days": parse_days(user_message)}
    if _has(norm, TIME_TRIGGERS):
        place = place_finder(user_message) if place_finder else None
        place = place or last_place
        if place:
            return "best_time", {"place_name": place, "text": user_message}
        return None
    if _has(norm, GEM_TRIGGERS):
        return "hidden_gems", {"category": category_finder(norm) if category_finder else None}
    return None


def _components():
    import ai_api
    return ai_api


def _need(name, factory):
    status, value = _components()._load(name, factory)
    if status != "ok":
        raise RuntimeError(value)
    return value


def run(tool, args, arabic=True):
    api = _components()
    if tool == "plan_trip":
        return _plan_trip(args, arabic, api)
    if tool == "hidden_gems":
        return _hidden_gems(args, arabic, api)
    if tool == "best_time":
        return _best_time(args, arabic, api)
    raise ValueError(tool)


def _leg_text(leg, arabic):
    if not leg or leg.get("distance_km") is None:
        return ""
    km = leg["distance_km"]
    if leg.get("is_road_distance"):
        mins = leg.get("duration_minutes")
        extra = (f"، حوالي {round(mins)} دقيقة بالسيارة" if arabic else f", about {round(mins)} min drive") if mins else ""
        return f" ({km} كم بالطريق{extra})" if arabic else f" ({km} km by road{extra})"
    return f" (~{km} كم خط مستقيم)" if arabic else f" (~{km} km straight line)"


def _plan_trip(args, arabic, api):
    engine = _need("recommendations", api._recommendation_engine)
    planner = _need("trip_planner", api._trip_planner)
    days = args["days"]
    profile = engine.create_profile(text=args["text"])
    hood, coords = find_neighborhood(args["text"])
    kwargs = {"top_k": 40, "language": "ar" if arabic else "en"}
    if coords:
        kwargs.update(location={"lat": coords[0], "lon": coords[1]}, radius_km=8)
    rec = engine.recommend(profile, **kwargs)
    items = rec.get("recommendations") or []
    if len(items) < 2 and coords:
        kwargs.pop("location"), kwargs.pop("radius_km")
        items = engine.recommend(profile, **kwargs).get("recommendations") or []
    if not items:
        return ("ما لقيت أماكن مناسبة لهالطلب، جرّب تحدد اهتماماتك (تاريخ، قهوة، طبيعة...)." if arabic else
                "I could not find suitable places; try naming your interests (history, coffee, nature...)."), None, []
    picked = pick_compact_days(items, days)
    request = {"place_ids": [r["place_id"] for r in picked], "days": days, "max_stops_per_day": STOPS_PER_DAY}
    if coords:
        request["start"] = {"latitude": coords[0], "longitude": coords[1], "name": hood}
    import datetime
    weekday = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[datetime.date.today().weekday()]
    request["schedule"] = {"start_weekday": weekday, "start_time": "10:00", "visit_minutes": 75}
    api.ensure_start_legs(planner, request.get("start"))
    plan = planner.plan(request)
    if plan.get("status") != "ok":
        raise RuntimeError(f"trip planner: {plan.get('errors')}")
    interests = [v["label"] for v in (rec.get("profile_summary") or {}).get("interests", {}).values()] if rec.get("profile_summary") else []
    lines, names = [], []
    if arabic:
        head = f"هاي خطة {({1: 'يوم', 2: 'يومين'}).get(days, f'{days} أيام')} بعمّان"
        head += f" حسب اهتمامك بـ{'، '.join(interests)}" if interests else " بأعلى الأماكن تقييماً"
        lines.append(head + (f"، بداية من {hood}:" if coords else ":"))
    else:
        lines.append(f"Here is a {days}-day plan in Amman" + (f" for your interest in {', '.join(interests)}" if interests else "")
                     + (f", starting from {hood}:" if coords else ":"))
    for day in plan["days"]:
        if days > 1:
            lines.append(f"\nاليوم {day['day_index']}:" if arabic else f"\nDay {day['day_index']}:")
        for i, stop in enumerate(day["stops"], 1):
            place = stop["place"]
            name = place.get("name_ar") or place.get("name") if arabic else place.get("name_en") or place.get("name")
            names.append(place.get("name_ar") or place.get("name"))
            sched = stop.get("schedule") or {}
            when = f" [{sched['arrival']}–{sched['departure']}]" if sched.get("arrival") else ""
            lines.append(f"{i}. {name}{when}{_leg_text(stop.get('leg_from_previous'), arabic) if i > 1 or coords else ''}")
    total = plan["summary"]["distance"]
    road = plan["summary"].get("ordering_metric") == "road_km"
    if arabic:
        lines.append("\nالترتيب محسوب " + ("بالمسافة الفعلية على الطريق." if road else
                                           "لأقصر مسار (المسافات بين الأماكن تقريبية لغاية ما تكتمل ذاكرة مسافات الطرق)."))
    else:
        lines.append("\nOrder optimised by " + ("actual road distance." if road else "shortest path (straight-line until road distances are cached)."))
    return "\n".join(lines), {"plan": plan, "interests": interests}, names


def _hidden_gems(args, arabic, api):
    q = _need("quality", api._quality)
    gems = q.hidden_gems(args.get("category"), 5) or q.hidden_gems(None, 5)
    if not gems:
        return ("ما في جواهر مخفية بهالتصنيف حالياً." if arabic else "No hidden gems in this category yet."), None, []
    if arabic:
        lines = ["أماكن حلوة بس مش مشهورة كثير (تقييمها أعلى من أغلب الأماكن من نفس نوعها، وزوارها لسا قلال):"]
        lines += [f"{i}. {g['name']} ({g['category']}) - ⭐ {g['rating']} من {g['rating_count']} تقييم"
                  for i, g in enumerate(gems, 1)]
    else:
        lines = ["Great places that are not widely known (rated higher than most places of their type, few reviews so far):"]
        lines += [f"{i}. {g['name_en'] or g['name']} ({g['category']}) - ⭐ {g['rating']} from {g['rating_count']} reviews"
                  for i, g in enumerate(gems, 1)]
    return "\n".join(lines), {"hidden_gems": gems}, [g["name"] for g in gems]


_WEEKDAY_WORDS = [("saturday", ["السبت", "saturday"]), ("sunday", ["الاحد", "sunday"]),
                  ("monday", ["الاثنين", "الاتنين", "monday"]), ("tuesday", ["الثلاثاء", "التلاتا", "الثلاثا", "tuesday"]),
                  ("wednesday", ["الاربعاء", "الاربعا", "wednesday"]), ("thursday", ["الخميس", "thursday"]),
                  ("friday", ["الجمعه", "friday"])]
_PY_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_PART_WORDS = [("morning", ["الصبح", "الصباح", "صباحا", "morning"]), ("noon", ["الظهر", "الضهر", "noon", "midday"]),
               ("afternoon", ["العصر", "afternoon"]), ("sunset", ["المغرب", "الغروب", "sunset"]),
               ("evening", ["المسا", "المساء", "بالليل", "الليل", "evening", "night"])]


def parse_when(text, today):
    import datetime
    norm = normalize_ar(text or "")
    out = {}
    if re.search(r"(بعد بكرا|بعد بكره|day after tomorrow)", norm):
        out["dates"] = [today + datetime.timedelta(days=2)]
    elif re.search(r"(بكرا|بكره|tomorrow)", norm):
        out["dates"] = [today + datetime.timedelta(days=1)]
    elif re.search(r"(اليوم|هلا|هلأ|هسا|today|now)", norm):
        out["dates"] = [today]
    else:
        for day, words in _WEEKDAY_WORDS:
            if any(re.search(r"(?<!\w)(?:يوم\s*)?" + re.escape(normalize_ar(w)) + r"(?!\w)", norm) for w in words):
                ahead = (_PY_WEEKDAYS.index(day) - today.weekday()) % 7
                out["dates"] = [today + datetime.timedelta(days=ahead)]
                break
    if re.search(r"(هالاسبوع|هذا الاسبوع|this week|الايام الجايه)", norm):
        out.pop("dates", None)
    for part, words in _PART_WORDS:
        if any(normalize_ar(w) in norm for w in words):
            out["part"] = part
            break
    return out


def _part_range(part, times):
    return {"morning": (7 * 60, 12 * 60), "noon": (11 * 60, times["asr"]),
            "afternoon": (times["asr"] - 30, times["maghrib"]), "sunset": (times["maghrib"] - 100, times["maghrib"] + 40),
            "evening": (max(times["maghrib"], 17 * 60), 24 * 60)}.get(part, (7 * 60, 24 * 60))


def _date_label(date, today, arabic):
    from trip_planner.hours import WEEKDAY_AR
    import datetime
    wd = _PY_WEEKDAYS[date.weekday()]
    if arabic:
        rel = "اليوم " if date == today else "بكرا " if date == today + datetime.timedelta(days=1) else ""
        return f"{rel}{WEEKDAY_AR[wd]} {date.day}/{date.month}"
    rel = "today, " if date == today else "tomorrow, " if date == today + datetime.timedelta(days=1) else ""
    return f"{rel}{wd.title()} {date.day}/{date.month}"


def best_visit_times(place, advisor, when=None, visit_minutes=None):
    import datetime
    import trip_context as ctx
    from trip_planner.hours import check_visit
    from ai_models.data import primary_category
    from ai_models.visit_advisor import _VISIT_MINUTES
    when = when or {}
    now = ctx.now()
    today = now.date()
    cat = primary_category(place)
    duration = int(visit_minutes or _VISIT_MINUTES.get(cat, 90))
    dates = when.get("dates") or [today + datetime.timedelta(days=d) for d in range(7)]
    outdoor = cat in ctx.OUTDOOR and cat not in ("اسواق شعبية",)
    options, closed_days, rainy_days, per_day = [], [], [], []
    for date in dates:
        wd = _PY_WEEKDAYS[date.weekday()]
        times = ctx.prayer_times(date)
        lo, hi = _part_range(when.get("part"), times)
        day_opts = []
        for start in range(max(7 * 60, lo // 30 * 30), min(24 * 60, hi) - min(duration, hi - lo) + 1, 30):
            end = start + duration
            if date == today and start < now.hour * 60 + now.minute:
                continue
            status = check_visit(place.hours, wd, start, end)
            if status == "closed":
                continue
            pts = range(start, end, 15)
            crowd = sum(advisor.crowd(place, wd, m, date.month) for m in pts) / len(pts)
            penalty, notes = 0.0, []
            weather = ctx.weather_for(date, start, end)
            cond = (weather or {}).get("condition")
            if outdoor and cond == "rain":
                penalty += 0.8
            elif outdoor and cond == "hot" and 11 * 60 <= start <= 16 * 60:
                penalty += 0.3
            elif cond == "cold" and outdoor:
                penalty += 0.15
            if outdoor and cat not in ("ملاهي", "اماكن كرة قدم (رياضة)", "شوارع ومناطق سياحية") and start > times["maghrib"] + 30:
                penalty += 0.25
            part = ctx.day_part(start + min(duration, 60) // 2, times)
            penalty += (1.0 - ctx.season_factor(cat, part, date.month)) * 0.5
            if cat in ctx.SUNSET_SPOTS and start <= times["maghrib"] - 20 and end >= times["maghrib"]:
                penalty -= 0.15
                notes.append("sunset")
            note = ctx.period_note(part, date.month, cat, True)
            note_en = ctx.period_note(part, date.month, cat, False)
            score = crowd + penalty + (0 if status == "open" else 0.05)
            day_opts.append({"date": date.isoformat(), "weekday": wd, "start": start, "end": end, "score": round(score, 3),
                             "crowd": round(crowd, 3), "weather": weather, "notes": notes, "hours_check": status,
                             "period": part, "period_note_ar": note, "period_note_en": note_en})
        if not day_opts:
            closed_days.append(date.isoformat())
            continue
        if outdoor and all((o["weather"] or {}).get("condition") == "rain" for o in day_opts):
            rainy_days.append(date.isoformat())
        day_opts.sort(key=lambda o: (o["score"], o["start"]))
        per_day.append(day_opts[0])
        options.extend(day_opts)
    options.sort(key=lambda o: (o["score"], o["date"], o["start"]))
    busiest = max(options, key=lambda o: o["crowd"]) if options else None
    return {"place_id": place.place_id, "category": cat, "visit_minutes": duration,
            "best": options[0] if options else None, "per_day": sorted(per_day, key=lambda o: o["score"]),
            "busiest": busiest, "closed_dates": closed_days, "rainy_dates": rainy_days,
            "is_estimate": True}


def _best_time(args, arabic, api):
    import datetime
    import trip_context as ctx
    from smart_features import get_place_summary
    advisor = _need("visit_advisor", api._visit_advisor)
    summary = get_place_summary(args["place_name"])
    if not summary or not summary.get("place_id"):
        raise RuntimeError("place not found")
    place = advisor._places.get(summary["place_id"])
    if place is None:
        raise RuntimeError("place not in advisor")
    today = ctx.now().date()
    when = parse_when(args.get("text", ""), today)
    result = best_visit_times(place, advisor, when)
    name = args["place_name"]
    best = result["best"]
    crowd_ar = lambda v: "هادئ" if v < 0.35 else "متوسط" if v < 0.65 else "مزدحم"
    crowd_en = lambda v: "quiet" if v < 0.35 else "moderate" if v < 0.65 else "busy"
    if not best:
        if when.get("dates"):
            label = _date_label(when["dates"][0], today, arabic)
            msg = (f"{name} غالباً مسكّر {label}" + (" بهالفترة" if when.get("part") else "") + " حسب ساعات الدوام المسجّلة. جرّب يوم ثاني وبحكيلك أحسن وقت." if arabic
                   else f"{name} looks closed on {label} by its listed hours. Try another day.")
        else:
            msg = (f"ما عندي ساعات دوام كافية لـ{name} عشان أقترح وقت." if arabic else
                   f"Not enough opening-hours data for {name} to suggest a time.")
        return msg, result, [name]

    def describe(o, lead):
        date = datetime.date.fromisoformat(o["date"])
        w = ctx.weather_text(o["weather"], arabic)
        if arabic:
            line = (f"{lead}{_date_label(date, today, True)} من {ctx.fmt_clock(o['start'])} لـ {ctx.fmt_clock(o['end'])} "
                    f"(الزحمة المتوقعة: {crowd_ar(o['crowd'])})")
            if o.get("period_note_ar") and (o["weather"] or {}).get("condition") != "rain":
                line += f" {o['period_note_ar']}"
            if o["weather"]:
                line += f"، الطقس: {w.split(' — ')[0]}"
        else:
            line = (f"{lead}{_date_label(date, today, False)} {ctx.fmt_clock(o['start'], False)}–{ctx.fmt_clock(o['end'], False)} "
                    f"(expected crowd: {crowd_en(o['crowd'])})")
            if o.get("period_note_en") and (o["weather"] or {}).get("condition") != "rain":
                line += f" {o['period_note_en']}"
            if o["weather"]:
                line += f", weather: {w.split(' — ')[0]}"
        return line

    lines = [describe(best, f"⏰ أنسب وقت لزيارة {name}: " if arabic else f"⏰ Best time to visit {name}: ") + "."]
    others = [o for o in result["per_day"] if o is not best and o["date"] != best["date"]][:2]
    if others:
        lines.append(("خيارات ثانية:" if arabic else "Other good options:"))
        lines += ["• " + describe(o, "") for o in others]
    if when.get("dates") and result["rainy_dates"]:
        alt = best_visit_times(place, advisor, {"part": when.get("part")})
        alt_best = alt["best"]
        lines = [("☔ " + _date_label(when["dates"][0], today, True) + " متوقع مطر والمكان مكشوف. " if arabic else
                  "☔ Rain is expected on " + _date_label(when["dates"][0], today, False) + " and it's outdoors. ")
                 + (("إذا لازم تروح فيه، أحسن وقت: " if arabic else "If you must go then, best: ")
                    + describe(best, "").strip())]
        if alt_best and alt_best["date"] != best["date"]:
            lines.append(describe(alt_best, "💡 وإذا بتقدر تأجّل، أحسن: " if arabic else "💡 If you can wait, better: ") + ".")
        result["alternative"] = alt_best
        result["rainy_dates"] = []
    if result["rainy_dates"]:
        days = "، ".join(_date_label(datetime.date.fromisoformat(d), today, arabic) for d in result["rainy_dates"][:3])
        lines.append(f"☔ تجنّب {days} لأنه متوقع مطر والمكان مكشوف." if arabic else f"☔ Avoid {days}: rain is expected and it's outdoors.")
    if result["closed_dates"] and len(result["closed_dates"]) < 7:
        days = "، ".join(_date_label(datetime.date.fromisoformat(d), today, arabic) for d in result["closed_dates"][:3])
        lines.append(f"🚫 مسكّر: {days}." if arabic else f"🚫 Closed: {days}.")
    busy = result["busiest"]
    if busy and busy["crowd"] >= 0.5 and busy is not best:
        bd = datetime.date.fromisoformat(busy["date"])
        lines.append((f"⚠️ الأكثر زحمة: {_date_label(bd, today, True)} حوالي {ctx.fmt_clock(busy['start'])}." if arabic
                      else f"⚠️ Busiest: {_date_label(bd, today, False)} around {ctx.fmt_clock(busy['start'], False)}."))
    lines.append("(تقدير مبني على ساعات الدوام ونمط الزحمة والطقس المتوقع وفترة اليوم والفصل، مش بيانات حيّة.)" if arabic else
                 "(Estimate from opening hours, typical crowd patterns, the forecast, time of day and season, not live data.)")
    return "\n".join(lines), result, [name]
