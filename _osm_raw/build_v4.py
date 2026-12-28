import csv
import glob
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from urllib.parse import quote

RAW = sys.argv[1]
V3 = sys.argv[2]
OUT = sys.argv[3]
REPORT = sys.argv[4] if len(sys.argv) > 4 else None

NO_RATING = "لا يوجد تقييم حالياً"
NOTE_TAIL = "الأسعار تقديرية وقد تختلف."

NEIGHBORHOODS = {
    "المقابلين": (31.9250, 35.8820), "الشميساني": (31.9620, 35.9040), "عبدون": (31.9480, 35.8730),
    "الدوار الاول": (31.9540, 35.9160), "الدوار السابع": (31.9610, 35.8800), "جبل عمان": (31.9510, 35.9220),
    "جبل الحسين": (31.9560, 35.9110), "الرابية": (31.9650, 35.8650), "خلدا": (31.9670, 35.8480),
    "تلاع العلي": (31.9800, 35.8650), "الجبيهة": (32.0150, 35.8720), "الجامعة الاردنية": (32.0100, 35.8720),
    "وسط البلد": (31.9520, 35.9350), "الصويفية": (31.9530, 35.8680),
    "ماركا": (31.9880, 35.9820), "طبربور": (32.0050, 35.9450), "أبو نصير": (32.0350, 35.8880),
    "دابوق": (31.9950, 35.8150), "ناعور": (31.8830, 35.8280), "مرج الحمام": (31.9020, 35.8300),
    "صويلح": (32.0200, 35.8580), "اللويبدة": (31.9585, 35.9185), "العبدلي": (31.9645, 35.9075),
    "الدوار الثالث": (31.9500, 35.9045), "الدوار الرابع": (31.9535, 35.8960), "الجاردنز": (31.9870, 35.8700),
}

TAGS = {
    "حدائق": "جلسات خارجية، أطفال، طبيعة، عائلي",
    "كافيهات": "سهرة، جلسات شبابية وعائلية، أكل وشرب",
    "مطاعم": "سهرة، جلسات شبابية وعائلية، أكل وشرب",
    "حلويات ومخابز": "سهرة، جلسات شبابية وعائلية، أكل وشرب",
    "مساجد و اماكن دينية": "عام، عائلي",
    "مولات": "عائلي، تسوق، مطاعم ومحلات",
    "اسواق شعبية": "عائلي، تسوق، مطاعم ومحلات",
    "اماكن كرة قدم (رياضة)": "أنشطة ومغامرة، ترفيه، أطفال وشباب",
    "نوادي رياضية": "أنشطة ومغامرة، ترفيه، أطفال وشباب",
    "مسابح": "أنشطة ومغامرة، ترفيه، أطفال وشباب",
    "الأماكن المائية": "أنشطة ومغامرة، ترفيه، أطفال وشباب",
    "ملاهي": "أنشطة ومغامرة، ترفيه، أطفال وشباب",
    "متاحف": "ثقافي، تاريخي، صور، سياحة تعليمية",
    "مراكز ثقافية ومعارض": "ثقافي، تاريخي، صور، سياحة تعليمية",
    "سينما ومسارح": "سهرة، ترفيه، شباب وعائلات",
    "اماكن أثرية": "ثقافي، تاريخي، صور، سياحة تعليمية",
    "إطلالات": "جلسات خارجية، صور، طبيعة، سهرة",
    "شوارع ومناطق سياحية": "ثقافي، تاريخي، صور، سياحة تعليمية",
    "فنادق": "إقامة، سياحة، عائلي",
}

# (price level, entry fee, spend, price note)
PRICES = {
    "مطاعم": ("2", "لا يوجد عادةً", "حسب الطلب",
              "لا توجد رسوم دخول عادةً؛ التكلفة تعتمد على الطلب وعدد الأشخاص."),
    "مطاعم_سريعة": ("1", "لا يوجد عادةً", "من حوالي 3 دنانير للشخص",
                   "لا توجد رسوم دخول عادةً؛ التكلفة حسب الطلب، وتبدأ تقريباً من 3 دنانير."),
    "كافيهات": ("2", "لا يوجد عادةً", "من حوالي 3 دنانير للشخص",
                "لا توجد رسوم دخول عادةً؛ التكلفة حسب الطلب، وتبدأ تقريباً من 3 دنانير."),
    "حلويات ومخابز": ("1", "لا يوجد عادةً", "من حوالي 2 دينار للشخص",
                      "لا توجد رسوم دخول عادةً؛ التكلفة حسب المشتريات، وتبدأ تقريباً من 2 دينار."),
    "مساجد و اماكن دينية": ("1", "مجاني", "مجاني", "الدخول مجاني."),
    "مولات": ("3", "مجاني", "حسب المشتريات",
              "الدخول مجاني، والمبلغ الإجمالي يعتمد على المشتريات والمطاعم والأنشطة داخل المول."),
    "اسواق شعبية": ("2", "مجاني", "حسب المشتريات", "الدخول مجاني، والمبلغ الإجمالي يعتمد على ما يشتريه الزائر."),
    "حدائق": ("1", "غير معروف", "غير معروف", "الأسعار غير معروفة (لم يتم التحقق منها)."),
    "اماكن كرة قدم (رياضة)": ("2", "غير معروف", "غير معروف",
                              "يُستأجر الملعب عادةً بالساعة، والسعر غير معروف."),
    "نوادي رياضية": ("2", "غير معروف", "حسب الاشتراك",
                     "الرسوم حسب الاشتراك أو النشاط، والسعر غير معروف."),
    "مسابح": ("3", "غير معروف", "حوالي 5 دنانير للشخص",
              "رسوم الدخول غير معروفة؛ الإنفاق التقديري حوالي 5 دنانير للشخص."),
    "الأماكن المائية": ("3", "غير معروف", "غير معروف", "رسوم الدخول غير معروفة (لم يتم التحقق منها)."),
    "ملاهي": ("3", "غير معروف", "غير معروف", "رسوم الدخول غير معروفة، والتكلفة تعتمد على عدد الألعاب والمشتريات."),
    "متاحف": ("2", "غير معروف", "غير معروف", "الأسعار غير معروفة (لم يتم التحقق منها)."),
    "مراكز ثقافية ومعارض": ("1", "غير معروف", "غير معروف",
                            "الدخول غالباً مجاني، وبعض الفعاليات قد تكون برسوم (لم يتم التحقق منها)."),
    "سينما ومسارح": ("2", "غير معروف", "حوالي 6 دنانير للتذكرة",
                     "السعر حسب العرض أو الفيلم، والتذكرة تقريباً من 6 دنانير."),
    "اماكن أثرية": ("1", "غير معروف", "غير معروف", "الأسعار غير معروفة (لم يتم التحقق منها)."),
    "إطلالات": ("1", "مجاني", "مجاني", "الدخول مجاني."),
    "شوارع ومناطق سياحية": ("1", "مجاني", "حسب المشتريات",
                            "التجول مجاني، والتكلفة حسب المشتريات أو المطاعم والمقاهي في المنطقة."),
}

