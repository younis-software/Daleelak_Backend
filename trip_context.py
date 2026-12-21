import datetime
import json
import math
import os
import threading
import time
import urllib.parse
import urllib.request

AMMAN = (31.9539, 35.9106)
JORDAN_TZ = datetime.timezone(datetime.timedelta(hours=3))
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_TIMEOUT_S = 4
WEATHER_TTL_S = 1800

INDOOR = {"متاحف", "مولات", "كافيهات", "مطاعم", "مساجد و اماكن دينية", "سينما ومسارح", "مراكز ثقافية ومعارض",
          "حلويات ومخابز", "نوادي رياضية", "فنادق"}
OUTDOOR = {"حدائق", "اماكن أثرية", "شوارع ومناطق سياحية", "مزارع", "ملاهي", "اماكن كرة قدم (رياضة)",
           "الأماكن المائية", "مسابح", "اسواق شعبية"}
WATER = {"مسابح", "الأماكن المائية"}
SUNSET_SPOTS = {"اماكن أثرية", "شوارع ومناطق سياحية", "حدائق"}

PRAYER_NAMES_AR = {"fajr": "الفجر", "sunrise": "الشروق", "dhuhr": "الظهر", "asr": "العصر",
                   "maghrib": "المغرب", "isha": "العشاء"}
PRAYER_NAMES_EN = {"fajr": "Fajr", "sunrise": "Sunrise", "dhuhr": "Dhuhr", "asr": "Asr",
                   "maghrib": "Maghrib", "isha": "Isha"}

_clock = None
_weather_provider = None
_weather_cache = {}
_weather_lock = threading.Lock()


def set_clock(fn):
    global _clock
    _clock = fn


def set_weather_provider(fn):
    global _weather_provider
    _weather_provider = fn
    _weather_cache.clear()


def now():
    if _clock is not None:
        return _clock()
    return datetime.datetime.now(JORDAN_TZ).replace(tzinfo=None)


def fmt_clock(minutes, arabic=True):
    minutes = int(round(minutes)) % 1440
    h, m = divmod(minutes, 60)
    suffix = ("ص" if h < 12 else "م") if arabic else ("AM" if h < 12 else "PM")
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}"


def _julian(date):
    return date.toordinal() + 1721424.5


