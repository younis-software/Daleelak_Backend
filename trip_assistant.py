import copy
import datetime
import math
import os
import re
import urllib.parse

import trip_context as ctx
from city_context import MAAN, city_of, get_city
from smart_features import find_neighborhood, normalize_ar

QUESTION_ORDER = ("mood", "time", "transport", "budget", "area", "hotel", "spread")
STEP_QUESTION_ORDER = ("area", "hotel", "time", "transport", "budget", "order")
HOTEL_WORDS = ["فندق", "فندقي", "اوتيل", "الاوتيل", "hotel", "my hotel"]
MAX_RETRIES = 1

MOODS = {
    "calm": (["رايق", "هادي", "هدوء", "رواق", "استرخاء", "ارتاح", "relax", "chill", "calm", "quiet"],
             {"كافيهات": 1.0, "حدائق": 0.9, "شوارع ومناطق سياحية": 0.6, "متاحف": 0.5, "مساجد و اماكن دينية": 0.4}),
    "culture": (["تاريخ", "تاريخي", "ثقافه", "ثقافي", "اثار", "اثري", "متاحف", "متحف", "تراث", "history", "culture",
                 "museum", "heritage"],
                {"متاحف": 1.0, "اماكن أثرية": 1.0, "شوارع ومناطق سياحية": 0.7, "مساجد و اماكن دينية": 0.7,
                 "اسواق شعبية": 0.6, "مراكز ثقافية ومعارض": 0.8}),
    "nature": (["طبيعه", "هوا", "خضره", "حدايق", "حدائق", "حديقه", "برا", "مزرعه", "خارجي", "خارجيه", "بالطلق",
                "nature", "park", "outdoor"],
               {"حدائق": 1.0, "مزارع": 1.0, "الأماكن المائية": 0.8}),
    "food": (["اكل", "مطاعم", "مطعم", "جوعان", "سهر", "سهره", "عشا", "غدا", "فطور", "food", "eat", "dinner", "lunch"],
             {"مطاعم": 1.0, "كافيهات": 0.9, "شوارع ومناطق سياحية": 0.6, "حلويات ومخابز": 0.6}),
    "shopping": (["تسوق", "شوبينج", "شوبنج", "مول", "مولات", "سوق", "اسواق", "shopping", "mall", "market"],
                 {"مولات": 1.0, "اسواق شعبية": 1.0, "شوارع ومناطق سياحية": 0.6}),
    "adventure": (["مغامره", "نشاط", "حماس", "اكشن", "رياضه", "العاب", "ملاهي", "adventure", "active", "fun", "sport"],
                  {"ملاهي": 1.0, "اماكن كرة قدم (رياضة)": 0.8, "مسابح": 0.8, "الأماكن المائية": 0.9, "مزارع": 0.7,
                   "اماكن أثرية": 0.5}),
    "family": (["عيله", "عائله", "اولاد", "ولاد", "اطفال", "الصغار", "kids", "family", "children"],
               {"ملاهي": 1.0, "حدائق": 0.9, "مسابح": 0.7, "مولات": 0.7, "مزارع": 0.7, "مطاعم": 0.5}),
    "romantic": (["رومانسي", "رومنسي", "خطيبتي", "خطيبي", "زوجتي", "زوجي", "مرتي", "couple", "romantic", "date"],
                 {"كافيهات": 1.0, "مطاعم": 0.9, "شوارع ومناطق سياحية": 0.8, "حدائق": 0.6}),
    "coffee": (["قهوه", "كافيه", "كوفي", "coffee", "cafe"], {"كافيهات": 1.0}),
    "religious": (["مسجد", "مساجد", "ديني", "دينيه", "mosque", "religious"], {"مساجد و اماكن دينية": 1.0}),
    "swim": (["سباحه", "مسبح", "مسابح", "اسبح", "نسبح", "swim", "pool"], {"مسابح": 1.0, "الأماكن المائية": 0.9}),
    "movie": (["سينما", "فلم", "فيلم", "افلام", "مسرح", "مسرحيه", "movie", "movies", "cinema", "film", "theatre", "theater"],
              {"سينما ومسارح": 1.0, "مطاعم": 0.6, "كافيهات": 0.6, "حلويات ومخابز": 0.5}),
}
MOOD_LABEL_AR = {"calm": "رايق", "culture": "ثقافة وتاريخ", "nature": "طبيعة", "food": "أكل وسهر", "shopping": "تسوق",
                 "adventure": "مغامرة ونشاط", "family": "مع العيلة", "romantic": "رومانسي", "coffee": "قهوة",
                 "religious": "أماكن دينية", "swim": "سباحة", "movie": "سينما ومسرح"}
MOOD_LABEL_EN = {"calm": "relaxed", "culture": "culture & history", "nature": "nature", "food": "food & evening out",
                 "shopping": "shopping", "adventure": "adventure", "family": "family", "romantic": "romantic",
                 "coffee": "coffee", "religious": "religious sites", "swim": "swimming", "movie": "cinema & theatre"}
DEFAULT_WEIGHTS = {"مساجد و اماكن دينية": 0.35, "اماكن كرة قدم (رياضة)": 0.2, "مسابح": 0.3, "مزارع": 0.4,
                   "الأماكن المائية": 0.35, "سينما ومسارح": 0.4, "مراكز ثقافية ومعارض": 0.5, "حلويات ومخابز": 0.35}
NEVER_STOPS = {"فنادق", "نوادي رياضية"}

TRANSPORT = {
    "walk": ["مشي", "ماشي", "ماشيه", "مشيا", "على اجري", "على رجلي", "walk", "walking", "on foot"],
    "car": ["سياره", "سيارتي", "بسوق", "بالسياره", "بوصلني", "بيوصلني", "رح يوصلني", "car", "drive", "driving"],
    "taxi": ["تكسي", "تاكسي", "اوبر", "كريم", "careem", "uber", "taxi", "cab"],
    "bus": ["باص", "باصات", "مواصلات", "سرفيس", "نقل عام", "bus", "transit", "public transport"],
}
TRANSPORT_AR = {"walk": "مشي 🚶", "car": "بالسيارة 🚗", "taxi": "تكسي 🚕", "bus": "باصات 🚌"}
TRANSPORT_EN = {"walk": "walking 🚶", "car": "by car 🚗", "taxi": "by taxi 🚕", "bus": "by bus 🚌"}
TRAVEL_MODE = {"walk": "walking", "car": "driving", "taxi": "driving", "bus": "transit"}
RADIUS_KM = {"walk": 1.3, "bus": 4.0, "car": 4.5, "taxi": 4.5}
START_RADIUS_KM = {"walk": 1.6, "bus": 7.0, "car": 15.0, "taxi": 12.0}

BUDGET_WORDS = {
    "low": ["اقتصادي", "رخيص", "على القد", "ع القد", "على قد الحال", "ما معي مصاري", "مفلس", "ببلاش", "مجاني", "قليل", "توفير", "cheap", "budget", "low", "free"],
    "mid": ["متوسط", "معقول", "عادي", "نص نص", "medium", "moderate", "mid"],
    "high": ["مش فارق", "مش مشكله", "مفتوح", "فخم", "غالي", "بدون حدود", "ما في مشكله", "high", "luxury",
             "no limit", "doesn't matter", "no object", "any budget", "flexible", "flex"],
}
BUDGET_AR = {"low": "اقتصادية", "mid": "متوسطة", "high": "مفتوحة"}
BUDGET_EN = {"low": "low", "mid": "medium", "high": "flexible"}
BUDGET_LIMIT = {"low": 10, "mid": 25, "high": None}


def _budget_limit(prefs):
    lim = BUDGET_LIMIT.get(prefs.get("budget"))
    amount = prefs.get("budget_amount")
    if amount:
        lim = amount if lim is None else min(lim, amount)
    return lim


def _budget_label(prefs, arabic=True):
    amount = prefs.get("budget_amount")
    if amount:
        return f"حدود {amount:g} د.أ" if arabic else f"up to {amount:g} JOD"
    return BUDGET_AR[prefs["budget"]] if arabic else f"{BUDGET_EN[prefs['budget']]} budget"
BUDGET_PRICE = {"low": {1: 1.0, 2: 0.45}, "mid": {1: 1.0, 2: 1.0, 3: 0.5}, "high": {1: 0.9, 2: 1.0, 3: 1.0}}

SKIP_WORDS = ["مش فارقه", "مش فارق", "اي اشي", "أي إشي", "انت اختار", "اختارلي", "اختار انت", "عادي", "مش مهم",
              "ما بتفرق", "skip", "any", "whatever", "you choose", "dont care", "don't care", "no preference"]
GO_WORDS = ["خططلي هلا", "خطط بس", "يلا خطط", "اعملها", "خلص خطط", "just plan", "go ahead"]
CANCEL_WORDS = ["الغي", "إلغاء", "الغاء", "بطلت", "خلص ما بدي", "ما بدي رحله", "cancel", "stop planning",
                "forget it"]
QUICK_WORDS = ["بسرعه", "بدون اسئله", "بلا اسئله", "مباشره", "quick", "no questions"]
CURRENT_LOCATION_WORDS = ["موقعي", "مكاني", "من هون", "من عندي", "my location", "current location", "here"]

PLAN_TRIGGERS_EXTRA = ["بدي رحله", "بدي اطلع رحله", "اعملي رحله", "اعملي خطه", "ساعدني اخطط", "بدي اطلع مشوار",
                       "بدي مشوار", "رتبلي طلعه", "بدي طلعه", "خطط رحلتي", "plan a trip", "plan my trip", "اعمل رحله", "اعمللي رحله",
                       "نعمل رحله", "بدنا رحله", "بدنا نعمل رحله", "نطلع رحله", "بدي اطلع اليوم", "بدنا نطلع اليوم", "وين اطلع اليوم",
                       "وين نطلع اليوم", "وين اروح اليوم", "وين نروح اليوم", "جوله سياحيه", "رحله سياحيه", "بدي جوله", "رتبلي رحله",
                       "رتبلنا رحله", "ابي رحله", "اريد رحله", "اريد خطه", "make me a trip", "plan a day out", "plan an outing"]

CLOSED_RE = re.compile(r"(مسكر|مسكّر|مغلق|سكر|سكّر|مقفل|قافل|closed|shut)")
CLOSED_QUESTION_RE = re.compile(r"(هل|امتى|متى|ايمتى|بيسكر|بسكر|بيفتح|بفتح|when|\?|؟)")
SWAP_RE = re.compile(r"(غير|بدل|بدّل|غيّر|ما بدي|مابدي|ما عجبني|شيل|احذف|replace|swap|change|remove|skip)")
NEW_PLAN_RE = re.compile(r"(خطه ثانيه|خطه تانيه|خطه جديده|غير الخطه|غيرلي الخطه|بدل الخطه|غير كل الخطه|اعمل خطه ثانيه|"
                         r"خطه غير|another plan|new plan|different plan|plan b)")
RAIN_RE = re.compile(r"(صارت تشتي|عم تشتي|بتشتي|نازل مطر|في مطر|فيه مطر|مطر|شتا|it'?s raining|rain)")
NEXT_RE = re.compile(r"(خلصت|وصلت|التالي|الجاي|وين بعدين|شو بعدين|وين بروح هلا|next|done|arrived)")
END_RE = re.compile(r"(خلصت الرحله|انتهت الرحله|الغي الخطه|الغي الرحله|end trip|cancel trip|cancel the plan)")
RELAX_RE = re.compile(r"(زي ما بدك|زي ما بتحب|على ذوقك|ع ذوقك|مش ضروري|مش لازم على|مش شرط|انت اختار|اختار انت|اختارلي|"
                      r"اي اشي|أي إشي|اي شي|فاجئني|surprise me|up to you|whatever you like|you choose|anything)")
REMOVE_RE = re.compile(r"(شيل|شيلي|احذف|اشطب|بلاش|ما بدي|مابدي|remove|delete|skip|drop)")
REPLACE_WORDS_RE = re.compile(r"(بدل|بدّل|غير|غيّر|حط|حطلي|replace|swap|change|instead)")
RESTORE_RE = re.compile(r"(رجع الخطه|رجعلي الخطه|ارجع للخطه|رجع الرحله|رجعها|ارجعها|bring (it|the plan) back|restore|undo)")
SHOW_RE = re.compile(r"(وريني الخطه|اعرض الخطه|شو الخطه|ذكرني بالخطه|show (me )?the plan|my plan)")

ORDINALS = [(r"(الاول|الأول|اول مكان|رقم ?1\b|^1$|first)", 0), (r"(الثاني|التاني|ثاني مكان|رقم ?2\b|^2$|second)", 1),
            (r"(الثالث|التالت|رقم ?3\b|^3$|third)", 2), (r"(الرابع|رقم ?4\b|^4$|fourth)", 3),
            (r"(الخامس|رقم ?5\b|^5$|fifth)", 4), (r"(السادس|رقم ?6\b|^6$|sixth)", 5),
            (r"(الاخير|الأخير|اخر مكان|last)", -1)]

VISIT_MINUTES = {"كافيهات": 60, "مطاعم": 75, "مولات": 90, "اماكن كرة قدم (رياضة)": 90, "حدائق": 60,
                 "مساجد و اماكن دينية": 30, "مسابح": 150, "متاحف": 75, "اسواق شعبية": 60, "ملاهي": 120,
                 "مزارع": 150, "اماكن أثرية": 75, "شوارع ومناطق سياحية": 60, "الأماكن المائية": 150,
                 "سينما ومسارح": 150, "مراكز ثقافية ومعارض": 60, "حلويات ومخابز": 30, "إطلالات": 30}
MIN_VISIT = 25
SPEND_GUESS = {"كافيهات": {1: 3, 2: 5, 3: 8}, "مطاعم": {1: 5, 2: 10, 3: 20}, "ملاهي": {1: 5, 2: 10, 3: 15},
               "مسابح": {1: 5, 2: 10, 3: 20}, "الأماكن المائية": {1: 5, 2: 12, 3: 20}, "مزارع": {1: 5, 2: 10, 3: 20},
               "اماكن كرة قدم (رياضة)": {1: 3, 2: 5, 3: 8}, "حلويات ومخابز": {1: 2, 2: 4, 3: 6},
               "سينما ومسارح": {1: 5, 2: 7, 3: 10}}
MAX_SAME_CATEGORY = 2
COMPLEMENT = {"كافيهات": 0.45, "شوارع ومناطق سياحية": 0.4, "مولات": 0.35, "اسواق شعبية": 0.3, "حلويات ومخابز": 0.3}
BROWSE_FREE = {"مولات", "اسواق شعبية", "شوارع ومناطق سياحية", "حدائق", "مساجد و اماكن دينية"}
CATEGORY_EN = {"حدائق": "park", "كافيهات": "cafe", "مطاعم": "restaurant", "مساجد و اماكن دينية": "mosque",
               "مولات": "mall", "اماكن كرة قدم (رياضة)": "football", "مسابح": "pool", "ملاهي": "amusement park",
               "متاحف": "museum", "اماكن أثرية": "historic site", "اسواق شعبية": "market",
               "شوارع ومناطق سياحية": "tourist street", "مزارع": "farm", "الأماكن المائية": "water park",
               "سينما ومسارح": "cinema / theatre", "مراكز ثقافية ومعارض": "cultural centre", "حلويات ومخابز": "sweets shop",
               "فنادق": "hotel", "نوادي رياضية": "gym"}


def _n(text):
    return normalize_ar(text or "")


def _has_any(norm, words):
    return any(re.search(r"(?<!\w)" + re.escape(_n(w)) + r"(?!\w)", norm) for w in words)


def _has_sub(norm, words):
    return any(_n(w) in norm for w in words)


def wants_trip(message):
    import ai_chat_tools
    norm = _n(message)
    return _has_sub(norm, ai_chat_tools.PLAN_TRIGGERS) or _has_sub(norm, PLAN_TRIGGERS_EXTRA)


def parse_moods(norm, category_finder=None):
    moods, weights = [], {}
    for key, (words, cats) in MOODS.items():
        if _has_sub(norm, words):
            moods.append(key)
            for c, w in cats.items():
                weights[c] = max(weights.get(c, 0), w)
    if category_finder:
        try:
            for c in category_finder(norm) or []:
                weights[c] = 1.0
        except Exception:
            pass
    return moods, weights


def _hour_to_min(h, mins, norm_after):
    h = int(h)
    mins = int(mins or 0)
    pm_hint = re.match(r"\s*(م\b|مساء|المسا|بالليل|العصر|الظهر|pm|المغرب|بليل)", norm_after or "")
    am_hint = re.match(r"\s*(ص\b|صباحا|الصبح|الصباح|am)", norm_after or "")
    if pm_hint and h < 12:
        h += 12
    elif not am_hint and 1 <= h <= 7:
        h += 12
    return (h % 24) * 60 + mins


WEEKDAYS = ((r"(السبت|saturday)", 5), (r"(الاحد|الأحد|sunday)", 6), (r"(الاثنين|الاتنين|التنين|monday)", 0),
            (r"(الثلاثاء|الثلاثا|التلاتا|التلاتاء|tuesday)", 1), (r"(الاربعاء|الاربعا|wednesday)", 2),
            (r"(الخميس|thursday)", 3), (r"(الجمعه|الجمعة|friday)", 4))