LUXURY_HOTEL_RE = re.compile(
    r"(?i)(?:^|\b)(?:w amman|four seasons|ritz|fairmont|st\.? regis|kempinski|marriott|hilton|sheraton|"
    r"intercontinental|le royal|grand hyatt|hyatt|crowne plaza|landmark|bristol|le meridien|m[oö]venpick|"
    r"sofitel|rotana|signia|corinthia|radisson|holiday inn|regency|انتركونتننتال|شيراتون|فورسيزونز|"
    r"ماريوت|هيلتون|روتانا|لو رويال|حياة|كمبنسكي|لاندمارك|موفنبيك|راديسون|كراون بلازا)")

HOTEL_PRICE = {
    5: ("3", "حوالي 120 دينار لليلة"),
    4: ("3", "حوالي 70 دينار لليلة"),
    3: ("2", "حوالي 40 دينار لليلة"),
    2: ("1", "حوالي 30 دينار لليلة"),
    0: ("2", "حوالي 35 دينار لليلة"),
    "budget": ("1", "حوالي 20 دينار لليلة"),
}

AR_RE = re.compile(r"[؀-ۿ]")
GENERIC = {
    "cafe", "coffee", "coffee shop", "restaurant", "mosque", "masjid", "park", "garden", "playground",
    "hotel", "church", "school", "pitch", "football", "football field", "stadium", "swimming pool", "pool",
    "museum", "bakery", "sweets", "market", "mall", "gym", "fitness", "shawarma", "falafel", "fast food",
    "مقهى", "كافيه", "كوفي شوب", "قهوة", "مطعم", "مسجد", "جامع", "حديقة", "حديقه", "منتزه", "ملعب",
    "ملعب كرة قدم", "فندق", "كنيسة", "مخبز", "مخبزة", "حلويات", "سوق", "مول", "نادي", "متحف", "مسبح",
    "شاورما", "فلافل", "بقالة", "دوار", "جاليري", "ساحة", "مدرسة", "مصلى", "مصلّى", "test", "unknown",
    "خاص", "المكتبة", "مكتبة", "library", "indoor cafe", "private", "no name", "noname", "بدون اسم",
}
BAD_WORDS_RE = re.compile(
    r"\b(closed|permanently closed|demolished|abandoned|former|old location|temporar(?:y|ily) closed|"
    r"under construction|fixme|todo|test|private)\b|مغلق|مسكر|مسكّر|سابقاً|سابقا|قيد الانشاء|قيد الإنشاء",
    re.I)
DROP_KEY_PREFIXES = ("disused:", "abandoned:", "was:", "removed:", "demolished:", "razed:", "destroyed:")


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = re.sub(r"[ًٌٍَُِّْـ]", "", s)
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
    s = re.sub(r"^(ال)", "", s)
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\b(the|al|el|cafe|café|coffee|restaurant|hotel|مطعم|مقهى|كافيه|فندق|جامع|مسجد)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def core_tokens(name):
    name = re.split(r"\s[-–|]\s", name or "")[0]
    return {t for t in norm(name).split() if len(t) >= 2}


def contained(c, p):
    for mine in (core_tokens(c["nar"]), core_tokens(c["nen"])):
        if len("".join(mine)) < 4:
            continue
        for theirs in (set(p[0].split()), set(p[1].split())):
            if mine and mine <= theirs:
                return True
    return False


def sim(a, b):
    if not a or not b:
        return 0.0
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def hav(a, b, c, d):
    r = 6371000.0
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin(math.radians(c - a) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(x))


def point_in_poly(lat, lon, rings):
    inside = False
    for ring in rings:
        n = len(ring)
        j = n - 1
        for i in range(n):
            yi, xi = ring[i]
            yj, xj = ring[j]
            if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi):
                inside = not inside
            j = i
    return inside


AMMAN_POLY = [(32.105, 35.80), (32.105, 35.93), (32.045, 36.00), (31.985, 36.03), (31.90, 36.035),
              (31.80, 35.985), (31.775, 35.88), (31.85, 35.775), (31.95, 35.755), (32.035, 35.765)]


def load_boundary():
    return [AMMAN_POLY], {"name:en": "Greater Amman (approximate polygon)"}


def _unused_load_boundary():
    path = os.path.join(RAW, "boundary.json")
    if not os.path.exists(path):
        return None, None
    data = json.load(open(path, encoding="utf-8"))
    best = None
    for el in data.get("elements", []):
        t = el.get("tags", {})
        names = " ".join(str(v) for k, v in t.items() if k.startswith("name"))
        if "Greater Amman" in names or "أمانة عمان" in names or "Amman Municipality" in names:
            best = el
            break
    if best is None:
        cands = [el for el in data.get("elements", []) if "Amman" in el.get("tags", {}).get("name:en", "")]
        cands.sort(key=lambda el: (el["tags"].get("admin_level", "9")))
        best = cands[0] if cands else None
    if best is None:
        return None, None
    ways = [[(p["lat"], p["lon"]) for p in m.get("geometry", [])]
            for m in best.get("members", []) if m.get("type") == "way" and m.get("role") in ("outer", "")]
    rings = assemble(ways)
    return rings, best.get("tags", {})


def assemble(ways):
    ways = [w for w in ways if len(w) > 1]
    rings = []
    while ways:
        cur = list(ways.pop(0))
        changed = True
        while cur[0] != cur[-1] and changed:
            changed = False
            for i, w in enumerate(ways):
                if w[0] == cur[-1]:
                    cur += w[1:]
                elif w[-1] == cur[-1]:
                    cur += w[::-1][1:]
                elif w[-1] == cur[0]:
                    cur = w[:-1] + cur
                elif w[0] == cur[0]:
                    cur = w[::-1][:-1] + cur
                else:
                    continue
                ways.pop(i)
                changed = True
                break
        rings.append(cur)
    return rings


def classify(t):
    a, tour, lei, shop, hist = t.get("amenity"), t.get("tourism"), t.get("leisure"), t.get("shop"), t.get("historic")
    if tour in ("hotel", "motel", "guest_house", "hostel", "apartment"):
        return "فنادق"
    if tour == "museum" or a == "museum":
        return "متاحف"
    if a == "place_of_worship":
        if t.get("religion") in ("muslim", "christian"):
            return "مساجد و اماكن دينية"
        return None
    if a in ("restaurant", "food_court"):
        return "مطاعم"
    if a == "fast_food":
        return "مطاعم_سريعة"
    if a == "cafe":
        return "كافيهات"
    if a == "ice_cream" or shop in ("bakery", "pastry", "confectionery"):
        return "حلويات ومخابز"
    if shop == "mall":
        return "مولات"
    if a == "marketplace":
        return "اسواق شعبية"
    if a in ("cinema", "theatre"):
        return "سينما ومسارح"
    if a in ("arts_centre", "library") or tour == "gallery":
        return "مراكز ثقافية ومعارض"
    if lei == "water_park":
        return "الأماكن المائية"
    if lei == "swimming_pool":
        return "مسابح"
    if lei in ("park", "garden", "nature_reserve") or tour in ("picnic_site", "zoo"):
        return "حدائق"
    if lei == "pitch" or lei == "stadium":
        sport = t.get("sport", "")
        if "soccer" in sport or "football" in sport or re.search(r"كرة|football|soccer|ملاعب|ملعب", t.get("name", ""), re.I):
            return "اماكن كرة قدم (رياضة)"
        return None
    if lei in ("fitness_centre", "sports_centre"):
        if lei == "sports_centre" and "soccer" in t.get("sport", ""):
            return "اماكن كرة قدم (رياضة)"
        return "نوادي رياضية"
    if lei in ("amusement_arcade", "bowling_alley", "escape_game", "miniature_golf", "ice_rink",
               "trampoline_park", "horse_riding") or tour in ("theme_park", "aquarium"):
        return "ملاهي"
    if tour == "viewpoint":
        return "إطلالات"
    if hist in ("archaeological_site", "ruins", "castle", "fort", "monument", "city_gate", "aqueduct",
                "tomb", "citadel", "palace", "church", "mosque", "theatre", "building", "heritage"):
        return "اماكن أثرية"
    if tour == "attraction" and (t.get("wikidata") or t.get("wikipedia")):
        return "شوارع ومناطق سياحية"
    if t.get("place") == "square" and (t.get("wikidata") or t.get("wikipedia")):
        return "شوارع ومناطق سياحية"
    return None


