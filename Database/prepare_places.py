"""Prepare the combined catalogue in memory. No database connection or file writes.

The parent keys below are lookup keys, never database IDs. Resolve city by
(country_code, name_en), area by (city_id, name_en), tags/categories by slug
and places by external_id. MySQL generates the numeric primary keys.
"""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from decimal import Decimal

SOURCE = Path(__file__).resolve().parents[1] / "amman_places_final_v4.csv"
DAYS = "الاثنين الثلاثاء الأربعاء الخميس الجمعة السبت الأحد".split()
CITIES = {"Amman": "عمّان", "Maan": "معان"}
AREAS = {
    "Amman": {
        "المقابلين": "Al Muqabalayn", "الشميساني": "Shmeisani", "عبدون": "Abdoun",
        "الدوار الاول": "First Circle", "الدوار السابع": "Seventh Circle", "جبل عمان": "Jabal Amman",
        "جبل الحسين": "Jabal Al Hussein", "الرابية": "Rabieh", "خلدا": "Khalda",
        "تلاع العلي": "Tla Al Ali", "الجبيهة": "Jubeiha", "الجامعة الاردنية": "University of Jordan",
        "وسط البلد": "Downtown Amman", "الصويفية": "Sweifieh", "ماركا": "Marka",
        "طبربور": "Tabarbour", "أبو نصير": "Abu Nseir", "دابوق": "Dabouq", "ناعور": "Naour",
        "مرج الحمام": "Marj Al Hamam", "صويلح": "Sweileh", "اللويبدة": "Jabal Al Weibdeh",
        "العبدلي": "Abdali", "الدوار الثالث": "Third Circle", "الدوار الرابع": "Fourth Circle",
        "الجاردنز": "Gardens", "حدائق الحسين": "Al Hussein Parks",
    },
    "Maan": {
        "وادي موسى": "Wadi Musa", "البتراء": "Petra", "أم صيحون": "Umm Sayhoun", "الطيبة": "Taybeh",
        "الشوبك": "Shobak", "أذرح": "Adhruh", "راس النقب": "Ras Al Naqab", "الجفر": "Al Jafr",
    },
}
CATEGORIES = {
    "اسواق شعبية": "Traditional Markets", "الأماكن المائية": "Water Attractions",
    "اماكن أثرية": "Archaeological Places", "اماكن كرة قدم (رياضة)": "Football Grounds",
    "حدائق": "Gardens", "حلويات ومخابز": "Sweets and Bakeries", "سينما ومسارح": "Cinemas and Theaters",
    "شوارع ومناطق سياحية": "Tourist Streets and Districts", "فنادق": "Hotels", "كافيهات": "Cafes",
    "متاحف": "Museums", "مراكز ثقافية ومعارض": "Cultural Centers and Galleries",
    "مزارع": "Farms", "مسابح": "Swimming Pools", "مساجد و اماكن دينية": "Religious Sites",
    "مطاعم": "Restaurants", "ملاهي": "Amusement Parks", "مولات": "Malls", "نوادي رياضية": "Gyms",
}
TAGS = {
    "أطفال": "Kids", "أطفال وشباب": "Kids and Youth", "أكل وشرب": "Food and Drink",
    "أنشطة ومغامرة": "Activities and Adventure", "إقامة": "Accommodation", "تاريخي": "Historical",
    "ترفيه": "Entertainment", "تسوق": "Shopping", "ثقافي": "Cultural", "جلسات خارجية": "Outdoor Seating",
    "جلسات شبابية وعائلية": "Youth and Family Seating", "سهرة": "Nightlife", "سياحة": "Tourism",
    "سياحة تعليمية": "Educational Tourism", "شباب وعائلات": "Youth and Families", "صور": "Photography",
    "طبيعة": "Nature", "عائلي": "Family", "عام": "General", "مطاعم ومحلات": "Dining and Shops",
}


def area_of(city, address):
    def clean(s):
        return re.sub("[أإآ]", "ا", re.sub("[\u064b-\u065f]", "", s.strip())).lower()

    tokens = {clean(x) for x in re.split("[،,]", address)}
    for ar, en in AREAS[city].items():
        if clean(ar) in tokens or en.lower() in tokens:
            return ar, en
    return "غير محددة", "Unspecified"


def clock(value, suffix):
    h, m = map(int, value.split(":"))
    if not 1 <= h <= 12 or not 0 <= m < 60:
        raise ValueError(value)
    return f"{h % 12 + (12 if suffix == 'م' else 0):02d}:{m:02d}:00"


