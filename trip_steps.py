import copy
import csv
import datetime
import math
import os
import re

import trip_assistant as ta
import trip_context as ctx
from city_context import AMMAN, MAAN, CITY_LABEL_AR, CITY_LABEL_EN, city_of, get_city


PER_PAGE = 5
MAX_STOPS = 8
STEP_RADIUS_KM = {"walk": 1.5, "bus": 4.0, "car": 6.0, "taxi": 6.0}
MAX_KM = {"walk": 3.0, "bus": 10.0, "car": 15.0, "taxi": 15.0}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
FIRST_DEFAULT = "اماكن أثرية"
NOT_STOPS = {"فنادق", "نوادي رياضية"}
AREA_KM = {"وادي موسى": 7.0, "البتراء": 7.0, "أم صيحون": 7.0, "معان": 5.0, "الشوبك": 5.0}
AREA_KM_DEFAULT = {AMMAN: 1.8, MAAN: 5.0}
MOSQUE = "مساجد و اماكن دينية"
TOUR_CATS = ["اماكن أثرية", "متاحف", "مطاعم", "كافيهات", "حلويات ومخابز", "حدائق", "مولات", "اسواق شعبية", MOSQUE]
EXTRA_CATS = ["شوارع ومناطق سياحية", "مراكز ثقافية ومعارض", "ملاهي", "سينما ومسارح"]

LABEL_AR = {
    "اماكن أثرية": "مكان أثري", "متاحف": "متحف", "مطاعم": "مطعم", "كافيهات": "كافيه", "حلويات ومخابز": "حلويات",
    "حدائق": "حديقة", "مولات": "مول", "اسواق شعبية": "سوق شعبي", "شوارع ومناطق سياحية": "شارع أو منطقة سياحية",
    "سينما ومسارح": "سينما أو مسرح", "ملاهي": "ملاهي", "مسابح": "مسبح", "مزارع": "مزرعة",
    "مراكز ثقافية ومعارض": "مركز ثقافي", "الأماكن المائية": "مكان مائي", "إطلالات": "إطلالة",
    MOSQUE: "مسجد", "اماكن كرة قدم (رياضة)": "ملعب",
}
LABEL_EN = {
    "اماكن أثرية": "historic site", "متاحف": "museum", "مطاعم": "restaurant", "كافيهات": "cafe",
    "حلويات ومخابز": "sweets", "حدائق": "park", "مولات": "mall", "اسواق شعبية": "market",
    "شوارع ومناطق سياحية": "tourist street", "سينما ومسارح": "cinema or theatre", "ملاهي": "amusement park",
    "مسابح": "pool", "مزارع": "farm", "مراكز ثقافية ومعارض": "cultural centre", "الأماكن المائية": "water place",
    "إطلالات": "viewpoint", MOSQUE: "mosque", "اماكن كرة قدم (رياضة)": "football pitch",
}
PLURAL_AR = {
    "اماكن أثرية": "أماكن أثرية", "متاحف": "متاحف", "مطاعم": "مطاعم", "كافيهات": "كافيهات",
    "حلويات ومخابز": "محلات حلويات", "حدائق": "حدائق", "مولات": "مولات", "اسواق شعبية": "أسواق شعبية",
    "شوارع ومناطق سياحية": "شوارع سياحية", "مراكز ثقافية ومعارض": "مراكز ثقافية", "ملاهي": "ملاهي",
    "سينما ومسارح": "سينما أو مسارح", MOSQUE: "مساجد",
}
PLURAL_EN = {"اماكن أثرية": "historic sites", "متاحف": "museums", "مطاعم": "restaurants", "كافيهات": "cafes",
             "حلويات ومخابز": "sweet shops", "حدائق": "parks", "مولات": "malls", "اسواق شعبية": "markets",
             "شوارع ومناطق سياحية": "tourist streets", "مراكز ثقافية ومعارض": "cultural centres",
             "ملاهي": "amusement parks", "سينما ومسارح": "cinemas or theatres", MOSQUE: "mosques"}
ICONS = {"اماكن أثرية": "🏛️", "متاحف": "🖼️", "مطاعم": "🍽️", "كافيهات": "☕", "حلويات ومخابز": "🍰", "حدائق": "🌳",
         "مولات": "🛍️", "اسواق شعبية": "🧺", "شوارع ومناطق سياحية": "🚶", "مراكز ثقافية ومعارض": "🎨",
         "ملاهي": "🎡", "سينما ومسارح": "🎭", MOSQUE: "🕌"}

END_BTN = ("إنهاء الرحلة 🏁", "End the trip 🏁")
DONE_BTN = ("خلصت ✅", "I'm done ✅")
AREA_BTN = ("غيّر المنطقة 📍", "Change area 📍")
OTHER_TYPE_BTN = ("نوع ثاني 🔁", "Another type 🔁")
MORE_BTN = ("غيرهم 🔄", "Others 🔄")

START_QUESTION_AR = ("كيف حابب تبلّش رحلتك؟ 🗺️ اختار نوع أول مكان بدك تروحله، "
                     "وبعد ما تخلص منه بتختار شو بعده:")
START_QUESTION_EN = ("How would you like to start your trip? 🗺️ Pick the kind of place to go to first; "
                     "when you're done there, you'll choose what's next:")

MORE_RE = re.compile(r"(?<!\w)(?:غيرهم|غيرهن|غيره|ما عجبني|ما عجبوني|مش عاجبني|مش عاجبيني|ولا واحد|ولا وحده|"
                     r"none of (?:these|them)|don'?t like (?:these|them|any)|خيارات ثانيه|خيارات تانيه|كمان خيارات|اماكن ثانيه|غير هدول|غير هذول|"
                     r"بدي غيرهم|اقتراحات ثانيه|other options|more options|show more|others)(?!\w)")
OTHER_TYPE_RE = re.compile(r"(?<!\w)(?:تخطى|تخطي|تخطا|سكب|نط|نوع ثاني|نوع تاني|نوع غير|غير النوع|بلاش هاد النوع|"
                           r"ما بدي هاد النوع|another type|other type|skip)(?!\w)")
SKIP_STEP_RE = OTHER_TYPE_RE
END_TRIP_RE = re.compile(r"(?<!\w)(?:انهاء|انهي|انهاء الرحله|انهي الرحله|انهي الخطه|نهي الرحله|خلص الرحله|خلصت الرحله|خلصنا الرحله|"
                         r"خلص الخطه|خلصها|بكفي|هيك بكفي|كفايه|بس هيك|خلص هيك|اكتفيت|end the trip|end trip|"
                         r"finish the trip|that'?s it|enough|ما بدي اكمل|ما بدنا نكمل|مش حابب اكمل|بدي اوقف|بدنا نروح|روحنا|رجعنا عالبيت|"
                         r"stop here|i want to stop|تعبت|تعبنا|روحت|بدي اروح عالبيت|بدي اروح عالدار|بدي اروح ع البيت|"
                         r"بدي اروّح|رايح عالبيت|هيك كافي|كافي هيك|i'?m tired|going home|go home)(?!\w)")
NEXT_STOP_RE = re.compile(r"(?<!\w)(?:وين بعدين|شو بعدين|بعدين شو|بعدين وين|وين نروح بعدين|where to next|وين بعدها|شو بعده|شو بعدها|شو الجاي|الجاي|التالي|اللي بعده|what'?s next|next)(?!\w)")
ACK_RE = re.compile(r"(?<!\w)(?:وصلت|وصلنا|رجعت|رجعنا|انا هناك|احنا هناك|تمام|ماشي|اوكي|يلا|i'?m here|i'?m there|زبط|حلو|حلوه|روعه|يسلمو|يسلموا|شكرا|مشكور|تسلم|اوك|ok|okay|thanks|thank you|"
                    r"arrived|we'?re here|great|nice|cool)(?!\w)")
FINISH_RE = re.compile(r"(?<!\w)(?:خلصنا|خلص هيك|بس هيك|هيك بكفي|بكفي|كفايه|انهي الخطه|خلص الخطه|خلصها|اكتفيت|"
                       r"انهاء الرحله|انهي الرحله|that'?s it|finish|done|enough|end the trip)(?!\w)")
HARD_FINISH_RE = re.compile(r"(?<!\w)(?:خلص هيك|بس هيك|هيك بكفي|بكفي|كفايه|انهي الخطه|خلص الخطه|خلصها|اكتفيت|انهاء الرحله|انهي الرحله|"
                            r"خلصنا الرحله|خلصت الرحله|that'?s it|enough|end the trip|finish the trip)(?!\w)")
DONE_VISIT_RE = re.compile(r"(?<!\w)(?:خلص|تم|انتهيت|انتهينا|خلصنا زيارتنا|يلا عالجاي|يلا ع الجاي|يلا للجاي|يلا نكمل|نكمل|كملنا|"
                           r"continue|let'?s go on|شبعت|شبعنا|اكلنا|خلصت|خلصنا|خلصت منه|خلصنا منه|طلعت|طلعنا|زرته|زرناه|وصلنا وخلصنا|الجاي|التالي|"
                           r"اللي بعده|شو بعده|وين بعدين|done|i'?m done|we'?re done|finished|next)(?!\w)")
AREA_RE = re.compile(r"(?<!\w)(?:غير المنطقه|غيري المنطقه|منطقه ثانيه|منطقه تانيه|مكان ثاني ابلش|change (?:the )?area|another area)(?!\w)")
PICK_FOR_ME_RE = re.compile(r"(?<!\w)(?:اختارلي|اختار انت|انت اختار|اي واحد|اي اشي|على ذوقك|ع ذوقك|الاحسن|احسن واحد|"
                            r"مش عارف|ما بعرف|مبعرف|فاجئني|فاجئيني|you choose|any|the best|surprise me|i don'?t know)(?!\w)")
CHANGE_PICK_RE = re.compile(r"(?<!\w)(?:غير المكان|اغير المكان|بدي اغيره|بدي اغيرو|غيره|غيرو|بداله|بدالو|رجعني للخيارات|ارجع للخيارات|"
                            r"رجعني عالخيارات|ما عجبني|ما عجبنا|مش عاجبني|ما حبيته|change it|change the place|another one instead|"
                            r"back to the options)(?!\w)")
TOILET_RE = re.compile(r"(?<!\w)(?:حمام|حمامات|تواليت|دوره مياه|toilet|toilets|restroom|wc|bathroom)(?!\w)")
SWEET_RE = re.compile(r"(?<!\w)(?:بدي|بدنا|نوكل|اكل|ناكل)\s*(?:شي|اشي)?\s*حلو(?!\w)|(?<!\w)(?:شي|اشي) حلو(?!\w)")
SAME_TYPE_RE = re.compile(r"(?<!\w)(?:نفس الشي|نفس النوع|نفسه|same again|same type)(?!\w)")
DIST_Q_RE = re.compile(r"(?<!\w)(?:كم بعيد|قديش بعيد|بعيد|كم بيبعد|قديش بيبعد|كم ببعد|قديش ببعد|ببعد|بيبعد|كم بتبعد|بتبعد|المسافه|how far)(?!\w)")
DIST_TO_RE = re.compile(r"(?<!\w)(?:عن|من|لعند|ل|لـ|عال|على|ع|from|to)\s+(.+)$")
RATING_RE = re.compile(r"^\s*(?:⭐\s*)*([1-5١-٥])\s*(?:⭐\s*)*(?:/\s*5|من\s*5)?\s*(?:نجوم|نجمات|نجمه|stars?)?\s*$")


def enabled():
    return os.environ.get("DALEELAK_TRIP_STEPS", "1").strip().lower() not in ("0", "off", "false", "no")


def label(cat, arabic=True):
    return (LABEL_AR if arabic else LABEL_EN).get(cat, cat)


def plural(cat, arabic=True):
    return (PLURAL_AR if arabic else PLURAL_EN).get(cat) or label(cat, arabic)


def button(cat, arabic=True):
    return f"{label(cat, arabic)} {ICONS.get(cat, '')}".strip()