def is_bad(t, name_ar, name_en):
    for k, v in t.items():
        if k.startswith(DROP_KEY_PREFIXES):
            return "disused"
    if t.get("opening_hours", "").strip().lower() in ("closed", "off"):
        return "closed"
    if t.get("access") in ("private", "no"):
        return "private"
    if t.get("shop") == "vacant" or t.get("amenity") == "vacant":
        return "vacant"
    for n in (name_ar, name_en):
        if not n:
            continue
        if BAD_WORDS_RE.search(n):
            return "bad_word"
        nn = n.strip().lower()
        if nn in GENERIC or len(norm(n)) < 2 or re.fullmatch(r"[\d\s\-_.#]+", nn):
            return "generic"
        if re.search(r"(.)\1{4,}", nn) or nn.count("?") > 0:
            return "garbage"
        if re.search(r"[^\u0000-\u024F\u0600-\u06FF\u2000-\u206F\u00A0-\u00FF\s]", n.replace("⛩", "")):
            return "foreign_script"
        if re.search(r"[A-Za-z][\u0600-\u06FF]|[\u0600-\u06FF][A-Za-z]", n):
            return "mixed_script"
    return None


NON_VENUE_RE = re.compile(
    r"طبي|عياد|مستشف|صيدل|مدرس|جامعة|جامعه|كلية|وزار|لجنة|لجنه|جمعية|جمعيه|شركة|شركه|مؤسسة|المؤسسه|"
    r"مكتب |بنك|مصرف|سوبر ?ماركت|بقال|مركز الالباني|دراسات|ابحاث|أبحاث|بيتي|عمارة|عماره|"
    r"\b(medical|clinic|hospital|pharmacy|school|universit\w*|college|ministry|committee|association|company|"
    r"office|bank|supermarket|minimarket|my home|home|building|buildings|residential|apartment building)\b", re.I)
KEYWORDS = {
    "سينما ومسارح": re.compile(r"سينما|سينمات|مسرح|cinema|theat|imax|odeon", re.I),
    "اسواق شعبية": re.compile(r"(^|\s)(سوق|souq|souk|market|bazaar)", re.I),
    "إطلالات": re.compile(r"مطل|إطلال|اطلال|view|lookout|panoram", re.I),
}
HOTEL_WORD_RE = re.compile(r"فندق|نزل|شقق|اجنحة|أجنحة|hotel|inn\b|hostel|suites?\b|residence|apartments|"
                           r"resort|guest ?house|lodge|motel|b&b", re.I)
PERSON_RE = re.compile(r"^(ابو|أبو|ام|أم|بيت)\s", re.I)
NUMBERED_RE = re.compile(r"\s\d+$|\b(no\.?|#)\s*\d+", re.I)
GOOD_HISTORIC = {"archaeological_site", "ruins", "castle", "fort", "citadel", "theatre", "monument", "city_gate",
                 "aqueduct", "palace"}


BLACKLIST = {"ACOR", "MOENV", "Hrhr", "Mohammad", "children", "happiness", "Mahal", "عمان", "الجاردنز", "القصر",
             "Saif Abu Salameh", "Green roof", "Holiday Center", "Jordan Heritage"}
PARK_WORD_RE = re.compile(r"حديق|حدائق|حدبق|حدييق|منتزه|متنزه|غابة|park|garden|forest|trail", re.I)
SITE_WORD_RE = re.compile(r"خرب|رجم|تل |تل$|قصر|برج|عين|^أم |^ام |khirb|tell|tall|qasr|rujm|'ain|ain |umm|temple|"
                          r"معبد|مدرج|سبيل|كهف|kahf|cave|gate|بوابة|قلعة|citadel|tower|صهريج|cistern", re.I)


def nen_latin(n):
    return bool(n) and not AR_RE.search(n) and len(n.split()) >= 2


BOYCOTT_RE = re.compile(
    r"(?i)\bkfc\b|kentucky|كنتاكي|mc ?donald|م[اك]?كدونالد|ماك دونالد|starbucks|ستار ?بكس|burger ?king|"
    r"برج?غ?ر كي?نج|برغر كينغ|pizza ?hut|بيتزا ه[اي]?ت|domino'?s|دومينوز|papa ?john|بابا جونز|\bcosta\b|كوستا|"
    r"hardee|hardies|هارديز|\bsubway\b|صب ?واي|little caesar|ليتل سيزر|krispy kreme|كريسبي كريم|"
    r"baskin|باسكن|cinnabon|سينابون|popeyes|بوبايز|dunkin|دانكن|wendy'?s|ويندي|chili'?s|تشيليز|"
    r"applebee|fridays|texas roadhouse|carrefour|كارفور|\bzara\b(?! cinema)|زارا(?! ?سينما)|"
    r"pull ?& ?bear|bershka|massimo dutti|stradivarius|sbarro|سبارو|johnny rockets|cheesecake factory|"
    r"p\.?f\.? chang|caribou|كاريبو|buffalo wings|بافلو وينجز|coffee bean|كوفي بين|gold'?s gym|جولدز جيم|"
    r"hilton|هيلتون|doubletree|signia|marriott?|ماريوت|sheraton|شيراتون|st\.? regis|سانت ريجيس|ritz|ريتز|"
    r"\bw amman\b|w hotels|meridien|ميريديان|four points|\bjw\b|hyatt|حياة عمان|غراند حياة|days inn|"
    r"intercontinental|انتركونتي?ننتال|crowne plaza|كراون بلازا|holiday inn|هوليداي ان")
CHURCH_RE = re.compile(r"(?i)church|cathedral|chapel|basilica|église|كنيسة|كنسية|كاتدرائية")
BOYCOTT_BRANDS = {"kfc", "mcdonald's", "starbucks", "burger king", "pizza hut", "domino's", "papa john's",
                  "costa", "costa coffee", "hardee's", "subway", "little caesars", "krispy kreme",
                  "baskin-robbins", "cinnabon", "popeyes", "buffalo wings & rings", "the coffee bean & tea leaf",
                  "gold's gym", "hilton", "doubletree by hilton", "marriott", "sheraton", "st. regis", "w hotels",
                  "grand hyatt", "intercontinental", "crowne plaza"}