def _sun(jd):
    d = jd - 2451545.0
    g = math.radians((357.529 + 0.98560028 * d) % 360)
    q = (280.459 + 0.98564736 * d) % 360
    lam = math.radians((q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360)
    e = math.radians(23.439 - 0.00000036 * d)
    ra = math.degrees(math.atan2(math.cos(e) * math.sin(lam), math.cos(lam))) / 15 % 24
    decl = math.asin(math.sin(e) * math.sin(lam))
    eqt = q / 15 - ra
    eqt = (eqt + 12) % 24 - 12
    return decl, eqt


def _city_center():
    try:
        from city_context import CITY_CENTER, get_city
        return CITY_CENTER[get_city()]
    except ImportError:
        return AMMAN


def prayer_times(date=None, lat=None, lon=None, tz=3.0):
    if lat is None or lon is None:
        lat, lon = _city_center()
    date = date or now().date()
    decl, eqt = _sun(_julian(date) + 0.5 - tz / 24)
    phi = math.radians(lat)
    noon = 12 + tz - lon / 15 - eqt

    def hour_angle(altitude_deg):
        alt = math.radians(altitude_deg)
        cos_h = (math.sin(alt) - math.sin(phi) * math.sin(decl)) / (math.cos(phi) * math.cos(decl))
        return math.degrees(math.acos(max(-1.0, min(1.0, cos_h)))) / 15

    asr_alt = math.degrees(math.atan(1 / (1 + math.tan(abs(phi - decl)))))
    hours = {
        "fajr": noon - hour_angle(-18),
        "sunrise": noon - hour_angle(-0.833),
        "dhuhr": noon + 2 / 60,
        "asr": noon + hour_angle(asr_alt),
        "maghrib": noon + hour_angle(-0.833) + 2 / 60,
        "isha": noon + hour_angle(-18),
    }
    return {k: int(round(v * 60)) for k, v in hours.items()}


def day_part(minute, times):
    if minute < times["fajr"] or minute >= times["isha"] + 30:
        return "night"
    if minute < times["sunrise"] + 15:
        return "fajr"
    if minute < 11 * 60:
        return "morning"
    if minute < times["asr"]:
        return "noon"
    if minute < times["maghrib"] - 45:
        return "afternoon"
    if minute < times["maghrib"] + 45:
        return "sunset"
    return "evening"


DAY_PART_AR = {"fajr": "بعد الفجر", "morning": "الصبح", "noon": "الظهر", "afternoon": "العصر",
               "sunset": "وقت المغرب", "evening": "المسا", "night": "بالليل"}
DAY_PART_EN = {"fajr": "dawn", "morning": "morning", "noon": "midday", "afternoon": "afternoon",
               "sunset": "sunset", "evening": "evening", "night": "night"}

PART_FIT = {
    "fajr": {"حدائق": 1.0, "اماكن أثرية": 0.8, "شوارع ومناطق سياحية": 0.6, "مساجد و اماكن دينية": 0.8, "مطاعم": 0.5},
    "morning": {"حدائق": 0.9, "اماكن أثرية": 1.0, "متاحف": 0.9, "مراكز ثقافية ومعارض": 0.9, "مطاعم": 0.6, "كافيهات": 0.7, "اسواق شعبية": 0.7,
                "مساجد و اماكن دينية": 0.8, "مزارع": 0.8, "شوارع ومناطق سياحية": 0.6},
    "noon": {"متاحف": 1.0, "مولات": 0.9, "مطاعم": 1.0, "مساجد و اماكن دينية": 0.7, "اسواق شعبية": 0.7,
             "مسابح": 0.9, "الأماكن المائية": 0.9, "كافيهات": 0.7, "اماكن أثرية": 0.7, "مزارع": 0.8},
    "afternoon": {"مراكز ثقافية ومعارض": 0.8, "حلويات ومخابز": 0.8, "اسواق شعبية": 0.9, "شوارع ومناطق سياحية": 0.9, "حدائق": 0.9, "ملاهي": 0.9, "مسابح": 0.7,
                  "كافيهات": 0.8, "اماكن أثرية": 0.8, "مولات": 0.8, "مزارع": 0.8, "متاحف": 0.7},
    "sunset": {"شوارع ومناطق سياحية": 1.0, "اماكن أثرية": 1.0, "حدائق": 0.8, "كافيهات": 0.9},
    "evening": {"مطاعم": 1.0, "كافيهات": 1.0, "مولات": 0.9, "شوارع ومناطق سياحية": 0.9, "ملاهي": 0.8,
                "اسواق شعبية": 0.8, "اماكن كرة قدم (رياضة)": 0.8, "سينما ومسارح": 1.0, "حلويات ومخابز": 0.9},
    "night": {"مطاعم": 0.9, "كافيهات": 1.0, "مولات": 0.6, "شوارع ومناطق سياحية": 0.7, "اماكن كرة قدم (رياضة)": 0.7,
              "سينما ومسارح": 0.9, "حلويات ومخابز": 0.8},
}


def part_fit(category, part):
    return PART_FIT.get(part, {}).get(category, 0.5)


_RAIN_CODES = set(range(51, 68)) | set(range(80, 83)) | set(range(95, 100))
_SNOW_CODES = set(range(71, 78)) | {85, 86}
_CODE_AR = [((0,), "صافي ☀️", "clear ☀️"), ((1, 2), "غيوم خفيفة 🌤️", "partly cloudy 🌤️"),
            ((3,), "غائم ☁️", "cloudy ☁️"), ((45, 48), "ضباب 🌫️", "fog 🌫️")]


def _code_label(code, arabic):
    if code in _RAIN_CODES:
        return "مطر 🌧️" if arabic else "rain 🌧️"
    if code in _SNOW_CODES:
        return "ثلج ❄️" if arabic else "snow ❄️"
    for codes, ar, en in _CODE_AR:
        if code in codes:
            return ar if arabic else en
    return "متقلب" if arabic else "mixed"


def _fetch_open_meteo(lat, lon):
    params = {"latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}",
              "hourly": "temperature_2m,precipitation_probability,weather_code",
              "forecast_days": 8, "timezone": "Asia/Amman"}
    url = WEATHER_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "daleelak-trip-assistant/1.0"})
    with urllib.request.urlopen(req, timeout=WEATHER_TIMEOUT_S) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    hourly = data["hourly"]
    out = {}
    for t, temp, prob, code in zip(hourly["time"], hourly["temperature_2m"],
                                   hourly["precipitation_probability"], hourly["weather_code"]):
        out[t] = {"temp": temp, "precip_prob": prob, "code": code}
    return out


