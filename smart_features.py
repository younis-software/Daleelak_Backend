import re
import math
from recommendations import df
from city_context import city_mask, city_of
NEIGHBORHOODS = {
    "المقابلين":        (31.9250, 35.8820),
    "الشميساني":         (31.9620, 35.9040),
    "عبدون":            (31.9480, 35.8730),
    "الدوار الاول":      (31.9517, 35.9238),
    "الدوار السابع":     (31.9610, 35.8800),
    "جبل عمان":          (31.9510, 35.9220),
    "جبل الحسين":        (31.9560, 35.9110),
    "الرابية":           (31.9650, 35.8650),
    "خلدا":              (31.9670, 35.8480),
    "تلاع العلي":        (31.9800, 35.8650),
    "الجبيهة":           (32.0150, 35.8720),
    "الجامعة الاردنية":  (32.0100, 35.8720),
    "وسط البلد":         (31.9520, 35.9350),
    "البلد":            (31.9520, 35.9350),
    "الصويفية":          (31.9530, 35.8680),
    "ماركا":            (31.9880, 35.9820),
    "طبربور":           (32.0050, 35.9450),
    "أبو نصير":          (32.0350, 35.8880),
    "دابوق":            (31.9950, 35.8150),
    "ناعور":            (31.8830, 35.8280),
    "مرج الحمام":        (31.9020, 35.8300),
    "صويلح":            (32.0200, 35.8580),
    "اللويبدة": (31.9585, 35.9185),
    "العبدلي": (31.9645, 35.9075),
    "الدوار الثالث": (31.9500, 35.9045),
    "الدوار الرابع": (31.9535, 35.8960),
    "الجاردنز": (31.9870, 35.8700),
    "معان": (30.1962, 35.7341),
    "وادي موسى": (30.3197, 35.4790),
    "البتراء": (30.3290, 35.4440),
    "الشوبك": (30.5310, 35.5600),
    "أم صيحون": (30.3350, 35.4630),
}

NEIGHBORHOOD_ALIASES_EN = {
    "abdoun": "عبدون",
    "shmeisani": "الشميساني",
    "shmeisany": "الشميساني",
    "muqabalain": "المقابلين",
    "al-muqabalain": "المقابلين",
    "first circle": "الدوار الاول",
    "seventh circle": "الدوار السابع",
    "jabal amman": "جبل عمان",
    "jabal al-hussein": "جبل الحسين",
    "jabal al hussein": "جبل الحسين",
    "rabieh": "الرابية",
    "khalda": "خلدا",
    "tlaa al-ali": "تلاع العلي",
    "tla al-ali": "تلاع العلي",
    "tla al ali": "تلاع العلي",
    "tlaa al ali": "تلاع العلي",
    "tlaa el ali": "تلاع العلي",
    "tla el ali": "تلاع العلي",
    "jabal al-hussain": "جبل الحسين",
    "jabal hussein": "جبل الحسين",
    "jubaiha": "الجبيهة",
    "university of jordan": "الجامعة الاردنية",
    "downtown": "وسط البلد",
    "sweifieh": "الصويفية",
    "marka": "ماركا",
    "tabarbour": "طبربور",
    "abu nsair": "أبو نصير",
    "dabouq": "دابوق",
    "naour": "ناعور",
    "marj al hamam": "مرج الحمام",
    "sweileh": "صويلح",
    "weibdeh": "اللويبدة",
    "lweibdeh": "اللويبدة",
    "luweibdeh": "اللويبدة",
    "abdali": "العبدلي",
    "third circle": "الدوار الثالث",
    "3rd circle": "الدوار الثالث",
    "fourth circle": "الدوار الرابع",
    "4th circle": "الدوار الرابع",
    "gardens street": "الجاردنز",
    "1st circle": "الدوار الاول",
    "7th circle": "الدوار السابع",
    "ma'an": "معان",
    "maan": "معان",
    "petra": "البتراء",
    "wadi musa": "وادي موسى",
    "wadi mousa": "وادي موسى",
    "shobak": "الشوبك",
    "shawbak": "الشوبك",
    "umm sayhoun": "أم صيحون",
}