EXCLUDED_IDS = {
    ("node", 10059097300): "closed_permanently",
    ("node", 1812226719): "hotel_restaurant_hotel_listed",
    ("way", 707879917): "unverified_park_name_of_amman_park",
}


def venue_check(cat, t, nar, nen):
    names = " ".join(x for x in (nar, nen, t.get("name", "")) if x)
    brand = " ".join(t.get(k, "") for k in ("brand", "brand:en", "brand:ar", "name:en", "name:ar"))
    local_zara = re.search(r"(?i)zara cinema|سينما زارا|zara (?:center|centre|hotel)|مركز زارا", names)
    if cat == "مساجد و اماكن دينية" and (t.get("religion") == "christian" or CHURCH_RE.search(names)):
        return "church_excluded"
    if (BOYCOTT_RE.search(names + " " + brand) and not local_zara) or (t.get("brand", "").strip().lower() in BOYCOTT_BRANDS):
        return "boycotted_brand"
    if NON_VENUE_RE.search(names) and not (cat == "حدائق" and re.search(r"حديق|park|garden", names, re.I)):
        return "not_a_venue"
    if NUMBERED_RE.search(names) and cat in ("اماكن كرة قدم (رياضة)", "مسابح", "نوادي رياضية"):
        return "numbered_facility"
    if cat == "اماكن كرة قدم (رياضة)" and re.search(r"سلة|basket|tennis|تنس|طائرة|volley", names, re.I):
        return "not_football"
    rx = KEYWORDS.get(cat)
    if rx and not rx.search(names):
        return "keyword_missing"
    if cat == "اسواق شعبية" and re.match(r"^(اسواق|أسواق)", nar or ""):
        return "supermarket"
    if cat == "حدائق" and re.match(r"^(دوار|جزيرة|roundabout|circle)", (nar or nen).strip(), re.I):
        return "roundabout"
    if cat == "مراكز ثقافية ومعارض" and t.get("amenity") == "library" and not re.search(
            r"شومان|shoman|الوطنية|national|عامة|public|عمان|amman|مركز|center|centre", names, re.I):
        return "minor_library"
    if cat == "سينما ومسارح" and re.search(r"مدرج", names):
        return "lecture_hall"
    if cat == "اماكن أثرية":
        if not (t.get("historic") in GOOD_HISTORIC or t.get("wikidata") or t.get("wikipedia")):
            return "minor_historic"
        if re.search(r"منزل|بيت|house|residential|units", names, re.I) and not (t.get("wikidata") or t.get("wikipedia")):
            return "minor_historic"
    if (nen or "").strip() in BLACKLIST or (nar or "").strip() in BLACKLIST:
        return "blacklist"
    if cat == "حدائق":
        if not PARK_WORD_RE.search(names) or re.search(r"cafe|كافيه|مزرعة|ملعب|نادي|مركز|مكتبة|fuhais|فحيص", names, re.I):
            return "not_a_park"
    if cat == "مساجد و اماكن دينية" and t.get("religion") == "muslim" and not AR_RE.search(nar or "") \
            and not re.search(r"mosque|masjid|masjed|jami", names, re.I):
        return "mosque_unclear"
    if cat == "مولات" and re.search(r"تموين|مجمع|كارفور|carrefour|hyper|سيفوي|safeway", names, re.I):
        return "not_a_mall"
    if cat == "اماكن أثرية" and not (t.get("wikidata") or t.get("wikipedia")):
        if t.get("historic") in ("monument", "memorial") or re.match(r"^(دوار|roundabout)", nar or ""):
            return "minor_historic"
        if len((nar or nen).split()) < 2 and not SITE_WORD_RE.search(names):
            return "minor_historic"
    if cat == "فنادق":
        tour = t.get("tourism")
        if re.search(r"منزل|شقة|شقتنا|مهندس|م\.|مفروش|furnished|rent|موقف|متحف|parking", names, re.I):
            return "hotel_suspicious"
        if tour in ("apartment", "guest_house") and not HOTEL_WORD_RE.search(names):
            return "hotel_suspicious"
        if not HOTEL_WORD_RE.search(names) and not (t.get("stars") or t.get("website") or t.get("contact:website")
                                                    or t.get("wikidata") or t.get("brand")) and not nen_latin(nen):
            return "hotel_suspicious"
        evidence = HOTEL_WORD_RE.search(names) or t.get("stars") or t.get("website") or t.get("contact:website") \
            or t.get("phone") or t.get("contact:phone") or t.get("wikidata")
        if PERSON_RE.search(nar or "") and not HOTEL_WORD_RE.search(names):
            return "hotel_suspicious"
        if tour in ("apartment", "guest_house") and not evidence:
            return "hotel_suspicious"
        if tour == "hotel" and not evidence and len(norm(nen or nar)) < 5:
            return "hotel_suspicious"
    return None


MAAN_AREAS = {
    "معان": (30.1962, 35.7341, 5000), "وادي موسى": (30.3197, 35.4790, 3000), "البتراء": (30.3290, 35.4440, 2600),
    "أم صيحون": (30.3350, 35.4630, 900), "الطيبة": (30.2580, 35.4870, 2500), "الشوبك": (30.5310, 35.5600, 4000),
    "أذرح": (30.3330, 35.5980, 3000), "راس النقب": (30.0000, 35.4900, 4000), "الجفر": (30.2950, 36.1880, 5000),
    "البيضا": (30.3720, 35.4520, 2500),
}
PETRA_NOTE = ("جزء من موقع البتراء الأثري. التذكرة: 1 دينار للأردنيين، 30 دينار للعرب، 50 دينار للسياح الأجانب "
              "(يوم واحد)، والأطفال تحت 12 سنة مجاناً. الدوام بالشتاء 6:30 ص – 5:00 م وبالصيف 6:00 ص – 6:00 م.")