def hours(row):
    for day, name in enumerate(DAYS, 1):
        text = row[name]
        if not text:
            continue  # Unknown is different from closed.
        if text in ("مغلق", "نعمل على مدار 24 ساعة"):
            yield dict(day_of_week=day, period_number=1, opens_at=None, closes_at=None,
                       is_closed=text == "مغلق", is_24_hours=text != "مغلق", closes_next_day=False)
            continue
        for number, period in enumerate(re.split("[,،]", text), 1):
            match = re.fullmatch(r"(\d{1,2}:\d\d)([صم])?[-–](\d{1,2}:\d\d)([صم])", re.sub(r"\s", "", period))
            if not match:
                raise ValueError(period)
            a, am, b, bm = match.groups()
            start, end = clock(a, am or bm), clock(b, bm)
            if start == end:
                raise ValueError("Ambiguous period " + period)
            yield dict(day_of_week=day, period_number=number, opens_at=start, closes_at=end,
                       is_closed=False, is_24_hours=False, closes_next_day=end < start)


def labels(text, mapping):
    result = []
    for label in dict.fromkeys(re.split(r"\s*[,،]\s*", text)):
        en = mapping[label]
        result.append(dict(name_ar=label, name_en=en, slug=en.lower().replace(" ", "-")))
    return result


def prepare(row):
    key = row["Place ID"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key) or key.isdigit():
        raise ValueError("Invalid provider ID")
    lat, lon = float(row["Latitude"]), float(row["Longitude"])
    if not (29 <= lat <= 33.5 and 34.5 <= lon <= 39.5):
        raise ValueError("Unexpected coordinates")
    # Same regional grouping as city_context.py, including Petra and Wadi Musa.
    city = "Maan" if lat < 31 else "Amman"
    ar, en = area_of(city, row["العنوان"])
    count = int(row["عدد التقييمات"])
    rating = None if row["التقييم"] in ("", "لا يوجد تقييم حالياً") else Decimal(row["التقييم"])
    if not (0 <= count <= 4294967295 and (rating is None) == (count == 0)):
        raise ValueError("Inconsistent rating and count")
    if rating is not None and not (1 <= rating <= 5 and rating == rating.quantize(Decimal(".01"))):
        raise ValueError("Invalid rating")
    base = re.sub("[^a-z0-9]+", "-", row["الاسم بالإنجليزي"].lower()).strip("-") or "place"
    # Case-sensitive external IDs are encoded losslessly in a case-insensitive slug.
    suffix = key.encode("ascii").hex()
    if len(suffix) > 250:
        raise ValueError("Source key exceeds slug budget")
    slug = base[:254-len(suffix)].rstrip("-") + "-" + suffix
    place = dict(external_id=key, slug=slug, name_ar=row["الاسم بالعربي"], name_en=row["الاسم بالإنجليزي"],
                 description_ar=row["Description"] or None, address=row["العنوان"],
                 phone=row["رقم الهاتف"] or None, website=row["الموقع الإلكتروني"] or None,
                 google_maps_url=row["رابط خرائط جوجل"] or None, price_level=int(row["مستوى السعر"]),
                 entry_fee_text=row["رسوم الدخول (دينار)"] or None, estimated_spend_text=row["الإنفاق التقديري"] or None,
                 price_notes=row["ملاحظات السعر"] or None, external_rating=str(rating) if rating is not None else None,
                 external_review_count=count, status="pending", publication_status="draft")
    if not all(place[x] for x in ("name_ar", "name_en", "address")) or not 1 <= place["price_level"] <= 4:
        raise ValueError("Missing required place data")
    return dict(city=city, area=en, area_ar=ar, place=place, latitude=lat, longitude=lon,
                categories=labels(row["التصنيف"], CATEGORIES), tags=labels(row["Tags"], TAGS),
                opening_hours=list(hours(row)))


def build_plan(source=SOURCE):
    records, ids, slugs = [], set(), set()
    with source.open(encoding="utf-8-sig", newline="") as f:
        for index, row in enumerate(csv.DictReader(f), 2):
            try:
                item = prepare({k: v.strip() for k, v in row.items()})
                place = item["place"]
                if place["external_id"] in ids or place["slug"] in slugs:
                    raise ValueError("Duplicate external ID or slug")
                ids.add(place["external_id"])
                slugs.add(place["slug"])
                records.append(item)
            except (ValueError, KeyError, AttributeError, ArithmeticError) as exc:
                raise ValueError(f"CSV record {index}: {exc}") from exc
    if not records:
        raise ValueError("Empty catalogue")
    return records


if __name__ == "__main__":
    items = build_plan()
    if sys.argv[1:] == ["--json"]:
        print(json.dumps(dict(cities=CITIES, records=items)))
    else:
        print("Dry run only:", len(items), dict(Counter(x["city"] for x in items)))
        print("Unknown district:", sum(x["area"] == "Unspecified" for x in items))
        print("Hours:", sum(len(x["opening_hours"]) for x in items))