NEIGHBORHOOD_ALIASES_AR = {
    "الشمساني": "الشميساني",
    "الشميسانى": "الشميساني",
    "الويبده": "اللويبدة",
    "جبل اللويبده": "اللويبدة",
    "شارع الجاردنز": "الجاردنز",
    "الجاردنز": "الجاردنز",
    "الدوار ثالث": "الدوار الثالث",
    "الدوار رابع": "الدوار الرابع",
    "دوار الرابع": "الدوار الرابع",
    "دوار الثالث": "الدوار الثالث",
    "دوار الاول": "الدوار الاول",
    "دوار السابع": "الدوار السابع",
    "وسط عمان": "وسط البلد",
    "الصويفيه": "الصويفية",
    "البترا": "البتراء",
    "بترا": "البتراء",
    "وادي موسي": "وادي موسى",
    "شوبك": "الشوبك",
    "ام صيحون": "أم صيحون",
}


_CHAR_VARIANTS = str.maketrans({
    "گ": "ك", "ک": "ك", "ڤ": "ف", "پ": "ب", "چ": "ج", "ی": "ي", "ٱ": "ا",
    **{chr(0x0660 + i): str(i) for i in range(10)},
    **{chr(0x06F0 + i): str(i) for i in range(10)},
})


def normalize_ar(text):
    text = text.strip().lower().translate(_CHAR_VARIANTS)
    text = re.sub(r"([\u0621-\u064A])\1{2,}", r"\1", text)
    text = re.sub(r"[إأآا]", "ا", text)
    text = re.sub(r"ى", "ي", text)
    text = re.sub(r"ؤ", "و", text)
    text = re.sub(r"ئ", "ي", text)
    text = re.sub(r"ة", "ه", text)
    text = re.sub(r"[ًٌٍَُِّْـ]", "", text)
    return text


def strip_prefixes(word):
    for p in ("وبال", "وب", "بال", "كال", "فال", "وال", "لل", "ال", "و", "ف", "ب", "ك", "ل"):
        if word.startswith(p) and len(word) - len(p) >= 3:
            return word[len(p):]
    return word


def core_text(text):
    return " ".join(strip_prefixes(w) for w in text.split())


_NEIGHBORHOOD_NORM = {core_text(normalize_ar(k)): (k, v) for k, v in NEIGHBORHOODS.items()}


def contains_phrase(haystack, phrase):
    return bool(phrase) and re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", haystack) is not None


_PREFIX_BEFORE_WAW_RE = re.compile(r"(?<!\S)[بلو](?=[وا]\S)")


def find_neighborhood(text):
    norm = core_text(normalize_ar(text))
    texts = [norm]
    unglued = core_text(_PREFIX_BEFORE_WAW_RE.sub("", normalize_ar(text)))
    if unglued != norm:
        texts.append(unglued)
    for norm_name, (official_name, coords) in _NEIGHBORHOOD_NORM.items():
        if any(contains_phrase(t, norm_name) for t in texts):
            return official_name, coords
    for alias, official_name in NEIGHBORHOOD_ALIASES_AR.items():
        if any(contains_phrase(t, core_text(normalize_ar(alias))) for t in texts):
            return official_name, NEIGHBORHOODS[official_name]
    lower_text = text.lower()
    for alias, official_name in NEIGHBORHOOD_ALIASES_EN.items():
        if contains_phrase(lower_text, alias):
            return official_name, NEIGHBORHOODS[official_name]
    return None, None


def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def _valid_coords(row):
    try:
        lat, lon = float(row["Latitude"]), float(row["Longitude"])
        if math.isnan(lat) or math.isnan(lon):
            return None
        return lat, lon
    except (TypeError, ValueError):
        return None


def find_nearby_places_by_coords(lat0, lon0, category=None, top_n=5, exclude_name=None):
    candidates = df
    if category:
        candidates = candidates[candidates["التصنيف_قائمة"].apply(lambda cats: category in cats)]

    results = []
    for _, row in candidates.iterrows():
        if exclude_name and row["الاسم بالعربي"] == exclude_name:
            continue
        c = _valid_coords(row)
        if c is None:
            continue
        dist = haversine_km(lat0, lon0, c[0], c[1])
        results.append({
            "name": row["الاسم بالعربي"],
            "distance_km": round(dist, 2),
            "rating": row.get("التقييم"),
        })

    results.sort(key=lambda r: r["distance_km"])
    return results[:top_n]


