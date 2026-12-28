import argparse
import csv
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

LEGACY = os.environ.get("PLACES_LEGACY_BASE", "https://maps.googleapis.com")
API = os.environ.get("PLACES_API_BASE", "https://places.googleapis.com")
CATALOGS = ("commons_pilot", "commons_expansion", "flickr_places", "reviewed_singles", "mapillary_places")
HERE = Path(__file__).resolve().parent
BACKEND = next((d for d in (HERE.parent / "Daleelak_Backend", HERE) if (d / "amman_places_final_v4.csv").exists()), HERE)
LOG, CREDITS, MANIFEST = HERE / "photo_log.csv", HERE / "photo_credits.csv", HERE / "images_manifest_new.json"
LOG_FIELDS = ["external_id", "name", "status", "google_place_id", "distance_m", "name_score", "duplicate_of", "check_link"]
CREDIT_FIELDS = ["file", "external_id", "photographer", "photographer_url"]
MAX_METRES, MIN_SCORE = 150, 0.6


GENERIC = set("مسجد جامع مطعم مطاعم كافيه مقهي قهوه فندق حديقه منتزه مول مركز نادي مخبز حلويات محل سوق شركه "
              "mosque masjid restaurant cafe coffee hotel hostel park garden mall center centre club gym "
              "bakery sweets shop the al el and".split())


TEAM_PHOTOS = {{"n": "osm_node_", "w": "osm_way_"}[i[0]] + i[1:] for i in """
    n10232745984 n1076109739 n11093165473 n11240810733 n1128148805 n11298177844 n11747951403 n12097172705
    n1240523670 n13060018778 n13288935295 n13770758239 n13910039702 n14079212552 n14080963342 n14175659402
    n14175659403 n14175659702 n14214123601 n14289696506 n14300592302 n14360959301 n14375136848 n1632064634
    n1654277402 n1789652385 n1824743367 n1896393575 n1932930563 n2109018162 n2109018173 n2163982894 n2417964227
    n2417964229 n2437205269 n2437205279 n2437205283 n2437205291 n2437205296 n2437205299 n2437205304 n2437205310
    n2449155066 n2522315951 n2528846741 n2528846745 n2533844437 n2539806178 n2578085645 n2698239997 n2815452705
    n2840976595 n2873740834 n2892437456 n3261391827 n3319607412 n3377390237 n3493505120 n3681496662 n3748997311
    n3830597667 n3991818789 n4003468942 n4010295708 n4171748695 n4188891358 n4200167808 n4341414091 n4353688190
    n4354560989 n4368955289 n4379262790 n4488702698 n4503630589 n4505735389 n4510710289 n4534895317 n4565113289
    n4617737397 n4617737399 n474712132 n474976842 n4779945121 n4788766570 n4795986721 n4857324821 n4945581023
    n5024847923 n5088429723 n5088429822 n5167013933 n5218732921 n535400294 n546597034 n547987081 n5514504094
    n5515555415 n5536513819 n5550001921 n5552261621 n5745004125 n5938803687 n5962129286 n5966259385 n5966490852
    n5978065300 n5998457688 n6004237787 n6167973450 n6251449138 n6469738785 n6577531453 n6644064794 n6704334585
    n6774443598 n6990779085 n7034548085 n7070076902 n7076285384 n7083943516 n7089728220 n7090760765 n7091117401
    n7098059630 n7100026981 n7101172985 n7104098853 n7109161113 n7112217699 n7119740391 n7128562799 n7146813287
    n747693258 n7554180546 n7881425000 n7930470672 n798906933 n8058480648 n8758716718 n8786812517 n8855258827
    n8855279411 n9038098478 n9065773317 n9098305418 n9106293501 n9135129441 n9160412314 n9412885817 n9680510617
    n9680510717 n9682281021 n970179153 n9707945584 n9716264306 n9759562317 w1103130037 w115512688 w115512690
    w115512703 w115512705 w115515973 w115661515 w1222042805 w1372566739 w1496528551 w1496672632 w1548464809
    w156571190 w178903759 w179440342 w182604288 w183316345 w200129431 w200945994 w237097489 w237098320
    w238773829 w238773831 w238773838 w246349385 w264749519 w298925981 w303607784 w303608606 w303608675
    w303936539 w324340449 w325285396 w325285399 w330741818 w331749260 w331764489 w331766003 w331766005
    w370575208 w374295414 w379635737 w381743927 w40995686 w41022794 w41032088 w419597162 w420027981 w420030507
    w444668279 w488848937 w506714231 w546643788 w546645511 w572894318 w579966555 w608094629 w651686882
    w652293835 w658916239 w659402975 w659422039 w673883109 w676172392 w680399141 w686677476 w688251356
    w688511247 w688513564 w690242209 w691260664 w691487328 w691798474 w703503003 w731974789 w751173171
    w757668998 w757880133 w758135470 w856889992 w856899726 w958939318 w959114351 w972338370
""".split()}


class ApiError(Exception):
    pass