def parse_time(norm, current=None):
    current = current or ctx.now()
    out = {}
    weekday = next((d for pattern, d in WEEKDAYS if re.search(pattern, norm)), None)
    if re.search(r"(بعد بكرا|بعد بكره|بعد بكرة|day after tomorrow)", norm):
        out["date_offset"] = 2
    elif re.search(r"(بكرا|بكره|بكرة|tomorrow)", norm):
        out["date_offset"] = 1
    elif weekday is not None:
        out["date_offset"] = (weekday - current.weekday()) % 7
    elif re.search(r"(اليوم|هلا|هلأ|هسا|هسه|الحين|(?<!\w)(?:الان|الآن|حالا|هلق)(?!\w)|now|today)", norm):
        out["date_offset"] = 0
    m = re.search(r"(\d+)\s*(?:ايام|days?)", norm)
    days = None
    if m:
        days = int(m.group(1))
    elif re.search(r"(يومين|two days|2 days)", norm):
        days = 2
    elif re.search(r"(ثلاث ايام|تلات ايام|three days)", norm):
        days = 3
    if days:
        out["days"] = max(1, min(3, days))
        out.setdefault("minutes", 9 * 60)
        out.setdefault("start_min", 10 * 60)
    date = current.date() + datetime.timedelta(days=out.get("date_offset", 0))
    times = ctx.prayer_times(date)
    rng = re.search(r"(?:من|from)\s*(?:الساعه\s*)?(\d{1,2})(?::(\d{2}))?(.{0,12}?)\s*(?:ل|الى|لـ|لعند|لحد|to|till|until|-)\s*"
                    r"(?:الساعه\s*)?(\d{1,2})(?::(\d{2}))?(.{0,10})", norm)
    if rng:
        a = _hour_to_min(rng.group(1), rng.group(2), rng.group(3))
        b = _hour_to_min(rng.group(4), rng.group(5), rng.group(6))
        if b <= a:
            b += 12 * 60 if b + 12 * 60 > a else 24 * 60
        out["start_min"], out["minutes"] = a, min(b - a, 14 * 60)
        return out
    m = re.search(r"(?:الساعه|ساعه|at)\s*(\d{1,2})(?::(\d{2}))?(.{0,10})", norm)
    if m and not re.search(r"\d\s*ساع", norm[m.start():m.end()]):
        out["start_min"] = _hour_to_min(m.group(1), m.group(2), m.group(3))
    part_map = [(r"(بعد الفجر|الفجر|fajr|dawn|sunrise|الشروق)", times["fajr"] + 30),
                (r"(الصبح|الصباح|صباحا|morning)", 9 * 60),
                (r"(بعد الظهر|الظهر|الضهر|noon|midday)", times["dhuhr"]),
                (r"(بعد العصر|العصر|afternoon|asr)", times["asr"]),
                (r"(المغرب|الغروب|المغربيه|sunset|maghrib)", times["maghrib"] - 60),
                (r"(المساء|المسا(?!\w)|مسا(?!\w)|بالليل|الليل|بليل|سهره|evening|night)", max(times["maghrib"], 18 * 60))]
    found = []
    for pattern, minute in part_map:
        mm = re.search(pattern, norm)
        if mm:
            found.append((mm.start(), minute // 15 * 15))
    found.sort()
    if found and "start_min" not in out:
        out["start_min"] = found[0][1]
        if len(found) > 1 and found[-1][1] > found[0][1]:
            end = found[-1][1] + (180 if found[-1][1] >= 17 * 60 else 120)
            out["minutes"] = min(end - found[0][1], 12 * 60)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:ساعات|ساعه|hours?|hrs?)", norm)
    if m:
        out["minutes"] = int(float(m.group(1)) * 60)
    elif re.search(r"ساعتين|two hours|couple of hours", norm):
        out["minutes"] = 120
    elif re.search(r"(?<!\w)ساعه(?!\w)|an hour|one hour", norm) and "start_min" not in out:
        out["minutes"] = 60
    elif re.search(r"(نص يوم|نصف يوم|half ?a? day|half-day)", norm):
        out["minutes"] = 5 * 60
    elif re.search(r"(يوم كامل|طول اليوم|كل اليوم|full day|whole day|all day|وقت كثير|وقت كتير|وقتي مفتوح|"
                   r"lots of time|plenty of time)", norm) or (weekday is not None and "start_min" not in out):
        out["minutes"] = 9 * 60
        out.setdefault("start_min", 10 * 60)
    if re.search(r"(هلا|هلأ|هسا|هسه|الحين|من هلا|(?<!\w)(?:الان|الآن|حالا|هلق)(?!\w)|now|right away)", norm) and "start_min" not in out:
        out["start_now"] = True
        out["date_offset"] = 0
    return out


def parse_budget_amount(norm):
    m = re.search(r"(?<![\d.])([-−–]\s*)?(\d+(?:\.\d+)?)\s*(?:دينار|دنانير|ليره|ليرات|د\.?ا|jd|jod|dinar)", norm)
    if not m or m.group(1):
        return None
    return float(m.group(2))


def parse_budget(norm):
    if re.search(r"(?<!\d)(?<!\d\s)[-−–]\s*\d+(?:\.\d+)?\s*(?:دينار|دنانير|ليره|jd|jod|dinar)|(?:سالب|ناقص)\s*\d", norm):
        return None
    m = re.search(r"(\d+)\s*(?:دينار|دنانير|ليره|ليرات|jd|jod|dinar)", norm)
    if m:
        v = int(m.group(1))
        return "low" if v <= 12 else "mid" if v <= 30 else "high"
    for key in ("high", "low", "mid"):
        if _has_sub(norm, BUDGET_WORDS[key]):
            return key
    return None


def _no_car(norm):
    return bool(re.search(r"((ما|مش|مو)\s*(عندي|معي)\s*سياره|بدون سياره|بلا سياره|ما بسوق|مش رح اسوق|"
                          r"no car|don'?t have a car|without a car|can'?t drive|don'?t drive)", norm))


def parse_transport(norm):
    for key in ("walk", "taxi", "bus", "car"):
        if key == "car" and _no_car(norm):
            continue
        if _has_sub(norm, TRANSPORT[key]):
            return key
    return None


SPEED_ORDER = ("car", "taxi", "bus", "walk")


def parse_transports(norm):
    return [k for k in SPEED_ORDER if _has_sub(norm, TRANSPORT[k]) and not (k == "car" and _no_car(norm))]


def transport_label(prefs, arabic=True):
    labels = TRANSPORT_AR if arabic else TRANSPORT_EN
    main = labels[prefs["transport"]]
    if (prefs.get("walk_short") and prefs["transport"] != "walk") or prefs["transport"] == "bus":
        return (f"{main} + مشي للمسافات القريبة 🚶" if arabic else f"{main} + walking for short hops 🚶")
    return main


def parse_area(text, norm):
    name, coords = find_neighborhood(text or "")
    if coords:
        return {"name": name, "lat": coords[0], "lon": coords[1]}
    if _has_sub(norm, CURRENT_LOCATION_WORDS):
        return {"name": None, "current": True}
    return None


_MAAN_QUESTIONS = {
    True: {"area": ("من وين رح تبلش؟ اكتب اسم المنطقة، أو اختار:",
                    ["موقعي الحالي 📍", "وادي موسى", "البتراء", "معان", "اختارلي إنت", "من فندقي 🏨"]),
           "hotel": ("أهلا فيك بمعان 🏨 بأي منطقة فندقك؟ اكتب اسم المنطقة (مثلاً وادي موسى، البتراء)، أو اختار:",
                     ["أنا بالفندق هلأ 📍", "وادي موسى", "البتراء", "معان"])},
    False: {"area": ("Where will you start? Type an area, or pick:",
                     ["My current location 📍", "Wadi Musa", "Petra", "Ma'an", "You choose", "From my hotel 🏨"]),
            "hotel": ("Welcome to Ma'an 🏨 Which area is your hotel in? Type the area (e.g. Wadi Musa, Petra), or pick:",
                      ["I'm at the hotel now 📍", "Wadi Musa", "Petra", "Ma'an"])},
}


def _questions(arabic, prefs=None):
    import trip_steps
    qs = _questions_amman(arabic)
    if get_city() == MAAN:
        qs.update(_MAAN_QUESTIONS[bool(arabic)])
    qs["order"] = trip_steps.start_question(arabic, prefs)
    return qs


def _questions_amman(arabic):
    if arabic:
        return {
            "mood": ("خليني أظبطلك رحلة على مزاجك 😊 شو جوّك اليوم؟ بتقدر تختار أكثر من إشي.",
                     ["رايق وهادي ☕", "ثقافة وتاريخ 🏛️", "طبيعة وهوا 🌳", "أكل وسهر 🍽️", "تسوق 🛍️",
                      "مغامرة ونشاط 🎢", "مع العيلة والأولاد 👨‍👩‍👧"]),
            "time": ("قديش وقت معك؟ وإمتى بدك تبلش؟",
                     ["ساعتين من هلأ", "من العصر للمسا", "نص يوم الصبح", "يوم كامل بكرا", "يومين"]),
            "transport": ("كيف رح تتنقل بين الأماكن؟", ["مشي 🚶", "سيارتي 🚗", "تكسي أو أوبر 🚕", "باصات 🚌"]),
            "budget": ("قديش الميزانية تقريباً للشخص؟",
                       ["اقتصادي (أقل من 10 د.أ)", "متوسط (10–25 د.أ)", "مش فارقة 💸"]),
            "area": ("من وين رح تبلش؟ اكتب اسم المنطقة، أو اختار:",
                     ["موقعي الحالي 📍", "وسط البلد", "جبل عمان", "الشميساني", "اختارلي إنت", "من فندقي 🏨"]),
            "hotel": ("أهلا فيك بعمّان 🏨 بأي منطقة فندقك؟ اكتب اسم المنطقة (مثلاً العبدلي، الشميساني، الدوار الخامس)، أو اختار:",
                      ["أنا بالفندق هلأ 📍", "الشميساني", "جبل عمان", "الدوار السابع", "عبدون"]),
            "spread": ("الرحلة أكثر من يوم 🗓️ بدك كل يوم نستكشف منطقة جديدة، ولا نضل بنفس المنطقة؟",
                       ["كل يوم منطقة جديدة ✨", "نفس المنطقة"]),
        }
    return {
        "mood": ("Let me build a trip that fits your mood 😊 What are you in the mood for? Pick one or more.",
                 ["Relaxed ☕", "Culture & history 🏛️", "Nature 🌳", "Food & evening out 🍽️", "Shopping 🛍️",
                  "Adventure 🎢", "Family with kids 👨‍👩‍👧"]),
        "time": ("How much time do you have, and when do you want to start?",
                 ["2 hours from now", "Afternoon to evening", "Half a day in the morning", "Full day tomorrow",
                  "Two days"]),
        "transport": ("How will you get around?", ["Walking 🚶", "My car 🚗", "Taxi / Uber 🚕", "Bus 🚌"]),
        "budget": ("Roughly what budget per person?", ["Low (under 10 JOD)", "Medium (10–25 JOD)", "Flexible 💸"]),
        "area": ("Where will you start? Type an area, or pick:",
                 ["My current location 📍", "Downtown", "Jabal Amman", "Shmeisani", "You choose", "From my hotel 🏨"]),
        "hotel": ("Welcome to Amman 🏨 Which area is your hotel in? Type the area (e.g. Shmeisani, Abdoun), or pick:",
                  ["I'm at the hotel now 📍", "Shmeisani", "Jabal Amman", "Seventh Circle", "Abdoun"]),
        "spread": ("It's a multi-day trip 🗓️ Explore a new area each day, or stay in the same area?",
                   ["A new area each day ✨", "Same area"]),
    }


def _next_question(prefs):
    for key in (STEP_QUESTION_ORDER if prefs.get("steps") else QUESTION_ORDER):
        if key in prefs.get("answered", []):
            continue
        if key == "area" and (prefs.get("start") or prefs.get("location") or prefs.get("use_current_location")
                              or (prefs.get("transport") not in ("walk", "bus") and not prefs.get("stepwise"))):
            continue
        if key == "hotel" and not prefs.get("hotel_pending"):
            continue
        if key == "spread" and (prefs.get("days", 1) < 2 or not prefs.get("stepwise")):
            continue
        return key
    return None


def _apply_answers(prefs, text, norm, category_finder=None, only=None):
    got = []
    if prefs.get("steps") and only in (None, "order"):
        import trip_steps
        order = trip_steps.parse_type(text, category_finder) if only == "order" else trip_steps.parse_order(text, category_finder)
        opts = prefs.get("order_opts") or []
        if (only == "order" and order == ["مولات"] and "مولات" not in opts and "اسواق شعبية" in opts
                and any(w in norm.lower().split() for w in trip_steps.SHOPPING_WORDS)):
            order = ["اسواق شعبية"]
        if order and (only == "order" or len(order) >= 2):
            prefs["order"] = order
            got.append("order")
    moods, weights = parse_moods(norm, category_finder)
    if weights and (only in (None, "mood")):
        prefs["moods"] = sorted(set(prefs.get("moods", [])) | set(moods))
        merged = dict(prefs.get("weights", {}))
        for c, w in weights.items():
            merged[c] = max(merged.get(c, 0), w)
        prefs["weights"] = merged
        got.append("mood")
    t = parse_time(norm)
    if t and (only in (None, "time") or "days" in t):
        prefs.update(t)
        got.append("time")
    trs = parse_transports(norm)
    if trs and (only in (None, "transport") or not prefs.get("transport")):
        prefs["transport"] = trs[0]
        prefs["walk_short"] = "walk" in trs and trs[0] != "walk"
        prefs["transport_combo"] = trs
        got.append("transport")
    b = parse_budget(norm)
    bare = re.fullmatch(r"\s*(?:بين\s*\d+\s*(?:و|ل|-|الى)\s*)?(\d+)\s*", norm) if only == "budget" else None
    if bare and not b and 0 < int(bare.group(1)) < 10000:
        v = int(bare.group(1))
        b = "low" if v <= 12 else "mid" if v <= 30 else "high"
        norm = f"{v} دينار"
    if b and not (b == "mid" and only not in (None, "budget") and _has_sub(norm, ["عادي"])):
        prefs["budget"] = b
        amount = parse_budget_amount(norm)
        if amount and amount > 0:
            prefs["budget_amount"] = amount
        else:
            prefs.pop("budget_amount", None)
        got.append("budget")
    area = parse_area(text, norm)
    if only == "hotel" and not area and re.search(r"(هلا|هلأ|هسا|الحين|now|بالفندق|at the hotel)", norm):
        area = {"name": None, "current": True}
    hotel = _has_sub(norm, HOTEL_WORDS) or only == "hotel"
    if area and only in (None, "area", "hotel"):
        if area.get("current"):
            prefs["use_current_location"] = True
        else:
            if hotel:
                area = dict(area, name=f"فندقك ب{area['name']}", hotel=True)
            prefs["start"] = area
        prefs.pop("hotel_pending", None)
        got.append("hotel" if only == "hotel" else "area")
    elif hotel and only in (None, "area") and _has_sub(norm, HOTEL_WORDS):
        prefs["hotel_pending"] = True
        got.append("area")
    if only in (None, "spread") and prefs.get("days", 1) > 1:
        if re.search(r"(نفس|same)", norm):
            prefs["spread"] = "same"
            got.append("spread")
        elif re.search(r"(جديد|مختلف|غير|ثاني|new|different|explore)", norm):
            prefs["spread"] = "different"
            got.append("spread")
    answered = set(prefs.get("answered", []))
    answered.update(got)
    prefs["answered"] = sorted(answered)
    return got


def _defaults(prefs):
    current = ctx.now()
    minute = current.hour * 60 + current.minute
    if "start_min" not in prefs and not prefs.get("start_now"):
        if prefs.get("date_offset", 0) == 0 and 8 * 60 <= minute <= 19 * 60:
            prefs["start_now"] = True
        else:
            prefs.setdefault("date_offset", 1 if minute > 19 * 60 else 0)
            prefs["start_min"] = 10 * 60
    if prefs.get("start_now"):
        if minute >= 22 * 60:
            prefs["date_offset"], prefs["start_min"], prefs["shifted"] = 1, 10 * 60, "late"
            prefs["start_now"] = False
        elif minute < 6 * 60:
            prefs["date_offset"], prefs["start_min"], prefs["shifted"] = 0, 9 * 60, "early"
            prefs["start_now"] = False
        else:
            prefs["start_min"] = int(math.ceil((minute + 15) / 15.0) * 15)
            prefs["date_offset"] = 0
    if prefs.get("date_offset", 0) == 0 and prefs["start_min"] < minute and not prefs.get("start_now"):
        if prefs["start_min"] + prefs.get("minutes", 240) <= minute + 60:
            prefs["date_offset"] = 1
            prefs["shifted"] = "tomorrow"
        else:
            later = int(math.ceil((minute + 15) / 15.0) * 15)
            if later >= 23 * 60:
                prefs["date_offset"] = 1
                prefs["shifted"] = "tomorrow"
            else:
                prefs["start_min"] = later
    prefs.setdefault("minutes", 240)
    prefs.setdefault("days", 1)
    prefs.setdefault("transport", "car")
    prefs.setdefault("budget", "mid")
    prefs.setdefault("weights", {})
    prefs.setdefault("moods", [])
    prefs["start_min"] = int(prefs["start_min"]) % (24 * 60)
    if 24 * 60 - prefs["start_min"] < 60:
        prefs["date_offset"] = prefs.get("date_offset", 0) + 1
        prefs["start_min"] = 10 * 60
        prefs["shifted"] = "late"
    if prefs["start_min"] + prefs["minutes"] > 24 * 60:
        prefs["minutes"] = 24 * 60 - prefs["start_min"]
    return prefs


def _services():
    import ai_api
    status, planner = ai_api._load("trip_planner", ai_api._trip_planner)
    if status != "ok":
        raise RuntimeError(planner)
    status, quality = ai_api._load("quality", ai_api._quality)
    return ai_api, planner, (quality if status == "ok" else None)


def _cat(place):
    return place.categories[0] if place.categories else None


def _km(a, b):
    from trip_planner.geo import haversine_km
    return haversine_km(a, b)


def _quality(place, quality):
    if quality is not None:
        try:
            s = quality.score(place.place_id)
            if s and s.get("score_100") is not None:
                return s["score_100"] / 100.0
        except Exception:
            pass
    r = place.rating or 4.0
    n = place.rating_count or 0
    fair = (r * n + 4.2 * 50) / (n + 50)
    return max(0.0, min(1.0, (fair - 3.5) / 1.5))


def _open_status(place, weekday, start, end, visit):
    from trip_planner.hours import check_visit
    best = "closed"
    for s in range(int(start), int(max(start, end - visit)) + 1, 30):
        st = check_visit(place.hours, weekday, s, s + visit)
        if st == "open":
            return "open"
        if st == "unknown":
            best = "unknown"
    return best


def _parts_in_window(start, minutes, times):
    parts = []
    for m in range(int(start), int(start + max(minutes, 30)), 30):
        p = ctx.day_part(m % 1440, times)
        if p not in parts:
            parts.append(p)
    return parts


DOWNTOWN = (31.952, 35.935)
URBAN_ONLY_OUTSIDE_KM = {"مزارع": 4.0}


def _suspicious(place):
    lim = URBAN_ONLY_OUTSIDE_KM.get(_cat(place))
    return bool(lim) and _km(DOWNTOWN, place.coords) < lim


MOSQUE_RE = re.compile(r"(مسجد|جامع|mosque)")


def _is_mosque(place):
    if "مساجد و اماكن دينية" in (place.categories or [])[:1]:
        return True
    return bool(MOSQUE_RE.search(_n(place.name_ar or "") + " " + (place.name_en or "").lower()))


def _score_places(planner, quality, prefs, weekday, start, minutes, times, weather, exclude, month=None):
    month = month or ctx.now().month
    weights = prefs.get("weights") or {}
    parts = _parts_in_window(start, minutes, times)
    condition = (weather or {}).get("condition")
    if prefs.get("weather_override"):
        condition = prefs["weather_override"]
    if prefs.get("indoor"):
        condition = "rain"
    price_w = BUDGET_PRICE[prefs.get("budget", "mid")]
    food_ok = "food" in prefs.get("moods", []) or weights.get("مطاعم", 0) >= 1.0
    kid_friendly = "family" in prefs.get("moods", [])
    religious = "religious" in prefs.get("moods", [])
    if condition == "rain" and weights:
        weights = dict(weights)
        for c, w in (("متاحف", 0.7), ("مولات", 0.7), ("كافيهات", 0.6)):
            weights[c] = max(weights.get(c, 0.0), w)
    out = []
    city = get_city()
    for p in planner.dataset:
        if p.place_id in exclude:
            continue
        if p.coords and city_of(p.coords[0]) != city:
            continue
        cat = _cat(p)
        if cat in NEVER_STOPS or any(c in NEVER_STOPS for c in (p.categories or [])[:1]):
            continue
        if cat == "مطاعم" and not food_ok:
            continue
        if cat in prefs.get("_done_cats", ()) and cat not in prefs.get("extra_cats", []):
            continue
        if not religious and _is_mosque(p):
            continue
        if _suspicious(p):
            continue
        if kid_friendly and any(k in _n(p.name_ar or "") + " " + (p.name_en or "").lower() for k in ("شيشه", "ارجيله", "shisha", "hookah", "bar ", "pub")):
            continue
        if weights:
            w = weights.get(cat, 0.0)
            if w <= 0:
                for c in p.categories[1:]:
                    w = max(w, weights.get(c, 0.0) * 0.8)
            if w <= 0:
                w = COMPLEMENT.get(cat, 0.0)
                if w > 0 and re.search(r"(مسجد|جامع|كنيسه|mosque|church)", _n(p.name_ar or "") + " " + (p.name_en or "").lower()):
                    w = 0.0
            if w <= 0:
                continue
        else:
            w = DEFAULT_WEIGHTS.get(cat, 0.7)
        pw = price_w.get(p.price_level or 2, 0.0)
        if cat in BROWSE_FREE:
            pw = max(pw, 0.7)
        if pw <= 0:
            continue
        lim = _limit(prefs)
        if lim and sum(_stop_cost(p, cat)) >= lim * 0.8:
            continue
        fit = max(ctx.part_fit(cat, part) for part in parts)
        wf = ctx.weather_factor(cat, condition, parts[0] if len(parts) == 1 else None)
        wf *= max(ctx.season_factor(cat, part, month) for part in parts)
        visit = VISIT_MINUTES.get(cat, 60)
        status = _open_status(p, weekday, start, start + minutes, min(visit, minutes))
        if status == "closed":
            continue
        q = _quality(p, quality)
        score = w * (0.45 + 0.55 * q) * (0.6 + 0.4 * fit) * wf * pw * (1.0 if status == "open" else 0.75)
        out.append((score, p))
    out.sort(key=lambda x: -x[0])
    if condition == "rain":
        dry = [(sc, p) for sc, p in out if _cat(p) not in ctx.OUTDOOR]
        if prefs.get("indoor") or len(dry) >= 4:
            out = dry
    return out


def _n_stops(prefs):
    per = {"walk": 60, "car": 75, "taxi": 75, "bus": 90}[prefs["transport"]]
    if prefs.get("n_override"):
        return max(1, min(6, int(prefs["n_override"])))
    return max(1, min(6, int(prefs["minutes"] / per + 0.4)))


def _centroid(places):
    return (sum(p.latitude for p in places) / len(places), sum(p.longitude for p in places) / len(places))


COMPACT_WEIGHT = 0.04
AVOID_KM = 2.5
AVOID_STOP_KM = 1.0
MOVED_START_KM = 3.0
NEAR_WEIGHT = 0.08
FILL_RADIUS = 1.15
TAXI_WALK_KM = 0.4
LOW_TAXI_RADIUS_KM = 2.5
KM_TIE_WEIGHT = 1.0


def _fill_radius(prefs):
    return _radius(prefs) * (1.0 if prefs.get("transport") in ("walk", "bus") else FILL_RADIUS)


DARK_OUTDOOR_PENALTY = 45
TRAVEL_WEIGHT = 4
TRAVEL_SCALE = {"walk": 1.0, "bus": 1.0, "car": 2.0, "taxi": 2.0}


def _radius(prefs):
    base = RADIUS_KM[prefs["transport"]]
    if prefs["transport"] == "taxi" and prefs.get("budget") == "low":
        base = LOW_TAXI_RADIUS_KM
    return base * prefs.get("radius_factor", 1.0)


def _limit(prefs):
    lim = _budget_limit(prefs)
    if lim and prefs.get("_spent"):
        return max(lim - prefs["_spent"], 1.5)
    return lim


MAAN_MULTI_CATS = {"اماكن أثرية": 4}


def _cap_for(prefs, cat):
    if cat in prefs.get("extra_cats", []):
        return MAX_SAME_CATEGORY
    if get_city() == MAAN and cat in MAAN_MULTI_CATS:
        return MAAN_MULTI_CATS[cat]
    return 1


def _category_cap(prefs):
    return 1


def _group(scored, n, prefs, start_xy, used):
    radius = _radius(prefs)
    start_r = START_RADIUS_KM[prefs["transport"]] * max(0.5, prefs.get("radius_factor", 1.0))
    if prefs.get("_start_r"):
        start_r = min(start_r, prefs["_start_r"])
    pool = [(s, p) for s, p in scored if p.place_id not in used]
    if prefs.get("_start_r") and start_xy:
        near_start = [(s, p) for s, p in pool if _km(start_xy, p.coords) <= start_r]
        if len(near_start) >= n:
            pool = near_start
    weights = prefs.get("weights") or {}

    def complement(p):
        return bool(weights) and not any(weights.get(c, 0) > 0 for c in p.categories)
    max_comp = max(1, (n - 1) // 2)
    best, best_val = None, -1.0
    anchors = [(s, p) for s, p in pool if not complement(p)] or pool
    avoid = [tuple(a) for a in prefs.get("_avoid", [])]
    if avoid:
        far_pool = [(s, p) for s, p in pool if all(_km(p.coords, a) > AVOID_KM * 0.6 for a in avoid)]
        if len(far_pool) >= n:
            pool = far_pool
            anchors = [(s, p) for s, p in pool if not complement(p)] or pool
        far_anchors = [(s, p) for s, p in anchors if all(_km(p.coords, a) > AVOID_KM for a in avoid)]
        anchors = far_anchors or anchors
    if start_xy:
        anchors = [(s, p) for s, p in anchors if _km(start_xy, p.coords) <= start_r]
    for s0, anchor in anchors[:25]:
        group, cats = [anchor], {_cat(anchor): 1}
        comps = 0
        near = sorted(((s, p) for s, p in pool if p is not anchor and _km(anchor.coords, p.coords) <= radius),
                      key=lambda x: -x[0])
        for s, p in near:
            if len(group) >= n:
                break
            c = _cat(p)
            if cats.get(c, 0) >= _cap_for(prefs, c) or any(_km(q.coords, p.coords) > radius for q in group):
                continue
            if complement(p):
                if comps >= max_comp:
                    continue
                comps += 1
            group.append(p)
            cats[c] = cats.get(c, 0) + 1
        scores = {p.place_id: s for s, p in pool}
        group = _cover_core(group, near, scores, prefs)
        cats = {}
        for p in group:
            cats[_cat(p)] = cats.get(_cat(p), 0) + 1
        spread = max((_km(a.coords, b.coords) for i, a in enumerate(group) for b in group[i + 1:]), default=0.0)
        val = sum(scores[p.place_id] for p in group) + 0.15 * len(set(cats)) - COMPACT_WEIGHT * spread - (0.02 * _km(start_xy, anchor.coords) if start_xy else 0)
        if len(group) < min(n, 2):
            val *= 0.5
        if val > best_val:
            best, best_val = group, val
    return best or []


def _cover_core(group, near, scores, prefs):
    core = [c for c, w in (prefs.get("weights") or {}).items() if w >= 1.0]
    group = list(group)
    for c in core:
        if len(group) < 2 or any(c in p.categories for p in group):
            continue
        counts = {}
        for p in group:
            counts[_cat(p)] = counts.get(_cat(p), 0) + 1
        swappable = [i for i in range(1, len(group)) if counts[_cat(group[i])] > 1 or _cat(group[i]) not in core]
        if not swappable:
            continue
        i = min(swappable, key=lambda k: scores.get(group[k].place_id, 0))
        radius = _radius(prefs)
        options = [p for s, p in near if _cat(p) == c and p not in group
                   and all(_km(p.coords, q.coords) <= radius for j, q in enumerate(group) if j != i)]
        if not options:
            continue
        group[i] = options[0]
    return group


def _ensure_meal(group, scored, prefs, start, minutes, used):
    if len(group) < 3 or prefs.get("budget") is None:
        return group
    covers = any(start + 30 <= m <= start + minutes - 30 for m in (13 * 60 + 30, 19 * 60 + 30))
    if not covers or any(_cat(p) in ("مطاعم",) for p in group) or "مطاعم" in prefs.get("_done_cats", ()):
        return group
    centre = (sum(p.latitude for p in group) / len(group), sum(p.longitude for p in group) / len(group))
    radius = _radius(prefs) * 1.2
    ids = {p.place_id for p in group} | set(used)
    import ai_api
    status, planner = ai_api._load("trip_planner", ai_api._trip_planner)
    price_w = BUDGET_PRICE[prefs.get("budget", "mid")]
    options = [p for p in planner.dataset if _cat(p) == "مطاعم" and p.place_id not in ids
               and price_w.get(p.price_level or 2, 0) > 0 and _km(centre, p.coords) <= radius
               and not (_limit(prefs) and sum(_stop_cost(p, "مطاعم")) >= _limit(prefs) * 0.8)
               and all(_km(p.coords, q.coords) <= _fill_radius(prefs) for q in group)]
    if not options:
        return group
    options.sort(key=lambda p: (sum(_stop_cost(p, "مطاعم")) if prefs.get("budget") == "low" else 0,
                                -((p.rating or 4) * math.log1p(p.rating_count or 0))))
    core = {c for c, w in (prefs.get("weights") or {}).items() if w >= 1.0}
    scores = dict((q.place_id, s) for s, q in scored)
    counts = {}
    for p in group:
        counts[_cat(p)] = counts.get(_cat(p), 0) + 1
    candidates = ([i for i in range(1, len(group)) if counts[_cat(group[i])] > 1]
                  or [i for i in range(1, len(group)) if _cat(group[i]) not in core])
    if not candidates:
        return group
    weakest = min(candidates, key=lambda i: scores.get(group[i].place_id, 0))
    group = list(group)
    group[weakest] = options[0]
    return group


WALK_SHORT_KM = 0.9
WALK_MAX_LEG_KM = 2.2


PETRA_CORE = (30.3270, 35.4440)
PETRA_PARK_KM = 2.6
PETRA_GATE = (30.3222, 35.4676)


def in_petra_park(coords):
    return bool(coords) and coords[1] < 35.462 and _km(tuple(coords[:2]), PETRA_CORE) <= PETRA_PARK_KM


def _leg_mode(a, b, transport, walk_short=False):
    if transport == "walk" or a is None:
        return transport
    if in_petra_park(a) and in_petra_park(b):
        return "walk"
    km = _km(a, b)
    if (walk_short or transport == "bus") and km <= WALK_SHORT_KM:
        return "walk"
    if transport == "taxi" and km <= TAXI_WALK_KM:
        return "walk"
    return transport


ROAD_TRAFFIC_FACTOR = 1.6
ROAD_MAX_KMH = 40
CITY_KMH = 26
PARK_MINUTES = {"car": 5, "taxi": 3}


def _drive_minutes(entry_minutes, road_km):
    if entry_minutes is None:
        return max(3, int(round(road_km / CITY_KMH * 60)))
    return max(3, int(round(max(entry_minutes * ROAD_TRAFFIC_FACTOR, road_km / ROAD_MAX_KMH * 60))))


def _travel_parts(planner, a, b, transport, walk_short=False):
    straight = _km(a, b)
    transport = _leg_mode(a, b, transport, walk_short)
    if transport != "walk" and a is not None and in_petra_park(a) != in_petra_park(b):
        inside = b if in_petra_park(b) else a
        outside = a if inside is b else b
        move, park, km, is_road = _travel_parts(planner, outside, PETRA_GATE, transport, walk_short)
        walk_km = _km(PETRA_GATE, inside) * 1.3
        return move + int(round(walk_km / 4.5 * 60)), park, round(km + walk_km, 2), is_road
    if transport == "walk":
        return max(3, int(round(straight * 1.3 / 4.5 * 60))), 0, round(straight * 1.3, 2), False
    if transport == "bus":
        return max(8, int(round(straight * 1.4 / 16 * 60 + 12))), 0, round(straight * 1.4, 2), False
    entry = planner.road_cache.get(a, b)
    if entry is not None:
        return _drive_minutes(entry.minutes, entry.km), PARK_MINUTES.get(transport, 3), round(entry.km, 2), True
    return _drive_minutes(None, straight * 1.4), PARK_MINUTES.get(transport, 3), round(straight * 1.4, 2), False


def _travel_minutes(planner, a, b, transport, walk_short=False):
    move, park, km, is_road = _travel_parts(planner, a, b, transport, walk_short)
    return move + park, km, is_road


def _visit_plan(planner, places, prefs, minutes, start_xy):
    visits = {p.place_id: VISIT_MINUTES.get(_cat(p), 60) for p in places}
    est_travel = 0
    prev = start_xy
    for p in places:
        if prev is not None:
            est_travel += _travel_minutes(planner, prev, p.coords, prefs["transport"], prefs.get("walk_short"))[0]
        prev = p.coords
    room = minutes - est_travel
    total_visit = sum(visits.values())
    if room > 0 and total_visit > room:
        scale = room / total_visit
        visits = {k: max(MIN_VISIT, int(v * scale // 5 * 5)) for k, v in visits.items()}
    return visits


def _stop_penalty(place, arr, times, month, condition):
    cat = _cat(place)
    part = ctx.day_part(arr % 1440, times)
    fit = ctx.season_factor(cat, part, month) * ctx.weather_factor(cat, condition, part)
    pen = max(0.0, 1.0 - fit) * 60 + (1.0 - ctx.part_fit(cat, part)) * 20
    a = arr % 1440
    if cat == "مطاعم" and not _meal_time(place, a):
        pen += 60
        fit = min(fit, 0.4)
    elif cat == "مطاعم" and not BREAKFAST_RE.search(_n(place.name_ar or "") + " " + (place.name_en or "").lower()):
        pen += _meal_drift(a) * MEAL_DRIFT_WEIGHT
    if cat not in ctx.OUTDOOR and fit >= 1.0 and part in ("evening", "night") and ctx.season(month) in ("winter", "cool"):
        pen -= 15
    if cat in DARK_CATS and a > times["maghrib"] + 10 and ctx.season(month) in ("winter", "cool"):
        pen += DARK_OUTDOOR_PENALTY
        fit = min(fit, 0.4)
    return pen, fit


DARK_CATS = {"حدائق", "مزارع", "اماكن أثرية", "الأماكن المائية", "ملاهي"}
BREAKFAST_RE = re.compile(r"(فطور|فول|حمص|فلافل|هاشم|كنافه|breakfast|brunch|bakery|مخبز)")


LUNCH_IDEAL = (12 * 60 + 30, 14 * 60)
DINNER_IDEAL = (19 * 60, 20 * 60 + 30)
MEAL_DRIFT_WEIGHT = 1.2


def _meal_drift(minute):
    gaps = []
    for lo, hi in (LUNCH_IDEAL, DINNER_IDEAL):
        gaps.append(0 if lo <= minute <= hi else min(abs(minute - lo), abs(minute - hi)))
    return min(gaps)


def _meal_time(place, minute):
    if 12 * 60 <= minute <= 15 * 60 or 18 * 60 + 30 <= minute <= 21 * 60 + 30:
        return True
    if 7 * 60 + 30 <= minute <= 11 * 60 and BREAKFAST_RE.search(_n(place.name_ar or "") + " " + (place.name_en or "").lower()):
        return True
    return False


def _build_day(planner, places, prefs, weekday, start_min, minutes, start, date=None, condition=None, fixed_order=False):
    import itertools
    from trip_planner.hours import check_visit
    date = date or ctx.now().date()
    times = ctx.prayer_times(date)
    month = date.month
    condition = "rain" if prefs.get("weather_override") == "rain" or prefs.get("indoor") else condition
    transport = prefs["transport"]
    start_xy = (start["lat"], start["lon"]) if start else None
    visits = _visit_plan(planner, places, prefs, minutes, start_xy)
    n = len(places)
    travel, dist = {}, {}
    for i, a in enumerate(places):
        if start_xy:
            travel[("s", i)], dist[("s", i)] = _travel_minutes(planner, start_xy, a.coords, transport, prefs.get("walk_short"))[:2]
        else:
            travel[("s", i)], dist[("s", i)] = 0, 0.0
        for j, b in enumerate(places):
            if i != j:
                travel[(i, j)], dist[(i, j)] = _travel_minutes(planner, a.coords, b.coords, transport, prefs.get("walk_short"))[:2]
    status_cache = {}

    def status(i, arr):
        key = (i, arr)
        if key not in status_cache:
            p = places[i]
            status_cache[key] = check_visit(p.hours, weekday, arr, arr + visits[p.place_id])
        return status_cache[key]

    orders = [tuple(range(n))] if fixed_order or n > 7 else itertools.permutations(range(n))
    best = None
    end_limit = start_min + minutes
    for order in orders:
        t, prev, cost, rows = start_min, "s", 0.0, []
        for i in order:
            tr = travel[(prev, i)] if prev != "s" else travel[("s", i)]
            arr = t + tr
            st = status(i, arr)
            if st == "closed":
                for wait in (15, 30, 45, 60):
                    if status(i, arr + wait) != "closed":
                        arr += wait
                        cost += wait
                        st = status(i, arr)
                        break
            if _cat(places[i]) == "مطاعم" and not _meal_time(places[i], arr % 1440):
                for wait in (10, 20, 30, 45, 60):
                    if _meal_time(places[i], (arr + wait) % 1440) and status(i, arr + wait) != "closed":
                        arr += wait
                        cost += wait
                        st = status(i, arr)
                        break
            pen, fit = _stop_penalty(places[i], arr, times, month, condition)
            if st == "closed":
                pen += 500
            if _cat(places[i]) == "مطاعم" and not _meal_time(places[i], arr % 1440):
                pen += 200
                fit = min(fit, 0.5)
            cost += tr * TRAVEL_WEIGHT * TRAVEL_SCALE.get(transport, 1.0) + pen + (dist[(prev, i)] or 0.0) * KM_TIE_WEIGHT
            rows.append((i, arr, arr + visits[places[i].place_id], st, fit, tr))
            t = arr + visits[places[i].place_id]
            prev = i
            if best is not None and cost >= best[0]:
                break
        else:
            over = max(0, t - end_limit)
            cost += min(over, 25) * 1 + max(0, over - 25) * 4
            if best is None or cost < best[0]:
                best = (cost, rows)
    stops = []
    for i, arr, dep, st, fit, tr in best[1]:
        p = places[i]
        stops.append({
            "place": {"place_id": p.place_id, "name_ar": p.name_ar, "name_en": p.name_en,
                      "categories": list(p.categories), "latitude": p.latitude, "longitude": p.longitude,
                      "rating": p.rating, "maps_url": p.maps_url},
            "schedule": {"arrival": f"{(arr // 60) % 24:02d}:{arr % 60:02d}", "departure": f"{(dep // 60) % 24:02d}:{dep % 60:02d}"},
            "hours": {"visit_fits_opening_hours": st != "closed", "status": st},
            "fit": round(fit, 2), "late": dep > end_limit + 20,
        })
    return {"status": "ok", "days": [{"stops": stops}]}


def _clock_to_min(value):
    if not value:
        return None
    h, m = value.split(":")[:2]
    return int(h) * 60 + int(m)


def _bad_stops(plan, times=None, weekday=None):
    bad = []
    for stop in plan["days"][0]["stops"]:
        fits = (stop.get("hours") or {}).get("visit_fits_opening_hours")
        if fits is False or stop.get("fit", 1.0) < 0.55 or stop.get("late"):
            bad.append(stop["place"]["place_id"])
    return bad


def _arrival_parts(plan, times):
    out = {}
    for stop in plan["days"][0]["stops"]:
        arr = _clock_to_min(stop["schedule"]["arrival"])
        out[stop["place"]["place_id"]] = (arr, ctx.day_part(arr, times))
    return out


def _drop_bad(planner, plan, prefs, weekday, start_min, minutes, start, date, condition, times):
    by_id = {p.place_id: p for p in planner.dataset}
    bad = _bad_stops(plan, times, weekday)
    keep = [by_id[st["place"]["place_id"]] for st in plan["days"][0]["stops"]]
    for _ in range(4):
        if not bad:
            return plan
        keep = [p for p in keep if p.place_id not in bad]
        if not keep:
            return None
        plan = _build_day(planner, keep, prefs, weekday, start_min, minutes, start, date, condition)
        bad = _bad_stops(plan, times, weekday)
    return plan if not bad else None


def _plan_one_day(planner, quality, prefs, date, start_min, minutes, start, used, weather, times):
    weekday = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[date.weekday()]
    exclude = set(used) | set(prefs.get("excluded", []))
    condition = (weather or {}).get("condition")
    scored = _score_places(planner, quality, prefs, weekday, start_min, minutes, times, weather, exclude, date.month)
    if not scored:
        return None, weekday, []
    n = _n_stops(prefs)
    avoid = [tuple(a) for a in prefs.get("_avoid", [])]
    if avoid:
        pts = [tuple(a) for a in prefs.get("_avoid_pts", [])]
        far = [(sc, p) for sc, p in scored if all(_km(p.coords, a) > AVOID_KM * 0.6 for a in avoid)
               and all(_km(p.coords, q) > AVOID_STOP_KM for q in pts)]
        if len(far) >= n + 2:
            scored = far
    start_xy = (start["lat"], start["lon"]) if start else None
    group = _group(scored, n, prefs, start_xy, used)
    group = _ensure_meal(group, scored, prefs, start_min, minutes, exclude)
    tried = set()
    plan = None
    best_plan, best_bad = None, None
    for _ in range(6):
        if not group:
            break
        plan = _build_day(planner, group, prefs, weekday, start_min, minutes, start, date, condition)
        bad = _bad_stops(plan, times, weekday)
        if best_plan is None or len(bad) < len(best_bad):
            best_plan, best_bad = plan, bad
        if not bad:
            break
        tried.update(bad)
        when = _arrival_parts(plan, times)
        keep = [p for p in group if p.place_id not in bad]
        late = [s for s in plan["days"][0]["stops"] if s.get("late") and s["place"]["place_id"] in bad]
        anchor = _centroid(keep) if keep else (start_xy or group[0].coords)
        radius = _radius(prefs)
        ids = {p.place_id for p in group} | tried | exclude
        cap = _category_cap(prefs)
        counts = {}
        for p in keep:
            counts[_cat(p)] = counts.get(_cat(p), 0) + 1
        added = []
        need = [b for b in bad if b not in {s["place"]["place_id"] for s in late}] if len(keep) >= 2 else bad
        for pid in need:
            arr, part = when.get(pid, (start_min, None))
            for sc, p in sorted(scored, key=lambda x: -(x[0] - NEAR_WEIGHT * _km(anchor, x[1].coords))):
                if p.place_id in ids or p in added or _km(anchor, p.coords) > radius or counts.get(_cat(p), 0) >= _cap_for(prefs, _cat(p)):
                    continue
                if any(_km(p.coords, q.coords) > _fill_radius(prefs) for q in keep + added):
                    continue
                if start_xy and _km(start_xy, p.coords) > min(prefs.get("_start_r") or 99, START_RADIUS_KM[prefs["transport"]]) * max(0.5, prefs.get("radius_factor", 1.0)):
                    continue
                fit = ctx.season_factor(_cat(p), part, date.month) * ctx.weather_factor(_cat(p), condition, part)
                if part and fit < 0.8:
                    continue
                if _open_status(p, weekday, arr, arr + 90, min(VISIT_MINUTES.get(_cat(p), 60), 60)) == "closed":
                    continue
                added.append(p)
                counts[_cat(p)] = counts.get(_cat(p), 0) + 1
                break
        group = keep + added
    plan = best_plan
    if plan is not None and best_bad:
        plan = _drop_bad(planner, plan, prefs, weekday, start_min, minutes, start, date, condition, times)
        if plan is None:
            return None, weekday, scored
    if plan is not None:
        plan = _fit_budget(planner, plan, scored, prefs, weekday, start_min, minutes, start, date, condition, exclude)
        if os.environ.get("DALEELAK_PRAYER_NUDGE", "1") != "0":
            try:
                plan = _ensure_prayer_cover(planner, plan, scored, prefs, weekday, start_min, minutes, start, date,
                                            condition, exclude, times)
            except Exception:
                pass
        plan = _trim_budget(planner, plan, prefs, weekday, start_min, minutes, start, date, condition)
    return plan, weekday, scored


def _trim_budget(planner, plan, prefs, weekday, start_min, minutes, start, date, condition):
    limit = _limit(prefs)
    if not limit or plan is None:
        return plan
    by_id = {p.place_id: p for p in planner.dataset}
    start_xy = (start["lat"], start["lon"]) if start else None
    for _ in range(4):
        group = [by_id[s["place"]["place_id"]] for s in plan["days"][0]["stops"]]
        if len(group) <= 1 or _plan_cost(planner, group, prefs, start_xy) < limit - 0.05:
            return plan
        options = []
        for i in range(len(group)):
            rebuilt = _build_day(planner, group[:i] + group[i + 1:], prefs, weekday, start_min, minutes, start, date, condition)
            rebuilt = _drop_bad(planner, rebuilt, prefs, weekday, start_min, minutes, start, date, condition, ctx.prayer_times(date))
            if not rebuilt or not rebuilt["days"][0]["stops"]:
                continue
            kept = [by_id[s["place"]["place_id"]] for s in rebuilt["days"][0]["stops"]]
            cost = _plan_cost(planner, kept, prefs, start_xy)
            options.append((cost >= limit - 0.05, -len(kept), cost, i, rebuilt))
        if not options:
            return plan
        plan = min(options, key=lambda x: x[:4])[4]
    return plan


def _prayer_ok(coords, category, transport, mosques):
    if category == "مولات":
        return True
    if not mosques:
        return False
    km = min(_km(coords, m.coords) for m in mosques)
    if transport == "walk":
        return km * 1.3 / 4.5 * 60 <= WALK_TO_MOSQUE_MAX_MIN
    return km <= PRAYER_MOSQUE_MAX_KM.get(transport, 4.0)


def _prayer_slots(stops, times):
    rows = []
    for i, st in enumerate(stops):
        rows.append((i, _clock_to_min(st["schedule"]["arrival"]), _clock_to_min(st["schedule"]["departure"])))
    if not rows:
        return {}
    start, end = rows[0][1], rows[-1][2]
    out = {}
    for key in PRAYER_KEYS:
        t = times[key]
        if not (start <= t <= end):
            continue
        idx = next((i for i, a, d in rows if t <= d), rows[-1][0])
        out[key] = idx
    return out


def _ensure_prayer_cover(planner, plan, scored, prefs, weekday, start_min, minutes, start, date, condition, exclude, times):
    mosques = _mosques(planner)
    transport = prefs["transport"]
    by_id = {p.place_id: p for p in planner.dataset}
    limit = _limit(prefs)
    start_xy = (start["lat"], start["lon"]) if start else None
    tried = set(exclude)
    for _ in range(6):
        stops = plan["days"][0]["stops"]
        group = [by_id[s["place"]["place_id"]] for s in stops]
        slots = _prayer_slots(stops, times)
        gaps = sorted({i for i in slots.values() if not _prayer_ok(group[i].coords, _cat(group[i]), transport, mosques)})
        if not gaps:
            return plan
        idx = gaps[0]
        old = group[idx]
        tried.add(old.place_id)
        others = [p for j, p in enumerate(group) if j != idx]
        centre = _centroid(others) if others else old.coords
        ids = {p.place_id for p in group} | tried
        counts = {}
        for p in others:
            counts[_cat(p)] = counts.get(_cat(p), 0) + 1
        arr = _clock_to_min(stops[idx]["schedule"]["arrival"])
        part = ctx.day_part(arr, times)
        radius = _fill_radius(prefs)

        def usable(p):
            return (p.place_id not in ids and counts.get(_cat(p), 0) < _cap_for(prefs, _cat(p))
                    and _km(centre, p.coords) <= radius
                    and all(_km(p.coords, q.coords) <= _fill_radius(prefs) for q in others)
                    and _prayer_ok(p.coords, _cat(p), transport, mosques)
                    and (not start_xy or _km(start_xy, p.coords) <= START_RADIUS_KM[transport] * max(0.5, prefs.get("radius_factor", 1.0))
                         or (others and min(_km(start_xy, q.coords) for q in others) <= _km(start_xy, p.coords) * 0.5))
                    and ctx.season_factor(_cat(p), part, date.month) * ctx.weather_factor(_cat(p), condition, part) >= 0.8
                    and _open_status(p, weekday, arr, arr + 90, 60) != "closed"
                    and not (limit and _plan_cost(planner, others + [p], prefs, start_xy) >= limit))
        ranked = sorted(scored, key=lambda x: (_cat(x[1]) != _cat(old), -(x[0] - NEAR_WEIGHT * _km(centre, x[1].coords))))
        swapped = False
        for sc, p in ranked:
            if not usable(p):
                continue
            trial_group = others[:idx] + [p] + others[idx:]
            trial = _build_day(planner, trial_group, prefs, weekday, start_min, minutes, start, date, condition)
            t_stops = trial["days"][0]["stops"]
            t_group = [by_id[s["place"]["place_id"]] for s in t_stops]
            t_gaps = {i for i in _prayer_slots(t_stops, times).values()
                      if not _prayer_ok(t_group[i].coords, _cat(t_group[i]), transport, mosques)}
            if _bad_stops(trial, times, weekday) or len(t_stops) < len(stops) or len(t_gaps) >= len(gaps):
                tried.add(p.place_id)
                ids.add(p.place_id)
                continue
            plan = trial
            swapped = True
            break
        if not swapped:
            return plan
    return plan


def _plan_cost(planner, places, prefs, start_xy):
    total, prev = 0.0, start_xy
    for p in places:
        f, sp = _stop_cost(p, _cat(p))
        total += f + sp
        if prev is not None:
            mode = _leg_mode(prev, p.coords, prefs["transport"], prefs.get("walk_short"))
            total += _transport_cost(mode, _travel_minutes(planner, prev, p.coords, prefs["transport"], prefs.get("walk_short"))[1])
        prev = p.coords
    return total


def _fit_budget(planner, plan, scored, prefs, weekday, start_min, minutes, start, date, condition, exclude):
    limit = _limit(prefs)
    if not limit:
        by_id = {p.place_id: p for p in planner.dataset}
        group = [by_id[s["place"]["place_id"]] for s in plan["days"][0]["stops"]]
        return _fill_free_time(planner, plan, group, scored, prefs, weekday, start_min, minutes, start, date, condition, set(exclude))
    by_id = {p.place_id: p for p in planner.dataset}
    start_xy = (start["lat"], start["lon"]) if start else None
    group = [by_id[s["place"]["place_id"]] for s in plan["days"][0]["stops"]]
    tried = set(exclude)
    for _ in range(6):
        if _plan_cost(planner, group, prefs, start_xy) < limit - 0.05:
            break
        costs = [(sum(_stop_cost(p, _cat(p))), i) for i, p in enumerate(group)]
        top, idx = max(costs)
        if top <= 0:
            break
        old = group[idx]
        tried.add(old.place_id)
        ids = {p.place_id for p in group} | tried
        radius = _radius(prefs)
        others = [p for p in group if p is not old]
        centre = _centroid(others) if others else old.coords
        times = ctx.prayer_times(date)
        arr = next((_clock_to_min(s["schedule"]["arrival"]) for s in plan["days"][0]["stops"]
                    if s["place"]["place_id"] == old.place_id), start_min)
        part = ctx.day_part(arr, times)
        counts = {}
        for p in others:
            counts[_cat(p)] = counts.get(_cat(p), 0) + 1
        cap = _category_cap(prefs)
        price_w = BUDGET_PRICE[prefs.get("budget", "mid")]

        def usable(p):
            return (p.place_id not in ids and sum(_stop_cost(p, _cat(p))) <= top - 2 and _km(centre, p.coords) <= radius
                    and all(_km(p.coords, q.coords) <= _fill_radius(prefs) for q in others)
                    and counts.get(_cat(p), 0) < _cap_for(prefs, _cat(p)) and (price_w.get(p.price_level or 2, 0) > 0 or _cat(p) in BROWSE_FREE)
                    and ctx.season_factor(_cat(p), part, date.month) * ctx.weather_factor(_cat(p), condition, part) >= 0.8
                    and _open_status(p, weekday, arr, arr + 90, 60) != "closed")
        same = sorted((p for p in planner.dataset if _cat(p) == _cat(old) and usable(p)),
                      key=lambda p: -(_quality(p, None) - NEAR_WEIGHT * _km(centre, p.coords)))
        cheaper = [p for sc, p in sorted(scored, key=lambda x: -(x[0] - NEAR_WEIGHT * _km(centre, x[1].coords))) if usable(p)]
        pick = (same or cheaper or [None])[0]
        if pick is None:
            if len(group) > 1:
                group.pop(idx)
                continue
            break
        group[idx] = pick
    if [p.place_id for p in group] == [s["place"]["place_id"] for s in plan["days"][0]["stops"]]:
        return _fill_free_time(planner, plan, group, scored, prefs, weekday, start_min, minutes, start, date, condition, tried)
    rebuilt = _build_day(planner, group, prefs, weekday, start_min, minutes, start, date, condition)
    rebuilt = _drop_bad(planner, rebuilt, prefs, weekday, start_min, minutes, start, date, condition, ctx.prayer_times(date))
    if rebuilt is None:
        return plan
    plan = rebuilt
    by_id = {p.place_id: p for p in planner.dataset}
    group = [by_id[s["place"]["place_id"]] for s in plan["days"][0]["stops"]]
    return _fill_free_time(planner, plan, group, scored, prefs, weekday, start_min, minutes, start, date, condition, tried)


def _fill_free_time(planner, plan, group, scored, prefs, weekday, start_min, minutes, start, date, condition, tried):
    times = ctx.prayer_times(date)
    limit = _limit(prefs)
    start_xy = (start["lat"], start["lon"]) if start else None
    for _ in range(4):
        stops = plan["days"][0]["stops"]
        end = _clock_to_min(stops[-1]["schedule"]["departure"]) if stops else start_min
        if end is None or end + 75 > start_min + minutes or len(group) >= min(6, prefs.get("n_override") or 6):
            break
        part = ctx.day_part(end, times)
        counts = {}
        for p in group:
            counts[_cat(p)] = counts.get(_cat(p), 0) + 1
        centre = _centroid(group)
        ids = {p.place_id for p in group} | set(tried)
        extra = None
        for sc, p in scored:
            if p.place_id in ids or counts.get(_cat(p), 0) >= _cap_for(prefs, _cat(p)) or _km(centre, p.coords) > _fill_radius(prefs):
                continue
            if any(_km(q.coords, p.coords) > _fill_radius(prefs) for q in group):
                continue
            if start_xy and prefs.get("_start_r") and _km(start_xy, p.coords) > max(prefs["_start_r"], max(_km(start_xy, q.coords) for q in group)):
                continue
            if ctx.season_factor(_cat(p), part, date.month) * ctx.weather_factor(_cat(p), condition, part) < 0.8:
                continue
            if _open_status(p, weekday, end, end + 90, 60) == "closed":
                continue
            if limit and _plan_cost(planner, group + [p], prefs, start_xy) >= limit - 0.05:
                continue
            extra = p
            break
        if extra is None:
            break
        trial = _build_day(planner, group + [extra], prefs, weekday, start_min, minutes, start, date, condition)
        if _bad_stops(trial, times, weekday) or len(trial["days"][0]["stops"]) <= len(stops):
            tried = set(tried) | {extra.place_id}
            continue
        group = group + [extra]
        plan = trial
    return plan


def _google_place_id(pid):
    return isinstance(pid, str) and pid.startswith("ChIJ")


def _maps_url(origin, stops, transport, single_leg=False):
    params = {"api": "1", "travelmode": TRAVEL_MODE[transport]}
    if origin:
        params["origin"] = f"{origin[0]:.6f},{origin[1]:.6f}"
        if _google_place_id(origin[2]):
            params["origin_place_id"] = origin[2]
    last = stops[-1]
    params["destination"] = f"{last['lat']:.6f},{last['lon']:.6f}"
    if _google_place_id(last["place_id"]):
        params["destination_place_id"] = last["place_id"]
    mids = stops[:-1][:9]
    if mids and not single_leg:
        if transport == "bus":
            params["travelmode"] = "driving"
        params["waypoints"] = "|".join(f"{s['lat']:.6f},{s['lon']:.6f}" for s in mids)
        if all(_google_place_id(s["place_id"]) for s in mids):
            params["waypoint_place_ids"] = "|".join(s["place_id"] for s in mids)
    return "https://www.google.com/maps/dir/?" + urllib.parse.urlencode(params, safe=",|")


def _stop_cost(stop_place, cat):
    from trip_planner.dataset import Place
    fee = stop_place.entry_fee.amount_jod if stop_place.entry_fee.amount_jod is not None else 0.0
    spend = stop_place.spend.amount_jod
    if spend is None:
        spend = SPEND_GUESS.get(cat, {}).get(stop_place.price_level or 2, 0)
    return float(fee or 0), float(spend or 0)


def _transport_cost(transport, km):
    if transport == "walk" or km is None:
        return 0.0
    if transport == "bus":
        return 0.6
    if transport == "taxi":
        return 0.5 + 0.35 * km
    return 0.08 * km


def _clean_en(name):
    if not name:
        return name
    name = re.sub(r"\s+", " ", re.sub(r"[%#*|]+", " ", name)).strip()
    if name.isupper() and len(name) > 4:
        name = name.title()
    return name


def _compact_day(plan, planner, prefs, date, weekday, start):
    day = plan["days"][0]
    by_id = {p.place_id: p for p in planner.dataset}
    stops, prev = [], (start["lat"], start["lon"]) if start else None
    fees = spend = move = 0.0
    for s in day["stops"]:
        pl = s["place"]
        place = by_id[pl["place_id"]]
        cat = _cat(place)
        if prev is not None:
            mins, _park, km, is_road = _travel_parts(planner, prev, place.coords, prefs["transport"], prefs.get("walk_short"))
            mode = _leg_mode(prev, place.coords, prefs["transport"], prefs.get("walk_short"))
        else:
            mins, km, is_road, mode = None, None, False, prefs["transport"]
        f, sp = _stop_cost(place, cat)
        fees, spend = fees + f, spend + sp
        move += _transport_cost(mode, km)
        sched = s.get("schedule") or {}
        stops.append({
            "place_id": pl["place_id"], "name": pl.get("name_ar"), "name_en": _clean_en(pl.get("name_en")), "category": cat,
            "lat": pl["latitude"], "lon": pl["longitude"], "rating": pl.get("rating"),
            "arrival": sched.get("arrival"), "departure": sched.get("departure"),
            "travel_minutes": mins, "distance_km": km, "is_road_distance": is_road,
            "maps_url": pl.get("maps_url"), "status": "planned", "leg_mode": mode,
        })
        prev = place.coords
    origin = (start["lat"], start["lon"], None) if start else None
    for i, st in enumerate(stops):
        o = origin if i == 0 else (stops[i - 1]["lat"], stops[i - 1]["lon"], stops[i - 1]["place_id"])
        st["directions_url"] = _maps_url(o, [st], st.get("leg_mode") or prefs["transport"], single_leg=True)
    return {
        "date": date.isoformat(), "weekday": weekday, "start": start, "stops": stops,
        "route_url": _maps_url(origin, stops, prefs["transport"]) if stops else None,
        "cost": {"entry_fees_jod": round(fees, 1), "food_and_activities_jod": round(spend, 1),
                 "transport_jod": round(move, 1), "total_jod": round(fees + spend + move, 1), "is_estimate": True},
    }


class _Pt:
    def __init__(self, lat, lon):
        self.latitude, self.longitude = lat, lon
        self.coords = (lat, lon)


def _first_leg_km(plan, start):
    stops = plan["days"][0]["stops"]
    if not stops or not start:
        return 0.0
    p = stops[0]["place"]
    return _km((start["lat"], start["lon"]), (p["latitude"], p["longitude"]))


AUTO_AREA_DISTANCE_DECAY = 0.45


def _auto_area(planner, quality, prefs, date, avoid=(), near=None):
    from smart_features import NEIGHBORHOODS
    weekday = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[date.weekday()]
    times = ctx.prayer_times(date)
    weather = ctx.weather_for(date, prefs["start_min"], prefs["start_min"] + prefs["minutes"])
    scored = _score_places(planner, quality, prefs, weekday, prefs["start_min"], prefs["minutes"], times, weather,
                           set(prefs.get("excluded", [])), date.month)
    if not scored:
        return None
    n = _n_stops(prefs)
    reach = START_RADIUS_KM[prefs["transport"]]
    core = {c for c, w in (prefs.get("weights") or {}).items() if w >= 1.0}
    best, best_val = None, 0.0
    for name, coords in NEIGHBORHOODS.items():
        if city_of(coords[0]) != get_city():
            continue
        if name == "البلد" or any(_km(coords, a) <= AVOID_KM for a in avoid):
            continue
        per_cat = {}
        for sc, p in scored:
            d = _km(coords, p.coords)
            if d <= reach:
                c = _cat(p)
                per_cat[c] = max(per_cat.get(c, 0.0), sc * (1.0 - AUTO_AREA_DISTANCE_DECAY * d / reach))
        if not per_cat:
            continue
        top = sorted(per_cat.values(), reverse=True)[:n]
        val = sum(top) + (0.5 if core & set(per_cat) else 0.0) + 0.1 * min(len(per_cat), n)
        if near:
            val -= 0.08 * _km(near, coords)
        if val > best_val:
            best, best_val = {"name": name, "lat": coords[0], "lon": coords[1]}, val
    return best


def build_plan(prefs, location=None):
    _defaults(prefs)
    api, planner, quality = _services()
    start = prefs.get("start")
    if not start and location:
        start = {"name": None, "lat": location[0], "lon": location[1], "current": True}
    today = ctx.now().date()
    if not start and prefs["transport"] in ("walk", "bus"):
        date0 = today + datetime.timedelta(days=prefs.get("date_offset", 0))
        start = _auto_area(planner, quality, prefs, date0)
        if start:
            prefs["start"] = start
            prefs["auto_area"] = start["name"]
            prefs["auto_area_used"] = True
    days_out, used = [], list(prefs.get("used_ids", []))
    weather_all = []
    base_start = start
    centres, points = [], []
    for d in range(prefs.get("days", 1)):
        date = today + datetime.timedelta(days=prefs.get("date_offset", 0) + d)
        start_min = prefs["start_min"] if d == 0 else 10 * 60
        minutes = prefs["minutes"]
        times = ctx.prayer_times(date)
        weather = ctx.weather_for(date, start_min, start_min + minutes)
        start = base_start
        if d > 0 and centres and prefs.get("spread", "different") != "same":
            if True:
                moved = _auto_area(planner, quality, prefs, date, avoid=centres + ([(base_start["lat"], base_start["lon"])] if base_start else []))
                if moved:
                    start = dict(moved, moved=True)
                    prefs["_start_r"] = MOVED_START_KM
            prefs["_avoid"] = centres
            prefs["_avoid_pts"] = points
        plan, weekday, _ = _plan_one_day(planner, quality, prefs, date, start_min, minutes, start, used, weather, times)
        if start and prefs["transport"] in ("walk", "bus") and not start.get("moved") and (
                plan is None or _first_leg_km(plan, start) > START_RADIUS_KM[prefs["transport"]] * 1.4):
            moved = _auto_area(planner, quality, prefs, date, avoid=centres, near=(start["lat"], start["lon"]))
            if moved and _km((moved["lat"], moved["lon"]), (start["lat"], start["lon"])) > 0.3:
                trial, weekday, _ = _plan_one_day(planner, quality, prefs, date, start_min, minutes,
                                                  dict(moved, moved=True, from_name=start.get("name")), used, weather, times)
                if trial is not None:
                    plan, start = trial, dict(moved, moved=True, from_name=start.get("name"))
        prefs.pop("_avoid", None)
        prefs.pop("_avoid_pts", None)
        prefs.pop("_start_r", None)
        if plan is None:
            continue
        day = _compact_day(plan, planner, prefs, date, weekday, start)
        day["start_min"], day["minutes"] = start_min, minutes
        day["weather"] = weather
        day["rain_override"] = prefs.get("weather_override") == "rain"
        day["sunrise"], day["sunset"] = ctx.fmt_clock(times["sunrise"]), ctx.fmt_clock(times["maghrib"])
        day["prayer_minutes"] = times
        used.extend(s["place_id"] for s in day["stops"])
        points.extend((s["lat"], s["lon"]) for s in day["stops"])
        if day["stops"]:
            centres.append(_centroid([by_coords for by_coords in [_Pt(s["lat"], s["lon"]) for s in day["stops"]]]))
        days_out.append(day)
        weather_all.append(weather)
    return {"days": days_out, "transport": prefs["transport"], "budget": prefs["budget"],
            "moods": prefs.get("moods", []), "current": [0, 0]}


def _plan_span(day):
    stops = day.get("stops") or []
    end = _clock_to_min(stops[-1]["departure"]) if stops else None
    if end is None:
        return day.get("minutes", 0)
    start = day.get("start_min", end)
    if end < start:
        end += 1440
    return end - start


def _minutes_text(n, arabic=True):
    if not arabic:
        return f"{n} min"
    if n == 1:
        return "دقيقة"
    if n == 2:
        return "دقيقتين"
    if 3 <= n <= 10:
        return f"{n} دقايق"
    return f"{n} دقيقة"


def _fmt(hhmm, arabic):
    m = _clock_to_min(hhmm)
    return ctx.fmt_clock(m, arabic) if m is not None else ""


def _leg_icon(transport):
    return {"walk": "🚶", "car": "🚗", "taxi": "🚕", "bus": "🚌"}[transport]


def state_rain(day):
    return bool(day.get("rain_override"))


def _why(stop, day, arabic):
    m = _clock_to_min(stop["arrival"])
    if m is None:
        return ""
    times = day["prayer_minutes"]
    part = ctx.day_part(m, times)
    if part == "sunset" and m > times["maghrib"] + 5:
        part = "evening"
    cat = stop["category"]
    month = datetime.date.fromisoformat(day["date"]).month
    w = (day.get("weather") or {}).get("condition")
    first_indoor = next((s for s in day["stops"] if s["category"] in ctx.INDOOR), None)
    if w == "rain" and cat in ctx.INDOOR and first_indoor is stop:
        return " — مكان مسكّر ودافي ☔" if arabic else " — indoors, good for rain ☔"
    if w == "hot" and cat in ctx.WATER:
        return " — بترد فيه من الشوب 💦" if arabic else " — cool off from the heat 💦"
    if cat == "مطاعم" and (12 * 60 + 30 <= m <= 15 * 60 or 19 * 60 <= m <= 21 * 60 + 30):
        return " — وقت الأكل 🍽️" if arabic else " — meal time 🍽️"
    if w == "rain" or state_rain(day):
        return ""
    note = ctx.period_note(part, month, cat, arabic)
    return f" — {note}" if note else ""


def _keycap(i):
    return f"{i}️⃣" if 1 <= i <= 9 else f"{i}."


def _slot(arrival, departure, arabic):
    a, d = _clock_to_min(arrival), _clock_to_min(departure)
    if a is None or d is None:
        return ""
    fa, fd = ctx.fmt_clock(a, arabic), ctx.fmt_clock(d, arabic)
    if fa.split(" ")[1] == fd.split(" ")[1]:
        return f"{fa.split(' ')[0]}–{fd}"
    return f"{fa}–{fd}"


RULE = "━━━━━━━━━━━━━━"


def _filler_note(plan, prefs, arabic):
    weights = prefs.get("weights") or {}
    moods = plan.get("moods") or []
    if not weights or not moods or len(plan["days"]) != 1:
        return ""
    stops = plan["days"][0]["stops"]
    fillers = [s for s in stops if weights.get(s["category"], 0) < 0.5]
    if not stops or len(fillers) * 2 < len(stops) or (len(stops) == 1 and not fillers):
        return ""
    mood_txt = " و".join(MOOD_LABEL_AR[m] for m in moods) if arabic else " & ".join(MOOD_LABEL_EN[m] for m in moods)
    cats = []
    for s in fillers:
        c = s["category"] if arabic else CATEGORY_EN.get(s["category"], s["category"])
        if c not in cats:
            cats.append(c)
    where = {"walk": "على مسافة مشي", "bus": "على خط قريب"}.get(prefs.get("transport"), "بهالمنطقة")
    if arabic:
        return f"ℹ️ أماكن {mood_txt} {where} قليلة بهالوقت، فكمّلت ب{' و'.join(cats)} حواليها."
    return f"ℹ️ Few {mood_txt} places nearby at this time, so I filled in with {', '.join(cats)}."


def render_plan(state, arabic=True, intro=None):
    plan = state["plan"]
    prefs = state["prefs"]
    lines = []
    if intro:
        lines += [intro, ""]
    if not plan["days"]:
        return ("ما لقيت أماكن مفتوحة بتناسب طلبك بهالوقت 😕 جرّب وقت ثاني أو مزاج أوسع." if arabic else
                "I couldn't find open places that fit this request; try another time or a broader mood.")
    moods = [(MOOD_LABEL_AR if arabic else MOOD_LABEL_EN)[m] for m in plan.get("moods", [])]
    span_min = _plan_span(plan["days"][0]) if len(plan["days"]) == 1 else prefs["minutes"]
    hours = max(0.5, round(span_min / 60 * 2) / 2)
    if arabic:
        hours_txt = {1: "ساعة", 2: "ساعتين"}.get(hours) or (f"{int(hours)} ساعات" if hours == int(hours) and hours <= 10
                                                          else f"{hours:g} ساعة")
        lines.append(f"🗺️ {'رحلتك بالأماكن اللي اخترتها' if plan.get('chosen') else ' · '.join(moods) if moods else 'أحلى الأماكن'}")
        meta = f"{transport_label(prefs, True)} · 💰 {_budget_label(prefs, True)}"
        if len(plan["days"]) == 1:
            meta += f" · ⏱️ حوالي {hours_txt}"
    else:
        lines.append(f"🗺️ {'Your trip, with the places you picked' if plan.get('chosen') else ' · '.join(moods) if moods else 'Top places'}")
        meta = f"{transport_label(prefs, False)} · 💰 {_budget_label(prefs, False)}"
        if len(plan["days"]) == 1:
            meta += f" · ⏱️ about {hours:g} hours"
    lines.append(meta)
    filler_note = _filler_note(plan, prefs, arabic)
    if filler_note:
        lines.append(filler_note)
    from trip_planner.hours import WEEKDAY_AR
    used_texts = set()
    for di, day in enumerate(plan["days"]):
        date = datetime.date.fromisoformat(day["date"])
        today = ctx.now().date()
        multi = len(plan["days"]) > 1
        if arabic:
            when = "اليوم" if date == today else "بكرا" if date == today + datetime.timedelta(days=1) else ""
            label = f"{when}، " if when else ""
            lines.append(("\n" if multi else "") + f"📅 {('اليوم ' + str(di + 1) + ': ') if multi else ''}{label}{WEEKDAY_AR[day['weekday']]} {date.day}/{date.month}")
        else:
            lines.append(("\n" if multi else "") + f"📅 {('Day ' + str(di + 1) + ': ') if multi else ''}{day['weekday'].title()} {date.day}/{date.month}")
        wt = ctx.weather_text(day.get("weather"), arabic)
        if prefs.get("weather_override") == "rain":
            wt = "مطر 🌧️ — ركّزت على أماكن داخلية" if arabic else "rain 🌧️ — focusing on indoor places"
        elif prefs.get("indoor") and wt:
            wt = wt.split(" — ")[0] + (" — ركّزت على أماكن داخلية زي ما طلبت" if arabic else " — indoor places, as you asked")
        if wt and not prefs.get("indoor") and (day.get("weather") or {}).get("condition") == "cold" and any(
                s["category"] in ctx.OUTDOOR for s in day["stops"]):
            wt = wt.split(" — ")[0] + (" — برد، فخليت الأماكن المفتوحة لأدفى وقت بالنهار والباقي داخلي" if arabic else
                                        " — cold, so outdoor stops are at the warmest hours and the rest indoors")
        if wt:
            lines.append("🌦️ " + wt)
        start_txt = ctx.fmt_clock(day["start_min"], arabic)
        if day.get("start") and day["start"].get("name"):
            extra = ""
            if day["start"].get("moved") and di > 0:
                extra = " 🆕 منطقة جديدة" if arabic else " 🆕 new area"
                if (prefs.get("start") or {}).get("hotel"):
                    extra += "، مشوار قصير بالتكسي من فندقك" if arabic else ", a short taxi ride from your hotel"
            elif day["start"].get("moved") and day["start"].get("from_name"):
                extra = (f"\n   (حوالين {day['start']['from_name']} ما في أماكن كفاية على مسافة مشي، فبلّشتها من هون، مشوار تكسي قصير)"
                         if arabic else f"\n   (not enough walkable places around {day['start']['from_name']}, so it starts here, a short taxi ride away)")
            lines.append(f"📍 البداية من {day['start']['name']}، {start_txt}{extra}" if arabic
                         else f"📍 Start: {day['start']['name']}, {start_txt}{extra}")
        elif day.get("start") and day["start"].get("current"):
            lines.append(f"📍 البداية من موقعك، {start_txt}" if arabic else f"📍 Start: your location, {start_txt}")
        else:
            lines.append(f"📍 البداية من أول مكان بالخطة، {start_txt}" if arabic else f"📍 Start: at the first stop, {start_txt}")
        lines.append(RULE)
        notes = _day_prayers(day, prefs["transport"])
        for i, st in enumerate(day["stops"], 1):
            if i > 1:
                lines.append("")
            if st["travel_minutes"] is not None:
                dist = f" · {st['distance_km']:g} كم" if arabic else f" · {st['distance_km']:g} km"
                lines.append(f"   ⬇️ {_leg_icon(st.get('leg_mode') or prefs['transport'])} {_minutes_text(st['travel_minutes'], arabic)}{dist if st['distance_km'] else ''}")
            name = st["name"] if arabic else (st["name_en"] or st["name"])
            rating = f" ⭐{st['rating']}" if st.get("rating") else ""
            mark = "✅ " if st.get("status") == "done" else ""
            cat_txt = st["category"] if arabic else CATEGORY_EN.get(st["category"], st["category"])
            lines.append(f"{_keycap(i)} {mark}{name}{rating}")
            slot = _slot(st["arrival"], st["departure"], arabic) if st["arrival"] else ""
            lines.append(f"   🕒 {slot} · {cat_txt}" if slot else f"   {cat_txt}")
            why = _why(st, day, arabic).replace(" — ", "", 1).strip()
            if why:
                lines.append(f"   {why}")
            for note in notes:
                if note["stop_index"] == i - 1:
                    lines.append(_prayer_text(note, arabic, used_texts))
        lines.append(RULE)
        c = day["cost"]
        span = _plan_span(day)
        if day["stops"] and day.get("minutes") and span < day["minutes"] - 75 and not plan.get("chosen"):
            end_txt = _fmt(day["stops"][-1]["departure"], arabic)
            lines.append((f"⏳ الخطة بتخلص الساعة {end_txt}، لأنه ما في أماكن قريبة ثانية بتناسبك بهالوقت. "
                          "بدك تكمّل؟ احكيلي «ضيفلي مكان»." if arabic else
                          f"⏳ The plan ends at {end_txt}, earlier than your time window; say \"add a place\" to extend it."))
        if arabic:
            parts = []
            if c["entry_fees_jod"]:
                parts.append(f"دخول {c['entry_fees_jod']:g}")
            if c["food_and_activities_jod"]:
                parts.append(f"أكل وأنشطة {c['food_and_activities_jod']:g}")
            if c["transport_jod"]:
                parts.append(f"مواصلات {c['transport_jod']:g}")
            detail = f" ({'، '.join(parts)})" if parts else ""
            if c["total_jod"] < 0.5:
                lines.append("💰 التكلفة: شبه ببلاش 🎉")
            else:
                lines.append(f"💰 التكلفة: حوالي {c['total_jod']:g} د.أ للشخص{detail}")
            limit = _budget_limit(prefs)
            if limit and c["total_jod"] >= limit and any(s.get("status") != "done" for s in day["stops"]):
                lines.append("   " + _over_budget_hint(day, limit))
            lines.append(f"🧭 المسار كامل على خرائط Google:\n{day['route_url']}")
            if prefs["transport"] == "bus":
                lines.append("🚌 للباصات افتح رابط كل مرحلة لحال عشان يطلعلك خط الباص:")
                for st in day["stops"]:
                    lines.append(f"   • {st['name']}: {st['directions_url']}")
        else:
            lines.append(f"💰 Cost: about {c['total_jod']:g} JOD per person, excluding shopping")
            limit = _budget_limit(prefs)
            if limit and c["total_jod"] >= limit and any(s.get("status") != "done" for s in day["stops"]):
                lines.append("   " + _over_budget_hint(day, limit, arabic=False))
            lines.append(f"🧭 Full route on Google Maps:\n{day['route_url']}")
            if prefs["transport"] == "bus":
                for st in day["stops"]:
                    lines.append(f"   • {st['name_en'] or st['name']}: {st['directions_url']}")
    if plan.get("chosen"):
        pass
    elif arabic:
        lines.append("\n💬 وإنت ماشي احكيلي: «لقيته مسكّر» · «غيّر رقم 2» · «خطة ثانية» · «صارت تشتي» · «خلصت»")
    else:
        lines.append("\n💬 On the way, say: \"it's closed\" · \"change number 2\" · \"another plan\" · \"it's raining\" · \"done\"")
    return "\n".join(lines)


PRAYER_NEAR_BEFORE = 20
PRAYER_NEAR_AFTER = 15


def prayer_nudge(coords, arabic=True, current=None, planner=None):
    current = current or ctx.now()
    minute = current.hour * 60 + current.minute
    times = ctx.prayer_times(current.date())
    near = [(k, t) for k, t in times.items() if k != "sunrise" and -PRAYER_NEAR_AFTER <= t - minute <= PRAYER_NEAR_BEFORE]
    if not near or not coords:
        return None
    key, t = near[0]
    if planner is None:
        _, planner, _ = _services()
    mosques = [p for p in planner.dataset if "مساجد و اماكن دينية" in p.categories]
    if not mosques:
        return None
    best = min(mosques, key=lambda p: _km(coords, p.coords))
    km = round(_km(coords, best.coords), 1)
    name = (ctx.PRAYER_NAMES_AR if arabic else ctx.PRAYER_NAMES_EN)[key]
    url = _maps_url(None, [{"lat": best.latitude, "lon": best.longitude, "place_id": best.place_id}], "car", single_leg=True)
    if arabic:
        when = "قرّب" if t >= minute else "أذّن قبل شوي"
        faith = _faith_line({"prayers": [key], "prayer_minutes": [t], "mosque": best.name_ar, "far": km > 1.5}).replace("\n      ", "\n")
        return {"text": f"🕌 بالمناسبة، {name} {when} ({ctx.fmt_clock(t)}). أقرب مسجد: {best.name_ar} (حوالي {km} كم): {url}{faith}",
                "mosque": best.name_ar, "prayer": key}
    return {"text": f"🕌 By the way, {name} is around {ctx.fmt_clock(t, False)}. Nearest mosque: {best.name_en or best.name_ar} (~{km} km): {url}",
            "mosque": best.name_ar, "prayer": key}


PRAYER_KEYS = ("fajr", "dhuhr", "asr", "maghrib", "isha")
WALK_TO_MOSQUE_MAX_MIN = 12
PRAYER_MOSQUE_MAX_KM = {"walk": 1.5, "bus": 3.0, "car": 4.0, "taxi": 4.0}


def _mosques(planner):
    return [p for p in planner.dataset if "مساجد و اماكن دينية" in p.categories and MOSQUE_RE.search(
        _n(p.name_ar or "") + " " + (p.name_en or "").lower())] or \
        [p for p in planner.dataset if "مساجد و اماكن دينية" in p.categories]


def prayer_stops(day, transport="car", planner=None):
    stops = day.get("stops") or []
    times = day.get("prayer_minutes") or ctx.prayer_times(datetime.date.fromisoformat(day["date"]))
    if not stops:
        return []
    start = day["start_min"]
    end = _clock_to_min(stops[-1]["departure"])
    if end is None:
        return []
    if end < start:
        end += 1440
    if planner is None:
        _, planner, _ = _services()
    mosques = _mosques(planner)
    if not mosques:
        return []
    limit = PRAYER_MOSQUE_MAX_KM.get(transport, 4.0)
    out = []
    for key in PRAYER_KEYS:
        t = times[key]
        if not start <= t <= end:
            continue
        idx, during = len(stops) - 1, True
        for i, st in enumerate(stops):
            a, d = _clock_to_min(st["arrival"]), _clock_to_min(st["departure"])
            if a is None or d is None:
                continue
            if t < a:
                idx, during = i, False
                break
            if t <= d:
                idx, during = i, True
                break
        st = stops[idx]
        here = (st["lat"], st["lon"])
        if (st.get("category") == "مساجد و اماكن دينية" and MOSQUE_RE.search(_n(st["name"]))):
            continue
        best = min(mosques, key=lambda p: _km(here, p.coords))
        km = round(_km(here, best.coords), 1)
        walk_min = max(1, int(round(km * 1.3 / 4.5 * 60)))
        if km > limit or (transport == "walk" and walk_min > WALK_TO_MOSQUE_MAX_MIN) or (
                st.get("category") == "مولات" and walk_min > 10):
            if st.get("category") == "مولات":
                out.append({"prayers": [key], "times": [ctx.fmt_clock(t)], "prayer_minutes": [t], "minute": t,
                            "stop_index": idx, "during": during, "mosque": None, "mosque_en": None, "place_id": None,
                            "in_mall": st["name"], "in_mall_en": st.get("name_en") or st["name"],
                            "distance_km": 0, "mode": "walk", "minutes": 0, "url": None})
                continue
        on_foot = transport == "walk" or walk_min <= 10 or (transport == "bus" and walk_min <= WALK_TO_MOSQUE_MAX_MIN)
        mode = "walk" if on_foot else transport
        minutes = walk_min if on_foot else (max(8, int(round(km * 1.4 / 16 * 60 + 12))) if transport == "bus" else
                                            max(3, int(round(km * 1.4 / 28 * 60 + 3))))
        out.append({"prayers": [key], "times": [ctx.fmt_clock(t)], "prayer_minutes": [t], "minute": t, "stop_index": idx, "during": during,
                    "mosque": best.name_ar, "mosque_en": best.name_en or best.name_ar,
                    "place_id": best.place_id, "stop_xy": [st["lat"], st["lon"]], "mosque_xy": [best.latitude, best.longitude],
                    "distance_km": km, "mode": mode, "minutes": minutes,
                    "far": km > limit or (transport == "walk" and walk_min > WALK_TO_MOSQUE_MAX_MIN),
                    "url": _maps_url(None, [{"lat": best.latitude, "lon": best.longitude, "place_id": best.place_id}],
                                     mode, single_leg=True)})
    return _merge_prayers(out)


def _join(a, b):
    a["prayers"] += b["prayers"]
    a["times"] += b["times"]
    a["prayer_minutes"] += b["prayer_minutes"]


def _merge_prayers(notes):
    merged = []
    for n in notes:
        if merged and merged[-1]["stop_index"] == n["stop_index"]:
            _join(merged[-1], n)
            continue
        merged.append(n)
    for n in merged:
        n["prayer"] = n["prayers"][0]
        n["time"] = n["times"][0]
        n.pop("stop_xy", None)
        n.pop("mosque_xy", None)
    return merged


MODE_AR = {"walk": "مشي", "car": "بالسيارة", "taxi": "بالتكسي", "bus": "بالباص"}
MODE_EN = {"walk": "walk", "car": "drive", "taxi": "taxi ride", "bus": "bus ride"}


FAITH_TEXTS = [
    {"id": "nisa103", "kind": "ayah", "text": "﴿إِنَّ الصَّلَاةَ كَانَتْ عَلَى الْمُؤْمِنِينَ كِتَابًا مَّوْقُوتًا﴾",
     "source": "النساء: 103", "note": "للصلاة وقت محدد، فلا تخلّي المشوار يفوّتها عليك."},
    {"id": "baqara43", "kind": "ayah", "text": "﴿وَأَقِيمُوا الصَّلَاةَ وَآتُوا الزَّكَاةَ وَارْكَعُوا مَعَ الرَّاكِعِينَ﴾",
     "source": "البقرة: 43", "note": "دعوة للصلاة مع الجماعة."},
    {"id": "tawba18", "kind": "ayah", "text": "﴿إِنَّمَا يَعْمُرُ مَسَاجِدَ اللَّهِ مَنْ آمَنَ بِاللَّهِ وَالْيَوْمِ الْآخِرِ﴾",
     "source": "التوبة: 18", "note": "اللي بيعمّروا المساجد بالصلاة فيها هم أهل الإيمان."},
    {"id": "taha14", "kind": "ayah", "text": "﴿وَأَقِمِ الصَّلَاةَ لِذِكْرِي﴾",
     "source": "طه: 14", "note": "الصلاة ذكرٌ لله."},
    {"id": "yasin12", "kind": "ayah", "far": True, "text": "﴿وَنَكْتُبُ مَا قَدَّمُوا وَآثَارَهُمْ﴾",
     "source": "يس: 12", "note": "فسّر المفسرون «آثارهم» بخطاهم إلى المساجد، يعني خطواتك للمسجد مكتوبة إلك."},
    {"id": "jamaa27", "kind": "hadith", "text": "«صلاةُ الجماعةِ أفضلُ من صلاةِ الفذِّ بسبعٍ وعشرين درجة»",
     "source": "البخاري 645، مسلم 650", "note": "صلاتك مع الجماعة أجرها أضعاف صلاتك لحالك."},
    {"id": "ghada", "kind": "hadith", "text": "«من غدا إلى المسجد أو راح، أعدَّ اللهُ له نُزُلَه من الجنة كلما غدا أو راح»",
     "source": "البخاري 662، مسلم 669", "note": "كل مشوار للمسجد إلك فيه ضيافة بالجنة."},
    {"id": "abaduhum", "kind": "hadith", "far": True, "text": "«إنَّ أعظمَ الناسِ أجرًا في الصلاة أبعدُهم فأبعدُهم ممشى»",
     "source": "البخاري 651، مسلم 662", "note": "كل ما بعد المسجد، زاد أجر مشيك إله."},
    {"id": "khutwatah", "kind": "hadith",
     "text": "«من تطهَّر في بيته ثم مشى إلى بيتٍ من بيوت الله ليقضيَ فريضةً من فرائض الله، كانت خطوتاه إحداهما تحطُّ خطيئة والأخرى ترفعُ درجة»",
     "source": "مسلم 666", "note": "كل خطوة للمسجد بتمحي خطيئة وبترفع درجة."},
    {"id": "ahabb", "kind": "hadith", "text": "«أحبُّ البلادِ إلى اللهِ مساجدُها»",
     "source": "مسلم 671", "note": "أحب الأماكن لله هي المساجد."},
    {"id": "mashshain", "kind": "hadith", "dark": True,
     "text": "«بشِّرِ المشَّائين في الظُّلَمِ إلى المساجدِ بالنورِ التامِّ يومَ القيامة»",
     "source": "أبو داود 561، الترمذي 223، وصححه الألباني",
     "note": "اللي بيمشي للمسجد بالعتمة إله نور كامل يوم القيامة."},
]
DARK_PRAYERS = {"fajr", "isha"}


def _pick_faith(note, used):
    if not FAITH_TEXTS or os.environ.get("DALEELAK_FAITH_TEXTS", "1") == "0":
        return None
    used = used if used is not None else set()
    far = bool(note.get("far"))
    dark = bool(set(note.get("prayers") or []) & DARK_PRAYERS)
    fresh = [t for t in FAITH_TEXTS if t.get("id", t["text"]) not in used]
    pools = []
    if dark:
        pools.append([t for t in fresh if t.get("dark")])
    if far:
        pools.append([t for t in fresh if t.get("far")])
    pools.append([t for t in fresh if not t.get("far") and not t.get("dark")])
    pools.append(fresh)
    pools.append(list(FAITH_TEXTS))
    pool = next(p for p in pools if p)
    pick = pool[(sum(note.get("prayer_minutes") or [0]) + len(note.get("mosque") or "")) % len(pool)]
    used.add(pick.get("id", pick["text"]))
    return pick


def _faith_line(note, used=None):
    pick = _pick_faith(note, used)
    if not pick:
        return ""
    out = f"\n      📖 {pick['text']} ({pick['source']})"
    if pick.get("note"):
        out += f"\n      💡 {pick['note']}"
    return out


def _prayer_text(note, arabic, used=None):
    pairs = list(zip(note["prayers"], note["times"]))
    if note.get("in_mall"):
        if arabic:
            names = " و".join(f"{ctx.PRAYER_NAMES_AR[k]} {t}" for k, t in pairs)
            where = f"وإنت بـ{note['in_mall']}" if note.get("during", True) else f"وإنت بالطريق لـ{note['in_mall']}"
            return (f"   🕌 بأذّن {names} {where}\n"
                    f"      المولات عادةً فيها مصلّى، اسأل عنه هناك." + _faith_line(note, used))
        names = " and ".join(f"{ctx.PRAYER_NAMES_EN[k]} at {ctx.fmt_clock(m, False)}" for k, m in
                             zip(note["prayers"], note["prayer_minutes"]))
        where = "while you're at" if note.get("during", True) else "on your way to"
        return f"   🕌 {names} {where} {note['in_mall_en']}; malls usually have a prayer room."
    if arabic:
        names = [ctx.PRAYER_NAMES_AR[k] for k, _ in pairs]
        how = f"{_minutes_text(note['minutes'])} {MODE_AR[note['mode']]}"
        if len(pairs) == 1:
            head = f"الساعة {pairs[0][1]} بأذّن {names[0]}" + ("" if note.get("during", True) else " وإنت بالطريق لهون")
        else:
            head = "بأذّن " + " و".join(f"{ctx.PRAYER_NAMES_AR[k]} {t}" for k, t in pairs)
        if note.get("far"):
            body = (f"      أقرب مسجد عنا هو {note['mosque']} ({how}).\n"
                    f"      إذا ما لقيت مصلّى أقرب، روح عليه، كل خطوة إلها أجر 🤍")
        else:
            near = "قريب منك" if note["mode"] == "walk" or note["minutes"] <= 12 else "أقرب مسجد عليك"
            body = f"      بنصحك تصلي ب{note['mosque']}، {near} ({how})"
        hint = f"\n      🔗 بدك موقعه؟ احكيلي «موقع {note['mosque']}»"
        return f"   🕌 {head}\n{body}{hint}" + _faith_line(note, used)
    how = f"{note['minutes']} min {MODE_EN[note['mode']]}"
    head = " and ".join(f"{ctx.PRAYER_NAMES_EN[k]} at {ctx.fmt_clock(m, False)}" for k, m in
                        zip(note["prayers"], note["prayer_minutes"]))
    if note.get("far"):
        return (f"   🕌 {head}\n      Nearest mosque we know: {note['mosque_en']} ({how}). "
                f"If there's no closer prayer room, it's worth the walk.\n"
                f"      🔗 Say \"location of {note['mosque_en']}\" for the map link")
    near = "is close by" if note["mode"] == "walk" or note["minutes"] <= 12 else "is the nearest mosque"
    return (f"   🕌 {head}\n      {note['mosque_en']} {near} ({how})\n"
            f"      🔗 Say \"location of {note['mosque_en']}\" for the map link")


def _day_prayers(day, transport):
    if os.environ.get("DALEELAK_PRAYER_NUDGE", "1") == "0":
        return []
    try:
        return prayer_stops(day, transport)
    except Exception:
        return []


def _payload(state, question=None, quick=None):
    plan = state.get("plan")
    out = {"stage": state.get("stage"), "question": question, "quick_replies": quick or [],
           "prefs": {k: v for k, v in state.get("prefs", {}).items() if k in
                     ("moods", "minutes", "start_min", "date_offset", "days", "transport", "budget", "budget_amount", "start",
                      "walk_short", "spread", "extra_cats", "weights", "indoor", "weather_override")}}
    if plan:
        out["plan"] = {"days": [dict({k: v for k, v in d.items() if k != "prayer_minutes"},
                                     prayer_stops=_day_prayers(d, plan["transport"])) for d in plan["days"]],
                       "transport": plan["transport"], "current": plan.get("current")}
        out["maps_url"] = plan["days"][0]["route_url"] if plan["days"] else None
    return out


def _names(state):
    plan = state.get("plan") or {}
    return [s["name"] for d in plan.get("days", []) for s in d["stops"] if s.get("name")]


_QUESTION_HELP = {
    "order": ("بسألك عن نوع أول مكان بدك تروحله، مثلاً مكان أثري أو مطعم أو مسجد. بعطيك 5 أماكن منه تختار واحد، "
              "ولما تخلص منه بتختار النوع الجاي، أو احكيلي «اختارلي» 🙂\n",
              "I'm asking what kind of place you want to go to first, e.g. a historic site, a restaurant or a mosque. "
              "I'll give you 5 to pick from, and when you're done there you choose the next kind, or say \"you choose\" 🙂\n"),
    "mood": ("بسألك عن نوع الأماكن اللي بتحبها اليوم عشان أختارلك على ذوقك، مثلاً طبيعة أو أكل وسهر أو تراث. "
             "بتقدر تختار أكثر من وحدة، أو تحكيلي «اختارلي» 🙂\n",
             "I'm asking what kind of places you feel like today, e.g. nature, food or heritage. "
             "Pick one or more, or say \"surprise me\" 🙂\n"),
    "time": ("بدي أعرف قديش وقت عندك وإمتى بدك تبلش عشان أرتب الأوقات، مثلاً «من 4 لـ 9» أو «يوم كامل بكرا».\n",
             "I need how long you have and when you start, e.g. \"from 4 to 9\" or \"full day tomorrow\".\n"),
    "transport": ("بدي أعرف كيف رح تتنقل عشان أرتب المسافات بين الأماكن على قدّها.\n",
                  "I need to know how you'll get around so the distances fit.\n"),
    "budget": ("بدي أعرف قديش حابب تصرف للشخص تقريباً، «اقتصادي» يعني أقل من 10 د.أ.\n",
               "Roughly how much per person? \"Budget\" means under 10 JOD.\n"),
    "area": ("بدي أعرف من وين بتبلش عشان أبدأ الخطة من عندك، أو احكيلي «اختارلي».\n",
             "I need your starting point so the plan starts near you, or say \"pick for me\".\n"),
    "hotel": ("بدي أعرف منطقة فندقك عشان أبدأ الخطة من عنده.\n",
              "I need your hotel's area so the plan starts there.\n"),
    "spread": ("إذا الرحلة أكثر من يوم، بقدر كل يوم أوديك على منطقة جديدة أو نضل بنفس المنطقة.\n",
               "For a multi-day trip, each day can be a new area or the same one.\n"),
}


KEYCAPS = ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣")
OPTIONS_ASK_RE = re.compile(r"(?<!\w)(?:ال)?(?:خيارات|خيار|اختيارات|الاختيارات|options?|choices?)(?!\w)")


def options_in_text():
    return os.environ.get("DALEELAK_OPTIONS_IN_TEXT", "on").strip().lower() not in ("0", "off", "false", "no")


def _options_block(key, quick, arabic):
    lines = [f"{KEYCAPS[i]} {q}" for i, q in enumerate(quick[:len(KEYCAPS)])]
    if arabic:
        tail = ("اكتب رقم أو أكثر (مثلاً: 1 و 3)، أو جاوب بطريقتك." if key == "mood"
                else "اكتب رقم الخيار، أو جاوب بطريقتك.")
    else:
        tail = ("Type one or more numbers (e.g. 1 and 3), or answer in your own words." if key == "mood"
                else "Type the option number, or answer in your own words.")
    return "\n" + "\n".join(lines) + "\n" + tail


def _ask(state, key, arabic, prefix="", force_options=False):
    text, quick = _questions(arabic, state.get("prefs") if key == "order" else None)[key]
    if key == "order" and not quick:
        prefs = state["prefs"]
        where = (prefs.get("start") or {}).get("name") or ("موقعك" if arabic else "your location")
        prefs["answered"] = [k for k in prefs.get("answered", []) if k != "area"]
        prefs.pop("start", None)
        prefs.pop("use_current_location", None)
        prefs["location"] = None
        return _ask(state, "area", arabic, prefix + (
            f"ما لقيت أماكن مفتوحة قريبة من {where} بالوقت وطريقة التنقل اللي اخترتها 😕 "
            "اختار منطقة ثانية، أو اكتب «خططلي رحلة» عشان نغيّر الوقت.\n" if arabic else
            f"I couldn't find open places near {where} for that time and way of getting around 😕 "
            "Pick another area, or say \"plan a trip\" to change the time.\n"))
    state["stage"] = "asking"
    state["asked"] = key
    if quick and (force_options or options_in_text()):
        text += _options_block(key, quick, arabic)
    return (prefix + text), _payload(state, key, quick), []


_GOT_LABEL_AR = {"order": "أول مكان", "mood": "المزاج", "time": "الوقت", "transport": "طريقة التنقل", "area": "نقطة البداية", "hotel": "الفندق"}
_GOT_LABEL_EN = {"order": "the first place", "mood": "your mood", "time": "the time", "transport": "how you'll get around", "area": "the start point",
                 "hotel": "the hotel"}


def _saved_prefix(prefs, keys, arabic):
    parts = []
    for k in keys:
        if k == "budget":
            parts.append(("الميزانية " if arabic else "your budget ") + f"({_budget_label(prefs, arabic)})")
        elif k in _GOT_LABEL_AR:
            parts.append(_GOT_LABEL_AR[k] if arabic else _GOT_LABEL_EN[k])
    if not parts:
        return "تمام، سجلتها 👍 " if arabic else "Got it 👍 "
    return (f"تمام، سجلت {' و'.join(parts)} 👍 " if arabic else f"Got it, saved {' and '.join(parts)} 👍 ")


RELAX_STEPS = [
    ("excluded", "رجّعت أماكن من الخطة القديمة", "allowed places from the earlier plan again"),
    ("radius", "وسّعت المسافة شوي", "widened the distance a bit"),
    ("mood", "وسّعت المزاج لأحلى الأماكن حواليك", "broadened the mood to the best places nearby"),
    ("budget", "طلّعتها من حدود الميزانية شوي", "stretched the budget a little"),
]


def _relax(prefs, step):
    if step == "excluded":
        prefs["excluded"] = []
    elif step == "radius":
        prefs["radius_factor"] = max(prefs.get("radius_factor", 1.0), 1.0) * 1.6
        prefs.pop("n_override", None)
    elif step == "mood":
        prefs["moods"], prefs["weights"], prefs["extra_cats"] = [], {}, []
        prefs["indoor"] = False
    elif step == "budget":
        prefs["budget"] = {"low": "mid", "mid": "high"}.get(prefs.get("budget"), prefs.get("budget"))
        prefs.pop("budget_amount", None)


RELAX_KEYS = ("radius_factor", "moods", "weights", "extra_cats", "indoor", "budget", "budget_amount")


def _undo_relax(prefs):
    saved = prefs.pop("_pre_relax", None)
    if not saved:
        return
    relaxed = saved.pop("_after", {})
    for k, v in saved.items():
        if prefs.get(k) == relaxed.get(k):
            if v is None:
                prefs.pop(k, None)
            else:
                prefs[k] = v


def _relaxed_plan(prefs, location):
    done_ar, done_en = [], []
    plan = {"days": []}
    before = {k: copy.deepcopy(prefs.get(k)) for k in RELAX_KEYS}
    for step, ar, en in RELAX_STEPS:
        _relax(prefs, step)
        done_ar.append(ar)
        done_en.append(en)
        plan = build_plan(prefs, location)
        if plan["days"]:
            prefs["_pre_relax"] = dict(before, _after={k: copy.deepcopy(prefs.get(k)) for k in RELAX_KEYS})
            return plan, ("، و".join(done_ar), ", ".join(done_en))
    return plan, None


def _finish(state, arabic, location, intro=None):
    location = location or state["prefs"].get("location")
    if state["prefs"].get("steps") and state["prefs"].get("days", 1) == 1 and not state.get("plan"):
        import trip_steps
        state.pop("asked", None)
        return trip_steps.begin(state, arabic, location)
    _undo_relax(state["prefs"])
    try:
        plan = build_plan(state["prefs"], location)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(f"trip plan failed: {exc!r}", exc_info=True)
        state["stage"] = "cancelled"
        return (("صار خلل وأنا برتّب الخطة 😕 جرّب مرة ثانية بوقت أو مزاج مختلف، مثلاً: «خططلي رحلة بكرا الصبح»." if arabic else
                 "Something went wrong while building the plan. Please try again with another time or mood."),
                _payload(state), [])
    relaxed = None
    if not plan["days"]:
        plan, relaxed = _relaxed_plan(state["prefs"], location)
    shifted = state["prefs"].pop("shifted", None)
    if shifted and intro is None:
        intro = ({"late": "الوقت متأخر هلأ وأغلب الأماكن مسكّرة 🌙 فرتبتلك الخطة لبكرا الصبح 👇",
                  "early": "لسا بدري والأماكن مش فاتحة 🌄 فرتبتلك الخطة تبلش الساعة 9 الصبح 👇",
                  "tomorrow": "الوقت اللي طلبته راح لليوم، فرتبتلك نفس الوقت بكرا 👇"}[shifted] if arabic else
                 {"late": "It's late and most places are closed 🌙 so here's a plan for tomorrow morning 👇",
                  "early": "It's still early and places aren't open yet 🌄 so the plan starts at 9 AM 👇",
                  "tomorrow": "That time has passed today, so here's the same time tomorrow 👇"}[shifted])
    state["plan"] = plan
    state["stage"] = "planned"
    state.pop("asked", None)
    auto = state["prefs"].pop("auto_area", None)
    if relaxed and plan["days"]:
        note = (f"ما لقيت أماكن بالشروط بالزبط، فـ{relaxed[0]} 👇" if arabic else f"Nothing matched exactly, so I {relaxed[1]} 👇")
        intro = (intro.rstrip(" 👇") + "\n" + note) if intro else note
    if auto:
        no_loc = state["prefs"].get("use_current_location") and not location
        walk = state["prefs"].get("transport") == "walk"
        if arabic:
            why = "فيها أكثر أماكن قريبة من بعض بتناسب مزاجك" + (" وبتنمشى" if walk else "")
            note = (f"ما وصلني موقعك 📍 فاخترتلك {auto} لأنه {why}." if no_loc else f"اخترتلك {auto} 📍 لأنه {why}.")
        else:
            why = "it has the most nearby places that match your mood" + (" within walking distance" if walk else "")
            note = (f"I couldn't get your location 📍 so I picked {auto} because {why}." if no_loc else f"I picked {auto} 📍 because {why}.")
        intro = (intro.rstrip(" 👇") + "\n" + note + " 👇") if intro else (note + (" هاي خطتك 👇" if arabic else " Here is your plan 👇"))
    if intro is None:
        intro = "تمام، هاي خطتك 👇" if arabic else "Done, here is your plan 👇"
    text = render_plan(state, arabic, intro)
    payload = _payload(state)
    day0 = plan["days"][0] if plan["days"] else None
    if day0 and day0["date"] == ctx.now().date().isoformat() and day0["start_min"] <= ctx.now().hour * 60 + ctx.now().minute + 30:
        anchor = (day0["start"]["lat"], day0["start"]["lon"]) if day0.get("start") else (day0["stops"][0]["lat"], day0["stops"][0]["lon"])
        try:
            nudge = prayer_nudge(anchor, arabic)
        except Exception:
            nudge = None
        shown = {n["prayer"] for n in (payload.get("plan") or {}).get("days", [{}])[0].get("prayer_stops", [])}
        if nudge and nudge["prayer"] not in shown:
            text += "\n\n" + nudge["text"]
            payload["prayer_nudge"] = nudge
    return text, payload, _names(state)


def start(message, arabic=True, category_finder=None, location=None):
    norm = _n(message)
    state = {"stage": "asking", "prefs": {"answered": []}, "retries": 0}
    prefs = state["prefs"]
    import trip_steps
    prefs["steps"] = trip_steps.enabled() and not _has_sub(norm, QUICK_WORDS)
    _apply_answers(prefs, message, norm, category_finder)
    if "time" in prefs["answered"] and not (set(parse_time(norm)) - {"date_offset", "days"} or "days" in prefs):
        prefs["answered"].remove("time")
    if location:
        prefs["location"] = list(location)
    if "mood" not in prefs["answered"] and _has_sub(norm, SKIP_WORDS):
        prefs["answered"].append("mood")
    if prefs.get("steps") and prefs.get("days", 1) > 1:
        prefs["steps"] = False
    if _has_sub(norm, QUICK_WORDS):
        return state, _finish(state, arabic, location)
    nxt = _next_question(prefs)
    if nxt is None:
        return state, _finish(state, arabic, location)
    prefs["stepwise"] = True
    nxt = _next_question(prefs)
    got = [k for k in prefs["answered"] if k in QUESTION_ORDER]
    prefix = ""
    if got:
        prefix = ("حلو، فهمت عليك 👌 " if arabic else "Got it 👌 ")
    return state, _ask(state, nxt, arabic, prefix)


def _pick_options(message, asked, arabic, prefs=None):
    import trip_steps
    text = (message or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if asked not in ("mood", "transport"):
        text = trip_steps.number_text(text)
        m = re.fullmatch(r"(?:رقم|number|الخيار|option)\s*(\d)", text)
        text = m.group(1) if m else text
    if not asked or not re.fullmatch(r"[\d\s,،و+&-]+", text) or not re.search(r"\d", text):
        return None
    if asked == "order" and prefs and prefs.get("order_opts"):
        import trip_steps
        options = [trip_steps.button(c, arabic) for c in prefs["order_opts"]]
    else:
        options = _questions(arabic)[asked][1]
    nums = [int(x) for x in re.findall(r"\d+", text)]
    chosen = [options[k - 1] for k in nums if 1 <= k <= len(options)]
    if not chosen:
        return None
    if asked not in ("mood", "transport"):
        chosen = chosen[:1]
    return " و ".join(chosen)


PLACE_REQUEST_RE = re.compile(r"(?<!\w)(?:رشحلي|رشح لي|اقترحلي|اقترح لي|دلني|دلني على|بدي اعرف|وين في|وين بلاقي|في عندكم|"
                              r"top|best|recommend|suggest|show me|find me|attractions|افضل|احسن)(?!\w)")
START_PHRASE_RE = re.compile(r"(?<!\w)(?:من عند|عند|جنب|قريب من|من|بلش من|ابلش من|نبلش من|start(?:ing)? (?:from|at)|near)(?!\w)")


def _new_place_request(message, norm, asked, prefs, category_finder):
    if asked in (None, "order", "mood") or not prefs.get("steps"):
        return False
    if asked == "area" and (parse_area(message, norm) and START_PHRASE_RE.match(norm.strip()) or _landmark_in(norm)):
        return False
    if PLACE_REQUEST_RE.search(norm) or PLACE_REQUEST_RE.search((message or "").lower()):
        return True
    if not category_finder or len(norm.split()) > 6 or START_PHRASE_RE.match(norm.strip()):
        return False
    try:
        cats = [c for w in norm.split() for c in (category_finder(w) or [])]
    except Exception:
        cats = []
    if not cats:
        return False
    if asked in ("area", "hotel"):
        return True
    only = dict(prefs, answered=list(prefs.get("answered", [])))
    return asked not in _apply_answers(only, message, norm, None, only=asked)


OTHER_CITY_RE = re.compile(r"(الزرقا|اربد|العقب|السلط|مادبا|جرش|عجلون|الكرك|الطفيل|المفرق|الرمثا|البحر الميت|"
                           r"zarqa|irbid|aqaba|salt\b|madaba|jerash|ajloun|karak|tafila|mafraq|dead sea)")
ANY_AREA_RE = re.compile(r"(وين ما كان|وين ما بدك|ما بعرف|مش عارف|مبعرف|اي مكان|اي منطقه|مش فارقه|على راحتك|"
                         r"anywhere|i don'?t know|doesn'?t matter|wherever)")
AREA_ALIASES = ((re.compile(r"(رينبو|rainbow)"), "الدوار الاول"),)


_LANDMARKS = None


def _landmark_in(norm):
    global _LANDMARKS
    if _LANDMARKS is None:
        api, planner, quality = _services()
        _LANDMARKS = sorted(((_n(p.name_ar), p) for p in planner.dataset if p.name_ar and p.coords and len(_n(p.name_ar)) >= 6),
                            key=lambda x: -len(x[0]))
    city = get_city()
    for name, p in _LANDMARKS:
        if name in norm and city_of(p.latitude) == city:
            return p
    return None


def _area_answer(state, message, norm, arabic):
    if parse_area(message, norm):
        return None
    if state.get("asked") == "area":
        p = _landmark_in(norm)
        if p:
            prefs = state["prefs"]
            prefs["start"] = {"name": p.name_ar, "lat": p.latitude, "lon": p.longitude}
            prefs["answered"] = sorted(set(prefs["answered"]) | {"area"})
            return "__landmark__"
    for pattern, name in AREA_ALIASES:
        if pattern.search(norm) or pattern.search(message.lower()):
            return name
    squeezed = re.sub(r"(.)\1+", r"\1", message)
    if squeezed != message and parse_area(squeezed, _n(squeezed)):
        return squeezed
    asked = state.get("asked")
    if asked == "area" and ANY_AREA_RE.search(norm) and len(norm.split()) <= 5:
        return "اختارلي"
    m = OTHER_CITY_RE.search(norm) or OTHER_CITY_RE.search(message.lower())
    if m and len(norm.split()) <= 5:
        return _ask(state, asked, arabic,
                    ("هاي المنطقة مش متوفرة حالياً عنا 🙏 الرحلات عنا بعمّان ومعان بس. " if arabic else
                     "That area isn't available yet 🙏 Trips are only in Amman and Ma'an for now. "))
    return None


def _continue_questions(state, message, arabic, category_finder, location, is_other_query):
    norm = _n(message)
    prefs = state["prefs"]
    asked = state.get("asked")
    if location:
        prefs["location"] = list(location)
    location = location or prefs.get("location")
    if _has_sub(norm, GO_WORDS) or re.fullmatch(r"\s*(يلا\s*)?بلش(\s*(هلا|هلق|هسا))?\s*[!.]*\s*", norm):
        return _finish(state, arabic, location)
    picked = _pick_options(message, asked, arabic, prefs)
    if not picked and asked and OPTIONS_ASK_RE.search(norm) and len(norm.split()) <= 5:
        return _ask(state, asked, arabic, "هاي الخيارات 👇 " if arabic else "Here are the options 👇 ", force_options=True)
    if not picked and _new_place_request(message, norm, asked, prefs, category_finder) and is_other_query is not None:
        state["side_pending"] = True
        return None
    if picked:
        message, norm = picked, _n(picked)
    elif asked in ("area", "hotel") and (area_reply := _area_answer(state, message, norm, arabic)) is not None:
        if area_reply == "__landmark__":
            state["retries"] = 0
            nxt = _next_question(prefs)
            return _finish(state, arabic, location) if nxt is None else _ask(state, nxt, arabic)
        if isinstance(area_reply, str):
            message, norm = area_reply, _n(area_reply)
        else:
            return area_reply
    elif SIDE_QUESTION_RE.search(norm) and is_other_query and is_other_query(message):
        state["side_pending"] = True
        return None
    got = _apply_answers(prefs, message, norm, category_finder, only=asked)
    if asked not in got:
        if _has_sub(norm, SKIP_WORDS) or (asked in ("time", "transport", "budget") and len(norm.split()) <= 4 and
                                          re.search(r"(ما بعرف|مش عارف|مبعرف|i don'?t know|not sure)", norm)):
            prefs["answered"] = sorted(set(prefs["answered"]) | {asked})
            got.append(asked)
        elif (SIDE_QUESTION_RE.search(norm) or "؟" in message or "?" in message) and \
                not (is_other_query and is_other_query(message)) and state.get("retries", 0) < MAX_RETRIES:
            state["retries"] = state.get("retries", 0) + 1
            return _ask(state, asked, arabic, _QUESTION_HELP[asked][0 if arabic else 1])
        elif asked == "mood" and len(norm.split()) <= 6 and not is_other_query(message):
            prefs["interest_text"] = message
            prefs["answered"] = sorted(set(prefs["answered"]) | {"mood"})
            got.append("mood")
        elif is_other_query and is_other_query(message):
            state["side_pending"] = True
            return None
        elif asked not in ("hotel", "area", "order") and state.get("retries", 0) < MAX_RETRIES and \
                (other_keys := [k for k in _apply_answers(prefs, message, norm, category_finder) if k != asked]):
            state["retries"] = state.get("retries", 0) + 1
            return _ask(state, asked, arabic, _saved_prefix(prefs, other_keys, arabic))
        elif state.get("retries", 0) < MAX_RETRIES:
            state["retries"] = state.get("retries", 0) + 1
            hint = ("ما فهمت عليك تماماً 😅 اختار من الخيارات أو اكتبها بطريقتك. " if arabic else
                    "Sorry, I didn't catch that 😅 Pick an option or say it your way. ")
            if asked == "hotel":
                hint = ("ما عندي مواقع الفنادق بالزبط 🙏 " if arabic else "I don't have hotel locations 🙏 ")
            elif asked == "transport" and _no_car(norm):
                hint = ("تمام، بدون سيارة 👍 " if arabic else "OK, no car 👍 ")
            elif asked == "area" and len(norm.split()) <= 4 and not re.search(r"\d", norm):
                hint = ("ما عندي هاي المنطقة بالبيانات 🙏 اكتب منطقة قريبة منها أو معلم معروف جنبك، أو ابعثلي موقعك. "
                        if arabic else "I don't have that area in my data 🙏 Type a nearby area or landmark, or share your location. ")
            return _ask(state, asked, arabic, hint)
        else:
            prefs["answered"] = sorted(set(prefs["answered"]) | {asked})
    state["retries"] = 0
    nxt = _next_question(prefs)
    if nxt is None:
        return _finish(state, arabic, location)
    return _ask(state, nxt, arabic)


def _find_stop(state, message, norm, place_finder):
    plan = state["plan"]
    named = None
    if place_finder:
        try:
            named = place_finder(message)
        except Exception:
            named = None
    for di, day in enumerate(plan["days"]):
        for si, st in enumerate(day["stops"]):
            if named and named == st["name"]:
                return di, si
            nm = _n(st["name"] or "")
            if nm and (nm in norm or (st.get("name_en") and st["name_en"].lower() in message.lower())):
                return di, si
    di = plan.get("current", [0, 0])[0]
    di = min(di, len(plan["days"]) - 1)
    for pattern, idx in ORDINALS:
        if re.search(pattern, norm.strip()):
            stops = plan["days"][di]["stops"]
            if not stops:
                return None
            return di, (idx if idx >= 0 else len(stops) - 1) if abs(idx) <= len(stops) else None
    cur = plan.get("current", [0, 0])
    if cur[0] < len(plan["days"]) and cur[1] < len(plan["days"][cur[0]]["stops"]):
        return cur[0], cur[1]
    return None


def _replan_day(state, di, keep_done, start_override=None, exclude_extra=(), start_now=False):
    prefs = state["prefs"]
    plan = state["plan"]
    day = plan["days"][di]
    done = day["stops"][:keep_done]
    api, planner, quality = _services()
    used = [s["place_id"] for d in plan["days"] for s in d["stops"]]
    prefs["excluded"] = sorted(set(prefs.get("excluded", [])) | set(exclude_extra))
    date = datetime.date.fromisoformat(day["date"])
    start_min = day["start_min"]
    if done:
        last_dep = _clock_to_min(done[-1]["departure"]) or start_min
        start_min = last_dep
    current = ctx.now()
    if start_now and date == current.date():
        start_min = max(start_min, int(math.ceil((current.hour * 60 + current.minute) / 15.0) * 15))
    left = day["start_min"] + day["minutes"] - start_min
    if done and left < 40:
        day["stops"] = done
        day["cost"] = _day_cost(planner, day)
        return True
    remaining = max(45, left)
    start = start_override or (
        {"name": done[-1]["name"], "lat": done[-1]["lat"], "lon": done[-1]["lon"]} if done else day.get("start"))
    sub = dict(prefs)
    sub["minutes"] = remaining
    sub["_done_cats"] = [s["category"] for s in done]
    if done:
        sub["_spent"] = _day_cost(planner, {"stops": done})["total_jod"]
    others = [d for j, d in enumerate(plan["days"]) if j != di and d["stops"]]
    if others and prefs.get("spread", "different") != "same":
        sub["_avoid"] = [(sum(s["lat"] for s in d["stops"]) / len(d["stops"]), sum(s["lon"] for s in d["stops"]) / len(d["stops"]))
                         for d in others]
        sub["_avoid_pts"] = [(s["lat"], s["lon"]) for d in others for s in d["stops"]]
    if sub.get("n_override"):
        sub["n_override"] = max(1, sub["n_override"])
    times = ctx.prayer_times(date)
    weather = day.get("weather")
    keep_ids = [s["place_id"] for s in done]
    other_days = [s["place_id"] for j, d in enumerate(plan["days"]) if j != di for s in d["stops"]]
    if done:
        sub["_start_r"] = _radius(prefs) * {"car": 0.7, "taxi": 0.7, "bus": 0.75}.get(prefs["transport"], 1.0)
    elif sub.get("_avoid") and start and start.get("moved"):
        if any(_km((start["lat"], start["lon"]), tuple(a)) <= AVOID_KM for a in sub["_avoid"]):
            base = prefs.get("start")
            extra = [(base["lat"], base["lon"])] if base and base.get("lat") else []
            moved = _auto_area(planner, quality, sub, date, avoid=[tuple(a) for a in sub["_avoid"]] + extra)
            if moved:
                start = dict(moved, moved=True, from_name=start.get("from_name"))
                day["start"] = start
        sub["_start_r"] = MOVED_START_KM
    new_plan, weekday, _ = _plan_one_day(planner, quality, sub, date, start_min, remaining, start,
                                         keep_ids + other_days, weather, times)
    if new_plan is None and not done and sub.get("_avoid") and start:
        moved = _auto_area(planner, quality, sub, date, avoid=[tuple(a) for a in sub["_avoid"]], near=(start["lat"], start["lon"]))
        if moved and _km((moved["lat"], moved["lon"]), (start["lat"], start["lon"])) > 0.3:
            moved = dict(moved, moved=True, from_name=start.get("from_name") or start.get("name"))
            sub["_start_r"] = MOVED_START_KM
            new_plan, weekday, _ = _plan_one_day(planner, quality, sub, date, start_min, remaining, moved,
                                                 keep_ids + other_days, weather, times)
            sub.pop("_start_r", None)
            if new_plan is not None:
                start = moved
                day["start"] = moved
    for key in ("_start_r", "_avoid"):
        if new_plan is None and sub.get(key):
            if key == "_start_r" and sub["_start_r"] < _radius(prefs) * 1.3:
                sub["_start_r"] = _radius(prefs) * 1.3
            else:
                sub.pop(key, None)
            if key == "_avoid":
                sub.pop("_avoid_pts", None)
            new_plan, weekday, _ = _plan_one_day(planner, quality, sub, date, start_min, remaining, start,
                                                 keep_ids + other_days, weather, times)
    if new_plan is None and not done and start and prefs["transport"] in ("walk", "bus"):
        avoid = [tuple(a) for a in sub.get("_avoid", [])]
        moved = _auto_area(planner, quality, sub, date, avoid=avoid, near=(start["lat"], start["lon"]))
        if moved:
            moved = dict(moved, moved=True, from_name=start.get("name"))
            new_plan, weekday, _ = _plan_one_day(planner, quality, sub, date, start_min, remaining, moved,
                                                 keep_ids + other_days, weather, times)
            if new_plan is not None:
                start = moved
                day["start"] = moved
    if new_plan is not None and not done and start and prefs["transport"] in ("walk", "bus") and \
            _first_leg_km(new_plan, start) > START_RADIUS_KM[prefs["transport"]] * 1.4:
        sub["_start_r"] = START_RADIUS_KM[prefs["transport"]]
        trial, wd2, _ = _plan_one_day(planner, quality, sub, date, start_min, remaining, start,
                                      keep_ids + other_days, weather, times)
        if trial is not None and _first_leg_km(trial, start) <= START_RADIUS_KM[prefs["transport"]] * 1.4:
            new_plan, weekday = trial, wd2
        else:
            moved = _auto_area(planner, quality, sub, date, avoid=[tuple(a) for a in sub.get("_avoid", [])],
                               near=(start["lat"], start["lon"]))
            if moved and _km((moved["lat"], moved["lon"]), (start["lat"], start["lon"])) > 0.3:
                moved = dict(moved, moved=True, from_name=start.get("from_name") or start.get("name"))
                sub["_start_r"] = MOVED_START_KM
                trial, wd2, _ = _plan_one_day(planner, quality, sub, date, start_min, remaining, moved,
                                              keep_ids + other_days, weather, times)
                if trial is not None:
                    new_plan, weekday, start = trial, wd2, moved
                    day["start"] = moved
    if new_plan is None:
        return False
    compact = _compact_day(new_plan, planner, sub, date, weekday, start)
    if prefs["transport"] == "walk" and done and max((st.get("distance_km") or 0 for st in compact["stops"]), default=0) > WALK_MAX_LEG_KM:
        return False
    day["stops"] = done + compact["stops"]
    all_origin = (day["start"]["lat"], day["start"]["lon"], None) if day.get("start") else None
    day["route_url"] = _maps_url(all_origin, day["stops"], prefs["transport"])
    day["cost"] = _day_cost(planner, day) if done else compact["cost"]
    return True


def _day_cost(planner, day):
    by_id = {p.place_id: p for p in planner.dataset}
    fees = sum(_stop_cost(by_id[s["place_id"]], s["category"])[0] for s in day["stops"])
    spend = sum(_stop_cost(by_id[s["place_id"]], s["category"])[1] for s in day["stops"])
    move = sum(_transport_cost(s.get("leg_mode") or "walk", s.get("distance_km")) for s in day["stops"])
    return {"entry_fees_jod": round(fees, 1), "food_and_activities_jod": round(spend, 1),
            "transport_jod": round(move, 1), "total_jod": round(fees + spend + move, 1), "is_estimate": True}


def _cap_ok(day, si, cat, prefs, want_cats=()):
    if cat in want_cats:
        return True
    others = [s["category"] for j, s in enumerate(day["stops"]) if j != si]
    return others.count(cat) < _cap_for(prefs, cat)


def _over_budget_hint(day, limit=None, arabic=True):
    stops = [(i, s) for i, s in enumerate(day["stops"]) if s.get("status") != "done"]
    if not stops:
        return "أعلى شوي من ميزانيتك." if arabic else "A bit over your budget."
    api, planner, quality = _services()
    done = [s for s in day["stops"] if s.get("status") == "done"]
    if done and limit:
        spent = _day_cost(planner, {"stops": done})["total_jod"]
        if spent >= limit * 0.5 and day["cost"]["total_jod"] - spent < max(limit - spent, 1.5) + 0.5:
            return (f"صارت أعلى شوي من ميزانيتك بسبب اللي صرفته على الأماكن اللي خلصتها (حوالي {spent:g} د.أ)، والباقي من الخطة رخيص 👌" if arabic else
                    f"A bit over your budget because of what you already spent on the stops you finished (about {spent:g} JOD); the rest of the plan is cheap 👌")
    by_id = {p.place_id: p for p in planner.dataset}
    i, st = max(stops, key=lambda x: sum(_stop_cost(by_id[x[1]["place_id"]], x[1]["category"])))
    if sum(_stop_cost(by_id[st["place_id"]], st["category"])) <= 0:
        return ("أعلى شوي من ميزانيتك بسبب المواصلات. احكيلي «قربلي الأماكن» أو «أماكن أقل» وبظبطها." if arabic else
                "A bit over your budget because of transport. Say \"closer together\" or \"fewer stops\" and I'll fix it.")
    return (f"أعلى شوي من ميزانيتك. احكيلي «غيّر رقم {i + 1}» ({st['name']}) أو «شيل رقم {i + 1}» وبظبطها." if arabic else
            f"A bit over your budget. Say \"change number {i + 1}\" ({st['name_en'] or st['name']}) or \"remove number {i + 1}\" and I'll fix it.")


def _bad_number_text(n, verb):
    if n <= 1:
        cmd = "شيل" if verb == "تشيله" else "غيّر"
        return f"خطتك فيها مكان واحد بس 🙂 إذا بدك {verb} احكيلي «{cmd} رقم 1»."
    count = "مكانين" if n == 2 else f"{n} أماكن"
    return f"خطتك فيها {count} بس 🙂 احكيلي رقم من 1 لـ {n}، أو اسم المكان اللي بدك {verb}."


def _removed_text(old, arabic, head_ar, head_en, gap=None):
    also = old.get("also") or []
    if arabic:
        extra = ("\nوشلت كمان " + " و".join(also) + " لأنه وقته صار مش مناسب بعد التعديل") if also else ""
        if gap:
            extra += (f"\nبعد ما شلته صار المشوار لـ{gap['name']} أطول شوي ({_minutes_text(gap['travel_minutes'])} "
                      f"{MODE_AR[gap.get('leg_mode') or 'walk']})، إذا بدك احكيلي «قربلي الأماكن»")
        return head_ar + extra + " 👇"
    extra = ("\nAlso removed " + ", ".join(also) + " since its time no longer fits") if also else ""
    if gap:
        extra += f"\nThe walk to {gap['name_en'] or gap['name']} is now longer ({gap['travel_minutes']} min); say \"closer together\" if you like"
    return head_en + extra + " 👇"


def _gap_after_remove(state, di):
    day = state["plan"]["days"][di]
    cap = _radius(state["prefs"]) * 1.7
    for st in day["stops"]:
        if st.get("status") != "done" and (st.get("distance_km") or 0) > cap and st is not day["stops"][0]:
            return st
    return None


def _remove_stop(state, di, si):
    prefs = state["prefs"]
    plan = state["plan"]
    day = plan["days"][di]
    if len([s for s in day["stops"] if s.get("status") != "done"]) <= 1:
        return None
    api, planner, quality = _services()
    by_id = {p.place_id: p for p in planner.dataset}
    old = day["stops"][si]
    prefs["excluded"] = sorted(set(prefs.get("excluded", [])) | {old["place_id"]})
    first_open = min(si, next((k for k, s in enumerate(day["stops"]) if s.get("status") != "done"), si))
    prev = day["stops"][first_open - 1] if first_open > 0 else None
    done = day["stops"][:first_open]
    group = [by_id[s["place_id"]] for k, s in enumerate(day["stops"]) if k >= first_open and k != si]
    if group:
        date = datetime.date.fromisoformat(day["date"])
        start = ({"name": prev["name"], "lat": prev["lat"], "lon": prev["lon"]} if prev else day.get("start"))
        start_min = (_clock_to_min(prev["departure"]) if prev else day["start_min"]) or day["start_min"]
        remaining = max(45, day["start_min"] + day["minutes"] - start_min)
        cond = (day.get("weather") or {}).get("condition")
        new_plan = _build_day(planner, group, dict(prefs), day["weekday"], start_min, remaining, start, date, cond)
        if _bad_stops(new_plan):
            first = next(s for k, s in enumerate(day["stops"]) if k >= first_open and k != si)
            origin_xy = (start["lat"], start["lon"]) if start else None
            lead = _travel_minutes(planner, origin_xy, group[0].coords, prefs["transport"], prefs.get("walk_short"))[0] if origin_xy else 0
            later = max(start_min, (_clock_to_min(first["arrival"]) or start_min) - lead)
            trial = _build_day(planner, group, dict(prefs), day["weekday"], later, max(45, remaining - (later - start_min)),
                               start, date, cond)
            if not _bad_stops(trial):
                new_plan = trial
            else:
                dropped = _drop_bad(planner, new_plan, dict(prefs), day["weekday"], start_min, remaining, start, date,
                                    cond, ctx.prayer_times(date))
                only_late = all(st["hours"]["status"] != "closed" and st.get("fit", 1.0) >= 0.55
                                for st in trial["days"][0]["stops"])
                new_plan = dropped or (trial if only_late else new_plan)
        compact = _compact_day(new_plan, planner, prefs, date, day["weekday"], start)
        day["stops"] = done + compact["stops"]
    else:
        day["stops"] = done
    origin = (day["start"]["lat"], day["start"]["lon"], None) if day.get("start") else None
    day["route_url"] = _maps_url(origin, day["stops"], prefs["transport"])
    day.pop("leg_route_url", None)
    day["cost"] = _day_cost(planner, day)
    if plan.get("current", [0, 0])[0] == di:
        plan["current"] = [di, min(plan["current"][1], max(0, len(day["stops"]) - 1))]
    kept = {s["place_id"] for s in day["stops"]}
    old = dict(old, also=[by_id[p.place_id].name_ar for p in group if p.place_id not in kept])
    return old


def _swap_stop(state, di, si, reason, arabic, want_cats=()):
    prefs = state["prefs"]
    plan = state["plan"]
    day = plan["days"][di]
    old = day["stops"][si]
    api, planner, quality = _services()
    by_id = {p.place_id: p for p in planner.dataset}
    used = {s["place_id"] for d in plan["days"] for s in d["stops"]} | set(prefs.get("excluded", []))
    prefs["excluded"] = sorted(set(prefs.get("excluded", [])) | {old["place_id"]})
    date = datetime.date.fromisoformat(day["date"])
    weekday = day["weekday"]
    arr = _clock_to_min(old["arrival"]) or day["start_min"]
    current = ctx.now()
    if reason == "closed" and date == current.date():
        arr = max(arr, current.hour * 60 + current.minute)
    visit = VISIT_MINUTES.get(old["category"], 60)
    times = ctx.prayer_times(date)
    scored = _score_places(planner, quality, prefs, weekday, arr, visit + 30, times, day.get("weather"), used, date.month)
    anchor = (old["lat"], old["lon"])
    prev = day["stops"][si - 1] if si > 0 else None
    nxt = day["stops"][si + 1] if si + 1 < len(day["stops"]) else None
    radius = _radius(prefs) * 1.6

    if want_cats:
        wanted = [it for it in scored if _cat(it[1]) in want_cats and _cap_ok(day, si, _cat(it[1]), prefs, want_cats)]
        if not wanted:
            boosted = dict(prefs, weights={c: 1.0 for c in want_cats}, moods=sorted(set(prefs.get("moods", [])) | {"food"}))
            wide = _score_places(planner, quality, boosted, weekday, arr, visit + 30, times, day.get("weather"), used, date.month)
            wanted = [it for it in wide if _cat(it[1]) in want_cats]
        if not wanted:
            return None
        scored = wanted

    def rank(item):
        s, p = item
        same = 1.0 if _cat(p) == old["category"] else 0.0
        d = _km(anchor, p.coords)
        if prev:
            d = min(d, _km((prev["lat"], prev["lon"]), p.coords))
        return s * (1 + 0.6 * same) - 0.04 * d

    capped = [it for it in scored if _cap_ok(day, si, _cat(it[1]), prefs, want_cats)]
    if not capped:
        wide = _score_places(planner, quality, dict(prefs, weights={}, moods=[]), weekday, arr, visit + 30, times,
                             day.get("weather"), used, date.month)
        capped = [it for it in wide if _cap_ok(day, si, _cat(it[1]), prefs, want_cats)]
    scored = capped
    near_pts = [(x["lat"], x["lon"]) for x in (prev, nxt) if x]
    options = [it for it in scored if _km(anchor, it[1].coords) <= radius
               and all(_km(it[1].coords, q) <= _fill_radius(prefs) for q in near_pts)
               and _open_status(it[1], weekday, arr, arr + visit + 30, visit) != "closed"]
    neigh = [(s["lat"], s["lon"]) for j, s in enumerate(day["stops"]) if j != si]
    if not options:
        options = [it for it in scored if _km(anchor, it[1].coords) <= radius * 1.6
                   and all(_km(it[1].coords, q) <= _fill_radius(prefs) * 1.3 for q in neigh)
                   and _open_status(it[1], weekday, arr, arr + visit + 30, visit) != "closed"]
    if len(plan["days"]) > 1 and prefs.get("spread", "different") != "same":
        other_pts = [(s["lat"], s["lon"]) for j, d in enumerate(plan["days"]) if j != di for s in d["stops"]]

        def apart(items):
            return [it for it in items if all(_km(it[1].coords, q) > AVOID_STOP_KM for q in other_pts)]
        wider = [it for it in scored if _km(anchor, it[1].coords) <= radius * 1.6
                 and all(_km(it[1].coords, q) <= _fill_radius(prefs) * 1.3 for q in neigh)
                 and _open_status(it[1], weekday, arr, arr + visit + 30, visit) != "closed"]
        options = apart(options) or apart(wider) or options
    if not options:
        return None
    options.sort(key=lambda it: -rank(it))
    if reason == "closed":
        group = [by_id[s["place_id"]] for s in day["stops"][si + 1:]]
        done = day["stops"][:si]
        start = {"name": old["name"], "lat": old["lat"], "lon": old["lon"]}
        start_min = int(math.ceil(arr / 5.0) * 5)
    else:
        first_open = next((k for k, s in enumerate(day["stops"]) if s.get("status") != "done"), si)
        first_open = min(first_open, si)
        done = day["stops"][:first_open]
        group = [by_id[s["place_id"]] for k, s in enumerate(day["stops"]) if k >= first_open and k != si]
        last = done[-1] if done else None
        start = ({"name": last["name"], "lat": last["lat"], "lon": last["lon"]} if last else day.get("start"))
        start_min = (_clock_to_min(last["departure"]) if last else day["start_min"]) or day["start_min"]
    remaining = max(45, day["start_min"] + day["minutes"] - start_min)
    sub = dict(prefs)
    cond = (day.get("weather") or {}).get("condition")
    new_plan = new_place = None
    limit = _budget_limit(prefs)
    spent_done = _day_cost(planner, {"stops": [s for s in day["stops"] if s.get("status") == "done"]})["total_jod"]
    if limit and spent_done:
        limit = spent_done + max(limit - spent_done, 1.5)
    origin_xy = (day["start"]["lat"], day["start"]["lon"]) if day.get("start") else None
    fallback = None

    def real_cost(trial):
        comp = _compact_day(trial, planner, sub, date, weekday, start)
        return _day_cost(planner, {"stops": done + comp["stops"]})["total_jod"]

    ahead = [s for s in day["stops"][len(done):] if s.get("status") != "done"]
    ref_leg = max([s.get("distance_km") or 0 for s in ahead[1:]] or [0])
    ref_first = (ahead[0].get("distance_km") or 0) if ahead else 0
    leg_cap = max(_radius(prefs) * 1.7, ref_leg + 0.2)
    first_cap = max(START_RADIUS_KM[prefs["transport"]] * 1.4, ref_first + 0.2)
    leg_fallback = None

    def legs_ok(trial):
        legs = [st.get("distance_km") or 0 for st in _compact_day(trial, planner, sub, date, weekday, start)["stops"]]
        if not legs:
            return True
        if start and reason != "closed" and legs[0] > first_cap:
            return False
        return all(x <= leg_cap for x in legs[1:])
    for _, cand in options[:10]:
        trial = _build_day(planner, [cand] + group, sub, weekday, start_min, remaining, start, date, cond)
        if _bad_stops(trial):
            continue
        if not legs_ok(trial):
            leg_fallback = leg_fallback or (trial, cand)
            continue
        if limit and real_cost(trial) >= limit - 0.05:
            fallback = fallback or (trial, cand)
            continue
        new_plan, new_place = trial, cand
        break
    if new_plan is None and fallback:
        before = _day_cost(planner, day)["total_jod"]
        if want_cats or before >= limit - 0.05:
            new_plan, new_place = fallback
    if new_plan is None:
        for _, cand in options[:4]:
            trial = _build_day(planner, [cand] + group, sub, weekday, start_min, remaining, start, date, cond)
            dropped = _drop_bad(planner, trial, sub, weekday, start_min, remaining, start, date, cond, times)
            if dropped and any(st["place"]["place_id"] == cand.place_id for st in dropped["days"][0]["stops"]) and legs_ok(dropped):
                if limit and not want_cats and real_cost(dropped) >= limit - 0.05:
                    continue
                new_plan, new_place = dropped, cand
                break
    if new_plan is None and leg_fallback and (reason == "closed" or want_cats):
        new_plan, new_place = leg_fallback
    if new_plan is None:
        prefs["excluded"] = [x for x in prefs.get("excluded", []) if x != old["place_id"]]
        return None
    kept = {st["place"]["place_id"] for st in new_plan["days"][0]["stops"]}
    old = dict(old, also=[p.name_ar for p in group if p.place_id not in kept])
    compact = _compact_day(new_plan, planner, sub, date, weekday, start)
    day["stops"] = done + compact["stops"]
    origin = (day["start"]["lat"], day["start"]["lon"], None) if day.get("start") else None
    day["route_url"] = _maps_url(origin, day["stops"], prefs["transport"])
    if si == 0 or reason == "closed":
        day["leg_route_url"] = compact["route_url"]
    day["cost"] = _day_cost(planner, day)
    if reason == "closed":
        plan["current"] = [di, si]
    new_stop = next(s for s in day["stops"] if s["place_id"] == new_place.place_id)
    return old, new_stop, compact["route_url"]


CLOSER_RE = re.compile(r"((?:قلل|قللي|قصر|قصرلي|صغر|خفف).{0,20}(?:المسافات|مسافات|المسافه|مسافه|المشاوير|السواقه|المشي)|(?:المسافات|مسافات|مسافه|المسافه).{0,30}(?:اقل|اقصر|قليله|قصيره)|(?:اقرب|قريبه|قريبين|قراب).{0,12}(?:لبعض|من بعض)|اقرب|قربلي|قربهم|قرب الاماكن|قربي الاماكن|اقل مسافه|المسافات اقل|المسافات تكون اقل|مسافات اقل|قريبه من بعض|قريبين من بعض|قراب من بعض|"
                       r"بعيده عن بعض|بعاد عن بعض|بعيد كثير|بعيدين|سواقه اقل|مشي اقل|closer|less driving|nearer|too far)")
FEWER_RE = re.compile(r"((?<!\w)(?:قلل|قللي|نقص|نقصلي|خفف|خففلي)\s+(?:عدد\s+)?(?:ال)?(?:اماكن|محطات)(?!\w)|اماكن اقل|محطات اقل|اقل اماكن|كثير اماكن|كتير اماكن|اماكن كثير|زحمه برنامج|fewer|less stops|too many)")
MORE_RE = re.compile(r"(اماكن اكثر|اماكن زياده|زيدلي|زودلي|ضيف مكان|ضيفلي|more stops|more places|add a place|"
                     r"(?<!\w)(?:زيد|زيدي|زود|زودي|ضيف|ضيفي|اضف|اضيف|حط|حطلي|حطي)\s+(?:كمان\s+)?(?:عدد\s+)?(?:ال)?(?:اماكن|مكان|محطه|محطات|وحده|واحد)(?!\w)|"
                     r"(?<!\w)كمان\s+(?:مكان|محطه|وحده)(?!\w)|(?<!\w)مكان\s+(?:كمان|زياده|ثاني)(?!\w)|"
                     r"^\s*(?:زيد|زيدي|زود|زودي|ضيف|ضيفي|اضف|كمان)(?:\s+كمان)?\s*$|"
                     r"\badd\s+(?:more\s+|another\s+|one\s+more\s+|some\s+)?(?:places?|stops?)\b|\bone more (?:place|stop)\b)")
CHEAPER_RE = re.compile(r"(ارخص|اوفر|غالي|غاليه|مكلف|cheaper|less expensive|too expensive)")
INDOOR_RE = re.compile(r"(داخلي|داخليه|اماكن مسكره|مكيف|مكيفه|indoor|inside)")
OUTDOOR_RE = re.compile(r"(برا|بالهوا|مفتوحه|بالطبيعه|outdoor|outside)")
NEG_RE = re.compile(r"(?<!\w)(?:ما\s*بدي|مش\s*بدي|بلاش|بدون|بلا|ما\s*بدنا|no|without|don'?t|not)(?!\w)")
TRIP_WORDS_RE = re.compile(r"(الخطه|الرحله|المسار|المسافات|المحطات|الاماكن|البرنامج|plan|trip|route|stops)")


_KEY_ROWS = ["ضصثقفغعهخحجد", "شسيبلاتنمكط", "ءؤرىةوزظ"]
_NEIGHBOURS = {}
for _row in _KEY_ROWS:
    for _i, _ch in enumerate(_row):
        _NEIGHBOURS.setdefault(_ch, set()).update(_row[max(0, _i - 1):_i] + _row[_i + 1:_i + 2])
for _a, _b in zip(_KEY_ROWS, _KEY_ROWS[1:]):
    for _i, _ch in enumerate(_a):
        if _i < len(_b):
            _NEIGHBOURS.setdefault(_ch, set()).add(_b[_i])
            _NEIGHBOURS.setdefault(_b[_i], set()).add(_ch)
REFINE_VOCAB = ["اقل", "اقرب", "ارخص", "اكثر", "المسافات", "المسافه", "مسافات", "الاماكن", "اماكن", "داخليه", "داخلي",
                "قريبه", "بعيده", "بعيد", "قريب", "المحطات", "غالي", "اوفر", "زيد", "ضيف", "ضيفلي", "الخطه", "الرحله"]
KNOWN_WORDS = {"اكل", "افضل", "احلى", "اول", "اكبر", "اصغر", "قبل", "بعد", "اخر", "كل", "قلي", "قال"}


def _typo_match(token, word):
    if token == word or len(token) != len(word) or len(token) < 3:
        return False
    diff = [(a, b) for a, b in zip(token, word) if a != b]
    return len(diff) == 1 and diff[0][1] in _NEIGHBOURS.get(diff[0][0], set())


def fix_typos(norm):
    import difflib
    out = []
    for tok in norm.split():
        fixed = tok
        if tok not in REFINE_VOCAB and tok not in KNOWN_WORDS:
            for w in REFINE_VOCAB:
                if _typo_match(tok, w) or (len(tok) >= 5 and difflib.SequenceMatcher(None, tok, w).ratio() >= 0.85):
                    fixed = w
                    break
        out.append(fixed)
    return " ".join(out)


SIDE_QUESTION_RE = re.compile(r"(?<!\w)(شو|وين|قديش|كم|ايش|ايش|مين|امتى|متى|ليش|what|where|which|how much|who|when|why)(?!\w)")
REQUEST_RE = re.compile(r"(ممكن|بتقدر|بتقدري|فيك|بدي|خلي|خليها|بدنا|can you|could you|please|make)")


def _refine(state, message, norm, arabic):
    prefs = state["prefs"]
    norm = fix_typos(norm)
    if SIDE_QUESTION_RE.search(norm) and not TRIP_WORDS_RE.search(norm) and not REQUEST_RE.search(norm):
        return None
    plan = state["plan"]
    snap_prefs, snap_days = copy.deepcopy(prefs), copy.deepcopy(plan["days"])
    changes = []
    more_req = False
    cur_day0 = plan["days"][min(plan.get("current", [0, 0])[0], len(plan["days"]) - 1)]
    old_longest = max((s["distance_km"] or 0 for s in cur_day0["stops"][1:] if s.get("status") != "done"), default=0)
    if CLOSER_RE.search(norm):
        prefs["radius_factor"] = max(0.25, prefs.get("radius_factor", 1.0) * 0.5)
        prefs["n_override"] = len([s for s in cur_day0["stops"] if s.get("status") != "done"])
        changes.append(("قرّبت الأماكن من بعض", "moved the stops closer together"))
    cur_day = plan["days"][min(plan.get("current", [0, 0])[0], len(plan["days"]) - 1)]
    remaining = len([s for s in cur_day["stops"] if s.get("status") != "done"])
    if FEWER_RE.search(norm):
        if remaining <= 1:
            return (("الخطة فيها مكان واحد بس 🙂" if arabic else "The plan has just one stop left 🙂"), _payload(state), _names(state))
        others = (CLOSER_RE.search(norm) or CHEAPER_RE.search(norm) or INDOOR_RE.search(norm) or OUTDOOR_RE.search(norm)
                  or find_neighborhood(message)[1] or parse_time(norm))
        if not others:
            ci = min(plan.get("current", [0, 0])[0], len(plan["days"]) - 1)
            done_n = len([s for s in cur_day["stops"] if s.get("status") == "done"])
            best = None
            for k in range(done_n, len(cur_day["stops"])):
                trial_state = copy.deepcopy(state)
                got = _remove_stop(trial_state, ci, k)
                if got is None:
                    continue
                legs = [x.get("distance_km") or 0 for x in trial_state["plan"]["days"][ci]["stops"][done_n:]]
                score = sum(legs) + 2 * max(legs, default=0) + 3 * len(got.get("also") or [])
                if best is None or score < best[0]:
                    best = (score, trial_state, got)
            old = None
            if best is not None:
                state.update(best[1])
                old = best[2]
            if old is not None:
                return render_plan(state, arabic, _removed_text(old, arabic, f"تمام، خففت الخطة وشلت {old['name']} عشان يقصر مشوارك",
                                                                f"Done, lighter plan: removed {old['name_en'] or old['name']} to shorten the route")), _payload(state), _names(state)
        prefs["n_override"] = remaining - 1
        changes.append(("خففت عدد الأماكن", "fewer stops"))
    elif MORE_RE.search(norm) and not CLOSER_RE.search(norm) and not parse_moods(norm)[1]:
        more_req = True
        prefs["n_override"] = min(6, remaining + 1)
        changes.append(("زدت مكان", "added a stop"))
    if CHEAPER_RE.search(norm):
        if prefs.get("budget") == "low" and not changes:
            total = cur_day["cost"]["total_jod"]
            return ((f"الخطة أصلاً على الميزانية الاقتصادية (حوالي {total:g} د.أ للشخص) 👌 إذا بدك أوفر، احكيلي «غيّر رقم» المكان اللي بدك تشيله أو «أماكن أقل»." if arabic else
                     f"The plan is already on the low budget (about {total:g} JOD). Say \"fewer stops\" or \"change number N\" to cut more."),
                    _payload(state), _names(state))
        prefs["budget"] = {"high": "mid", "mid": "low", "low": "low"}[prefs.get("budget", "mid")]
        changes.append(("خليتها أرخص", "made it cheaper"))
    if INDOOR_RE.search(norm) and not CLOSED_RE.search(norm):
        prefs["indoor"] = True
        changes.append(("ركّزت على أماكن داخلية", "focused on indoor places"))
    elif OUTDOOR_RE.search(norm) and not prefs.get("weather_override"):
        prefs["indoor"] = False
        weights = dict(prefs.get("weights") or {})
        for c in ("حدائق", "شوارع ومناطق سياحية", "اماكن أثرية"):
            weights[c] = max(weights.get(c, 0.0), 0.9)
        prefs["weights"] = weights
        changes.append(("زدت الأماكن المفتوحة", "more outdoor places"))
    moods, weights = parse_moods(norm)
    asks_more = re.search(r"(بدي|حابب|حابه|اكثر|كمان|زيد|زود|ضيف|اضف|حط|more|want|prefer|add)", norm) and not re.search(
        r"(?<!\w)(وين|شو|كم|امتى|متى|where|what|when)(?!\w)|[؟?]", norm)
    if weights and not changes and asks_more and not NEG_RE.search(norm) and not re.search(r"(رقم\s*\d|بدل|instead|number\s*\d)", norm):
        prefs["moods"] = sorted(set(prefs.get("moods", [])) | set(moods))
        if re.search(r"(كمان|زياده|ثاني|another|one more)", norm):
            prefs["extra_cats"] = sorted(set(prefs.get("extra_cats", [])) | {c for c, w in weights.items() if w >= 1.0})
        merged = dict(prefs.get("weights") or {})
        for c, w in weights.items():
            merged[c] = max(merged.get(c, 0.0), w) + 0.3
        prefs["weights"] = merged
        changes.append(("زدت أماكن على ذوقك الجديد", "added places that match your new mood"))
    area = find_neighborhood(message)
    if area[1] and re.search(r"(من|بمنطقه|بمنطقة|قريب|حوالين|ب|in|near|around)", norm):
        prefs["start"] = {"name": area[0], "lat": area[1][0], "lon": area[1][1]}
        ci = min(plan.get("current", [0, 0])[0], len(plan["days"]) - 1)
        for j, d in enumerate(plan["days"]):
            if j == ci or prefs.get("spread") == "same" or len(plan["days"]) == 1:
                d["start"] = prefs["start"]
        changes.append((f"خليت البداية من {area[0]}", f"start from {area[0]}"))
    t = parse_time(norm)
    if t.get("minutes") and re.search(r"(بدي|بس|خليها|معي|عندي|only|just|make it)", norm) and not t.get("days"):
        prefs["minutes"] = t["minutes"]
        prefs.pop("n_override", None)
        for d in plan["days"]:
            d["minutes"] = t["minutes"]
        changes.append(("عدّلت مدة الرحلة", "changed the trip length"))
    if not changes:
        if TRIP_WORDS_RE.search(norm) and not re.search(r"(?<!\w)(وين|شو|كم|امتى|متى|where|what|how much)(?!\w)", norm):
            return ((("فهمت إنك بدك تعدّل الخطة 🙂 بتقدر تحكيلي مثلاً: «بدي الأماكن أقرب لبعض»، «أماكن أقل»، «أرخص»، "
                      "«أماكن داخلية»، «من منطقة عبدون»، «بدي ساعتين بس»، «غيّر رقم 2»، أو «خطة ثانية».") if arabic else
                     "Tell me how to change the plan, e.g. \"closer together\", \"fewer stops\", \"cheaper\", \"indoor\", "
                     "\"start from Abdoun\", \"change number 2\" or \"another plan\"."), _payload(state), _names(state))
        return None
    plan["moods"] = prefs.get("moods", [])
    plan["transport"], plan["budget"] = prefs["transport"], prefs["budget"]
    cur = plan.get("current", [0, 0])
    done = len([s for s in plan["days"][cur[0]]["stops"] if s.get("status") == "done"])
    old = [s["place_id"] for s in plan["days"][cur[0]]["stops"]]
    ok = _replan_day(state, cur[0], done)
    if not ok and prefs.get("radius_factor", 1.0) < 1.0 and not CLOSER_RE.search(norm):
        prefs["radius_factor"] = 1.0
        ok = _replan_day(state, cur[0], done)
    global_change = any(x[1] not in ("moved the stops closer together", "fewer stops", "added a stop") for x in changes)
    for di in range(len(plan["days"])):
        if ok and di > cur[0] and global_change:
            keep_n, keep_rf = prefs.pop("n_override", None), prefs.get("radius_factor", 1.0)
            if not _replan_day(state, di, 0):
                prefs["radius_factor"] = 1.0
                _replan_day(state, di, 0)
            prefs["radius_factor"] = keep_rf
            if keep_n is not None:
                prefs["n_override"] = keep_n
    if not ok:
        prefs.clear()
        prefs.update(snap_prefs)
        plan["days"] = snap_days
        return (("ما قدرت ألاقي أماكن بتناسب هالتعديل 😕 جرّب تعديل ثاني أو «خطة ثانية»." if arabic else
                 "I couldn't find places for that change; try another tweak or \"another plan\"."), _payload(state), _names(state))
    day = plan["days"][cur[0]]
    if day["stops"] and all(s.get("status") == "done" for s in day["stops"]) and cur[0] == len(plan["days"]) - 1:
        return render_plan(state, arabic, "وقت الخطة قرّب يخلص، فما ضفت أماكن جديدة 🙂 إذا بدك رحلة جديدة احكيلي «خطة ثانية» 👇" if arabic else
                           "The plan is almost over, so I didn't add new places. Say \"another plan\" for a new one 👇"), _payload(state), _names(state)
    legs = [s["distance_km"] for s in day["stops"][1:] if s.get("distance_km")]
    longest = max(legs, default=0)
    before = len(old)
    dropped = None
    if CLOSER_RE.search(norm) and old_longest and longest >= old_longest - 0.3 and len(day["stops"]) - done > 2:
        snapshot = copy.deepcopy(day)
        far = _farthest_stop(day, done)
        prefs["n_override"] = len(day["stops"]) - done - 1
        if _replan_day(state, cur[0], done, exclude_extra=[far["place_id"]]):
            day = plan["days"][cur[0]]
            legs = [s["distance_km"] for s in day["stops"][1:] if s.get("distance_km")]
            longest = max(legs, default=0)
            dropped = far["name"] if arabic else (far["name_en"] or far["name"])
        else:
            plan["days"][cur[0]] = snapshot
            day = snapshot
    after = len(day["stops"])
    if more_req and after <= before:
        prefs.pop("n_override", None)
        return (("ما لقيت مكان زيادة قريب بيناسب مزاجك وبيكون مفتوح بهالوقت 😕 بتقدر تحكيلي «بدي أماكن داخلية» أو «خطة ثانية» أو تغيّر المزاج، مثلاً «بدي كمان كافيه»." if arabic else
                 "I couldn't find another nearby place that fits your mood and is open then. Try \"indoor places\" or \"another plan\"."),
                _payload(state), _names(state))
    if any(c[1] == "more outdoor places" for c in changes) and not any(
            s["category"] in ctx.OUTDOOR for s in day["stops"] if s.get("status") != "done"):
        cond = (day.get("weather") or {}).get("condition")
        arr = [_clock_to_min(s["arrival"]) for s in day["stops"] if s.get("status") != "done" and s.get("arrival")]
        arr = [m + 1440 if m < 300 else m for m in arr] or [day["start_min"]]
        dark = min(arr) >= ctx.prayer_times(datetime.date.fromisoformat(day["date"]))["maghrib"]
        if cond in ("rain", "snow") or day.get("rain_override"):
            why = ("حاولت أزيد أماكن مفتوحة، بس الجو ماطر فخليت الأماكن داخلية أحسنلك ☔", "I tried, but it's rainy so I kept indoor places ☔")
        elif cond == "cold":
            why = ("حاولت أزيد أماكن مفتوحة، بس الجو بارد فخليت الأماكن الدافية أحسنلك 🧥", "I tried, but it's cold so I kept cosy indoor places 🧥")
        elif dark:
            why = ("حاولت أزيد أماكن مفتوحة، بس الدنيا بتكون ليل بهالوقت فخليت الأماكن اللي بتنفع بالليل 🌙", "I tried, but it'll be dark then, so I kept places that suit the evening 🌙")
        else:
            why = ("حاولت أزيد أماكن مفتوحة، بس ما لقيت أماكن برا مفتوحة وقريبة بهالوقت", "I tried, but found no open outdoor places nearby at that time")
        changes = [why if c[1] == "more outdoor places" else c for c in changes]
        if len(changes) == 1:
            intro = (why[0] if arabic else why[1]) + " 👇"
            return render_plan(state, arabic, intro), _payload(state), _names(state)
    hop = None
    if area[1] and done and prefs["transport"] in ("walk", "bus") and len(day["stops"]) > done:
        nxt = day["stops"][done]
        if (nxt.get("distance_km") or 0) > _radius(prefs) * 1.7 or (nxt.get("travel_minutes") or 0) > 25:
            hop = nxt
    if arabic:
        intro = "تمام، " + "، و".join(c[0] for c in changes)
        if CLOSER_RE.search(norm) and legs:
            intro += f" (أطول مشوار بين مكانين هلأ حوالي {longest:g} كم)"
        if dropped:
            intro += f"\nشلت {dropped} لأنه كان أبعد مكان عن الباقي، وصارت الأماكن بمنطقة وحدة."
        elif after < before and not FEWER_RE.search(norm):
            intro += f"\nملاحظة: صاروا {after} أماكن بدل {before} لأنه ما في أماكن كفاية بتناسبك بهالقرب."
        if hop:
            intro += f"\nأول مشوار لـ{area[0]} أطول شوي ({_minutes_text(hop['travel_minutes'])} {MODE_AR[hop.get('leg_mode') or prefs['transport']]})، إذا بتحب خذ تكسي لهناك 🚕"
        intro += " 👇"
    else:
        intro = "Done: " + ", ".join(c[1] for c in changes)
        if CLOSER_RE.search(norm) and legs:
            intro += f" (longest drive between stops now ~{longest:g} km)"
        if dropped:
            intro += f"\nI dropped {dropped}, the stop farthest from the rest, so everything is in one area."
        elif after < before and not FEWER_RE.search(norm):
            intro += f"\nNote: {after} stops instead of {before}; not enough matching places that close together."
        if hop:
            intro += f"\nThe first hop to {area[0]} is a bit longer ({hop['travel_minutes']} min); a taxi there is an option 🚕"
        intro += " 👇"
    return render_plan(state, arabic, intro), _payload(state), _names(state)


def _farthest_stop(day, done=0):
    stops = [s for s in day["stops"][done:]]
    def spread(st):
        return sum(_km((st["lat"], st["lon"]), (o["lat"], o["lon"])) for o in stops if o is not st)
    return max(stops, key=spread)


def _closed_report(norm):
    return bool(CLOSED_RE.search(norm)) and not CLOSED_QUESTION_RE.search(norm) or bool(
        re.search(r"(لقيته|لقيتها|طلع|طلعت|كان|كانت|صار|it was|it is|it's)\s*\S*\s*(مسكر|مغلق|سكر|مقفل|closed)", norm))


MOSQUE_ASK_RE = re.compile(r"(موقع|رابط|لوكيشن|لوكيشين|وين|عنوان|location|link|where|directions|map)")
MOSQUE_WORD_RE = re.compile(r"(مسجد|جامع|مصلى|المسجد|الجامع|mosque)")


def _mosque_location(state, message, norm, arabic):
    if not (MOSQUE_ASK_RE.search(norm) and MOSQUE_WORD_RE.search(norm)):
        return None
    plan = state.get("plan") or {}
    notes = []
    for d in plan.get("days", []):
        for n in _day_prayers(d, state["prefs"]["transport"]):
            if n.get("mosque"):
                notes.append(n)
    _, planner, _ = _services()
    pool = {p.place_id: p for p in planner.dataset if "مساجد و اماكن دينية" in p.categories}
    msg = _n(message)
    low = (message or "").lower()

    def score(name_ar, name_en):
        core = re.sub(r"^(ال)?(مسجد|جامع)\s*", "", _n(name_ar or "")).strip()
        hit = core and core in msg
        hit_en = name_en and re.sub(r"\b(mosque|masjid)\b", "", name_en.lower()).strip() in low and len(name_en) > 3
        return 2 if hit else 1 if hit_en else 0
    best = None
    for n in notes:
        p = pool.get(n["place_id"])
        if p and score(p.name_ar, p.name_en):
            best = p
            break
    if best is None:
        ranked = sorted(pool.values(), key=lambda p: -score(p.name_ar, p.name_en))
        if ranked and score(ranked[0].name_ar, ranked[0].name_en):
            best = ranked[0]
    if best is None and len({n["place_id"] for n in notes}) == 1:
        best = pool.get(notes[0]["place_id"])
    if best is None:
        if not notes:
            return None
        names = list(dict.fromkeys(n["mosque"] if arabic else n["mosque_en"] for n in notes))
        return (("أي مسجد بدك؟ 🕌 " + " · ".join(f"«{x}»" for x in names)) if arabic else
                "Which mosque? 🕌 " + " · ".join(f'"{x}"' for x in names))
    url = _maps_url(None, [{"lat": best.latitude, "lon": best.longitude, "place_id": best.place_id}], "walk", single_leg=True)
    if arabic:
        return f"🕌 {best.name_ar}\n📍 {url}"
    return f"🕌 {best.name_en or best.name_ar}\n📍 {url}"


def _handle_planned(state, message, arabic, place_finder, location, category_finder=None):
    norm = _n(message)
    plan = state["plan"]
    if END_RE.search(norm):
        state["stage"] = "ended"
        return (("تمام، لغيت الخطة. إذا بدك رحلة جديدة بس احكيلي «خططلي رحلة» 👋" if arabic else
                 "OK, plan cancelled. Say \"plan a trip\" whenever you want a new one 👋"), _payload(state), [])
    if re.search(r"(?<!\w)(?:انهاء الرحله|انهي الرحله|خلصت رحلتي|end the trip|finish the trip)(?!\w)", norm) and len(norm.split()) <= 4:
        state["stage"] = "finished"
        return (("هيك خلصت رحلتك 🎉 بتمنى تكون انبسطت واستمتعت 🤍 إذا بدك رحلة جديدة احكيلي «خططلي رحلة»." if arabic else
                 "Your trip is finished 🎉 I hope you enjoyed it 🤍 Say \"plan a trip\" for a new one."), _payload(state), [])
    if SHOW_RE.search(norm) or RESTORE_RE.search(norm):
        return render_plan(state, arabic, "هاي خطتك الحالية 👇" if arabic else "Here is your current plan 👇"), _payload(state), _names(state)
    mosque_reply = _mosque_location(state, message, norm, arabic)
    if mosque_reply:
        return mosque_reply, _payload(state), _names(state)
    if NEW_PLAN_RE.search(norm):
        t = parse_time(norm)
        if set(t) - {"date_offset"}:
            prefs = state["prefs"]
            for k in ("start_now", "shifted"):
                prefs.pop(k, None)
            prefs.update(t)
            prefs.pop("n_override", None)
            return _finish(state, arabic, location, "تمام، رتبتلك خطة جديدة بالوقت اللي بدك إياه 👇" if arabic else
                           "Sure, here is a new plan for that time 👇")
        used = [s["place_id"] for d in plan["days"] for s in d["stops"]]
        state["prefs"]["excluded"] = sorted(set(state["prefs"].get("excluded", [])) | set(used))
        return _finish(state, arabic, location, "ولا يهمك، هاي خطة ثانية بأماكن مختلفة 👇" if arabic else
                       "Sure, here is a different plan 👇")
    if _closed_report(norm):
        found = _find_stop(state, message, norm, place_finder)
        if found is None:
            return (("ولا يهمك 🙂 أي مكان لقيته مسكّر؟ احكيلي رقمه بالخطة أو اسمه، مثلاً «رقم 2 مسكّر»." if arabic else
                     "No problem. Which place was closed? Tell me its number or name, e.g. \"number 2 is closed\"."),
                    _payload(state), _names(state))
        res = _swap_stop(state, found[0], found[1], "closed", arabic)
        if not res:
            return (("للأسف ما لقيت بديل مفتوح قريب هلأ 😕 جرّب «خطة ثانية»." if arabic else
                     "Sorry, no open alternative nearby right now. Try \"another plan\"."), _payload(state), _names(state))
        old, new, url = res
        is_today = plan["days"][found[0]]["date"] == ctx.now().date().isoformat()
        when_ar = "ومفتوح هلأ" if is_today else "ومفتوح بنفس الوقت"
        when_en = "open now" if is_today else "open at that time"
        far_alt = (new.get("distance_km") or 0) > _radius(state["prefs"])
        near_ar = (f"أقرب بديل {'مفتوح هلأ' if is_today else 'مفتوح بنفس الوقت'} لقيته ({new['distance_km']:g} كم)" if far_alt
                   else f"قريب {when_ar}")
        near_en = (f"the nearest alternative {when_en} I found ({new['distance_km']:g} km)" if far_alt
                   else f"it's close and {when_en}")
        intro = (f"ولا يهمك! بما إنه {old['name']} مسكّر، روح على {new['name']} ({new['category']}) — {near_ar}. "
                 f"الطريق: {new['directions_url']}" if arabic else
                 f"No problem! Since {old['name_en'] or old['name']} is closed, go to {new['name_en'] or new['name']} "
                 f"instead — {near_en}. Directions: {new['directions_url']}")
        also = _removed_text(old, arabic, "", "").rstrip(" 👇")
        return render_plan(state, arabic, intro + also + ("\n\nوهاي الخطة بعد التعديل 👇" if arabic else "\n\nUpdated plan 👇")), _payload(state), _names(state)
    if RAIN_RE.search(norm) and not CLOSED_QUESTION_RE.search(norm.replace("؟", "")):
        state["prefs"]["weather_override"] = "rain"
        cur = plan.get("current", [0, 0])
        for d in plan["days"]:
            d["rain_override"] = True
        ok = _replan_day(state, cur[0], cur[1], start_now=True)
        intro = ("☔ ولا يهمك، بدّلت باقي الخطة لأماكن داخلية ودافية 👇" if arabic else
                 "☔ No worries, I switched the rest of the plan to indoor places 👇")
        if ok and all(s.get("status") == "done" for s in plan["days"][cur[0]]["stops"]):
            intro = ("☔ ولا يهمك، وقت الخطة قرّب يخلص فما ضفت أماكن جديدة. دير بالك على حالك 🤍" if arabic else
                     "☔ No worries, the plan is almost over so I didn't add new places. Stay dry 🤍")
        if not ok:
            intro = "ما لقيت أماكن داخلية مفتوحة كفاية، بس هاي الخطة الحالية 👇" if arabic else "Not enough indoor places open; current plan 👇"
        return render_plan(state, arabic, intro), _payload(state), _names(state)
    tr = parse_transport(norm)
    if tr and tr != state["prefs"].get("transport") and re.search(r"(صرت|رح|بدي|غير|بدل|switch|now|instead|بطلت)", norm):
        state["prefs"]["transport"] = tr
        cur = plan.get("current", [0, 0])
        _replan_day(state, cur[0], cur[1])
        return render_plan(state, arabic, ("تمام، عدّلت الخطة على " + TRANSPORT_AR[tr] + " 👇") if arabic else
                           "Updated for " + TRANSPORT_EN[tr] + " 👇"), _payload(state), _names(state)
    t = parse_time(norm)
    if ((t.get("start_min") is not None or t.get("date_offset")) and not NEXT_RE.search(norm)
            and not re.search(r"(?:رقم|number)\s*\d", norm)
            and re.search(r"(بدي|خليها|خلي|غير|بدل|ابلش|بلش|نبلش|بكرا|make it|start|move|change)", norm)):
        prefs = state["prefs"]
        for k in ("start_now", "shifted"):
            prefs.pop(k, None)
        prefs.update(t)
        prefs.pop("n_override", None)
        return _finish(state, arabic, location, "تمام، رتبتلك الخطة على الوقت الجديد 👇" if arabic else
                       "Sure, here is the plan for the new time 👇")
    refined = _refine(state, message, norm, arabic)
    if refined is not None:
        return refined
    if REMOVE_RE.search(norm) and not REPLACE_WORDS_RE.search(norm):
        num = re.search(r"(?:رقم|number|no\.?|#)\s*(\d+)", norm)
        cur_day = plan["days"][min(plan.get("current", [0, 0])[0], len(plan["days"]) - 1)]
        if num and int(num.group(1)) > len(cur_day["stops"]):
            n = len(cur_day["stops"])
            return ((_bad_number_text(n, "تشيله") if arabic else
                     f"Your plan has only {n} stops; give a number from 1 to {n} or the place name."),
                    _payload(state), _names(state))
        found = _find_stop(state, message, norm, place_finder)
        explicit = found is not None and (num or any(re.search(p, norm.strip()) for p, _ in ORDINALS) or any(
            _n(s["name"] or "") in norm for d in plan["days"] for s in d["stops"]))
        if not explicit:
            cats, hits = _category_stops(state, message, category_finder)
            if hits:
                return _remove_category(state, hits, arabic)
            if cats and len(norm.split()) <= 4:
                return _category_missing_reply(state, cats[0], arabic)
        if explicit and plan["days"][found[0]]["stops"][found[1]].get("status") == "done":
            return _done_stop_reply(state, found, arabic)
        if explicit:
            old = _remove_stop(state, found[0], found[1])
            if old is None:
                return (("هاد آخر مكان بالخطة 🙂 إذا بدك تغيّره احكيلي «غيّر رقم " + str(found[1] + 1) + "»، أو «الغي الخطة»." if arabic else
                         "That's the last stop in the plan; say \"change it\" or \"cancel the plan\"."), _payload(state), _names(state))
            return render_plan(state, arabic, _removed_text(old, arabic, f"تمام، شلت {old['name']} من الخطة",
                                                            f"Done, removed {old['name_en'] or old['name']}",
                                                            _gap_after_remove(state, found[0]))), _payload(state), _names(state)
    if SWAP_RE.search(norm):
        num = re.search(r"(?:رقم|number|no\.?|#)\s*(\d+)", norm)
        ordinal = int(num.group(1)) - 1 if num else next((idx for p, idx in ORDINALS if re.search(p, norm.strip())), None)
        cur_day = plan["days"][min(plan.get("current", [0, 0])[0], len(plan["days"]) - 1)]
        if ordinal is not None and ordinal >= len(cur_day["stops"]):
            n = len(cur_day["stops"])
            return ((_bad_number_text(n, "تغيّره") if arabic else
                     f"Your plan has only {n} stops; give a number from 1 to {n} or the place name."),
                    _payload(state), _names(state))
        found = _find_stop(state, message, norm, place_finder)
        explicit = found is not None and (any(re.search(p, norm.strip()) for p, _ in ORDINALS) or any(
            _n(s["name"] or "") in norm for d in plan["days"] for s in d["stops"]))
        target_cat = None
        if not explicit and ordinal is None:
            cats, hits = _category_stops(state, message, category_finder)
            if hits:
                found, explicit = hits[0], True
                target_cat = plan["days"][found[0]]["stops"][found[1]]["category"]
            elif cats and len(norm.split()) <= 3:
                return _category_missing_reply(state, cats[0], arabic)
        if found is not None and (explicit or re.search(r"(المكان|هاد|هذا|this)", norm)) and \
                plan["days"][found[0]]["stops"][found[1]].get("status") == "done":
            return _done_stop_reply(state, found, arabic)
        if explicit or re.search(r"(المكان|هاد|هذا|this)", norm):
            want = []
            if category_finder:
                try:
                    want = [c for c in (category_finder(message) or []) if c not in ("مساجد و اماكن دينية", target_cat)]
                except Exception:
                    want = []
            if not want:
                want = [c for c, w in (parse_moods(norm)[1] or {}).items() if w >= 1.0 and c not in ("مساجد و اماكن دينية", target_cat)]
            res = _swap_stop(state, found[0], found[1], "swap", arabic, tuple(want))
            if res:
                old, new, _ = res
                head_ar = f"تمام، شلت {old['name']} وحطيت بداله {new['name']} ({new['category']})"
                head_en = f"Done, replaced {old['name_en'] or old['name']} with {new['name_en'] or new['name']}"
                if (new.get("distance_km") or 0) > _radius(state["prefs"]) * 1.2:
                    mode = new.get("leg_mode") or state["prefs"]["transport"]
                    head_ar += f"\nهاد أقرب {new['category']} لقيته مفتوح بهالوقت، المشوار إله حوالي {_minutes_text(new['travel_minutes'])} {MODE_AR[mode]}"
                    head_en += f"\nIt's the nearest {CATEGORY_EN.get(new['category'], 'option')} open then, about {new['travel_minutes']} min away"
                intro = _removed_text(old, arabic, head_ar, head_en)
                return render_plan(state, arabic, intro), _payload(state), _names(state)
            n = found[1] + 1
            if want:
                return ((f"ما لقيت مكان من نوع «{want[0]}» قريب ومفتوح بهالوقت بدل رقم {n} 😕 جرّب «غيّر رقم {n}» بس، وأنا بختارلك بديل مناسب." if arabic else
                         f"I couldn't find a nearby {want[0]} open at that time for stop {n}. Try just \"change number {n}\"."),
                        _payload(state), _names(state))
            return ((f"ما لقيت بديل قريب بيناسب وقتك ومزاجك بدل رقم {n} 😕 إذا بدك بشيله من الخطة، احكيلي «شيل رقم {n}»، أو جرّب «خطة ثانية»." if arabic else
                     f"I couldn't find a nearby alternative for stop {n} that fits. Say \"remove number {n}\" or \"another plan\"."),
                    _payload(state), _names(state))
    if (REMOVE_RE.search(norm) or SWAP_RE.search(norm)) and _bare_edit(norm):
        return _which_stop_reply(state, arabic, bool(REMOVE_RE.search(norm)) and not REPLACE_WORDS_RE.search(norm))
    if NEXT_RE.search(norm) and not END_RE.search(norm):
        di, si = plan.get("current", [0, 0])
        day = plan["days"][di]
        if si < len(day["stops"]):
            day["stops"][si]["status"] = "done"
        si += 1
        if si >= len(day["stops"]):
            if di + 1 < len(plan["days"]):
                di, si = di + 1, 0
            else:
                plan["current"] = [di, si]
                state["stage"] = "finished"
                return (("خلصت الرحلة 🎉 إن شاء الله انبسطت! إذا بدك رحلة ثانية احكيلي «خططلي رحلة»." if arabic else
                         "That's the whole trip 🎉 Hope you enjoyed it!"), _payload(state), [])
        plan["current"] = [di, si]
        st = plan["days"][di]["stops"][si]
        if arabic:
            msg = (f"يعطيك العافية 👏 المحطة الجاية: {st['name']} ({st['category']})"
                   + (f"، {_minutes_text(st['travel_minutes'])} {_leg_icon(st.get('leg_mode') or state['prefs']['transport'])}" if st['travel_minutes'] else "")
                   + (f"، الموعد المقترح {_fmt(st['arrival'], True)}" if st['arrival'] else "")
                   + f".\nالطريق: {st['directions_url']}")
        else:
            msg = (f"Nice 👏 Next stop: {st['name_en'] or st['name']}"
                   + (f", {st['travel_minutes']} min" if st['travel_minutes'] else "")
                   + f".\nDirections: {st['directions_url']}")
        return msg, _payload(state), [st["name"]]
    return None


def _category_stops(state, message, category_finder):
    cats = []
    if category_finder:
        text = _n(message)
        want = []
        for tok in text.split():
            if len(tok) > 3 and tok[0] in "بل":
                try:
                    want += [c for c in (category_finder(tok[1:]) or []) if c]
                except Exception:
                    pass
        for t in (text, message):
            try:
                cats += [c for c in (category_finder(t) or []) if c and c not in cats]
            except Exception:
                pass
        rest = [c for c in cats if c not in want]
        cats = rest or cats
    if not cats:
        return [], []
    plan = state["plan"]
    di = min(plan.get("current", [0, 0])[0], len(plan["days"]) - 1)
    hits = [(di, si) for si, st in enumerate(plan["days"][di]["stops"])
            if st.get("status") != "done" and st.get("category") in cats]
    return cats, hits


def _remove_category(state, hits, arabic):
    plan = state["plan"]
    removed = []
    for di, si in sorted(hits, key=lambda x: -x[1]):
        old = _remove_stop(state, di, si)
        if old is None:
            break
        removed.append(old)
    if not removed:
        st = plan["days"][hits[0][0]]["stops"][hits[0][1]]
        n = hits[0][1] + 1
        return (("هاد آخر مكان بالخطة 🙂 إذا بدك تغيّره احكيلي «غيّر رقم " + str(n) + "»، أو «الغي الخطة»." if arabic else
                 f"{st['name_en'] or st['name']} is the last stop; say \"change it\" or \"cancel the plan\"."), _payload(state), _names(state))
    if len(removed) == 1:
        old = removed[0]
        return render_plan(state, arabic, _removed_text(old, arabic, f"تمام، شلت {old['name']} من الخطة",
                                                        f"Done, removed {old['name_en'] or old['name']}",
                                                        _gap_after_remove(state, hits[0][0]))), _payload(state), _names(state)
    names_ar = "، ".join(o["name"] for o in reversed(removed))
    names_en = ", ".join(o["name_en"] or o["name"] for o in reversed(removed))
    return render_plan(state, arabic, f"تمام، شلت {names_ar} من الخطة 👇" if arabic else f"Done, removed {names_en} 👇"), _payload(state), _names(state)


def _category_missing_reply(state, cat, arabic):
    label = CATEGORY_EN.get(cat, cat) if not arabic else cat
    return ((f"ما في «{label}» بخطتك أصلاً 🙂 احكيلي رقم المكان أو اسمه، مثلاً «شيل رقم 2» أو «غيّر رقم 2»." if arabic else
             f"There's no {label} in your plan 🙂 Tell me the stop number or name, e.g. \"remove number 2\"."),
            _payload(state), _names(state))


_BARE_EDIT_WORDS = {"شيل", "شيلي", "شيله", "احذف", "احذفي", "اشطب", "بلاش", "غير", "غيري", "غيره", "بدل", "بدلي", "بدله",
                    "مكان", "المكان", "اماكن", "الاماكن", "محطه", "المحطه", "واحد", "وحده", "شي", "اشي", "من", "بالخطه",
                    "الخطه", "بالرحله", "الرحله", "ممكن", "لو", "سمحت", "بدي", "كمان", "منهم", "فيهم", "replace", "swap",
                    "change", "remove", "delete", "skip", "drop", "a", "an", "one", "place", "stop", "from", "the", "plan",
                    "trip", "please", "of", "them"}


def _bare_edit(norm):
    words = re.findall(r"\w+", norm)
    return bool(words) and len(words) <= 5 and all(w in _BARE_EDIT_WORDS for w in words)


def _which_stop_reply(state, arabic, remove):
    plan = state["plan"]
    di = min(plan.get("current", [0, 0])[0], len(plan["days"]) - 1)
    left = [(i, s) for i, s in enumerate(plan["days"][di]["stops"]) if s.get("status") != "done"]
    if remove:
        verb_ar, verb_en, quick = "تشيله", "remove", [f"شيل رقم {i + 1}" for i, _ in left] if arabic else [f"remove number {i + 1}" for i, _ in left]
    else:
        verb_ar, verb_en, quick = "تغيّره", "change", [f"غيّر رقم {i + 1}" for i, _ in left] if arabic else [f"change number {i + 1}" for i, _ in left]
    lines = "\n".join(f"{i + 1}. {s['name'] if arabic else (s.get('name_en') or s['name'])}" for i, s in left)
    if arabic:
        example = "شيل رقم 2" if remove else "غيّر رقم 2 بكافيه"
        text = f"أكيد 🙂 أي مكان بدك {verb_ar}؟ احكيلي رقمه أو اسمه، مثلاً «{example}»:\n{lines}"
    else:
        example = "remove number 2" if remove else "change number 2"
        text = f"Sure 🙂 Which place do you want to {verb_en}? Tell me its number or name, e.g. \"{example}\":\n{lines}"
    payload = _payload(state, quick=quick[:6])
    return text, payload, _names(state)


def _done_stop_reply(state, found, arabic):
    st = state["plan"]["days"][found[0]]["stops"][found[1]]
    return ((f"رقم {found[1] + 1} ({st['name']}) خلصته أصلاً ✅ بتقدر تغيّر أو تشيل الأماكن اللي لسا ما رحتلها." if arabic else
             f"Stop {found[1] + 1} ({st['name_en'] or st['name']}) is already done ✅ You can change the stops still ahead."),
            _payload(state), _names(state))


def pending_question(state, arabic):
    if state and state.get("stage") == "choosing" and state.pop("side_pending", None) and state.get("steps"):
        import trip_steps
        return ("وبالنسبة للرحلة: " if arabic else "Back to your trip: ") + trip_steps.reminder_text(state, arabic)
    if not state or state.get("stage") != "asking" or not state.pop("side_pending", None) or not state.get("asked"):
        return None
    text = re.sub(r"[،,]?\s*(أو اختار|or pick)[^:]*:\s*$", "؟" if arabic else "?", _questions(arabic)[state["asked"]][0])
    return ("وبالنسبة للرحلة: " if arabic else "Back to your trip: ") + text


def _after_trip(state, message, norm, arabic, location, is_other_query):
    mosque_reply = _mosque_location(state, message, norm, arabic)
    if mosque_reply:
        return mosque_reply, _payload(state), []
    if is_other_query(message) and not RESTORE_RE.search(norm):
        return None
    stage = state.get("stage")
    if RESTORE_RE.search(norm) or (SHOW_RE.search(norm) and stage != "finished"):
        state["stage"] = "planned"
        return render_plan(state, arabic, "رجّعتلك الخطة 👇" if arabic else "Here's your plan back 👇"), _payload(state), _names(state)
    if NEW_PLAN_RE.search(norm):
        state["stage"] = "planned"
        state["prefs"].pop("n_override", None)
        return _handle_planned(state, message, arabic, None, location)
    trip_cmd = (END_RE.search(norm) or NEXT_RE.search(norm) or CLOSER_RE.search(norm) or FEWER_RE.search(norm)
                or MORE_RE.search(norm) or CHEAPER_RE.search(norm) or SHOW_RE.search(norm) or _closed_report(norm)
                or re.search(r"(?:رقم|number)\s*\d", norm) or INDOOR_RE.search(norm) or RAIN_RE.search(norm)
                or ((SWAP_RE.search(norm) or REMOVE_RE.search(norm)) and (TRIP_WORDS_RE.search(norm) or any(re.search(p, norm.strip()) for p, _ in ORDINALS)))
                or (parse_time(norm) and (re.search(r"(خليها|خلي|ابلش|بلش|نبلش|make it|start)", norm) or TRIP_WORDS_RE.search(norm))))
    if not trip_cmd:
        return None
    if not (TRIP_WORDS_RE.search(norm) or END_RE.search(norm) or re.search(r"(?:رقم|number)\s*\d", norm)
            or any(re.search(p, norm.strip()) for p, _ in ORDINALS)):
        return None
    if stage == "finished":
        text = ("الرحلة خلصت 🎉 إذا بدك أرجعلك نفس الخطة احكيلي «رجّع الخطة»، أو «خطة ثانية» لخطة جديدة على نفس طلباتك."
                if arabic else "That trip is finished 🎉 Say \"bring the plan back\" to see it again, or \"another plan\" for a new one.")
    else:
        text = ("الخطة ملغية هلأ 🙂 إذا بدك أرجعها احكيلي «رجّع الخطة»، أو «خطة ثانية» لخطة جديدة على نفس طلباتك، أو «خططلي رحلة» من الأول."
                if arabic else "That plan is cancelled. Say \"bring the plan back\", \"another plan\", or \"plan a trip\" to start over.")
    return text, _payload(state), []


def _chosen_trip_done(norm):
    import trip_steps
    return bool(trip_steps.DONE_VISIT_RE.search(norm) or trip_steps.END_TRIP_RE.search(norm))


def _language(message, state, arabic):
    has_ar = re.search(r"[\u0600-\u06FF]", message or "")
    has_en = re.search(r"[A-Za-z]", message or "")
    if has_ar:
        return True
    if has_en and (state or {}).get("arabic") and re.fullmatch(
            r"\s*(?:(?:ok|okay|k|done|next|yes|yeah|no|thanks|thx|ty|cool|nice|wow|lol|bye|hi|hello|go|yalla)[\s!.]*){1,2}\d?\s*",
            (message or "").lower()):
        return True
    if has_en:
        return False
    return (state or {}).get("arabic", arabic)


def trip_steps_resume(norm):
    import trip_steps
    return bool(trip_steps.RESUME_RE.search(norm))


def handle(message, state, arabic=True, place_finder=None, category_finder=None, location=None, is_other_query=None):
    is_other_query = is_other_query or (lambda _t: False)
    stage = (state or {}).get("stage")
    arabic = _language(message, state, arabic)
    if state:
        state["arabic"] = arabic
    if wants_trip(message) and not (stage == "planned" and NEW_PLAN_RE.search(_n(message))):
        new_state, result = start(message, arabic, category_finder, location)
        new_state["arabic"] = arabic
        return new_state, result
    norm = _n(message)
    if state and stage == "choosing" and state.get("steps"):
        import trip_steps
        return state, trip_steps.handle(state, message, arabic, location, is_other_query, category_finder, place_finder)
    if state and stage in ("planned", "finished") and state.get("steps") and (state.get("plan") or {}).get("chosen") \
            and _n(message) and trip_steps_resume(norm):
        import trip_steps
        state.pop("await_rating", None)
        state["stage"] = "choosing"
        return state, trip_steps.show_types(state, arabic, "تمام، منكمّل 👍 " if arabic else "OK, let's continue 👍 ")
    if state and stage == "planned" and state.get("await_rating"):
        import trip_steps
        rating = trip_steps.parse_rating(message)
        if rating:
            return state, trip_steps.rating_reply(state, rating, arabic)
        if re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", message.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))):
            return state, (("التقييم من 1 لـ 5 🙂 اختار رقم من 1 لـ 5 ⭐" if arabic else "The rating is from 1 to 5 🙂 Pick a number from 1 to 5 ⭐"),
                           _payload(state, "rating", ["⭐ 1", "⭐⭐ 2", "⭐⭐⭐ 3", "⭐⭐⭐⭐ 4", "⭐⭐⭐⭐⭐ 5"]), [])
        if (trip_steps.FINISH_RE.search(norm) and len(norm.split()) <= 3) or (
                len(norm.split()) <= 2 and re.fullmatch(r"\s*(?:ok|okay|اوك|اوكي|تمام|ماشي|طيب|👍)\s*[!.]*\s*", norm.lower())):
            return state, trip_steps.rating_again(state, arabic)
    if state and stage == "planned" and (state.get("plan") or {}).get("chosen") and len(norm.split()) <= 3 and _chosen_trip_done(norm):
        state["stage"] = "finished"
        return state, (("يعطيك العافية 🤍 هيك خلصت رحلتك. إذا بدك رحلة جديدة احكيلي «خططلي رحلة»، أو «رجّع الخطة» عشان تشوفها." if arabic else
                        "Well done 🤍 Your trip is finished. Say \"plan a trip\" for a new one, or \"bring the plan back\" to see it."),
                       _payload(state), [])
    if state and stage == "planned" and (state.get("plan") or {}).get("chosen") and state.get("steps"):
        if RESTORE_RE.search(norm) or SHOW_RE.search(norm):
            return state, (render_plan(state, arabic, "هاي رحلتك 👇" if arabic else "Here's your trip 👇"), _payload(state), _names(state))
        edit = (SWAP_RE.search(norm) or REMOVE_RE.search(norm)) and (
            re.search(r"(?:رقم|number)\s*\d", norm) or TRIP_WORDS_RE.search(norm) or any(re.search(p, norm.strip()) for p, _ in ORDINALS))
        if not edit:
            state["stage"] = "finished"
            state.pop("await_rating", None)
            return state, None
    if state and stage in ("asking", "planned", "finished", "cancelled", "ended") and RELAX_RE.search(norm) and (
            stage != "asking" or re.search(r"(خطط|رحله|خطه|plan|trip)", norm)) and not (
            stage in ("finished", "cancelled", "ended") and (state.get("plan") or {}).get("chosen")):
        prefs = state.setdefault("prefs", {"answered": []})
        for step in ("excluded", "mood"):
            _relax(prefs, step)
        prefs["radius_factor"] = max(prefs.get("radius_factor", 1.0), 1.0)
        prefs.pop("n_override", None)
        return state, _finish(state, arabic, location,
                              "تمام، خليتها على ذوقي: أحلى الأماكن اللي بتناسب وقتك ومشوارك 👇" if arabic else
                              "Sure, here's my pick: the best places for your time and way of getting around 👇")
    if state and stage in ("finished", "cancelled", "ended") and state.get("plan"):
        after = _after_trip(state, message, norm, arabic, location, is_other_query)
        if after is not None:
            return state, after
    if not state or stage not in ("asking", "planned"):
        return state, None
    if stage == "asking":
        if _has_sub(norm, CANCEL_WORDS):
            state["stage"] = "cancelled"
            return state, (("تمام، لغيت. إذا غيرت رأيك احكيلي «خططلي رحلة» 😊" if arabic else
                            "OK, cancelled. Say \"plan a trip\" any time 😊"), _payload(state), [])
        result = _continue_questions(state, message, arabic, category_finder, location, is_other_query)
        return state, result
    return state, _handle_planned(state, message, arabic, place_finder, location, category_finder)