PETRA_HOURS = "6:30 ص – 5:00 م"
MAAN_FIXES = {
    ("way", 108392488): dict(desc="قلعة الشوبك (مونتريال) قلعة صليبية بناها الملك بلدوين الأول سنة 1115 على تلة بالشوبك.", keep=True, cat="اماكن أثرية", nar="قلعة الشوبك", nen="Shobak Castle (Montreal)",
                             entry="1", spend="1 دينار للأردنيين و3 دنانير للأجانب", hours="8:00 ص – 4:00 م",
                             note="الدوام بالشتاء 8:00 ص – 4:00 م وبالصيف لحد 6:00 م. السعر والدوام من مصادر سياحية وممكن يتغيروا."),
    ("way", 41022807): dict(desc="المدرج النبطي منحوت بالصخر وكان يتسع لآلاف المتفرجين، وهو على الطريق بعد الخزنة.", keep=True, cat="اماكن أثرية", nar="المدرج النبطي", nen="Petra Theater"),
    ("way", 115515462): dict(desc="الأضرحة الملكية مجموعة واجهات قبور ضخمة منحوتة بالجبل، منها قبر الجرّة وقبر الحرير والقبر الكورنثي وقبر القصر.", keep=True, cat="اماكن أثرية", nar="الأضرحة الملكية", nen="Royal Tombs"),
    ("node", 2437205290): dict(keep=True, cat="اماكن أثرية", nar="قبر المسلات وقاعة باب السيق",
                               nen="Obelisk Tomb & Bab al-Siq Triclinium", area="البتراء"),
    ("node", 2437205265): dict(desc="السيق ممر صخري طبيعي ضيق طوله حوالي 1.2 كم، وهو الطريق الرئيسي من مدخل البتراء لحد الخزنة.", keep=True, cat="اماكن أثرية", nar="السيق", nen="The Siq"),
    ("way", 696344553): dict(desc="قلعة معان قلعة عثمانية بمدينة معان كانت محطة على طريق الحج الشامي.", keep=True, cat="اماكن أثرية"),
    ("way", 108162949): dict(desc="ضريح النبي هارون على قمة جبل هارون، أعلى قمة بمنطقة البتراء، وبتوصله بطلعة مشي طويلة.", keep=True, cat="اماكن أثرية", nar="ضريح النبي هارون (قبر هارون - جبل هارون)",
                             nen="Tomb of Aaron (Jabal Harun)", area="البتراء"),
    ("way", 92785451): dict(keep=True, cat="مساجد و اماكن دينية", nar="مسجد وادي موسى الكبير", nen="Wadi Musa Grand Mosque"),
    ("node", 1240424385): dict(drop="duplicate_of_al_wueira_castle"),
    ("way", 303607784): dict(nar="موقع البيضا الأثري", nen="Beidha Archaeological Site"),
    ("way", 751173171): dict(nar="قلعة الوعيرة", nen="Al-Wu'eira Crusader Castle (Vaux Moise)"),
    ("node", 2437205259): dict(drop="duplicate_of_al_wueira_castle"),
    ("node", 2578085645): dict(cat="حلويات ومخابز"),
    ("way", 115512705): dict(desc="المعبد الكبير من أكبر المباني الأثرية بوسط البتراء، على الشارع المعمّد.", cat="اماكن أثرية"),
    ("way", 156571190): dict(desc="متحف البترا جنب مركز زوار البتراء، وبيعرض قطع أثرية من البتراء والمنطقة، ودخوله مجاني.", entry="مجاني", spend="مجاني", hours="8:30 ص – 8:30 م",
                             note="الدخول مجاني. الدوام بالشتاء 8:30 ص – 8:30 م وبالصيف لحد 10:00 م."),
    ("node", 546597034): dict(desc="البتراء الصغيرة (سيق البارد) موقع نبطي صغير شمال البتراء بحوالي 9 كم، ودخوله مجاني.", entry="مجاني", spend="مجاني", hours="6:30 ص – 5:00 م",
                              note="الدخول مجاني ومش محتاج تذكرة البتراء."),
}
MAAN_FIXES[("way", 488848937)] = dict(desc="الخزنة أشهر معالم البتراء: واجهة نبطية منحوتة بالصخر الوردي ارتفاعها حوالي 40 متر، وبتطلع قدامك بآخر السيق.")
MAAN_FIXES[("way", 41032088)] = dict(desc="الدير من أكبر واجهات البتراء المنحوتة (حوالي 47 متر ارتفاع)، وبتوصله بطلعة فيها حوالي 800 درجة.")
MAAN_FIXES[("way", 115512688)] = dict(desc="قصر البنت معبد نبطي رئيسي، ومن الأبنية القليلة بالبتراء اللي مبنية بالحجر مش منحوتة بالصخر.")
MAAN_FIXES[("way", 40995686)] = dict(desc="المذبح (المكان المرتفع) موقع قرابين نبطي على قمة جبل، بتوصله بطلعة درج وبيطل على البتراء.")
MAAN_STREETS = [
    (r"(?i)kings?[’']?s? highway", "الطريق الملوكي"), (r"(?i)queen rania street", "شارع الملكة رانيا"),
    (r"(?i)wadi musa main street", "الشارع الرئيسي"), (r"(?i)tourism street", "شارع السياحة"),
    (r"(?i)petra-wadi mousa street", "شارع البتراء - وادي موسى"), (r"(?i)little petra", "البتراء الصغيرة"),
]
MAAN_AR_NAMES = {
    'al qaysar cafe': 'كافيه القيصر',
    'downtown café': 'داون تاون كافيه',
    'orient cafe': 'أورينت كافيه',
    'tea parlour with waterpipe smoking': 'مقهى شاي وأرجيلة',
    'white bird cafe': 'وايت بيرد كافيه',
    'why not shop': 'واي نوت (استراحة داخل البتراء)',
    'lonely cafe': 'لونلي كافيه',
    'alqantarah': 'مطعم القنطرة',
    'deek duke chicken and burger restaurant': 'مطعم ديك ديوك للدجاج والبرجر',
    'falafel time': 'فلافل تايم',
    'reem beladi restaurant': 'مطعم ريم البلدي',
    'al arabi': 'مطعم العربي',
    'al-amaken crepe': 'كريب الأماكن',
    'basin restaurant': 'مطعم البيسن (داخل البتراء)',
    "cook n' dine restaurant petra": 'مطعم كوك آند داين',
    'fata feet restaurant': 'مطعم فتة فيت',
    'sajiat aljanoob restaurant': 'مطعم صاجية الجنوب',
    'the petra kitchen': 'مطبخ البتراء (بترا كيتشن)',
    'thousand and one night': 'مطعم ألف ليلة وليلة',
    'al-basha restaurant': 'مطعم الباشا',
    'bedouin cafe': 'المطعم البدوي (داخل البتراء)',
    'beit al-barakah restaurant': 'مطعم بيت البركة',
    'bon apetit restaurant': 'مطعم بون أبيتيت',
    'elan restaurant': 'مطعم إيلان',
    'hanisons pizzeria': 'بيتزا هانيسونز',
    'heritage jordan restaurant': 'مطعم هيريتج جوردان',
    'jordan heart restaurant': 'مطعم قلب الأردن',
    'my mom’s recipe restaurant': 'مطعم وصفة أمي (ماي مومز ريسيبي)',
    'mystic pizza': 'ميستك بيتزا',
    'nabatean resturant': 'المطعم النبطي (داخل البتراء)',
    'palm court restaurant & cafe': 'مطعم وكافيه بالم كورت',
    'petra fire burger': 'بترا فاير برجر',
    'red cave restaurant': 'مطعم الكهف الأحمر',
    'sand stone restaurant': 'مطعم ساند ستون',
    'shamat restaurant': 'مطعم شامات',
    'yummy bite': 'يمي بايت',
    'zawaya': 'مطعم زوايا',
    'albokhari restaurant': 'مطعم البخاري',
    'al-janoub sweets': 'حلويات الجنوب',
    'almond sweets': 'حلويات اللوز (ألموند)',
    'sanabel bakery': 'مخبز سنابل',
    'victoria center': 'مركز فكتوريا',
    'rujm tawil ifjeij': 'رجم طويل افجيج',
    'marsa city hotel': 'فندق مرسى سيتي',
    'mövenpick nabatean castle hotel': 'فندق موفنبيك القلعة النبطية',
    'al-anbat hotel i': 'فندق الأنباط 1',
    'asad apt.': 'شقق أسد الفندقية',
    'hayat zaman hotel & resort': 'فندق ومنتجع حياة زمان',
    '7 caves house': 'بيت الكهوف السبعة',
    'edom hotel': 'فندق أدوم',
    'jordan guest house': 'بيت ضيافة الأردن (جوردان جست هاوس)',
    'petra canyon hotel': 'فندق بترا كانيون',
    'seven wonders bedouin camp': 'مخيم العجائب السبع البدوي',
    'the little b&b on the hill': 'ذا ليتل بي آند بي على التلة',
    'value place': 'فاليو بليس (شقق فندقية)',
    'al-rashid hotel': 'فندق الرشيد',
    'mövenpick resort petra': 'منتجع موفنبيك البترا',
    'petra guest house': 'بيت ضيافة البترا (بترا جست هاوس)',
    'petra harmony b&b': 'بترا هارموني بي آند بي',
    'petra moon hotel': 'فندق قمر البترا (بترا مون)',
    'petra palace hotel': 'فندق قصر البترا (بترا بالاس)',
    'petra panorama hotel': 'فندق بترا بانوراما',
    'silk road hotel': 'فندق طريق الحرير (سيلك رود)',
    'abu subah beduin camp': 'مخيم أبو صباح البدوي',
    'al-anbat ii': 'فندق الأنباط 2',
    'amra palace hotel': 'فندق قصر عمرة',
    'candles hotel': 'فندق كاندلز',
    'cleopetra hotel': 'فندق كليوبترا',
    'elgee hotel': 'فندق الجي (Elgee)',
    'grand view hotel': 'فندق جراند فيو',
    'happy night hostel': 'نزل هابي نايت',
    'la maison': 'فندق لا ميزون',
    'leen guest house': 'بيت ضيافة لين',
    'little petra bedouin camp': 'مخيم البتراء الصغيرة البدوي',
    'little petra heritage village': 'قرية البتراء الصغيرة التراثية',
    'montreal hotel': 'فندق مونتريال (الشوبك)',
    'moses residence': 'موسى ريزيدنس',
    'mussa spring hotel': 'فندق عين موسى (موسى سبرنغ)',
    'nomads hostel': 'نزل نوماد',
    'orient gate hotel': 'فندق بوابة الشرق (أورينت جيت)',
    'oscar hotel': 'فندق أوسكار',
    'petra bods hostel': 'نزل بترا بودز',
    'petra boutique hotel': 'فندق بترا بوتيك',
    'petra cabin hostel & restaurant': 'نزل ومطعم بترا كابين',
    'petra capsule hostel': 'نزل بترا كابسول',
    'petra gate hotel': 'فندق بوابة البترا (بترا جيت)',
    'petra nights hotel': 'فندق ليالي البترا (بترا نايتس)',
    'petra sella': 'فندق بترا سيلا',
    'petra sofsaf': 'فندق بترا صفصاف',
    'petra star hostel': 'نزل نجمة البترا (بترا ستار)',
    'qaser albent hotel': 'فندق قصر البنت',
    'rafiki hostel': 'نزل رفيقي',
    'seven wonders hotel': 'فندق العجائب السبع',
    'sharah mountains hotel': 'فندق جبال الشراة',
    'tetra tree hotel': 'فندق تترا تري',
    'the smallest hotel in the world': 'أصغر فندق بالعالم (الشوبك)',
    'town season hotel': 'فندق تاون سيزن',
    'valentine inn': 'نزل فالنتاين',
    'venus hotel': 'فندق فينوس',
    "the treasury (al-khazneh)": "الخزنة", "monastery (ad deir)": "الدير", "petra museum": "متحف البترا",
    "colonnaded street (cardo maximus)": "الشارع المعمّد", "urn tomb": "قبر الجرّة", "palace tomb": "قبر القصر",
    "corinthian tomb": "القبر الكورنثي", "silk tomb": "قبر الحرير", "high place of sacrifice": "المذبح (المكان المرتفع)",
    "lion triclinium": "قاعة الأسود", "roman soldier tomb": "قبر الجندي الروماني", "crusaders castle": "قلعة الحبيس",
    "the outer siq": "السيق الخارجي", "street of facades (necropolis)": "شارع الواجهات", "royal palace": "القصر الملكي",
    "temenos gate": "بوابة التيمنوس", "garden temple": "معبد الحديقة", "upper market": "السوق العلوي",
    "middle market": "السوق الأوسط", "unfinished tomb": "القبر غير المكتمل", "the two obelisks": "المسلّتان",
    "lion monument": "نصب الأسد", "monumental pool": "البركة الأثرية", "garden and pool complex": "مجمّع الحديقة والبركة",
    "sextius florentinus tomb": "قبر سكستيوس فلورنتينوس", "villa on ez-zantur hill": "فيلا الزنطور",
    "north ridge church": "كنيسة الحافة الشمالية (أثرية)", "al-wu'eira fort": "قلعة الوعيرة",
    "ba'ja": "بعجة", "castra dajaniya": "قصر الدجانية", "abu hutana": "أبو حطانة",
    "khirbet el-qirana": "خربة القرانة", "mughar an-nasara": "مغر النصارى", "ma'an khirbet es-samra": "خربة السمرا",
}
MAAN_CITY = "معان"
MAAN_GOV = "محافظة معان"
MAAN_NAMES_NORM = {norm(k) for k in MAAN_AREAS} | {norm("maan"), norm("petra"), norm("wadi musa"), norm("محافظة معان")}
MAAN_MINOR_RE = re.compile(r"(?i)cistern|walls?\b|column|room|blocks|wadi |rujm|رجم|بئر|^road |view$|chemical|biclinium|"
                           r"khirb|خرب|قلبان|طلعة")