def _b(pair, arabic):
    return pair[0] if arabic else pair[1]


def _with_options(text, quick, arabic):
    if not ta.options_in_text() or not quick:
        return text
    return text + "\n" + ta._options_block("step", quick, arabic)


ALIASES = {"اطلاله": "إطلالات", "اطلالات": "إطلالات", "historic": "اماكن أثرية", "history": "اماكن أثرية",
           "sweets": "حلويات ومخابز", "dessert": "حلويات ومخابز", "desserts": "حلويات ومخابز", "mall": "مولات",
           "market": "اسواق شعبية", "viewpoint": "إطلالات", "غدا": "مطاعم", "غداء": "مطاعم", "عشا": "مطاعم",
           "عشاء": "مطاعم", "فطور": "مطاعم", "lunch": "مطاعم", "dinner": "مطاعم", "breakfast": "مطاعم",
           "coffee": "كافيهات", "theatre": "سينما ومسارح", "cinema": "سينما ومسارح",
           "جوعان": "مطاعم", "جعان": "مطاعم", "جوعانه": "مطاعم", "جعانه": "مطاعم", "hungry": "مطاعم",
           "اصلي": MOSQUE, "نصلي": MOSQUE, "صلاه": MOSQUE, "الصلاه": MOSQUE, "pray": MOSQUE,
           "اتسوق": "مولات", "نتسوق": "مولات", "تسوق": "مولات", "shopping": "مولات",
           "قلعه": "اماكن أثرية", "القلعه": "اماكن أثرية", "عالقلعه": "اماكن أثرية", "مدرج": "اماكن أثرية",
           "المدرج": "اماكن أثرية", "عالمدرج": "اماكن أثرية", "الخزنه": "اماكن أثرية", "عالخزنه": "اماكن أثرية"}
SHOPPING_WORDS = ("اتسوق", "نتسوق", "تسوق", "shopping")


def _cats_of(chunk, category_finder):
    alias = ALIASES.get(chunk)
    if alias:
        return [alias]
    try:
        return [c for c in (category_finder(chunk) or []) if c]
    except Exception:
        return []


def parse_order(text, category_finder):
    if not text or not category_finder:
        return []
    norm = ta._n(text).lower()
    norm = re.sub(r"[←→>،,\-\n؛;.]+", " ", norm)
    words = [re.sub(r"^و(?=\w{3,})", "", w) for w in norm.split()]
    out, i = [], 0
    while i < len(words) and len(out) < MAX_STOPS:
        one = _cats_of(words[i], category_finder)
        if one:
            out.append(one[0])
            i += 1
            continue
        if i + 1 < len(words) and not _cats_of(words[i + 1], category_finder):
            two = _cats_of(words[i] + " " + words[i + 1], category_finder)
            if two:
                out.append(two[0])
                i += 2
                continue
        i += 1
    return out


def parse_type(text, category_finder):
    clean = " ".join(re.sub(r"[^\w\s]", " ", ta._n(text or "").lower()).split())
    if not clean:
        return []
    for cat in TOUR_CATS + EXTRA_CATS:
        names = {ta._n(label(cat, True)).lower(), label(cat, False).lower(), ta._n(plural(cat, True)).lower(),
                 plural(cat, False).lower(), ta._n(cat).lower()}
        if clean in names:
            return [cat]
    return [c for c in parse_order(text, category_finder) if c not in NOT_STOPS]


_CITY_TYPES = {}


def city_types(city):
    if city not in _CITY_TYPES:
        api, planner, quality = ta._services()
        have = set()
        for p in planner.dataset:
            if p.coords and city_of(p.latitude) == city:
                have.update(tuple(p.categories or ())[:2])
        _CITY_TYPES[city] = [c for c in TOUR_CATS if c in have]
    return _CITY_TYPES[city]


def _prefs_anchor(prefs):
    start = prefs.get("start") or {}
    if start.get("lat") is not None:
        return (start["lat"], start["lon"]), start.get("name")
    if prefs.get("location") and (prefs.get("use_current_location") or not start):
        loc = prefs["location"]
        return (float(loc[0]), float(loc[1])), None
    return None, None


def area_types(prefs):
    city = get_city()
    try:
        everything = city_types(city)
    except Exception:
        return list(TOUR_CATS), None
    anchor, name = _prefs_anchor(prefs or {})
    if anchor is None:
        return everything, None
    p = copy.deepcopy(prefs)
    ta._defaults(p)
    city = city_of(anchor[0])
    state = {"prefs": p, "steps": {"anchor": list(anchor), "city": city, "picks": [], "clock": p["start_min"],
                                   "area": area_of(anchor, name)}}
    return [c for c in city_types(city) if candidates(state, c)[0]], name


def start_question(arabic, prefs=None):
    cats, name = area_types(prefs) if prefs is not None else (None, None)
    if cats is None:
        try:
            cats = city_types(get_city())
        except Exception:
            cats = list(TOUR_CATS)
    if prefs is not None:
        prefs["order_opts"] = cats
    text = START_QUESTION_AR if arabic else START_QUESTION_EN
    if name and arabic:
        text = text.replace("كيف حابب تبلّش رحلتك؟", f"كيف حابب تبلّش رحلتك بـ{name}؟")
        text += "\n(هاي الأنواع الموجودة عنا بـ" + name + ")"
    return text, [button(c, arabic) for c in cats]


order_question = start_question



LANDMARKS = {"المدرج الروماني", "قلعه عمان", "الخزنه", "الدير", "السيق", "قصر البنت", "المعبد الكبير",
             "المدرج النبطي", "البتراء", "البتراء الصغيره", "البيضا", "قلعه الشوبك", "الشوبك", "شارع الاعمده",
             "متحف الاردن", "the treasury", "the monastery", "the siq", "roman theater",
             "roman theatre", "amman citadel", "shobak castle", "little petra"}
LANDMARK_COUNT = 20000


def _is_landmark(place):
    names = {ta._n(place.name_ar or "").strip(), (place.name_en or "").strip().lower()}
    return bool(names & LANDMARKS)


def _importance(place, quality):
    q = ta._quality(place, quality)
    count = place.rating_count or 0
    if _is_landmark(place):
        count = max(count, LANDMARK_COUNT)
        q = max(q, 0.8)
    return (0.5 + 0.5 * q) * math.log10(10 + count) * (1.3 if _is_landmark(place) else 1.0)


def _weekday(date):
    return WEEKDAYS[date.weekday()]


def _plan_date(prefs):
    return ctx.now().date() + datetime.timedelta(days=prefs.get("date_offset", 0))




def over_budget(state, cat):
    prefs = state["prefs"]
    if prefs.get("budget", "mid") == "high" and not prefs.get("budget_amount"):
        return []
    relaxed = dict(prefs, budget="high")
    relaxed.pop("budget_amount", None)
    fake = dict(state, prefs=relaxed)
    have = {p.place_id for p, _d, _s in candidates(state, cat)[0]}
    api, planner, quality = ta._services()
    extra = [p for p, _d, _s in candidates(fake, cat)[0] if p.place_id not in have]
    return sorted(extra, key=lambda p: _importance(p, quality), reverse=True)


def _budget_note(state, cat, arabic):
    extra = over_budget(state, cat)
    if not extra:
        return ""
    top = extra[0].name_ar if arabic else (ta._clean_en(extra[0].name_en) or extra[0].name_ar)
    n = len(extra)
    return (f"💸 في كمان {n} أغلى من ميزانيتك (مثل {top})، إذا بدك تشوفهم احكيلي «الميزانية مش فارقة»." if arabic else
            f"💸 There {'is' if n == 1 else 'are'} {n} more above your budget (like {top}); say \"budget doesn't matter\" to see them.")


BUDGET_UP_RE = re.compile(r"(?<!\w)(?:الميزانيه مش فارقه|مش فارقه الميزانيه|الميزانيه مش مشكله|ميزانيه مفتوحه|زيد الميزانيه|"
                          r"غير الميزانيه|budget doesn'?t matter|raise the budget|any budget|show (?:them|the expensive ones))(?!\w)")


def _pool(planner, quality, prefs, cat, anchor, city, arrival, weekday, exclude, check_hours=True):
    from trip_planner.hours import check_visit
    visit = ta.VISIT_MINUTES.get(cat, 60)
    price_w = ta.BUDGET_PRICE[prefs.get("budget", "mid")]
    lim = ta._limit(prefs)
    out = []
    for p in planner.dataset:
        if p.place_id in exclude or not p.coords or city_of(p.latitude) != city:
            continue
        cats = tuple(p.categories or ())
        if cat not in cats[:2] or (cats and cats[0] in NOT_STOPS):
            continue
        if cat != MOSQUE and ta._is_mosque(p):
            continue
        if ta._suspicious(p):
            continue
        if cat not in ta.BROWSE_FREE and price_w.get(p.price_level or 2, 0.0) <= 0:
            continue
        if lim and sum(ta._stop_cost(p, cat)) >= lim:
            continue
        status = check_visit(p.hours, weekday, arrival, arrival + visit) if check_hours else "open"
        if status == "closed":
            continue
        out.append((p, ta._km(anchor, p.coords), status))
    return out


def _limits(prefs):
    transport = prefs.get("transport", "car")
    return STEP_RADIUS_KM.get(transport, 6.0), MAX_KM.get(transport, 15.0)


def candidates(state, cat, check_hours=True):
    api, planner, quality = ta._services()
    steps = state["steps"]
    prefs = state["prefs"]
    anchor = tuple(steps["anchor"])
    city = steps.get("city") or city_of(anchor[0])
    date = _plan_date(prefs)
    exclude = set(steps["picks"]) | set(steps.get("rejected", []))
    pool = _pool(planner, quality, prefs, cat, anchor, city, steps["clock"], _weekday(date), exclude, check_hours)
    area = steps.get("area")
    if area:
        center = tuple(area["center"])
        pool = [x for x in pool if ta._km(center, x[0].coords) <= area["km"]]
    radius, cap = _limits(prefs)
    near = [x for x in pool if x[1] <= radius]
    widened = False
    if not near:
        near = sorted((x for x in pool if x[1] <= cap), key=lambda x: x[1])[:PER_PAGE * 2]
        widened = bool(near)
        if near:
            radius = max(radius, max(x[1] for x in near))

    def score(x):
        p, d, status = x
        return _importance(p, quality) * (1.0 - 0.45 * min(d / radius, 1.5)) * (1.0 if status != "unknown" else 0.95)
    ranked = sorted(near, key=score, reverse=True)
    return ranked, widened


def available_types(state, skip=()):
    city = state["steps"].get("city") or get_city()
    return [c for c in city_types(city) if c not in skip and candidates(state, c)[0]]


def _cost_text(place, cat, arabic):
    fee, spend = ta._stop_cost(place, cat)
    if fee > 0:
        return f"دخول حوالي {fee:g} د.أ" if arabic else f"entry about {fee:g} JOD"
    if spend > 0:
        return f"حوالي {spend:g} د.أ للشخص" if arabic else f"about {spend:g} JOD per person"
    if cat in ta.BROWSE_FREE:
        return "مجاني غالباً" if arabic else "usually free"
    return None


def _hours_text(place, weekday, arabic):
    day = place.hours.days.get(weekday)
    if day is None or day.status in ("unknown", "unparsed"):
        return "الدوام مش مؤكد" if arabic else "hours not confirmed"
    if day.status == "open_24h":
        return "مفتوح 24 ساعة" if arabic else "open 24 hours"
    if day.status == "closed":
        return "مسكّر هاليوم" if arabic else "closed that day"
    raw = (day.raw or "").strip()
    return (f"دوامه هاليوم: {raw}" if arabic else f"hours that day: {raw}") if raw else None