def find_nearby_places(neighborhood_query, category=None, top_n=5):
    official_name, coords = find_neighborhood(neighborhood_query)
    if coords is None:
        return None

    lat0, lon0 = coords
    results = find_nearby_places_by_coords(lat0, lon0, category=category, top_n=top_n)
    return {"neighborhood": official_name, "results": results}

def _row_by_place_name(place_name):
    matches = df[df["الاسم بالعربي"] == place_name]
    if matches.empty:
        return None
    return matches.iloc[0]


def _clean_name(val):
    val = _clean(val)
    return re.sub(r"\s*%+\s*$", "", val) or None if isinstance(val, str) else val


def _clean(val):
    if isinstance(val, float) and math.isnan(val):
        return None
    if hasattr(val, "item") and not isinstance(val, str):
        try:
            return val.item()
        except Exception:
            pass
    return val


_PLUS_CODE_PREFIX = re.compile(r"^[A-Z0-9]{4,8}\+[A-Z0-9]{2,}\s*[،,]?\s*")


def clean_address(address):
    if not isinstance(address, str):
        return address
    cleaned = _PLUS_CODE_PREFIX.sub("", address).strip()
    return cleaned or address


def _rating_value(val):
    val = _clean(val)
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return val if num > 0 and not math.isnan(num) else None


def _rating_count_value(val, rating):
    return _clean(val) if rating is not None else None


NO_RATING_AR = "لا يوجد تقييم حالياً لهذا المكان"
NO_RATING_EN = "This place has no rating yet"


def no_rating_text(card, arabic=True):
    link = (card or {}).get("maps_link")
    if arabic:
        text = NO_RATING_AR + "."
        if link:
            text = NO_RATING_AR + "، وبتقدر تشوف تقييمه وآراء الزوار على Google Maps:\n" + link
        return text
    text = NO_RATING_EN + "."
    if link:
        text = NO_RATING_EN + ". You can check its reviews on Google Maps:\n" + link
    return text


def get_place_card(place_name):
    row = _row_by_place_name(place_name)
    if row is None:
        return None
    rating = _rating_value(row.get("التقييم"))
    return {
        "name_ar": row["الاسم بالعربي"],
        "name_en": _clean_name(row.get("الاسم بالإنجليزي")),
        "category": _clean(row.get("التصنيف")),
        "rating": rating,
        "rating_count": _rating_count_value(row.get("عدد التقييمات"), rating),
        "price_level": _clean(row.get("مستوى السعر")),
        "entry_fee": _clean(row.get("رسوم الدخول (دينار)")),
        "estimated_spending": _clean(row.get("الإنفاق التقديري")),
        "price_note": _clean(row.get("ملاحظات السعر")),
        "address": clean_address(_clean(row.get("العنوان"))),
        "phone": _clean(row.get("رقم الهاتف")),
        "website": _clean(row.get("الموقع الإلكتروني")),
        "maps_link": _clean(row.get("رابط خرائط جوجل")),
    }


def get_place_summary(place_name):
    row = _row_by_place_name(place_name)
    if row is None:
        return None
    coords = _valid_coords(row)
    return {
        "place_id": _clean(row.get("Place ID")),
        "name_ar": row["الاسم بالعربي"],
        "name_en": _clean_name(row.get("الاسم بالإنجليزي")),
        "category": _clean(row.get("التصنيف")),
        "latitude": coords[0] if coords else None,
        "longitude": coords[1] if coords else None,
        "rating": _rating_value(row.get("التقييم")),
        "rating_count": _rating_count_value(row.get("عدد التقييمات"), _rating_value(row.get("التقييم"))),
        "price_level": _clean(row.get("مستوى السعر")),
        "maps_link": _clean(row.get("رابط خرائط جوجل")),
    }


def get_rating_summary(place_name):
    card = get_place_card(place_name)
    if card is None or card["rating"] is None:
        return None
    rating = card["rating"]
    count = card["rating_count"]
    try:
        count_str = f"{int(count):,}"
    except (TypeError, ValueError):
        count_str = str(count)
    return {
        "place_name": card["name_ar"],
        "rating": rating,
        "rating_count": count_str,
    }


DAY_COLUMNS = {
    "الاحد": "الأحد", "الأحد": "الأحد",
    "الاثنين": "الاثنين",
    "الثلاثاء": "الثلاثاء", "الثلاثا": "الثلاثاء",
    "الاربعاء": "الأربعاء", "الأربعاء": "الأربعاء",
    "الخميس": "الخميس",
    "الجمعة": "الجمعة", "الجمعه": "الجمعة",
    "السبت": "السبت",
    "sunday": "الأحد", "monday": "الاثنين", "tuesday": "الثلاثاء", "wednesday": "الأربعاء",
    "thursday": "الخميس", "friday": "الجمعة", "saturday": "السبت",
}