MAAN_THEATRE_RE = re.compile(r"(?i)^the theat|المسرح")
AREA_NAMES_NORM = {norm(k) for k in NEIGHBORHOODS} | {norm("البلد"), norm("downtown"), norm("عمان"), norm("amman")}


def evidence(t):
    score = 3 if (t.get("wikidata") or t.get("wikipedia")) else 0
    for k in ("stars", "website", "contact:website", "phone", "contact:phone", "opening_hours", "brand",
              "addr:street", "name:en", "name:ar"):
        if t.get(k):
            score += 1
    return score


def nearest_area(lat, lon):
    best, bd = None, 1e18
    for k, (a, b) in NEIGHBORHOODS.items():
        d = hav(lat, lon, a, b)
        if d < bd:
            best, bd = k, d
    return best if bd <= 1800 else None


DAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"]
DAY_COLS = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]
TS = " – "


def fmt_t(hm):
    h, m = map(int, hm.split(":"))
    h %= 24
    suf = "ص" if h < 12 else "م"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suf}"


def parse_hours(oh):
    if not oh:
        return None
    oh = oh.strip()
    if oh == "24/7":
        return ["نعمل على مدار 24 ساعة"] * 7
    res = {d: None for d in DAYS}
    for part in oh.split(";"):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"((?:[A-Z][a-z](?:\s*-\s*[A-Z][a-z])?\s*,?\s*)+)?\s*"
                         r"((?:\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}\+?\s*,?\s*)+|off|closed)", part)
        if not m:
            return None
        days_s, times_s = m.group(1), m.group(2)
        days = []
        if not days_s:
            days = DAYS[:]
        else:
            for seg in days_s.replace(" ", "").strip(",").split(","):
                if "-" in seg:
                    a, b = seg.split("-")
                    if a not in DAYS or b not in DAYS:
                        return None
                    i = DAYS.index(a)
                    while True:
                        days.append(DAYS[i])
                        if DAYS[i] == b:
                            break
                        i = (i + 1) % 7
                elif seg in DAYS:
                    days.append(seg)
                else:
                    return None
        if times_s in ("off", "closed"):
            val = "مغلق"
        else:
            spans = re.findall(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", times_s)
            out = []
            for a, b in spans:
                if a == b and a != "00:00":
                    return None
                if a == "00:00" and b in ("24:00", "00:00"):
                    out.append("نعمل على مدار 24 ساعة")
                else:
                    out.append(fmt_t(a) + TS + fmt_t(b))
            val = "، ".join(out)
        for d in days:
            res[d] = val
    return [res[d] if res[d] is not None else "مغلق" for d in DAYS]


def gmaps_link(name, lat, lon):
    return f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lon:.6f}"


