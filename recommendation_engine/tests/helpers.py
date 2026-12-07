import csv
import math

CENTER = (31.95, 35.91)

COLUMNS = [
    "Place ID", "الاسم بالعربي", "الاسم بالإنجليزي", "التصنيف", "Latitude", "Longitude",
    "مستوى السعر", "Tags", "Description", "التقييم", "عدد التقييمات", "العنوان",
    "رابط خرائط جوجل", "رقم الهاتف", "الموقع الإلكتروني",
    "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت",
    "رسوم الدخول (دينار)", "الإنفاق التقديري", "ملاحظات السعر",
]
DAYS = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]

TAGS = {
    "كافيهات": "سهرة، جلسات شبابية وعائلية، أكل وشرب",
    "مطاعم": "سهرة، جلسات شبابية وعائلية، أكل وشرب",
    "حدائق": "جلسات خارجية، أطفال، طبيعة، عائلي",
    "متاحف": "ثقافي، تاريخي، صور، سياحة تعليمية",
    "اماكن أثرية": "ثقافي، تاريخي، صور، سياحة تعليمية",
    "مولات": "عائلي، تسوق، مطاعم ومحلات",
    "ملاهي": "أنشطة ومغامرة، ترفيه، أطفال وشباب",
    "مساجد و اماكن دينية": "ثقافي، تاريخي، صور، سياحة تعليمية",
}


def offset_km(km, bearing="N"):
    lat, lon = CENTER
    if bearing == "N":
        return lat + km / 111.195, lon
    return lat, lon + km / (111.195 * math.cos(math.radians(lat)))


def make_row(place_id, category, *, price=1, rating="4.0", reviews="500", km=1.0, bearing="N",
             fee="غير معروف", spend="غير معروف", hours="9:00 ص – 11:00 م", hours_by_day=None,
             tags=None, name_en=None, name_ar=None, coords=True):
    lat, lon = offset_km(km, bearing)
    row = {c: "" for c in COLUMNS}
    row.update({
        "Place ID": place_id,
        "الاسم بالعربي": name_ar if name_ar is not None else f"مكان {place_id}",
        "الاسم بالإنجليزي": name_en if name_en is not None else f"Place {place_id}",
        "التصنيف": category,
        "Latitude": f"{lat:.6f}" if coords else "",
        "Longitude": f"{lon:.6f}" if coords else "",
        "مستوى السعر": str(price),
        "Tags": TAGS.get(category, "") if tags is None else tags,
        "Description": f"{place_id} boilerplate",
        "التقييم": rating,
        "عدد التقييمات": reviews,
        "العنوان": "Amman",
        "رابط خرائط جوجل": f"https://maps.example/{place_id}",
        "رسوم الدخول (دينار)": fee,
        "الإنفاق التقديري": spend,
        "ملاحظات السعر": "synthetic",
    })
    for day in DAYS:
        row[day] = hours
    for day, value in (hours_by_day or {}).items():
        row[day] = value
    return row


def standard_rows():
    return [
        make_row("cafe_a", "كافيهات", price=2, rating="4.8", reviews="3000", km=0.5, fee="لا يوجد عادةً", hours="8:00 ص – 12:00 ص"),
        make_row("cafe_b", "كافيهات", price=2, rating="4.2", reviews="500", km=3.0, fee="غير معروف"),
        make_row("cafe_c", "كافيهات", price=2, rating="4.9", reviews="20", km=10.0, fee="لا يوجد عادةً"),
        make_row("cafe_d", "كافيهات", price=2, rating="", reviews="", km=2.0, fee="غير معروف", hours=""),
        make_row("rest_a", "مطاعم", price=2, rating="4.6", reviews="2000", km=1.5, fee="لا يوجد عادةً"),
        make_row("rest_b", "مطاعم", price=2, rating="4.0", reviews="100", km=8.0, fee="غير معروف"),
        make_row("park_a", "حدائق", price=1, rating="4.5", reviews="8000", km=2.0, fee="مجاني", hours="نعمل على مدار 24 ساعة"),
        make_row("park_b", "حدائق", price=1, rating="4.3", reviews="1000", km=6.0, fee="مجاني", hours="6:00 ص – 11:00 م"),
        make_row("park_c", "حدائق", price=1, rating="4.4", reviews="300", km=12.0, fee="غير معروف"),
        make_row("park_d", "حدائق", price=1, rating="4.1", reviews="90", km=20.0, fee=""),
        make_row("mus_a", "متاحف", price=2, rating="4.7", reviews="1500", km=1.0, fee="2"),
        make_row("mus_b", "متاحف", price=2, rating="4.5", reviews="400", km=4.0, fee="مجاني"),
        make_row("mus_c", "متاحف", price=2, rating="4.6", reviews="800", km=15.0, fee="غير معروف"),
        make_row("arch_a", "اماكن أثرية", price=1, rating="4.6", reviews="20000", km=2.5, fee="غير معروف",
                 hours="9:00 ص – 5:00 م", hours_by_day={"الجمعة": "مغلق"}),
        make_row("arch_b", "اماكن أثرية", price=1, rating="4.4", reviews="2000", km=7.0, fee="مجاني"),
        make_row("arch_c", "اماكن أثرية", price=1, rating="3.9", reviews="100", km=30.0, fee="3"),
        make_row("mall_a", "مولات", price=3, rating="4.5", reviews="30000", km=3.0, fee="مجاني"),
        make_row("mall_b", "مولات", price=3, rating="4.2", reviews="5000", km=9.0, fee="مجاني"),
        make_row("fun_a", "ملاهي", price=3, rating="4.4", reviews="6000", km=5.0, fee="2"),
        make_row("fun_b", "ملاهي", price=3, rating="4.0", reviews="700", km=11.0, fee="غير معروف"),
        make_row("mosque_a", "مساجد و اماكن دينية", price=1, rating="4.8", reviews="9000", km=1.2, fee="غير معروف"),
        make_row("misc_a", "فئة جديدة", price=2, rating="4.0", reviews="150", fee="غير معروف", tags="", coords=False),
        make_row("cafe_e", "كافيهات", price=2, rating="4.1", reviews="400", km=2.2, fee="لا يوجد عادةً", hours="4:00 م – 3:00 ص"),
    ]


def write_csv(path, rows, columns=COLUMNS, bom=False):
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def ids(result):
    return [r["place_id"] for r in result["recommendations"]]


def categories_of(result):
    return [tuple(r["categories"]) for r in result["recommendations"]]
