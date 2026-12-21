import contextvars
import re

AMMAN = "amman"
MAAN = "maan"
CITIES = (AMMAN, MAAN)
MAAN_LAT_MAX = 31.0
CITY_LABEL_AR = {AMMAN: "عمّان", MAAN: "معان"}
CITY_LABEL_EN = {AMMAN: "Amman", MAAN: "Ma'an"}
CITY_CENTER = {AMMAN: (31.9539, 35.9106), MAAN: (30.3197, 35.4790)}

_MAAN_RE = re.compile(
    r"(?:^|[\s،,.؟?!]|(?<=[بلوف]))(?:ال)?(?:معان|بترا[ءء]?|بتراء|البترا|وادي موسى|وادي موسي|الشوبك|شوبك|ام صيحون|أم صيحون|"
    r"البتراء الصغيره|البتراء الصغيرة|البيضا)(?=$|[\s،,.؟?!])"
    r"|(?i:\bma'?an\b|\bmaan\b|\bpetra\b|\bwadi mus[ae]\b|\bwadi mousa\b|\bshobak\b|\bshawbak\b)")
_AMMAN_RE = re.compile(r"(?:^|[\s،,.؟?!]|(?<=[بلوف]))(?:عمان|عمّان)(?=$|[\s،,.؟?!])|(?i:\bamman\b)")

_current = contextvars.ContextVar("daleelak_city", default=AMMAN)


def city_of(lat):
    try:
        return MAAN if float(lat) < MAAN_LAT_MAX else AMMAN
    except (TypeError, ValueError):
        return AMMAN


def mentioned_city(text):
    if not text:
        return None
    maan = bool(_MAAN_RE.search(text))
    amman = bool(_AMMAN_RE.search(text))
    if maan and not amman:
        return MAAN
    if amman and not maan:
        return AMMAN
    return None


def get_city():
    return _current.get()


def set_city(city):
    return _current.set(city if city in CITIES else AMMAN)


def reset_city(token):
    _current.reset(token)


def in_city(lat, city=None):
    return city_of(lat) == (city or get_city())


def city_mask(frame, city=None, lat_col="Latitude"):
    import pandas as pd
    lat = pd.to_numeric(frame[lat_col], errors="coerce")
    if (city or get_city()) == MAAN:
        return lat < MAAN_LAT_MAX
    return ~(lat < MAAN_LAT_MAX)