def _visit_text(minutes, arabic):
    if not arabic:
        return f"about {minutes} min"
    if minutes == 60:
        return "حوالي ساعة"
    if minutes == 90:
        return "حوالي ساعة ونص"
    if minutes == 120:
        return "حوالي ساعتين"
    if minutes == 75:
        return "حوالي ساعة وربع"
    if minutes == 150:
        return "حوالي ساعتين ونص"
    return f"حوالي {ta._minutes_text(minutes)}"


def _anchor_name(state, arabic):
    steps = state["steps"]
    if steps["picks"]:
        return steps.get("last_name") or ("المكان اللي اخترته" if arabic else "your last stop")
    return steps.get("anchor_name") or ("نقطة البداية" if arabic else "your start point")



def _stop_no(state):
    return len(state["steps"]["picks"]) + 1


def show_places(state, arabic, prefix=""):
    api, planner, quality = ta._services()
    steps = state["steps"]
    prefs = state["prefs"]
    cat = steps["cat"]
    ranked, widened = candidates(state, cat)
    if not ranked:
        return none_found(state, arabic, cat, prefix)
    offset = steps.get("offset", 0)
    if offset >= len(ranked):
        offset = 0
        prefix += "رجعتلك لأول الخيارات 🔄 " if arabic else "Back to the first options 🔄 "
    page = ranked[offset:offset + PER_PAGE]
    steps["offset"] = offset
    steps["shown"] = [p.place_id for p, _d, _s in page]
    steps["phase"] = "places"
    weekday = _weekday(_plan_date(prefs))
    transport = prefs.get("transport", "car")
    anchor = tuple(steps["anchor"])
    where = _anchor_name(state, arabic)
    k = len(page)
    if arabic:
        step_txt = f"المحطة {_stop_no(state)}: {label(cat)}"
        if widened:
            head = f"{step_txt}\nما في {label(cat)} قريب كثير من {where}، هاي أقرب {k} لقيتهم:" if k > 1 else \
                f"{step_txt}\nما في {label(cat)} قريب كثير من {where}، هاد أقرب واحد لقيته:"
        elif k > 1:
            head = f"{step_txt}\nهاي {k} قريبين من {where}، مرتبين من الأهم:"
        else:
            head = f"{step_txt}\nلقيت واحد بس قريب من {where}:"
    else:
        step_txt = f"Stop {_stop_no(state)}: {label(cat, False)}"
        head = (f"{step_txt}\nNothing very close to {where}; here are the nearest {k}:" if widened else
                f"{step_txt}\nHere are {k} near {where}, most important first:")
    lines = [prefix + head if prefix else head]
    names = []
    for idx, (p, d, status) in enumerate(page):
        mins, _park, km, _road = ta._travel_parts(planner, anchor, p.coords, transport, prefs.get("walk_short"))
        mode = ta._leg_mode(anchor, p.coords, transport, prefs.get("walk_short"))
        name = p.name_ar if arabic else (ta._clean_en(p.name_en) or p.name_ar)
        names.append(p.name_ar)
        rating = f" ⭐{p.rating:g}" if p.rating else ""
        if p.rating and p.rating_count:
            rating += f" ({p.rating_count:,} تقييم)" if arabic else f" ({p.rating_count:,} reviews)"
        visit = ta.VISIT_MINUTES.get(cat, 60)
        dist = km if km is not None else d
        icon = ta._leg_icon(mode)
        if mode != "walk" and ta.in_petra_park(anchor) != ta.in_petra_park(p.coords):
            icon += " + 🚶"
        if arabic:
            row = [f"{ta.KEYCAPS[idx]} {name}{rating}",
                   f"   📏 {dist:.1f} كم عن {where} · {icon} {ta._minutes_text(int(mins))}",
                   f"   ⏱️ وقت الزيارة {_visit_text(visit, True)}"]
        else:
            row = [f"{ta.KEYCAPS[idx]} {name}{rating}",
                   f"   📏 {dist:.1f} km from {where} · {icon} {int(mins)} min",
                   f"   ⏱️ visit {_visit_text(visit, False)}"]
        cost = _cost_text(p, cat, arabic)
        if cost:
            row[-1] += f" · 💰 {cost}"
        hours = _hours_text(p, weekday, arabic)
        if hours:
            row.append(f"   🕒 {hours}")
        if p.maps_url:
            row.append(f"   📍 {p.maps_url}")
        lines.append("\n".join(row))
    more = len(ranked) > offset + PER_PAGE or offset > 0
    if arabic:
        tail = f"اكتب رقم المكان اللي بدك إياه (1–{k})"
        tail += "، أو «غيرهم» لخيارات ثانية" if more else ""
        tail += "، أو «نوع ثاني» إذا بدك نوع غيره، أو «إنهاء الرحلة»."
    else:
        tail = f"Type the number you want (1–{k})" + (", \"others\" for more options" if more else "") + \
               ", \"another type\" for a different kind of place, or \"end the trip\"."
    quick = [str(i + 1) for i in range(k)] + ([_b(MORE_BTN, arabic)] if more else []) + \
        [_b(OTHER_TYPE_BTN, arabic), _b(END_BTN, arabic)]
    note = _budget_note(state, cat, arabic)
    if note:
        lines.append(note)
    lines.append(tail)
    state["stage"] = "choosing"
    payload = ta._payload(state, "step", quick)
    payload["step"] = {"index": len(steps["picks"]), "phase": "places", "category": cat,
                       "candidates": list(steps["shown"])}
    return "\n\n".join(lines), payload, names


def _type_payload(state, quick, phase="type"):
    state["stage"] = "choosing"
    state["steps"]["phase"] = phase
    payload = ta._payload(state, "step", quick)
    payload["step"] = {"index": len(state["steps"]["picks"]), "phase": phase, "category": state["steps"].get("cat"),
                       "candidates": []}
    return payload


def none_found(state, arabic, cat, prefix=""):
    steps = state["steps"]
    area_name = (steps.get("area") or {}).get("name")
    where = (f"بـ{area_name}" if arabic else f"in {area_name}") if area_name else \
        (("قريب من " if arabic else "near ") + _anchor_name(state, arabic))
    closed = not candidates(state, cat)[0] and bool(candidates(state, cat, check_hours=False)[0])
    opts = available_types(state, set(steps["order"]) | {cat})
    pricey = bool(over_budget(state, cat)) and not closed
    if arabic:
        if pricey:
            text = f"{plural(cat)} اللي {where} كلها أغلى من ميزانيتك 😕 إذا بدك تشوفها احكيلي «الميزانية مش فارقة»."
        elif closed:
            text = f"{plural(cat)} اللي {where} مسكّرة بهالوقت 😕"
        else:
            text = f"{plural(cat)} مش متوفرة حالياً عنا {where} 😕"
        if opts:
            text += "\nهاي الأنواع الموجودة، اختار واحد" + (" أو «إنهاء الرحلة»:" if steps["picks"] else
                                                        "، وإذا بدك منطقة ثانية اكتب اسمها:")
        else:
            text += "\nوما في أنواع ثانية قريبة" + ("، فبنقدر ننهي الرحلة هون." if steps["picks"] else
                                                   "؛ اكتب اسم منطقة ثانية.")
    else:
        text = (f"The {plural(cat, False)} {where} are all above your budget 😕 Say \"budget doesn't matter\" to see them." if pricey else
                f"The {plural(cat, False)} {where} are closed at that time 😕" if closed else
                f"{plural(cat, False).capitalize()} aren't currently available {where} 😕")
        text += ("\nHere's what is available; pick one" + (" or \"end the trip\":" if steps["picks"] else
                                                          ", or type another area:")) if opts else \
            ("\nThere's nothing else close by." if steps["picks"] else "\nType another area.")
    quick = [button(c, arabic) for c in opts] + ([_b(END_BTN, arabic)] if steps["picks"] else [])
    steps["cat"] = None
    steps["want"] = cat
    steps["type_opts"] = opts
    steps["type_extra"] = "end" if steps["picks"] else "none"
    return _with_options(prefix + text, quick, arabic), _type_payload(state, quick), []


def show_types(state, arabic, prefix="", head=None):
    steps = state["steps"]
    if len(steps["picks"]) >= MAX_STOPS:
        return finish(state, arabic, prefix + ("وصلنا لأكثر عدد محطات بالرحلة 🙂 " if arabic else "That's the most stops for one trip 🙂 "))
    opts = available_types(state, set(steps["order"]))
    last = steps.get("last_name")
    if not opts:
        return finish(state, arabic, prefix + (f"ما ضل أنواع ثانية قريبة من {last or _anchor_name(state, True)}، فخلّصنا الخطة 🙂\n\n"
                                               if arabic else "There's nothing else close by, so the plan is done 🙂\n\n"))
    end_min = state["prefs"].get("start_min", 0) + state["prefs"].get("minutes", 240)
    late = steps["picks"] and steps["clock"] >= end_min
    if head is None:
        if arabic:
            head = (f"إن شاء الله انبسطت بـ{last} 🤍\n" if last else "") + \
                "لوين حابب تروح هلأ؟ اختار نوع المكان الجاي، أو «إنهاء الرحلة» إذا بدك نوقف هون:"
        else:
            head = (f"Hope you enjoyed {last} 🤍\n" if last else "") + \
                "Where to next? Pick the next kind of place, or \"end the trip\" to stop here:"
    if late:
        head = (f"⏰ الوقت اللي حددته للرحلة خلص تقريباً، بس إذا حابب نكمّل اختار.\n{head}" if arabic else
                f"⏰ The time you set is about up, but you can keep going if you like.\n{head}")
    quick = [button(c, arabic) for c in opts] + [_b(END_BTN, arabic)]
    steps["type_opts"] = opts
    steps["type_extra"] = "end"
    return _with_options(prefix + head, quick, arabic), _type_payload(state, quick), []


def visiting(state, arabic, p, prefix=""):
    api, planner, quality = ta._services()
    name = p.name_ar if arabic else (ta._clean_en(p.name_en) or p.name_ar)
    link = f"\n📍 {p.maps_url}" if p.maps_url else ""
    if arabic:
        text = (f"{prefix}حلو، اخترت {name} ✅{link}\n"
                f"استمتع بوقتك 🤍 ولما تخلص منه ابعثلي «خلصت» عشان أقترحلك المكان الجاي، أو «إنهاء الرحلة» إذا بدك نوقف هون.")
    else:
        text = (f"{prefix}Nice, you picked {name} ✅{link}\n"
                f"Enjoy! When you're done there, send \"I'm done\" and I'll suggest the next place, or \"end the trip\" to stop here.")
    quick = [_b(DONE_BTN, arabic), _b(END_BTN, arabic)]
    return text, _type_payload(state, quick, "visiting"), [p.name_ar]


def _auto_anchor(state, cat):
    from smart_features import NEIGHBORHOODS
    api, planner, quality = ta._services()
    steps = state["steps"]
    prefs = state["prefs"]
    city = get_city()
    radius = _limits(prefs)[0]
    pool = _pool(planner, quality, prefs, cat, (0.0, 0.0), city, steps["clock"], _weekday(_plan_date(prefs)), set())
    best, best_val = None, 0.0
    for name, coords in NEIGHBORHOODS.items():
        if city_of(coords[0]) != city:
            continue
        vals = sorted((_importance(p, quality) * (1.0 - ta._km(coords, p.coords) / radius)
                       for p, _d, _s in pool if ta._km(coords, p.coords) <= radius), reverse=True)
        val = sum(vals[:3])
        if val > best_val:
            best, best_val = (name, coords), val
    return best


def area_of(coords, name):
    key = re.sub(r"^فندقك ب", "", name or "").strip()
    city = city_of(coords[0])
    return {"center": [float(coords[0]), float(coords[1])], "name": name,
            "km": AREA_KM.get(key) or AREA_KM_DEFAULT.get(city, 1.8)}


def _set_anchor(state, coords, name):
    steps = state["steps"]
    steps["anchor"] = [float(coords[0]), float(coords[1])]
    steps["anchor_name"] = name
    steps["city"] = city_of(steps["anchor"][0])
    steps["area"] = area_of(coords, name)