def _hourly(lat=None, lon=None):
    if lat is None or lon is None:
        lat, lon = _city_center()
    if os.environ.get("DALEELAK_WEATHER", "on").lower() in ("0", "off", "false", "no"):
        return None
    key = (round(lat, 2), round(lon, 2))
    with _weather_lock:
        hit = _weather_cache.get(key)
        if hit and time.time() - hit[0] < WEATHER_TTL_S:
            return hit[1]
    try:
        data = (_weather_provider or _fetch_open_meteo)(lat, lon)
    except Exception:
        data = None
    with _weather_lock:
        _weather_cache[key] = (time.time(), data)
    return data


def weather_for(date, start_min, end_min, lat=None, lon=None):
    data = _hourly(lat, lon)
    if not data:
        return None
    rows = []
    for minute in range(int(start_min) // 60 * 60, int(min(end_min, 23 * 60 + 59)) + 1, 60):
        key = f"{date.isoformat()}T{minute // 60:02d}:00"
        if key in data:
            rows.append(data[key])
    if not rows:
        return None
    temps = [r["temp"] for r in rows if r.get("temp") is not None]
    probs = [r["precip_prob"] for r in rows if r.get("precip_prob") is not None]
    codes = [r["code"] for r in rows if r.get("code") is not None]
    wet = sum(1 for c in codes if c in _RAIN_CODES | _SNOW_CODES)
    max_prob = max(probs) if probs else 0
    t_max = max(temps) if temps else None
    t_min = min(temps) if temps else None
    main_code = max(set(codes), key=codes.count) if codes else 0
    if wet >= max(1, len(codes) // 3) or max_prob >= 60:
        condition = "rain"
    elif t_max is not None and t_max >= 33:
        condition = "hot"
    elif t_max is not None and t_max <= 8:
        condition = "cold"
    else:
        condition = "nice"
    return {"date": date.isoformat(), "temp_min": t_min, "temp_max": t_max, "precip_prob_max": max_prob,
            "code": main_code, "condition": condition, "source": "open-meteo"}


def weather_text(w, arabic=True):
    if not w:
        return None
    label = _code_label(w["code"], arabic)
    if w["condition"] == "rain" and w["code"] not in _RAIN_CODES | _SNOW_CODES:
        label = "احتمال مطر 🌧️" if arabic else "chance of rain 🌧️"
    temp = f"{round(w['temp_min'])}–{round(w['temp_max'])}°" if w["temp_min"] is not None else ""
    prob = w["precip_prob_max"]
    if arabic:
        advice = {"rain": "رح أركّز على أماكن مسكّرة (داخلية)", "hot": "شوب، فخليت الأماكن المفتوحة للصبح أو العصر",
                  "cold": "برد، فركّزت على أماكن دافية وداخلية", "nice": "الجو حلو للأماكن المفتوحة"}[w["condition"]]
        return f"{label} {temp}، فرصة المطر {prob}% — {advice}"
    advice = {"rain": "focusing on indoor places", "hot": "hot, so outdoor spots go early or late",
              "cold": "cold, so mostly indoor and cosy places", "nice": "good weather for outdoor places"}[w["condition"]]
    return f"{label} {temp}, rain chance {prob}% — {advice}"


def weather_factor(category, condition, part=None):
    if not condition or condition == "nice":
        return 1.0
    if condition == "rain":
        if category in INDOOR:
            return 1.15
        return 0.6 if category == "اسواق شعبية" else 0.15
    if condition == "hot":
        if category in WATER:
            return 1.3
        if category in OUTDOOR and part in ("noon", None):
            return 0.5
        return 1.0
    if condition == "cold":
        if category in WATER:
            return 0.2
        if category in OUTDOOR:
            return 0.55
        return 1.1
    return 1.0


def prayer_line(times, arabic=True, keys=("fajr", "dhuhr", "asr", "maghrib", "isha")):
    names = PRAYER_NAMES_AR if arabic else PRAYER_NAMES_EN
    return "، ".join(f"{names[k]} {fmt_clock(times[k], arabic)}" for k in keys) if arabic else \
        ", ".join(f"{names[k]} {fmt_clock(times[k], arabic)}" for k in keys)


def season(month):
    if month in (6, 7, 8, 9):
        return "summer"
    if month in (12, 1, 2):
        return "winter"
    if month in (11, 3):
        return "cool"
    return "mild"


def season_factor(category, part, month):
    s = season(month)
    outdoor = category in OUTDOOR and category != "اسواق شعبية"
    if category in WATER:
        if s == "summer":
            return 1.3 if part in ("noon", "afternoon") else 1.0
        return 0.25 if s == "winter" else 0.6 if s == "cool" else 0.9
    if not outdoor:
        if s == "summer" and part in ("noon", "afternoon"):
            return 1.15
        if s in ("winter", "cool") and part in ("evening", "night"):
            return 1.15
        return 1.0
    if s == "summer":
        return {"fajr": 1.1, "morning": 1.0, "noon": 0.5, "afternoon": 0.75, "sunset": 1.25, "evening": 1.2,
                "night": 1.1}.get(part, 1.0)
    if s == "winter":
        return {"fajr": 0.6, "morning": 0.95, "noon": 1.15, "afternoon": 1.05, "sunset": 0.9, "evening": 0.5,
                "night": 0.4}.get(part, 1.0)
    if s == "cool":
        return {"fajr": 0.8, "noon": 1.1, "evening": 0.75, "night": 0.65}.get(part, 1.0)
    return {"sunset": 1.15, "evening": 1.05}.get(part, 1.0)


def period_note(part, month, category, arabic=True):
    s = season(month)
    outdoor = category in OUTDOOR and category != "اسواق شعبية"
    if not outdoor:
        if part == "noon" and s == "summer":
            return "🔥 وقت الحامية، مكان مكيّف" if arabic else "🔥 midday heat, air-conditioned"
        if part == "sunset" and category == "كافيهات":
            return "🌅 بتلحق الغروب" if arabic else "🌅 catch the sunset"
        if part in ("evening", "night"):
            return ("🌙 سهرة دافية" if s in ("winter", "cool") else "🌙 سهرة حلوة") if arabic else "🌙 evening out"
        return ""
    if part == "fajr":
        return "🌄 مع الشروق والهدوء" if arabic else "🌄 at sunrise, nice and quiet"
    if part == "morning":
        return "☀️ الصبح والجو لطيف" if arabic else "☀️ fresh morning"
    if part == "noon":
        if s == "summer":
            return ("🔥 وقت الحامية، مكان مكيّف" if not outdoor else "🔥 الشمس قوية، خذ مي وقبعة") if arabic else \
                ("🔥 midday heat, air-conditioned" if not outdoor else "🔥 strong sun, bring water")
        return "🌤️ أدفى وقت باليوم" if (arabic and s in ("winter", "cool")) else ("🌤️ warmest part of the day" if s in ("winter", "cool") else "")
    if part == "afternoon":
        return "🌤️ عصرية حلوة" if arabic else "🌤️ pleasant afternoon"
    if part == "sunset":
        if category in SUNSET_SPOTS or category == "كافيهات":
            return "🌅 بتلحق الغروب" if arabic else "🌅 catch the sunset"
        return "🌇 وقت المغرب" if arabic else "🌇 around sunset"
    if part in ("evening", "night"):
        if s in ("winter", "cool"):
            return ("🧥 الليل بارد، خذ جاكيت" if outdoor else "🌙 سهرة دافية") if arabic else \
                ("🧥 cold at night, bring a jacket" if outdoor else "🌙 cosy evening")
        return "🌙 الجو بالليل بجنن" if arabic else "🌙 lovely evening weather"
    return ""