_DAY_NORM = {normalize_ar(k): v for k, v in DAY_COLUMNS.items()}


def find_day(text):
    norm = normalize_ar(text)
    for norm_day, col in _DAY_NORM.items():
        if norm_day in norm:
            return col
    return None


def get_hours(place_name, day_column):
    row = _row_by_place_name(place_name)
    if row is None or day_column not in row:
        return None

    return _clean(row[day_column])

PRICE_WORDS = {
    1: ["ارخص", "أرخص", "cheapest", "رخيص", "رخيصة", "اقتصادي", "بسعر بسيط", "مش غالي", "cheap", "budget", "affordable"],
    2: ["متوسط", "معقول", "moderate", "mid range", "mid-range"],
    3: ["اغلى", "أغلى", "most expensive", "غالي", "فخم", "راقي", "expensive", "luxury", "fancy", "upscale"],
}


def get_place_coords(place_name):
    row = _row_by_place_name(place_name)
    if row is None:
        return None
    return _valid_coords(row)


def find_price_level(text):
    norm = normalize_ar(text)
    for level, words in PRICE_WORDS.items():
        for w in words:
            if normalize_ar(w) in norm:
                return level
    return None


def filter_by_price(price_level, category=None, top_n=50):
    candidates = df[df["مستوى السعر"] == price_level]
    if category:
        candidates = candidates[candidates["التصنيف_قائمة"].apply(lambda cats: category in cats)]
    return candidates["الاسم بالعربي"].head(top_n).tolist()


NEIGHBORHOOD_RADIUS_KM = 2.5
LANDMARK_RADIUS_KM = 0.8
_STREET_PREFIX_RE = re.compile(r"^\s*(?:ش\.|ش\s|شارع\s|street\s|st\.\s)", re.I)
_LANDMARK_PREFIXES = ("شارع ", "حي ")
_AREA_STOP_CORES = {"عمان", "amman"}


def add_area_stop_words(words):
    _AREA_STOP_CORES.update(core_text(normalize_ar(w)) for w in words)


def _address_phrases(address):
    phrases = []
    if not isinstance(address, str):
        return phrases
    for seg in re.split(r"[،,]", address):
        seg = re.sub(r"\d+", " ", seg).strip() + " "
        if not re.search(r"[ء-ي]", seg):
            continue
        is_street = bool(_STREET_PREFIX_RE.match(seg))
        name = _STREET_PREFIX_RE.sub("", seg).strip()
        core = core_text(normalize_ar(name))
        if len(core.replace(" ", "")) >= 3:
            phrases.append((core, is_street, name))
    return phrases


_ROW_ADDRESS_CORES = {}
_ADDRESS_AREAS = {}
_LANDMARKS = {}
for _idx, _row in df.iterrows():
    _cores = set()
    for _core, _is_street, _name in _address_phrases(_row.get("العنوان")):
        _cores.add(_core)
        _entry = _ADDRESS_AREAS.setdefault(_core, {"name": _name, "is_street": _is_street})
        _entry["is_street"] = _entry["is_street"] and _is_street
    _osm_area = _row.get("المنطقة (OSM)")
    if isinstance(_osm_area, str) and _osm_area != "غير معروف":
        for _core, _is_street, _name in _address_phrases(_osm_area):
            _cores.add(_core)
            _ADDRESS_AREAS.setdefault(_core, {"name": _name, "is_street": False})
    _ROW_ADDRESS_CORES[_idx] = _cores
    _pname = _row.get("الاسم بالعربي")
    if isinstance(_pname, str) and _pname.startswith(_LANDMARK_PREFIXES):
        _c = _valid_coords(_row)
        _lcore = core_text(normalize_ar(_pname.split(" ", 1)[1]))
        if _c and len(_lcore) >= 3:
            _LANDMARKS[_lcore] = {"name": _pname, "coords": _c}
            _en = _row.get("الاسم بالإنجليزي")
            if isinstance(_en, str):
                _en_core = re.sub(r"\s+(?:street|district|st\.?)$", "", _en.strip().lower())
                if len(_en_core) >= 4 and _en_core != _en.strip().lower():
                    _LANDMARKS[_en_core] = {"name": _pname, "coords": _c}