def begin(state, arabic, location):
    prefs = state["prefs"]
    ta._defaults(prefs)
    wanted = [c for c in (prefs.get("order") or []) if c not in NOT_STOPS]
    dropped = [c for c in (prefs.get("order") or []) if c in NOT_STOPS]
    city = get_city()
    note = ""
    cat = wanted[0] if wanted else None
    if cat is None:
        cat = FIRST_DEFAULT
        note = ("")
    start = prefs.get("start")
    location = location or prefs.get("location")
    state["steps"] = {"cat": cat, "order": [], "picks": [], "names": [], "shown": [], "offset": 0,
                      "clock": prefs["start_min"], "phase": "places"}
    if start and start.get("lat") is not None:
        _set_anchor(state, (start["lat"], start["lon"]), start.get("name"))
    elif location:
        _set_anchor(state, location, "موقعك" if arabic else "your location")
        prefs["start"] = {"name": state["steps"]["anchor_name"], "lat": float(location[0]), "lon": float(location[1]),
                          "current": True}
    else:
        picked = _auto_anchor(state, cat)
        if picked:
            name, coords = picked
            _set_anchor(state, coords, name)
            prefs["start"] = {"name": name, "lat": coords[0], "lon": coords[1]}
            note += (f"اخترتلك نبلش من {name} 📍 لأنه فيها أحلى {plural(cat)} حواليها. " if arabic else
                     f"I picked {name} as the start 📍 because it has the best {plural(cat, False)} around. ")
        else:
            from city_context import CITY_CENTER
            c = CITY_CENTER.get(city, CITY_CENTER[AMMAN])
            _set_anchor(state, c, CITY_LABEL_AR[city] if arabic else CITY_LABEL_EN[city])
    if dropped:
        note += ("الفنادق والنوادي ما بحطها كمحطات بالرحلة. " if arabic else "Hotels and gyms aren't trip stops. ")
    intro = (f"تمام 👌 رح نبلّش بـ{label(cat)}، وبعد ما تخلص منه بتختار شو بعده." if arabic else
             f"Great 👌 We'll start with a {label(cat, False)}; when you're done there, you'll choose what's next.")
    if not candidates(state, cat)[0]:
        return show_places(state, arabic, (note.strip() + "\n\n") if note else "")
    return show_places(state, arabic, intro + ("\n" + note.strip() if note else "") + "\n\n")


NUMBER_WORDS = {"واحد": "1", "وحده": "1", "اتنين": "2", "اثنين": "2", "تنين": "2", "ثنين": "2", "تلاته": "3", "ثلاثه": "3",
                "تلات": "3", "ثلاث": "3", "اربعه": "4", "اربع": "4", "خمسه": "5", "خمس": "5", "سته": "6", "one": "1",
                "two": "2", "three": "3", "four": "4", "five": "5", "اول": "1", "الاول": "1", "الثاني": "2", "التاني": "2",
                "الثالث": "3", "التالت": "3", "الرابع": "4", "الخامس": "5"}