def core(name):
    text = unicodedata.normalize("NFKD", name.lower())
    text = "".join(c for c in text if not unicodedata.combining(c) and c != "ـ")
    text = text.replace("ٱ", "ا").replace("ى", "ي").replace("ة", "ه")
    words = [re.sub(r"^ال(?=..)", "", w) for w in re.findall(r"\w+", text) if w not in GENERIC]
    return " ".join(w for w in words if w not in GENERIC)


def similarity(a, b):
    a, b = core(a), core(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    x, y = (Counter(s[i:i + 2] for i in range(len(s) - 1)) for s in (a, b))
    total = sum(x.values()) + sum(y.values())
    return 2 * sum((x & y).values()) / total if total else 0.0


def variants(name):
    """الاسم كامل، وجزؤه العربي لحاله، وجزؤه الإنجليزي لحاله."""
    return name, re.sub(r"[A-Za-z]+", " ", name), re.sub(r"[\u0600-\u06ff]+", " ", name)


def best_score(names, google_name):
    return max(similarity(a, b) for n in names for a in variants(n) for b in variants(google_name))


def metres(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


def load_key():
    key = os.environ.get("GOOGLE_PLACES_API_KEY", "").strip()
    if not key and (BACKEND / ".env").exists():
        for line in (BACKEND / ".env").read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("GOOGLE_PLACES_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    if not key:
        sys.exit("GOOGLE_PLACES_API_KEY مش موجود. حطه في متغير البيئة أو في ملف Daleelak_Backend/.env")
    return key


def request(url, key, body=None, mask=None):
    headers = {"X-Goog-Api-Key": key}
    if mask:
        headers["X-Goog-FieldMask"] = mask
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode("utf-8"), "application/json"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=30) as res:
                return res.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:300]
            if error.code != 429 and error.code < 500 or attempt == 3:
                raise ApiError(f"جوجل رد {error.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if attempt == 3:
                raise ApiError(f"مشكلة اتصال: {error}") from None
        time.sleep(2 ** (attempt + 1))


def place_photos(google_id, key):
    """صور المكان من Place Details. حقل photos لحاله مجاني."""
    return json.loads(request(f"{API}/v1/places/{google_id}", key, mask="id,photos")).get("photos", [])


def check_photos_work(places, key):
    """يجرّب مكان قديم أكيد إله صور. إذا رجع بدون صور فالمشكلة من حساب جوجل، وما في داعي نكمّل."""
    known = [r["Place ID"] for r in places if r["Place ID"].startswith("ChIJ")][:3]
    if not known or any(place_photos(i, key) for i in known):
        return
    try:
        url = f"{LEGACY}/maps/api/place/details/json?place_id={known[0]}&fields=photos&key={key}"
        answer = json.loads(urllib.request.urlopen(url, timeout=30).read())
        old_api = f"{answer.get('status')}، صور: {len(answer.get('result', {}).get('photos', []))}"
    except Exception as error:  # رسالة الخطأ ممكن يكون فيها الرابط والمفتاح
        old_api = type(error).__name__
    print("جوجل قبل المفتاح، بس ما رجّع صور حتى لأماكن أكيد إلها صور:", "، ".join(known))
    print("الخدمة القديمة Places API (Legacy):", old_api)
    sys.exit("المشكلة من حساب جوجل مش من السكربت. وقفت قبل ما أستهلك طلبات. انسخ هالأسطر وابعتها.")


def find_place(row, key):
    """أفضل نتيجة من جوجل حول إحداثيات المكان، أو None."""
    names = [n for n in (row["الاسم بالعربي"], row["الاسم بالإنجليزي"]) if n]
    lat, lon = float(row["Latitude"]), float(row["Longitude"])
    body = {"textQuery": names[0], "pageSize": 5,
            "languageCode": "ar" if re.search(r"[\u0600-\u06ff]", names[0]) else "en",
            "locationRestriction": {"rectangle": {"low": {"latitude": lat - .003, "longitude": lon - .003},
                                                  "high": {"latitude": lat + .003, "longitude": lon + .003}}}}
    found = json.loads(request(API + "/v1/places:searchText", key, body,
                               "places.id,places.displayName,places.location,places.photos")).get("places", [])
    ranked = [(best_score(names, p.get("displayName", {}).get("text", "")),
               metres(lat, lon, p["location"]["latitude"], p["location"]["longitude"]), p) for p in found]
    return max(ranked, key=lambda r: (r[0], -r[1])) if ranked else None


def read_csv(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    temp = path.with_suffix(".tmp")
    with open(temp, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temp, path)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="تنزيل صور الأماكن الناقصة من Google Places")
    ap.add_argument("--csv", default=str(BACKEND / "amman_places_final_v4.csv"))
    ap.add_argument("--out", default=str(HERE / "images"), help="مجلد الصور")
    ap.add_argument("--limit", type=int, help="عدد الأماكن في هاي التشغيلة")
    ap.add_argument("--photos", type=int, choices=(1, 2), default=1, help="كم صورة لكل مكان")
    ap.add_argument("--max-photos", type=int, default=1000, help="أقصى عدد صور في التشغيلة (المجاني 1000 بالشهر)")
    ap.add_argument("--recheck", action="store_true", help="افحص كمان الأماكن اللي طلعت no_photo، بدون إعادة البحث عنها")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if not (out / ".gitignore").exists():
        (out / ".gitignore").write_text("*\n", encoding="utf-8")  # حتى ما تنرفع الصور على GitHub بالغلط
    have = TEAM_PHOTOS | {re.sub(r"_[12]$", "", f.stem) for f in out.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png")}
    for name in CATALOGS:
        path = BACKEND / "Database" / (name + ".json")
        if path.exists():
            have |= {e["external_id"] for e in json.loads(path.read_text(encoding="utf-8"))}
    # أماكن ChIJ هي الـ219 القديمة، وصورها في مجلد OneDrive.
    places = read_csv(Path(args.csv))
    old = {r["Place ID"]: r["Place ID"] for r in places if r["Place ID"].startswith("ChIJ")}
    if not places:
        sys.exit("ما لقيت ملف الأماكن: " + args.csv)
    missing = [r for r in places if r["Place ID"].startswith("osm_") and r["Place ID"] not in have]
    log = {r["external_id"]: r for r in read_csv(LOG)}
    credits = read_csv(CREDITS)
    again = {None, "", "match", "done"} | ({"no_photo"} if args.recheck else set())
    todo = [r for r in missing if log.get(r["Place ID"], {}).get("status") in again]
    print(f"بدون صور: {len(missing)}، باقي للفحص: {len(todo)}")
    if args.limit is not None:
        todo = todo[:max(args.limit, 0)]
    if not todo:
        return
    key, saved = load_key(), 0

    def save():
        write_csv(LOG, LOG_FIELDS, log.values())
        write_csv(CREDITS, CREDIT_FIELDS, credits)
        manifest = {}
        for c in credits:
            manifest.setdefault(c["external_id"], []).append("images/" + c["file"])
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        check_photos_work(places, key)
        for number, row in enumerate(todo, 1):
            if saved + args.photos > args.max_photos:
                print("وصلنا الحد الأقصى للصور. شغّله مرة ثانية الشهر الجاي أو زيد --max-photos")
                break
            pid = row["Place ID"]
            name = row["الاسم بالعربي"] or row["الاسم بالإنجليزي"]
            entry = log.get(pid)
            if entry and entry["status"] in ("match", "done", "no_photo"):  # راجعه إنسان، أو انمسحت صورته، أو --recheck
                photos = place_photos(entry["google_place_id"], key)
            else:
                best = find_place(row, key)
                if best is None:
                    log[pid] = {"external_id": pid, "name": name, "status": "none"}
                    save()
                    continue
                score, distance, place = best
                sure = score >= MIN_SCORE and distance <= MAX_METRES
                # نفس مكان جوجل لمكان ثاني عندنا (من القديمة أو اللي نزلت صورته): ما نحفظ الصورة مرتين.
                taken = {**old, **{r["google_place_id"]: r["external_id"] for r in log.values() if r["status"] in ("match", "done", "no_photo")}}
                twin = taken.get(place["id"], "") if sure else ""
                entry = log[pid] = {"external_id": pid, "name": name, "status": "duplicate" if twin else "match" if sure else "review",
                                    "duplicate_of": twin,
                                    "google_place_id": place["id"], "distance_m": round(distance), "name_score": f"{score:.2f}",
                                    "check_link": "https://www.google.com/maps/place/?q=place_id:" + place["id"]}
                if twin or not sure:
                    save()
                    continue
                photos = place.get("photos") or place_photos(place["id"], key)
            if not photos:
                entry["status"] = "no_photo"
            credits[:] = [c for c in credits if c["external_id"] != pid]
            for slot, photo in enumerate(photos[:args.photos], 1):
                data = request(f"{API}/v1/{photo['name']}/media?maxWidthPx=1200", key)
                extension = "jpg" if data[:3] == b"\xff\xd8\xff" else "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else None
                if not extension:
                    raise ApiError("الملف اللي رجع مش صورة: " + pid)
                file = out / f"{pid}_{slot}.{extension}"
                temp = file.with_suffix(".part")
                temp.write_bytes(data)
                os.replace(temp, file)
                saved += 1
                authors = photo.get("authorAttributions", [])
                credits.append({"file": file.name, "external_id": pid,
                                "photographer": "، ".join(a.get("displayName", "") for a in authors),
                                "photographer_url": " ".join(a.get("uri", "") for a in authors)})
                entry["status"] = "done"
            save()
            if number % 25 == 0:
                print(f"{number}/{len(todo)}، صور: {saved}")
            time.sleep(0.1)
    except ApiError as error:
        print(error, "\nاللي نزل محفوظ. صلّح المشكلة وشغّل نفس الأمر وبكمّل.")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nوقف. شغّل نفس الأمر وبكمّل.")
    finally:
        save()
        print("صور نزلت الآن:", saved, dict(Counter(r["status"] for r in log.values())))


if __name__ == "__main__":
    main()