def _address_centroid(core):
    pts = [c for i, cores in _ROW_ADDRESS_CORES.items()
           if any(contains_phrase(x, core) for x in cores)
           for c in [_valid_coords(df.loc[i])] if c]
    if not pts:
        return None
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def find_area(text):
    if not text:
        return None
    official, coords = find_neighborhood(text)
    if official:
        core = core_text(normalize_ar(official))
        return {"name": official, "coords": coords, "radius_km": NEIGHBORHOOD_RADIUS_KM,
                "address_core": core, "place_name": None, "match": core}
    norm = core_text(normalize_ar(text))
    best = None
    for core, lm in _LANDMARKS.items():
        if core not in _AREA_STOP_CORES and contains_phrase(norm, core):
            if best is None or len(core) > len(best["match"]):
                best = {"name": lm["name"], "coords": lm["coords"], "radius_km": LANDMARK_RADIUS_KM,
                        "address_core": core, "place_name": lm["name"], "match": core}
    if best:
        return best
    for core, info in _ADDRESS_AREAS.items():
        if core in _AREA_STOP_CORES:
            continue
        if info["is_street"]:
            hit = next((p for p in ("شارع " + core, "ش " + core) if contains_phrase(norm, p)), None)
        else:
            hit = core if len(core.replace(" ", "")) >= 5 and contains_phrase(norm, core) else None
        if hit and (best is None or len(hit) > len(best["match"])):
            best = {"name": ("شارع " + info["name"]) if info["is_street"] else info["name"],
                    "coords": _address_centroid(core), "radius_km": None,
                    "address_core": core, "place_name": None, "match": hit}
    return best


def _row_in_area(row, area, dist):
    if area.get("place_name") and row["الاسم بالعربي"] == area["place_name"]:
        return False
    if any(contains_phrase(c, area["address_core"]) for c in _ROW_ADDRESS_CORES.get(row.name, ())):
        return True
    if isinstance(row["الاسم بالعربي"], str) and contains_phrase(core_text(normalize_ar(row["الاسم بالعربي"])), area["address_core"]):
        return True
    radius = area.get("radius_km")
    return bool(radius) and dist is not None and dist <= radius


def _day_is_open(row, day_column):
    val = row.get(day_column)
    return isinstance(val, str) and "مغلق" not in val


def combined_search(category=None, price_level=None, neighborhood=None, day=None, top_n=10, strict_area=False):
    def apply_filters(cat, price):
        candidates = df
        if cat:
            candidates = candidates[candidates["التصنيف_قائمة"].apply(lambda cats: cat in cats)]
        if price:
            candidates = candidates[candidates["مستوى السعر"] == price]
        if day:
            candidates = candidates[candidates.apply(lambda r: _day_is_open(r, day), axis=1)]
        return candidates

    relaxed_price = False
    candidates = apply_filters(category, price_level)
    if candidates.empty and price_level:
        candidates = apply_filters(category, None)
        relaxed_price = True

    outside_area = False
    area = find_area(neighborhood) if neighborhood else None
    if area and area.get("coords"):
        candidates = candidates[city_mask(candidates, city_of(area["coords"][0]))]
    elif not area:
        candidates = candidates[city_mask(candidates)]
    if area and not candidates.empty:
        candidates = candidates.copy()
        coords = area.get("coords")
        if coords:
            lat0, lon0 = coords

            def _dist(row):
                c = _valid_coords(row)
                return haversine_km(lat0, lon0, c[0], c[1]) if c else float("inf")

            candidates["_dist"] = candidates.apply(_dist, axis=1)
        else:
            candidates["_dist"] = float("inf")
        if not strict_area:
            inside = candidates
        else:
            inside = candidates[candidates.apply(lambda r: _row_in_area(r, area, r["_dist"]), axis=1)]
        if inside.empty and strict_area:
            outside_area = True
            candidates = candidates[candidates["_dist"] != float("inf")] if coords else inside
        else:
            candidates = inside
        candidates = candidates.sort_values("_dist")

    return {
        "names": candidates["الاسم بالعربي"].head(top_n).tolist(),
        "relaxed_price": relaxed_price,
        "outside_area": outside_area,
        "area_name": area["name"] if area else None,
    }