def number_text(message):
    text = (message or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    norm = re.sub(r"[.!،,؟?]+\s*$", "", ta._n(text).lower()).strip()
    norm = re.sub(r"^(?:ok|okay|اوك|تمام|طيب|يلا)\s+(?=\S+$)", "", norm)
    words = norm.split()
    if 1 <= len(words) <= 2 and words[-1] in NUMBER_WORDS and (len(words) == 1 or words[0] in ("رقم", "number", "الخيار")):
        return NUMBER_WORDS[words[-1]]
    return norm


def _pick_index(message, k):
    norm = number_text(message)
    m = re.fullmatch(r"\s*(?:رقم|number|no\.?|#)?\s*(\d)\s*(?:️⃣)?\s*", norm)
    if m and 1 <= int(m.group(1)) <= k:
        return int(m.group(1)) - 1
    m = re.search(r"(?:رقم|number|no\.?|#)\s*(\d)", norm)
    if m and 1 <= int(m.group(1)) <= k:
        return int(m.group(1)) - 1
    for pattern, idx in ta.ORDINALS:
        if re.search(pattern, norm.strip()) and len(norm.split()) <= 4:
            idx = idx if idx >= 0 else k - 1
            return idx if idx < k else None
    return None


GENERIC_NAME_WORDS = {"عمان", "معان", "الاردن", "مطعم", "مطاعم", "كافيه", "كوفي", "مقهي", "فندق", "جبل", "شارع", "البلد", "وسط",
                      "سوق", "مول", "حديقه", "متحف", "مسجد", "جامع", "restaurant", "cafe", "coffee", "hotel", "amman", "house",
                      "البتراء", "البترا", "وادي", "موسي", "petra", "next", "done", "ok", "okay", "yes", "no", "more", "other",
                      "others", "back", "stop", "end", "finish", "go", "top", "best", "new", "one", "two", "home", "تمام",
                      "خلص", "التالي", "الجاي", "غيرهم", "كمان", "اكثر", "احسن", "افضل", "بيت", "البيت"}


def _specific(message):
    core = _core_words(message)
    return bool(core) and not all(w in GENERIC_NAME_WORDS or (w.startswith("ال") and w[2:] in GENERIC_NAME_WORDS)
                                  or ta.find_neighborhood(w)[1] for w in core)


OTHER_PLACE_STOP = {"رقم", "تلفون", "تليفون", "هاتف", "phone", "number", "رايك", "عن", "عنه", "شو", "وين", "كم", "سعر", "اسعار",
                    "مطعم", "مطاعم", "كافيه", "مقهي", "محل", "فرع", "اقرب", "قريب", "الاول", "الثاني", "التاني", "جديد", "كبير",
                    "صغير", "القديم", "الجديد", "الكبير", "حلو", "حلوه", "ثاني", "تاني", "غير"}
OTHER_PLACE_EN = {"the", "and", "park", "garden", "gardens", "street", "mosque", "museum", "mall", "market", "sweets", "bakery",
                  "kitchen", "food", "house", "grill", "cafe", "coffee", "restaurant", "shop", "center", "centre", "city", "old",
                  "for", "jordan", "public", "plaza", "square"}
_NAME_INDEX = {}


def _name_index():
    if not _NAME_INDEX:
        api, planner, quality = ta._services()
        for p in planner.dataset:
            for name in (ta._n(p.name_ar or ""), (p.name_en or "").lower()):
                words = set(re.sub(r"[^\w\s]", " ", name).split())
                key = frozenset(w for w in words if len(w) >= 3 and w not in GENERIC_NAME_WORDS and w not in OTHER_PLACE_STOP
                                and w not in OTHER_PLACE_EN and not (w.startswith("ال") and w[2:] in GENERIC_NAME_WORDS)
                                and not ta.find_neighborhood(w)[1])
                if key:
                    _NAME_INDEX.setdefault(key, []).append(p.place_id)
    return _NAME_INDEX


def _other_place_named(state, message):
    norm = ta._n(message).lower()
    words = re.sub(r"[^\w\s]", " ", norm).split()
    if not words or len(words) > 9:
        return False
    forms = set()
    for w in words:
        forms.add(w)
        stem = re.sub(r"^(?:و|ب|ل|ع|عال|بال|لل|وال)(?=\w{3,})", "", w)
        forms.add(stem)
        if stem.startswith("ال"):
            forms.add(stem[2:])
        else:
            forms.add("ال" + stem)
    steps = state["steps"]
    mine = set(steps.get("picks") or []) | set(steps.get("shown") or [])
    for key, ids in _name_index().items():
        if key <= forms and not set(ids) <= mine:
            return True
    return False


def _pick_by_name(state, message):
    api, planner, quality = ta._services()
    by_id = {p.place_id: p for p in planner.dataset}
    norm = ta._n(message)
    hits = []
    for pid in state["steps"].get("shown", []):
        p = by_id.get(pid)
        if not p:
            continue
        names = [ta._n(p.name_ar or "")] + ([p.name_en.lower()] if p.name_en else [])
        if any(n and (n in norm or (len(norm) >= 4 and norm in n and _specific(message))) for n in names) and _name_covers(p, message):
            hits.append(pid)
    if not hits and not QUESTION_WORDS_RE.search(norm):
        core = _core_words(message)
        generic = GENERIC_NAME_WORDS
        core = [w for w in core if w not in generic and not ta.find_neighborhood(w)[1]] if core and all(
            w not in generic for w in core) else []
        if core and len(core) <= 3 and any(len(w) >= 3 for w in core):
            for pid in state["steps"].get("shown", []):
                p = by_id.get(pid)
                words = set(re.sub(r"[^\w\s]", " ", ta._n(p.name_ar or "") + " " + (p.name_en or "").lower()).split()) if p else set()
                if words and all(w in words or (w.startswith("ال") and w[2:] in words) or ("ال" + w) in words for w in core):
                    hits.append(pid)
    return hits[0] if len(hits) == 1 else None



def _record_pick(state, pid):
    api, planner, quality = ta._services()
    p = next(x for x in planner.dataset if x.place_id == pid)
    steps = state["steps"]
    prefs = state["prefs"]
    cat = steps["cat"]
    mins = ta._travel_parts(planner, tuple(steps["anchor"]), p.coords, prefs.get("transport", "car"), prefs.get("walk_short"))[0]
    steps["prev"] = {"anchor": list(steps["anchor"]), "clock": steps["clock"], "name": _anchor_name(state, True),
                     "last_name": steps.get("last_name"), "mins": int(mins)}
    steps["clock"] = int(steps["clock"] + mins + ta.VISIT_MINUTES.get(cat, 60))
    steps["picks"].append(pid)
    steps["order"].append(cat)
    steps["names"].append(p.name_ar)
    steps["last_name"] = p.name_ar
    steps["anchor"] = [p.latitude, p.longitude]
    steps["offset"] = 0
    steps["shown"] = []
    return p


def _undo_pick(state, arabic):
    steps = state["steps"]
    prev = steps.get("prev")
    if not steps["picks"] or not prev:
        return None
    pid = steps["picks"].pop()
    cat = steps["order"].pop()
    name = steps["names"].pop()
    steps.setdefault("rejected", []).append(pid)
    steps["anchor"] = prev["anchor"]
    steps["clock"] = prev["clock"]
    steps["last_name"] = prev.get("last_name")
    steps.pop("prev", None)
    steps["cat"] = cat
    steps["offset"] = 0
    if not candidates(state, cat)[0]:
        steps["cat"] = None
        if not steps["picks"] and not available_types(state, set()):
            return area_question(state, arabic, (f"تمام، شلت {name} 👍 وما ضل أماكن ثانية مفتوحة بهالمنطقة. " if arabic else
                                                 f"OK, removed {name} 👍 Nothing else is open in this area. "))
        return show_types(state, arabic, (f"تمام، شلت {name} 👍 وما في {label(cat)} غيره بالمنطقة. " if arabic else
                                          f"OK, removed {name} 👍 There's no other {label(cat, False)} in the area. "),
                          head=("شو نوع المكان اللي بدك إياه بداله؟" if arabic else "Which kind of place instead?"))
    return show_places(state, arabic, (f"تمام، شلت {name} 👍 اختار مكان بداله:\n\n" if arabic else
                                       f"OK, removed {name} 👍 Pick another one instead:\n\n"))


def _types_in(state, message, norm, category_finder, is_other_query):
    if not category_finder or len(norm.split()) > 6:
        return []
    if QUESTION_WORDS_RE.search(norm) and not NEAR_RE.search(norm):
        return []
    if SWEET_RE.search(norm):
        return ["حلويات ومخابز"]
    if SAME_TYPE_RE.search(norm) and state["steps"].get("order"):
        return [state["steps"]["order"][-1]]
    try:
        return parse_type(message, category_finder)
    except Exception:
        return []


def _start_type(state, arabic, cat, prefix=""):
    steps = state["steps"]
    steps["cat"] = cat
    steps["offset"] = 0
    return show_places(state, arabic, prefix)


def area_question(state, arabic, prefix=""):
    text, options = ta._questions(arabic)["area"]
    options = [o for o in options if "🏨" not in o]
    return _with_options(prefix + text, options, arabic), _type_payload(state, options, "area"), []


def _handle_area(state, message, norm, arabic, location, is_other_query):
    steps = state["steps"]
    cat = steps.get("cat") or steps.get("want") or FIRST_DEFAULT
    steps["cat"] = cat
    if PICK_FOR_ME_RE.search(norm) or (ta.RELAX_RE.search(norm) and len(norm.split()) <= 3):
        picked = _auto_anchor(state, cat)
        if picked:
            _set_anchor(state, picked[1], picked[0])
            return show_places(state, arabic, (f"اخترتلك {picked[0]} 📍\n\n" if arabic else f"I picked {picked[0]} 📍\n\n"))
        return area_question(state, arabic, "ما لقيت منطقة فيها هالنوع 😕 جرّب تكتب منطقة ثانية. " if arabic else
                             "I couldn't find an area with that kind of place 😕 Try another area. ")
    options = [o for o in ta._questions(arabic)["area"][1] if "🏨" not in o]
    idx = _pick_index(message, len(options))
    if idx is not None:
        message = options[idx]
        norm = ta._n(message)
        if PICK_FOR_ME_RE.search(norm) or ta.RELAX_RE.search(norm):
            return _handle_area(state, "اختارلي", "اختارلي", arabic, location, is_other_query)
    area = ta.parse_area(message, norm)
    if area and area.get("current"):
        location = location or state["prefs"].get("location")
        if not location:
            return area_question(state, arabic, "ما وصلني موقعك 📍 اكتب اسم المنطقة. " if arabic else
                                 "I couldn't get your location 📍 Type the area name. ")
        _set_anchor(state, location, "موقعك" if arabic else "your location")
    elif area:
        _set_anchor(state, (area["lat"], area["lon"]), area["name"])
    else:
        if is_other_query and is_other_query(message):
            state["side_pending"] = True
            return None
        return area_question(state, arabic, "ما عرفت هالمنطقة 😅 " if arabic else "I don't know that area 😅 ")
    return show_places(state, arabic, (f"تمام، رح نبلّش من {steps['anchor_name']} 📍\n\n" if arabic else
                                       f"OK, starting from {steps['anchor_name']} 📍\n\n"))


def _typed_area(state, message, norm, arabic):
    steps = state["steps"]
    if steps["picks"] or len(norm.split()) > 4 or QUESTION_WORDS_RE.search(norm) or SUPERLATIVE_RE.search(norm):
        return None
    area = ta.parse_area(message, norm)
    if not area or area.get("current") or area.get("name") == steps.get("anchor_name") or \
            ta._km(tuple(steps["anchor"]), (area["lat"], area["lon"])) < 0.5:
        return None
    _set_anchor(state, (area["lat"], area["lon"]), area["name"])
    return show_places(state, arabic, (f"تمام، رح نبلّش من {area['name']} 📍\n\n" if arabic else
                                       f"OK, starting from {area['name']} 📍\n\n"))


NAMES_ONLY_RE = re.compile(r"(?<!\w)(?:اسماء|اساميهم|اسامي|الاسماء|بس الاسم|بدون تفاصيل|من غير تفاصيل|names only|just the names|just names)(?!\w)")


def names_only(state, arabic):
    api, planner, quality = ta._services()
    by_id = {p.place_id: p for p in planner.dataset}
    shown = [by_id[pid] for pid in state["steps"].get("shown", []) if pid in by_id]
    lines = [f"{ta.KEYCAPS[i]} {p.name_ar if arabic else (ta._clean_en(p.name_en) or p.name_ar)}" for i, p in enumerate(shown)]
    k = len(shown)
    tail = (f"اكتب رقم المكان اللي بدك إياه (1–{k})، أو «غيرهم»، أو «نوع ثاني»، أو «إنهاء الرحلة»." if arabic else
            f"Type the number you want (1–{k}), \"others\", \"another type\" or \"end the trip\".")
    quick = [str(i + 1) for i in range(k)] + [_b(MORE_BTN, arabic), _b(OTHER_TYPE_BTN, arabic), _b(END_BTN, arabic)]
    payload = _type_payload(state, quick, "places")
    payload["step"]["candidates"] = list(state["steps"].get("shown", []))
    cat = state["steps"].get("cat")
    head = (f"المحطة {_stop_no(state)}: {label(cat)}" if arabic else f"Stop {_stop_no(state)}: {label(cat, False)}")
    return head + "\n" + "\n".join(lines) + "\n\n" + tail, payload, [p.name_ar for p in shown]


LIST_ORDINALS = [(r"(?<!\w)(?:اول|1) (?:واحد|وحده|مكان)", 0), (r"(?<!\w)(?:ثاني|تاني|2) (?:واحد|وحده|مكان)", 1),
                 (r"(?<!\w)(?:ثالث|تالت|3) (?:واحد|وحده|مكان)", 2), (r"(?<!\w)(?:رابع|4) (?:واحد|وحده|مكان)", 3),
                 (r"(?<!\w)(?:خامس|5) (?:واحد|وحده|مكان)", 4), (r"(?<!\w)(?:اخر|آخر) (?:واحد|وحده|مكان)", -1),
                 (r"(?<!\w)the (?:first|1st) one", 0), (r"(?<!\w)the (?:second|2nd) one", 1),
                 (r"(?<!\w)the (?:third|3rd) one", 2), (r"(?<!\w)the last one", -1)]
CHEAPER_ONE_RE = re.compile(r"(?<!\w)(?:واحد|اشي|شي|مكان|محل|مطعم|كافيه|خيارات|اماكن)\s+ارخص(?!\w)|(?<!\w)ارخص\s+(?:من هدول|من هيك|شوي)(?!\w)|"
                            r"(?<!\w)(?:غالي|غاليين|غاليه)\s*(?:كثير|كتير|عليي|علي)?\s*$|cheaper (?:one|options|place)")
SUPERLATIVE_RE = re.compile(r"(?<!\w)(?:الاحسن|احسن|الافضل|افضل|احلى|الاحلى|اقرب|الاقرب|ارخص|الارخص|اغلى|best|closest|nearest|cheapest)(?!\w)")
PICK_VERB_RE = re.compile(r"(?<!\w)(?:بدي|اريد|خذني|وديني|ودّيني|اختار|بختار|اخترت|نروح|روح|منروح|خليني|خلينا|يلا|"
                          r"take|pick|choose|go|want)(?!\w)")
LIST_Q_RE = re.compile(r"(?<!\w)(?:مين|اي واحد|انو واحد|انهي|which)(?!\w)")


def _list_index(norm, k):
    for pattern, idx in LIST_ORDINALS:
        if re.search(pattern, norm):
            idx = idx if idx >= 0 else k - 1
            return idx if idx < k else None
    m = re.search(r"(?:رقم|number|#)\s*(\d)", norm)
    if m and 1 <= int(m.group(1)) <= k:
        return int(m.group(1)) - 1
    for pattern, idx in ta.ORDINALS:
        if re.search(pattern, norm):
            idx = idx if idx >= 0 else k - 1
            return idx if idx < k else None
    return None


def _shown_places(state):
    api, planner, quality = ta._services()
    by_id = {p.place_id: p for p in planner.dataset}
    return [by_id[pid] for pid in state["steps"].get("shown", []) if pid in by_id], planner


def _superlative_index(state, norm):
    places, planner = _shown_places(state)
    if not places:
        return None, None
    prefs = state["prefs"]
    anchor = tuple(state["steps"]["anchor"])
    cat = state["steps"].get("cat")
    if re.search(r"(اقرب|الاقرب|closest|nearest)", norm):
        def km(p):
            mins, _park, road_km, _road = ta._travel_parts(planner, anchor, p.coords, prefs.get("transport", "car"),
                                                           prefs.get("walk_short"))
            return road_km if road_km is not None else mins
        return min(range(len(places)), key=lambda i: km(places[i])), "near"
    if re.search(r"(ارخص|الارخص|cheapest)", norm):
        return min(range(len(places)), key=lambda i: sum(ta._stop_cost(places[i], cat))), "cheap"
    if re.search(r"(اغلى)", norm):
        return max(range(len(places)), key=lambda i: sum(ta._stop_cost(places[i], cat))), "dear"
    return 0, "best"


LIST_FILLER = {"واحد", "وحده", "منهم", "منهن", "فيهم", "فيهن", "بينهم", "هدول", "هذول", "هاي", "هاد", "من", "في", "هو", "هي",
               "المكان", "مكان", "هون", "عن", "احكيلي", "اعطيني", "معلومات", "تفاصيل", "بقدم", "بيقدم", "فيه", "عنده", "ولا",
               "او", "اكثر", "the", "one", "of", "these", "them", "is", "are", "which", "who", "or", "about", "tell", "me", "more"}


def _list_extra(message, category_finder):
    words = re.sub(r"[^\w\s]", " ", ta._n(message).lower()).split()
    extra = [w for w in words if not (w in LIST_FILLER or w in PICK_FILLER or QUESTION_WORDS_RE.fullmatch(w) or LIST_Q_RE.fullmatch(w)
                                      or SUPERLATIVE_RE.fullmatch(w) or HOURS_Q_RE.fullmatch(w) or PRICE_Q_RE.fullmatch(w)
                                      or LOC_Q_RE.fullmatch(w) or DIST_Q_RE.fullmatch(w) or w in NUMBER_WORDS
                                      or any(re.fullmatch(pt, w) for pt, _i in ta.ORDINALS) or w.isdigit()
                                      or w in ("اي", "انو", "مين", "اقرب", "ارخص", "احسن", "افضل"))]
    blocked = any(ta.find_neighborhood(w)[1] or _cats_of(w, category_finder) for w in extra) if category_finder else \
        any(ta.find_neighborhood(w)[1] for w in extra)
    return extra, blocked


def _list_question(state, message, norm, arabic, category_finder=None):
    steps = state["steps"]
    k = len(steps.get("shown", []))
    if not k:
        return None
    extra, blocked = _list_extra(message, category_finder)
    if blocked or len(extra) > 2:
        return None
    asks = bool(QUESTION_WORDS_RE.search(norm) or LIST_Q_RE.search(norm) or
                re.search(r"(?<!\w)(?:احكيلي|احكي لي|معلومات|تفاصيل|tell me|info)(?!\w)", norm))
    sup = SUPERLATIVE_RE.search(norm)
    if DIST_Q_RE.search(norm) and _list_index(norm, k) is None and len(norm.split()) <= 5:
        norm = norm + " اقرب"
        sup = True
    if not (asks or sup):
        return None
    if PICK_VERB_RE.search(norm) and not asks:
        if sup:
            idx, _kind = _superlative_index(state, norm)
            return ("pick", idx)
        return None
    places, planner = _shown_places(state)
    if sup and _list_index(norm, k) is None:
        idx, kind = _superlative_index(state, norm)
        if idx is None:
            return None
        p = places[idx]
        name = p.name_ar if arabic else (ta._clean_en(p.name_en) or p.name_ar)
        why = {"near": ("الأقرب", "the closest"), "cheap": ("الأرخص", "the cheapest"), "dear": ("الأغلى", "the priciest"),
               "best": ("الأهم والأعلى تقييماً", "the top pick")}[kind]
        text = (f"{why[0]} من هدول: {ta.KEYCAPS[idx]} {name}." if arabic else f"{why[1].capitalize()} of these: {ta.KEYCAPS[idx]} {name}.")
    else:
        idx = _list_index(norm, k)
        if idx is None:
            return None
        p = places[idx]
        name = p.name_ar if arabic else (ta._clean_en(p.name_en) or p.name_ar)
        cat = steps.get("cat")
        info = []
        if HOURS_Q_RE.search(norm):
            info.append("🕒 " + (_hours_text(p, _weekday(_plan_date(state["prefs"])), arabic) or ""))
        elif PRICE_Q_RE.search(norm):
            cost = _cost_text(p, cat, arabic)
            info.append("💰 " + (cost or ("ما عندي سعر مؤكد" if arabic else "no confirmed price")))
        else:
            if p.rating:
                info.append(f"⭐ {p.rating:g}" + (f" ({p.rating_count:,} {'تقييم' if arabic else 'reviews'})" if p.rating_count else ""))
            cost = _cost_text(p, cat, arabic)
            if cost:
                info.append("💰 " + cost)
            hours = _hours_text(p, _weekday(_plan_date(state["prefs"])), arabic)
            if hours:
                info.append("🕒 " + hours)
        if p.maps_url:
            info.append("📍 " + p.maps_url)
        text = f"{ta.KEYCAPS[idx]} {name}\n" + "\n".join(info)
    tail = (f"إذا بدك إياه اكتب {idx + 1}، أو اختار رقم ثاني (1–{k})، أو «غيرهم»." if arabic else
            f"Send {idx + 1} to pick it, or another number (1–{k}), or \"others\".")
    _t, payload, names = show_places(state, arabic)
    return ("answer", (text + "\n\n" + tail, payload, [p.name_ar]))


def _handle_places(state, message, norm, arabic, location, is_other_query, category_finder, place_finder):
    steps = state["steps"]
    if NAMES_ONLY_RE.search(norm) and steps.get("shown"):
        return names_only(state, arabic)
    k = len(steps.get("shown", []))
    if re.fullmatch(r"\s*(?:next|التالي|الجاي|اللي بعدهم|more)\s*[!.]*\s*", norm.lower()):
        steps["offset"] = steps.get("offset", 0) + PER_PAGE
        return show_places(state, arabic, "هاي خيارات ثانية 🔄\n\n" if arabic else "Here are other options 🔄\n\n")
    if not re.sub(r"[\W_]+", "", norm):
        return show_places(state, arabic, (f"اكتب رقم المكان اللي بدك إياه (1–{k})، أو «غيرهم»، أو «إنهاء الرحلة» 🙂\n\n" if arabic else
                                           f"Type the number you want (1–{k}), \"others\", or \"end the trip\" 🙂\n\n"))
    if CHEAPER_ONE_RE.search(norm):
        prefs = state["prefs"]
        if prefs.get("budget") != "low" or prefs.get("budget_amount"):
            prefs["budget"] = "low"
            prefs.pop("budget_amount", None)
            steps["offset"] = 0
            if candidates(state, steps["cat"]):
                return show_places(state, arabic, "تمام، هاي خيارات أرخص (أقل من 10 د.أ) 💰\n\n" if arabic else "OK, here are cheaper options (under 10 JOD) 💰\n\n")
        return show_places(state, arabic, ("هدول أرخص خيارات عندي بهالمنطقة 🙂 اختار رقم، أو «نوع ثاني».\n\n" if arabic else
                                           "These are the cheapest options I have here 🙂 Pick a number, or \"another type\".\n\n"))
    listq = _list_question(state, message, norm, arabic, category_finder)
    if listq and listq[0] == "answer":
        return listq[1]
    idx = listq[1] if listq else None
    if idx is None:
        idx = _pick_index(message, k)
    if idx is None:
        idx = next(((i if i >= 0 else k - 1) for pattern, i in LIST_ORDINALS if re.search(pattern, norm)), None)
        idx = idx if idx is not None and idx < k else None
    pid = steps["shown"][idx] if idx is not None else _pick_by_name(state, message)
    if pid is None and PICK_FOR_ME_RE.search(norm) and k:
        pid = steps["shown"][0]
    if pid is None:
        pid = _named_pick(state, message, place_finder)
    if pid is not None:
        p = _record_pick(state, pid)
        if len(steps["picks"]) >= MAX_STOPS:
            return finish(state, arabic, f"حلو، اخترت {p.name_ar} ✅\n\n" if arabic else "Nice pick ✅\n\n")
        return visiting(state, arabic, p)
    if not steps["picks"] and len(norm.split()) <= 3 and DONE_VISIT_RE.search(norm) and not FINISH_RE.search(norm):
        return show_places(state, arabic, ("لسا ما اخترت ولا مكان 🙂 اختار رقم من القائمة، أو «إنهاء الرحلة» إذا بدك نوقف.\n\n" if arabic else
                                           "You haven't picked a place yet 🙂 Pick a number, or say \"end the trip\" to stop.\n\n"))
    if FINISH_RE.search(norm):
        if not steps["picks"] and len(norm.split()) <= 3:
            return show_places(state, arabic, ("لسا ما اخترت ولا مكان 🙂 اختار رقم من القائمة، أو «إنهاء الرحلة» إذا بدك نوقف.\n\n" if arabic else
                                               "You haven't picked a place yet 🙂 Pick a number, or say \"end the trip\" to stop.\n\n"))
        return finish(state, arabic)
    if AREA_RE.search(norm) and not steps["picks"]:
        return area_question(state, arabic)
    moved = _typed_area(state, message, norm, arabic)
    if moved:
        return moved
    if OTHER_TYPE_RE.search(norm):
        steps["cat"] = None
        return show_types(state, arabic, "تمام 👍 " if arabic else "OK 👍 ",
                          head=("شو نوع المكان اللي بدك إياه بداله؟" if arabic else "Which kind of place instead?"))
    if MORE_RE.search(norm) or re.fullmatch(r"\s*(?:غير|other|more)\s*", norm) or (CHANGE_PICK_RE.search(norm) and not QUESTION_WORDS_RE.search(norm)):
        steps["offset"] = steps.get("offset", 0) + PER_PAGE
        return show_places(state, arabic, "هاي خيارات ثانية 🔄\n\n" if arabic else "Here are other options 🔄\n\n")
    if _other_place_named(state, message):
        state["side_pending"] = True
        return None
    cats = _types_in(state, message, norm, category_finder, is_other_query)
    if cats:
        return _start_type(state, arabic, cats[0], (f"تمام، بدّلتها لـ{label(cats[0])} 👍\n\n" if arabic else
                                                    f"OK, switching to a {label(cats[0], False)} 👍\n\n"))
    if QUESTION_WORDS_RE.search(norm) or (is_other_query and is_other_query(message)):
        state["side_pending"] = True
        return None
    if DONE_VISIT_RE.search(norm) and len(norm.split()) <= 3:
        return show_places(state, arabic, (f"إذا بدك نوقف الرحلة هون اكتب «إنهاء الرحلة» 🏁، أو اختار رقم مكان من القائمة (1–{k})، أو «نوع ثاني».\n\n" if arabic else
                                           f"To stop here say \"end the trip\" 🏁, or pick a number (1–{k}), or \"another type\".\n\n"))
    hint = (f"ما فهمت عليك 😅 اكتب رقم المكان اللي بدك إياه (1–{k})، أو «غيرهم»، أو «نوع ثاني»، أو «إنهاء الرحلة».\n\n" if arabic else
            f"Sorry, I didn't catch that 😅 Type a number (1–{k}), \"others\", \"another type\" or \"end the trip\".\n\n")
    return show_places(state, arabic, hint)


def handle(state, message, arabic, location=None, is_other_query=None, category_finder=None, place_finder=None):
    norm = ta._n(message)
    steps = state["steps"]
    if ta._has_sub(norm, ta.CANCEL_WORDS) or (ta.END_RE.search(norm) and not END_TRIP_RE.search(norm)):
        state["stage"] = "cancelled"
        return (("تمام، لغيت. إذا غيرت رأيك احكيلي «خططلي رحلة» 😊" if arabic else
                 "OK, cancelled. Say \"plan a trip\" any time 😊"), ta._payload(state), [])
    if END_TRIP_RE.search(norm):
        return finish(state, arabic)
    phase = steps.get("phase", "places")
    if BUDGET_UP_RE.search(norm) and phase in ("places", "type"):
        state["prefs"]["budget"] = "high"
        state["prefs"].pop("budget_amount", None)
        cat = steps.get("cat") or steps.get("want")
        if cat:
            return _start_type(state, arabic, cat, "تمام، شلت حد الميزانية 💸\n\n" if arabic else "OK, no budget limit now 💸\n\n")
        return show_types(state, arabic, "تمام، شلت حد الميزانية 💸 " if arabic else "OK, no budget limit now 💸 ")
    if phase == "area":
        return _handle_area(state, message, norm, arabic, location, is_other_query)
    if phase == "places":
        return _handle_places(state, message, norm, arabic, location, is_other_query, category_finder, place_finder)
    asking = bool(QUESTION_WORDS_RE.search(norm))
    if TOILET_RE.search(norm) and len(norm.split()) <= 6:
        quick = ([_b(DONE_BTN, arabic), _b(END_BTN, arabic)] if phase == "visiting" else
                 [button(c, arabic) for c in steps.get("type_opts") or []] + [_b(END_BTN, arabic)])
        return (("ما عندي معلومات عن الحمامات العامة 🙏 غالباً بتلاقي حمام بالمطاعم والكافيهات والمولات والمساجد القريبة." if arabic else
                 "I don't have public restroom data 🙏 Nearby restaurants, cafes, malls and mosques usually have one.")
                + "\n\n" + ("وبالنسبة للرحلة: " if arabic else "Back to your trip: ") + reminder_text(state, arabic),
                _type_payload(state, quick, phase), [])
    if phase == "visiting" and CHANGE_PICK_RE.search(norm) and not asking:
        undone = _undo_pick(state, arabic)
        if undone:
            return undone
    if phase in ("visiting", "type") and not NEXT_STOP_RE.search(norm):
        answer = _place_question(state, message, norm, arabic, place_finder)
        if answer:
            text, names = answer
            quick = ([_b(DONE_BTN, arabic), _b(END_BTN, arabic)] if phase == "visiting" else
                     [button(c, arabic) for c in steps.get("type_opts") or []] + [_b(END_BTN, arabic)])
            return (text + "\n\n" + ("وبالنسبة للرحلة: " if arabic else "Back to your trip: ") + reminder_text(state, arabic),
                    _type_payload(state, quick, phase), names)
    if NEARBY_Q_RE.search(norm) and len(norm.split()) <= 5 and not _other_place_named(state, message):
        where = steps.get("last_name") or _anchor_name(state, arabic)
        return show_types(state, arabic, head=(f"هاي أنواع الأماكن اللي في منها قريب من {where} 👇 اختار واحد، أو «إنهاء الرحلة»:" if arabic else
                                              f"These kinds of places are near {where} 👇 Pick one, or \"end the trip\":"))
    if phase == "type":
        opts = steps.get("type_opts") or []
        idx = _pick_index(message, len(opts) + 1)
        if idx is not None and idx < len(opts):
            return _start_type(state, arabic, opts[idx])
        if idx == len(opts) and steps.get("type_extra") == "end":
            return finish(state, arabic)
    if _other_place_named(state, message):
        state["side_pending"] = True
        return None
    cats = _types_in(state, message, norm, category_finder, is_other_query)
    if cats:
        return _start_type(state, arabic, cats[0])
    if phase == "visiting":
        if ((DONE_VISIT_RE.search(norm) or FINISH_RE.search(norm)) and not asking) or NEXT_STOP_RE.search(norm):
            return show_types(state, arabic)
        last = steps.get("last_name") or ""
        if ACK_RE.search(norm) and len(norm.split()) <= 4 and not asking:
            return ((f"يا هلا 🤍 استمتع بـ{last}، ولما تخلص منه ابعثلي «خلصت» عشان أقترحلك المكان الجاي." if arabic else
                     "Enjoy 🤍 When you're done there, send \"I'm done\" and I'll suggest the next place."),
                    _type_payload(state, [_b(DONE_BTN, arabic), _b(END_BTN, arabic)], "visiting"), [last] if last else [])
        if asking or (is_other_query and is_other_query(message)) or len(norm.split()) >= 2:
            state["side_pending"] = True
            return None
        last = steps.get("last_name") or ""
        return (("ما فهمت عليك 😅 " if arabic else "Sorry, I didn't catch that 😅 ") + reminder_text(state, arabic),
                _type_payload(state, [_b(DONE_BTN, arabic), _b(END_BTN, arabic)], "visiting"), [last] if last else [])
    if AREA_RE.search(norm) and not steps["picks"]:
        return area_question(state, arabic)
    area = ta.parse_area(message, norm) if len(norm.split()) <= 4 else None
    if area and not area.get("current"):
        if not steps["picks"]:
            return _handle_area(state, message, norm, arabic, location, is_other_query)
        _set_anchor(state, (area["lat"], area["lon"]), area["name"])
        steps["last_name"] = area["name"]
        return show_types(state, arabic, head=(f"تمام 📍 رح أقترحلك أماكن قريبة من {area['name']}. شو نوع المكان الجاي؟" if arabic else
                                              f"OK 📍 I'll suggest places near {area['name']}. What kind of place next?"))
    if HARD_FINISH_RE.search(norm) or re.fullmatch(r"\s*(?:ولا اشي|ولا شي|ولا اي اشي|nothing|nothing else)\s*", norm):
        return finish(state, arabic)
    if FINISH_RE.search(norm) or DONE_VISIT_RE.search(norm):
        return show_types(state, arabic, head=("تمام 👍 هلأ اختار نوع المكان الجاي، أو «إنهاء الرحلة» إذا بدك نوقف هون:" if arabic else
                                              "OK 👍 Now pick the next kind of place, or \"end the trip\" to stop here:"))
    if PICK_FOR_ME_RE.search(norm):
        opts = available_types(state, set(steps["order"]))
        if opts:
            return _start_type(state, arabic, opts[0], (f"اخترتلك {label(opts[0])} {ICONS.get(opts[0], '')}\n\n" if arabic else
                                                        f"I picked a {label(opts[0], False)} {ICONS.get(opts[0], '')}\n\n"))
    if QUESTION_WORDS_RE.search(norm) or (is_other_query and is_other_query(message)):
        state["side_pending"] = True
        return None
    return show_types(state, arabic, "ما فهمت عليك 😅 " if arabic else "Sorry, I didn't catch that 😅 ",
                      head=("اختار نوع المكان الجاي من الخيارات، أو «إنهاء الرحلة»." if arabic else
                            "Pick the next kind of place, or \"end the trip\"."))


MOSQUE_Q_RE = re.compile(r"(?<!\w)(?:مسجد|جامع|مصلى|مصلي|اصلي|نصلي|الصلاه|mosque|pray)(?!\w)")
HOURS_Q_RE = re.compile(r"(?<!\w)(?:ال|بال)?(?:بتسكر|بتفتح|تسكر|تفتح|يسكر|يفتح|بيفتحوا|بيسكروا|مت[ىي]|امت[ىي]|دوام|دوامه|بفتح|بيفتح|بسكر|بيسكر|بيسكّر|بسكّر|مفتوح|مسكر|فاتح|سكر|open|close|closes|hours)(?!\w)")
PRICE_Q_RE = re.compile(r"(?<!\w)(?:ال|بال)?(?:سعر|اسعار|تذكره|تذاكر|التذكره|دخول|الدخول|بكلف|كلفه|قديش|بدفع|price|ticket|cost|fee|entry)(?!\w)")
LOC_Q_RE = re.compile(r"(?<!\w)(?:موقعه|موقعها|مكانه|مكانها|الرابط|رابط|اللوكيشن|لوكيشن|وينه|وينها|كيف بوصل|كيف اوصل|كيف بروح|"
                      r"كيف اروح|كيف نوصل|location|link|where is it|directions|how do i get there)(?!\w)")
DURATION_Q_RE = re.compile(r"(?<!\w)(?:كم ساعه|قديش ساعه|كم وقت|قديش وقت|كم بدي|قديش بدي|بدها وقت|بياخذ وقت|بتاخذ وقت|how long)(?!\w)")
NAME_Q_RE = re.compile(r"(?:شو|ايش|وش)\s+اسم(?:ه|ها)?(?:\s+المكان)?|(?:اسم|اسمه)\s+(?:المكان\s+)?(?:اللي|الي)\s+اخترت|what(?:'s| is) (?:the |its )?name|which place did i pick")
ABOUT_Q_RE = re.compile(r"(?:شو|ايش)\s+(?:في|فيه|فيها|بيبيعوا|بيبيع|بقدموا|بيقدموا|بيعملوا|نوعه|هو|هاد|هذا|القصه|قصته|قصتها|قصه|تاريخه|تاريخها|تاريخ|بميزه|مميز)(?:\s+فيه|\s+هناك|\s+هالمكان|\s+هاد المكان|\s+هذا المكان|\s+المكان|\s+هاد|\s+هذا|\s+فيه هاد المكان)?\s*[؟?]?\s*$|احكيلي عن(?:ه|ها| هالمكان| هاد المكان| المكان)\s*[؟?]?\s*$|what (?:is|do they sell|is there)|tell me about (?:it|this place)")
NEARBY_Q_RE = re.compile(r"(?<!\w)(?:شو|ايش|وش)\s+(?:في|فيه|في اشي|في شي)\s+(?:قريب|قريبه|حوالي|حواليه|حوالينا|هون|هنا|جنبه|جنبنا)(?!\w)|what'?s (?:near|nearby|around)")
NEAR_RE = re.compile(r"(?<!\w)(?:اقرب|قريب|جنب|حوالين|near|nearest|close)(?!\w)")


def _nearest(state, coords, cat):
    api, planner, quality = ta._services()
    city = state["steps"].get("city") or city_of(coords[0])
    best = None
    for p in planner.dataset:
        if not p.coords or city_of(p.latitude) != city or cat not in tuple(p.categories or ())[:2]:
            continue
        d = ta._km(coords, p.coords)
        if best is None or d < best[1]:
            best = (p, d)
    return best


def _dist_target(state, message, norm, place_finder):
    clean = re.sub(r"[؟?!.,،]", " ", norm).strip()
    m = DIST_TO_RE.search(clean)
    if m:
        tail = m.group(1).strip()
    else:
        d = DIST_Q_RE.search(clean)
        tail = clean[d.end():].strip() if d else ""
    if not tail or re.fullmatch(r"(?:هون|هنا|هناك|هاد|هذا|عني|here|there|it)", tail):
        return None
    area = ta.parse_area(tail, ta._n(tail))
    if area and not area.get("current") and area.get("lat") is not None:
        return area["name"], (area["lat"], area["lon"])
    if place_finder:
        try:
            named = place_finder(tail)
        except Exception:
            named = None
        if named:
            api, planner, quality = ta._services()
            city = state["steps"].get("city")
            hit = next((x for x in planner.dataset if x.name_ar == named and x.coords and city_of(x.latitude) == city), None) or \
                next((x for x in planner.dataset if x.name_ar == named and x.coords), None)
            if hit:
                return hit.name_ar, hit.coords
    return None


def _place_question(state, message, norm, arabic, place_finder):
    steps = state["steps"]
    if not steps["picks"] or not (QUESTION_WORDS_RE.search(norm) or MOSQUE_Q_RE.search(norm) or LOC_Q_RE.search(norm)
                                  or DIST_Q_RE.search(norm)):
        return None
    api, planner, quality = ta._services()
    p = next((x for x in planner.dataset if x.place_id == steps["picks"][-1]), None)
    if p is None:
        return None
    name = p.name_ar if arabic else (ta._clean_en(p.name_en) or p.name_ar)
    if MOSQUE_Q_RE.search(norm) and (NEAR_RE.search(norm) or re.search(r"(?<!\w)(?:وين|where)(?!\w)", norm)):
        hit = _nearest(state, p.coords, MOSQUE)
        if not hit:
            return None
        m, d = hit
        mname = m.name_ar if arabic else (ta._clean_en(m.name_en) or m.name_ar)
        text = (f"🕌 أقرب مسجد على {name}: {mname} (حوالي {d:.1f} كم)" if arabic else
                f"🕌 The nearest mosque to {name}: {mname} (about {d:.1f} km)")
        return text + (f"\n📍 {m.maps_url}" if m.maps_url else ""), [m.name_ar]
    if DIST_Q_RE.search(norm):
        target = _dist_target(state, message, norm, place_finder)
        if target:
            tname, tcoords = target
            prefs = state["prefs"]
            mins, _park, km, _road = ta._travel_parts(planner, p.coords, tcoords, prefs.get("transport", "car"), prefs.get("walk_short"))
            km = km if km is not None else ta._km(p.coords, tcoords)
            return ((f"📏 {tname} بيبعد حوالي {km:.1f} كم عن {name} ({ta._minutes_text(int(mins))})" if arabic else
                     f"📏 {tname} is about {km:.1f} km from {name} ({int(mins)} min)")), [p.name_ar]
    if (DURATION_Q_RE.search(norm) or NAME_Q_RE.search(norm) or ABOUT_Q_RE.search(norm)) and not _other_place_named(state, message):
        cat = steps["order"][-1] if steps["order"] else (p.categories or [""])[0]
        link = f"\n📍 {p.maps_url}" if p.maps_url else ""
        if DURATION_Q_RE.search(norm):
            visit = ta.VISIT_MINUTES.get(cat, 60)
            return ((f"⏱️ {name}: الزيارة بتاخذ {_visit_text(visit, True)} تقريباً، وإنت براحتك." if arabic else
                     f"⏱️ {name}: a visit takes {_visit_text(visit, False)} on average; take your time.")), [p.name_ar]
        if NAME_Q_RE.search(norm) or ABOUT_Q_RE.search(norm):
            rating = (f" ⭐{p.rating:g}" + (f" ({p.rating_count:,} تقييم)" if arabic and p.rating_count else
                                           f" ({p.rating_count:,} reviews)" if p.rating_count else "")) if p.rating else ""
            kind = label(cat, arabic) if cat in LABEL_AR else ""
            if arabic:
                text = f"المكان اللي اخترته: {name}" + (f" ({kind})" if kind else "") + rating + link
                if ABOUT_Q_RE.search(norm):
                    text += ("\nما عندي معلومات عن قصته أو تاريخه 🙏 بتقدر تشوف الصور والتعليقات على الرابط." if re.search(r"(?:قص|تاريخ)", norm) else "\nما عندي تفاصيل أكثر عن شو فيه بالضبط 🙏 بتقدر تشوف الصور والتعليقات على الرابط.")
            else:
                text = f"Your pick: {name}" + (f" ({kind})" if kind else "") + rating + link
                if ABOUT_Q_RE.search(norm):
                    text += "\nI don't have more details about it 🙏 The link has photos and reviews."
            return text, [p.name_ar]
    rest = " ".join(w for w in re.sub(r"[؟?!.,،]", " ", norm).split()
                    if not (QUESTION_WORDS_RE.fullmatch(w) or HOURS_Q_RE.fullmatch(w) or PRICE_Q_RE.fullmatch(w)
                            or LOC_Q_RE.fullmatch(w) or DIST_Q_RE.fullmatch(w) or w in ("بوصل", "اوصل", "اروح", "بروح", "نوصل", "بيبعد", "عنه", "عني", "منه", "كيف", "is", "it", "there", "from", "here", "far", "away", "long", "بعيد",  "get", "do", "i", "to", "the", "this", "place", "هناك", "هون", "فيه", "عنده", "المكان", "هاد", "هذا", "بدي", "ابعتلي", "ابعثلي",
                                                                   "للاجانب", "الاجانب", "اجانب", "للسياح", "للاردنيين", "للاردني", "للطلاب", "للشخص", "للواحد", "للاطفال",
                                                                   "foreigners", "foreigner", "tourists", "jordanians", "students", "per", "person", "kids", "children",
                                                                   "how", "much", "what", "time", "does", "open", "close", "when", "is", "price", "ticket")))
    own = ta._n(p.name_ar or "") + " " + (p.name_en or "").lower()
    if rest and not all(w in own or (w.startswith("ال") and w[2:] in own) for w in rest.split()):
        return None
    cat = steps["order"][-1] if steps["order"] else (p.categories or [""])[0]
    if DIST_Q_RE.search(norm) and steps.get("prev"):
        prev = steps["prev"]
        prefs = state["prefs"]
        mins, _park, km, _road = ta._travel_parts(planner, tuple(prev["anchor"]), p.coords, prefs.get("transport", "car"),
                                                  prefs.get("walk_short"))
        km = km if km is not None else ta._km(tuple(prev["anchor"]), p.coords)
        return ((f"📏 {name} بيبعد حوالي {km:.1f} كم عن {prev['name']} ({ta._minutes_text(int(mins))})" if arabic else
                 f"📏 {name} is about {km:.1f} km from your previous point ({int(mins)} min)")
                + (f"\n📍 {p.maps_url}" if p.maps_url else "")), [p.name_ar]
    if HOURS_Q_RE.search(norm):
        hours = _hours_text(p, _weekday(_plan_date(state["prefs"])), arabic)
        return (f"🕒 {name}: {hours}" if hours else
                (f"🕒 ما عندي دوام مؤكد لـ{name}." if arabic else f"🕒 I don't have confirmed hours for {name}.")), [p.name_ar]
    if PRICE_Q_RE.search(norm):
        cost = _cost_text(p, cat, arabic)
        foreign = re.search(r"(?<!\w)(?:للاجانب|الاجانب|اجانب|اجنبي|للسياح|سياح|foreigners?|tourists?|non-jordanians?)(?!\w)", norm)
        note = (("\nهاد السعر المسجل عندي وهو للأردنيين غالباً؛ سعر الأجانب بيكون أعلى بكثير، فتأكد منه من الموقع الرسمي قبل ما تروح." if arabic else
                 "\nThat is the price I have, usually for Jordanians; foreigners pay much more, so check the official site before you go.")
                if foreign and cost else ("\nالأسعار تقديرية وممكن تختلف." if arabic and cost else ""))
        return ((f"💰 {name}: {cost}" if cost else
                 (f"💰 ما عندي سعر مؤكد لـ{name}." if arabic else f"💰 I don't have a confirmed price for {name}.")) + note), [p.name_ar]
    if LOC_Q_RE.search(norm) and p.maps_url:
        return f"📍 {name}: {p.maps_url}", [p.name_ar]
    return None


def reminder_text(state, arabic):
    steps = state["steps"]
    phase = steps.get("phase", "places")
    if phase == "places":
        k = len(steps.get("shown", []))
        return (f"لسا بستنى تختار {label(steps['cat'])} للمحطة {_stop_no(state)}، اكتب رقمه (1–{k}) أو «غيرهم»." if arabic else
                f"pick a {label(steps['cat'], False)} for stop {_stop_no(state)} (1–{k}) or say \"others\".")
    if phase == "visiting":
        last = steps.get("last_name") or ""
        return (f"لما تخلص من {last} ابعثلي «خلصت» وبقترحلك المكان الجاي." if arabic else
                "when you're done there, send \"I'm done\" and I'll suggest the next place.")
    if phase == "area":
        return "لسا بستنى تحكيلي من أي منطقة بدك نبلّش." if arabic else "which area should we start from?"
    text = ("لسا بستنى تختار نوع المكان الجاي، أو «إنهاء الرحلة»." if arabic else
            "pick the next kind of place, or \"end the trip\".")
    quick = [button(c, arabic) for c in steps.get("type_opts") or []] + \
        ([_b(END_BTN, arabic)] if steps.get("type_extra") != "none" else [])
    return _with_options(text, quick, arabic)


QUESTION_WORDS_RE = re.compile(r"(?<!\w)(?:وين|شو|كم|قديش|مت[ىي]|امت[ىي]|ليش|هل|مين|where|what|how|when|why|who|which)(?!\w)|[؟?]")


PICK_FILLER = {"بدي", "اختار", "اخترت", "رقم", "خليني", "خلينا", "نروح", "روح", "رح", "اروح", "بروح", "منروح", "وديني",
               "خذني", "خدني", "بدنا", "لو", "سمحت", "please", "علي", "عند", "لعند", "على", "ع", "عال", "الى", "الي", "لـ",
               "اريد", "بختار", "منروح", "يلا", "i", "want", "go", "to", "the", "pick", "choose", "let's", "lets"}


def _core_words(message):
    words = re.sub(r"[^\w\s]", " ", ta._n(message).lower()).split()
    return [re.sub(r"^(?:ع|ل|عال|لل)(?=ال)", "", w) for w in words if w not in PICK_FILLER]


def _name_covers(place, message):
    core = _core_words(message)
    if not core or len(core) > 5:
        return False
    names = ta._n(place.name_ar or "") + " " + (place.name_en or "").lower()
    return all(w in names or (w.startswith("ال") and w[2:] in names) for w in core)


def _named_pick(state, message, place_finder):
    if not place_finder or QUESTION_WORDS_RE.search(ta._n(message)) or NAMES_ONLY_RE.search(ta._n(message)) or not _specific(message):
        return None
    try:
        named = place_finder(message)
    except Exception:
        named = None
    if not named:
        return None
    api, planner, quality = ta._services()
    steps = state["steps"]
    for p in planner.dataset:
        if p.name_ar == named and p.place_id not in steps["picks"] and city_of(p.latitude) == steps.get("city") \
                and _name_covers(p, message):
            return p.place_id
    return None


def rating_again(state, arabic):
    return (("تمام 🙂 بتمنالك رحلة حلوة! وإذا حابب تقيّم الخطة اختار رقم من 1 لـ 5 ⭐" if arabic else
             "Great 🙂 Enjoy your trip! If you like, rate the plan from 1 to 5 ⭐"),
            ta._payload(state, "rating", ["⭐ 1", "⭐⭐ 2", "⭐⭐⭐ 3", "⭐⭐⭐⭐ 4", "⭐⭐⭐⭐⭐ 5"]), [])




def finish(state, arabic, prefix=""):
    api, planner, quality = ta._services()
    steps = state["steps"]
    prefs = state["prefs"]
    by_id = {p.place_id: p for p in planner.dataset}
    places = [by_id[pid] for pid in steps["picks"] if pid in by_id]
    if not places:
        state["stage"] = "cancelled"
        return ((prefix + "ما اخترت ولا مكان، فما في خطة هالمرة 🙂 إذا بدك نبلش من جديد احكيلي «خططلي رحلة»."
                 if arabic else prefix + "You didn't pick any place, so there's no plan this time. Say \"plan a trip\" to start again."),
                ta._payload(state), [])
    date = _plan_date(prefs)
    weekday = _weekday(date)
    start = prefs.get("start")
    start_min = prefs["start_min"]
    needed = steps["clock"] - start_min
    minutes = max(prefs.get("minutes", 240), needed + 15)
    times = ctx.prayer_times(date)
    weather = ctx.weather_for(date, start_min, start_min + minutes)
    condition = (weather or {}).get("condition")
    plan = ta._build_day(planner, places, prefs, weekday, start_min, minutes, start, date, condition, fixed_order=True)
    day = ta._compact_day(plan, planner, prefs, date, weekday, start)
    day["start_min"], day["minutes"] = start_min, minutes
    day["weather"] = weather
    day["rain_override"] = prefs.get("weather_override") == "rain"
    day["sunrise"], day["sunset"] = ctx.fmt_clock(times["sunrise"]), ctx.fmt_clock(times["maghrib"])
    day["prayer_minutes"] = times
    state["plan"] = {"days": [day], "transport": prefs["transport"], "budget": prefs["budget"],
                     "moods": prefs.get("moods", []), "current": [0, 0], "chosen": True}
    state["stage"] = "planned"
    state["await_rating"] = True
    state.pop("asked", None)
    if arabic:
        text = prefix + ("هيك خلصت رحلتك 🎉 بتمنى تكون انبسطت واستمتعت 🤍\n"
                         "كم بتقيّم رحلتك من 1 لـ 5؟ ⭐")
    else:
        text = prefix + ("Your trip is finished 🎉 I hope you enjoyed it 🤍\n"
                         "How would you rate your trip from 1 to 5? ⭐")
    quick = ["⭐ 1", "⭐⭐ 2", "⭐⭐⭐ 3", "⭐⭐⭐⭐ 4", "⭐⭐⭐⭐⭐ 5"]
    payload = ta._payload(state, "rating", quick)
    return text, payload, ta._names(state)


def parse_rating(message):
    text = (message or "").strip()
    m = RATING_RE.match(text.translate(str.maketrans("١٢٣٤٥", "12345")))
    if m:
        return int(m.group(1))
    stars = text.count("⭐")
    if stars and not re.sub(r"[⭐\s]", "", text):
        return min(5, stars)
    norm = ta._n(text).lower().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    m = re.fullmatch(r"\s*(\d{1,2})\s*(?:/|من)\s*10\s*", norm)
    if m and 0 < int(m.group(1)) <= 10:
        return max(1, min(5, round(int(m.group(1)) / 2)))
    word = number_text(norm)
    if word in ("1", "2", "3", "4", "5"):
        return int(word)
    for score, pattern in RATING_WORDS:
        if re.search(pattern, norm) and len(norm.split()) <= 5:
            return score
    return None


RATING_WORDS = ((1, r"(?<!\w)(?:زفت|سي[ئي]ه جدا|سي[ئي]ه كثير|كثير سي[ئي]ه|كتير سي[ئي]ه|فاشله|terrible|awful|horrible|very bad)(?!\w)"),
                (2, r"(?<!\w)(?:مش حلوه|ما كانت حلوه|ما عجبتني|سي[ئي]ه|وحشه|مش منيحه|bad|not good|didn'?t like)(?!\w)"),
                (5, r"(?<!\w)(?:ممتازه|ممتاز|رائعه|روعه|خياليه|حلوه كثير|حلوه كتير|كثير حلوه|كتير حلوه|بتجنن|excellent|amazing|"
                    r"perfect|awesome|loved it|great)(?!\w)"),
                (3, r"(?<!\w)(?:عاديه|مقبوله|نص نص|ماشي حالها|average|so so)(?!\w)"),
                (4, r"(?<!\w)(?:حلوه|منيحه|جيده|كويسه|good|nice)(?!\w)"))
RESUME_RE = re.compile(r"(?<!\w)(?:بدي اكمل|بدنا نكمل|كمل الرحله|نكمل الرحله|كملها|رجعني للرحله|continue the trip|resume|keep going)(?!\w)")


def rating_reply(state, rating, arabic):
    state.pop("await_rating", None)
    _save_rating(state, rating)
    stars = "⭐" * rating
    if arabic:
        if rating >= 4:
            text = f"يسلموا على تقييمك {stars} 🤍 بتمنالك رحلة حلوة!"
        elif rating == 3:
            text = f"شكراً على تقييمك {stars} 🙏 إذا في إشي بدك أحسّنه بالخطة احكيلي."
        else:
            text = f"شكراً على صراحتك {stars} 🙏 احكيلي شو ما عجبك، أو اكتب «خططلي رحلة» ونرتبها من جديد."
    else:
        text = f"Thanks for rating {stars} 🙏" + (" Enjoy your trip!" if rating >= 4 else " Tell me what to improve.")
    return text, ta._payload(state), []


def _save_rating(state, rating):
    try:
        folder = os.environ.get("DALEELAK_LOG_DIR") or os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(folder, "trip_ratings.csv")
        new = not os.path.exists(path)
        stops = [s.get("name") for d in (state.get("plan") or {}).get("days", []) for s in d.get("stops", [])]
        with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["timestamp", "rating", "city", "stops"])
            w.writerow([ctx.now().isoformat(timespec="seconds"), rating, (state.get("steps") or {}).get("city", ""),
                        " | ".join(x for x in stops if x)])
    except Exception:
        pass