def maan_area(lat, lon):
    best, bd = None, 1e18
    for k, (a, b, r) in MAAN_AREAS.items():
        d = hav(lat, lon, a, b)
        if d <= r and d < bd:
            best, bd = k, d
    return best


def region_of(lat):
    return "maan" if lat < 31.0 else "amman"


def main():
    rings, btags = load_boundary()
    v3 = list(csv.DictReader(open(V3, encoding="utf-8-sig")))
    fields = list(v3[0].keys())
    v3pts = [(norm(r["الاسم بالعربي"]), norm(r["الاسم بالإنجليزي"]), float(r["Latitude"]), float(r["Longitude"]),
              r["التصنيف"].replace("مطاعم", "مطاعم مطاعم_سريعة")) for r in v3]

    elements = {}
    for f in sorted(glob.glob(os.path.join(RAW, "g4_*.json"))) + sorted(glob.glob(os.path.join(RAW, "m_*.json"))):
        for el in json.load(open(f, encoding="utf-8")).get("elements", []):
            elements[(el["type"], el["id"])] = el
    stats = Counter()
    stats["raw_unique"] = len(elements)
    cands = []
    for (typ, oid), el in elements.items():
        t = el.get("tags", {})
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None:
            stats["no_coords"] += 1
            continue
        fix = MAAN_FIXES.get((typ, oid), {})
        cat = fix.get("cat") or classify(t)
        if not cat:
            stats["no_category"] += 1
            continue
        name = re.sub(r"\s+", " ", (t.get("name") or "")).strip()
        nar = (t.get("name:ar") or "").strip()
        nen = (t.get("name:en") or "").strip()
        if not nar and AR_RE.search(name):
            nar = name
        if not nen and name and not AR_RE.search(name):
            nen = name
        if not nar and not nen:
            stats["no_name"] += 1
            continue
        nar, nen = fix.get("nar", nar), fix.get("nen", nen)
        why = fix.get("drop") or EXCLUDED_IDS.get((typ, oid)) or is_bad(t, nar, nen) or venue_check(cat, t, nar, nen)
        if fix.get("keep"):
            why = None
        area_names = MAAN_NAMES_NORM if lat < 31.0 else AREA_NAMES_NORM
        if not why and (norm(nar) in area_names or norm(nen) in area_names):
            why = "named_like_an_area"
        if lat < 31.0 and not AR_RE.search(nar or ""):
            ar = MAAN_AR_NAMES.get(re.sub(r"\s+", " ", nen or "").strip().lower())
            if ar:
                nar = ar
        if not why and lat < 31.0 and not fix.get("keep"):
            known = bool(t.get("wikidata") or t.get("wikipedia"))
            if cat == "إطلالات":
                why = "maan_viewpoint"
            elif MAAN_MINOR_RE.search(f"{nar} {nen}") and not known:
                why = "maan_minor"
            elif cat == "اماكن أثرية" and not known and not t.get("tourism") \
                    and hav(lat, lon, 30.3290, 35.4440) > 4000:
                why = "maan_minor_historic"
            elif cat == "سينما ومسارح" and MAAN_THEATRE_RE.search(f"{nen} {nar}") and t.get("historic"):
                cat = "اماكن أثرية"
        if why:
            stats["drop_" + why] += 1
            continue
        if lat < 31.0 and not (29.0 <= lat <= 31.0 and 34.9 <= lon <= 39.4):
            stats["outside_jordan"] += 1
            continue
        if lat >= 31.0 and rings and not point_in_poly(lat, lon, rings):
            stats["outside_amman"] += 1
            continue
        if cat == "مساجد و اماكن دينية" and t.get("religion") == "muslim" and nar and AR_RE.search(nar) \
                and not re.search(r"مسجد|جامع|مصلى|مصل", nar):
            nar = "مسجد " + nar
        cands.append(dict(typ=typ, oid=oid, t=t, lat=lat, lon=lon, cat=cat, nar=nar or nen, nen=nen or nar, fix=fix))

    pref = {"relation": 0, "way": 1, "node": 2}
    cands.sort(key=lambda c: (pref[c["typ"]], -len(c["t"])))
    kept = []
    grid = defaultdict(list)
    for c in cands:
        k1, k2 = norm(c["nar"]).replace(" ", ""), norm(c["nen"]).replace(" ", "")
        dup = False
        for p in (v3pts if c["lat"] >= 31.0 else ()):
            d = hav(c["lat"], c["lon"], p[2], p[3])
            if d > 600:
                continue
            r = max(sim(norm(c["nar"]), p[0]), sim(norm(c["nen"]), p[1]),
                    sim(norm(c["nar"]), p[1]), sim(norm(c["nen"]), p[0]))
            if (d < 600 and r >= 0.95) or (d < 300 and r >= 0.8) or (d < 200 and r >= 0.55 and c["cat"] in p[4]) \
                    or (d < 300 and contained(c, p)):
                dup = True
                break
        if not dup and c["lat"] >= 31.0:
            for p in v3pts:
                if contained(c, p) and c["cat"] in p[4]:
                    dup = True
                    stats["chain_branch_of_v3_name"] += 1
                    break
        if dup:
            stats["dup_of_v3"] += 1
            continue
        gk = (round(c["lat"], 2), round(c["lon"], 2))
        for dx in (-0.01, 0, 0.01):
            for dy in (-0.01, 0, 0.01):
                for o in grid[(round(gk[0] + dx, 2), round(gk[1] + dy, 2))]:
                    d = hav(c["lat"], c["lon"], o["lat"], o["lon"])
                    same = (k1 and k1 == norm(o["nar"]).replace(" ", "")) or (k2 and k2 == norm(o["nen"]).replace(" ", ""))
                    if not same and d < 150 and o["cat"] == c["cat"]:
                        a1, b1 = core_tokens(c["nen"]) or core_tokens(c["nar"]), core_tokens(o["nen"]) or core_tokens(o["nar"])
                        same = bool(a1 and b1) and len("".join(a1 & b1)) >= 4 and (a1 <= b1 or b1 <= a1)
                    if same and d < 250:
                        dup = True
                    if d < 15 and o["cat"] == c["cat"]:
                        dup = True
        if dup:
            stats["dup_osm"] += 1
            continue
        grid[gk].append(c)
        kept.append(c)

    name_count = Counter((region_of(c["lat"]), norm(c["nar"])) for c in kept)
    amman_names = {c["nar"].strip() for c in kept if region_of(c["lat"]) == "amman"} | {r["الاسم بالعربي"].strip() for r in v3}
    rows = []
    for c in kept:
        t, cat = c["t"], c["cat"]
        maan = region_of(c["lat"]) == "maan"
        area = maan_area(c["lat"], c["lon"]) if maan else nearest_area(c["lat"], c["lon"])
        area = (c.get("fix") or {}).get("area", area)
        city = (MAAN_CITY if area == MAAN_CITY else MAAN_GOV) if maan else "عمّان"
        street = (t.get("addr:street:ar") or t.get("addr:street") or "").strip()
        suburb = (t.get("addr:suburb:ar") or t.get("addr:suburb") or t.get("addr:district") or "").strip()
        if maan and not AR_RE.search(suburb):
            suburb = ""
        if maan:
            street = ", ".join(x.strip() for x in street.split(",") if x.strip() and not re.search(r"(?i)p\.?o\.?|box|\d", x))
            for rx, ar in MAAN_STREETS:
                street = re.sub(rx, ar, street)
            street = "، ".join(dict.fromkeys(x.strip() for x in re.split(r"[,،]", street) if x.strip()))
        parts = [p for p in (street, suburb if suburb and suburb != area else "", area if area != city else "", city) if p]
        address = re.sub(r"(?:،\s*){2,}", "، ", "، ".join(dict.fromkeys(p.strip(" ،,") for p in parts)))
        nar, nen = c["nar"], c["nen"]
        if name_count[(region_of(c["lat"]), norm(nar))] > 1 or (maan and nar.strip() in amman_names):
            if maan and not area:
                area = None
                tag_maan = MAAN_CITY
            else:
                tag_maan = None
            tag = area or (suburb if AR_RE.search(suburb) else "") or (tag_maan if maan else None)
            if tag and tag not in nar:
                nar = f"{nar} - {tag}"
                nen = f"{nen} - {tag}" if nen else nen
        out_cat = "مطاعم" if cat == "مطاعم_سريعة" else cat
        if cat == "فنادق":
            try:
                stars = int(float(str(t.get("stars", "0")).split()[0]))
            except ValueError:
                stars = 0
            if not stars and LUXURY_HOTEL_RE.search(" ".join(x for x in (t.get("name", ""), t.get("name:en", ""), t.get("name:ar", ""), t.get("brand", "")) if x)):
                stars = 4 if re.search(r"(?i)holiday inn|radisson|crowne|doubletree|كراون|راديسون", " ".join(str(v) for v in t.values())) else 5
            key = "budget" if t.get("tourism") in ("hostel", "guest_house") and stars < 3 else (stars if stars in HOTEL_PRICE else 0)
            lvl, spend = HOTEL_PRICE[key]
            entry = "لا يوجد"
            note = f"سعر الليلة تقريبي ({spend}) ويختلف حسب نوع الغرفة والموسم."
            if t.get("tourism") == "apartment":
                note = "شقق فندقية؛ " + note
        else:
            lvl, entry, spend, note = PRICES[cat]
        petra_park = maan and area == "البتراء" and out_cat in ("اماكن أثرية", "شوارع ومناطق سياحية")
        if petra_park:
            lvl, entry, spend = "1", "1", "حوالي 1 دينار للأردنيين"
            note = PETRA_NOTE
        fix = c.get("fix") or {}
        if fix.get("entry"):
            entry, spend, note = fix["entry"], fix["spend"], fix["note"]
            if entry == "مجاني":
                lvl = "1"
        note = note.strip() + " " + NOTE_TAIL
        hours = parse_hours(t.get("opening_hours", "")) or [""] * 7
        if petra_park and not any(hours):
            hours = [PETRA_HOURS] * 7
        if fix.get("hours"):
            hours = [fix["hours"]] * 7
        if cat in ("مساجد و اماكن دينية",) and not t.get("opening_hours"):
            hours = [""] * 7
        where = "، ".join(dict.fromkeys(x for x in (area, city) if x))
        desc = fix.get("desc") or f"{nar} مكان ضمن تصنيف ({out_cat}) في {where}."
        if cat == "فنادق" and t.get("stars"):
            desc = f"{nar} فندق {t.get('stars')} نجوم في {where}."
            if maan:
                st = str(t.get("stars")).split()[0]
                word = {"1": "نجمة واحدة", "2": "نجمتين"}.get(st, f"{st} نجوم")
                desc = f"{nar} فندق {word} في {where}."
        row = {k: "" for k in fields}
        row.update({
            "_ev": evidence(t),
            "Place ID": f"osm_{c['typ']}_{c['oid']}",
            "الاسم بالعربي": nar, "الاسم بالإنجليزي": nen, "التصنيف": out_cat,
            "Latitude": f"{c['lat']:.7f}", "Longitude": f"{c['lon']:.7f}",
            "مستوى السعر": lvl, "Tags": TAGS[out_cat], "Description": desc,
            "التقييم": NO_RATING, "عدد التقييمات": "0", "العنوان": address,
            "رابط خرائط جوجل": gmaps_link(c["nen"] if not AR_RE.search(c["nar"]) else c["nar"], c["lat"], c["lon"]),
            "رقم الهاتف": (t.get("phone") or t.get("contact:phone") or "").split(";")[0].strip(),
            "الموقع الإلكتروني": (t.get("website") or t.get("contact:website") or "").split(";")[0].strip(),
            "رسوم الدخول (دينار)": entry, "الإنفاق التقديري": spend, "ملاحظات السعر": note,
        })
        for col, val in zip(DAY_COLS, hours):
            row[col] = val
        rows.append(row)

    order = {c: i for i, c in enumerate(TAGS)}
    rows.sort(key=lambda r: (order.get(r["التصنيف"], 99), -r["_ev"], r["الاسم بالعربي"]))
    for r in rows:
        r.pop("_ev", None)
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in v3:
            w.writerow(r)
        for r in rows:
            w.writerow(r)
    stats["new_rows"] = len(rows)
    stats["new_rows_maan"] = sum(1 for r in rows if float(r["Latitude"]) < 31.0)
    rep = {"boundary": btags.get("name:en") if btags else None, "stats": dict(stats),
           "by_category": dict(Counter(r["التصنيف"] for r in rows).most_common())}
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    if REPORT:
        json.dump(rep, open(REPORT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
