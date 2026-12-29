"""Download and link missing published-place photos using Pixabay category pools."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parent
IMAGE_ROOT = BACKEND / "public" / "places_images"
POOL_ROOT = BACKEND / "images" / "category_pools"
PIXABAY_API = "https://pixabay.com/api/"
USER_AGENT = "DaleelakApp/1.0"
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_POOL_IMAGES = 30


def _local_image_path(image_url: str | None, image_root: Path) -> Path | None:
    if not image_url or not image_url.strip():
        return None
    parsed = urllib.parse.urlsplit(image_url.strip())
    prefix = "/places_images/"
    if parsed.scheme or parsed.netloc or not parsed.path.startswith(prefix):
        return None
    relative = Path(urllib.parse.unquote(parsed.path[len(prefix):]))
    if len(relative.parts) != 1 or relative.name in {"", ".", ".."}:
        return None
    return image_root / relative.name


def _needs_photo(
    image_rows: list[dict[str, Any]],
    image_root: Path,
) -> tuple[bool, list[dict[str, Any]]]:
    if not image_rows:
        return True, []
    active_rows = [row for row in image_rows if not row.get("deleted_at")]
    if not active_rows:
        return False, []

    missing_rows = []
    for row in active_rows:
        image_url = row.get("image_url")
        local_path = _local_image_path(image_url, image_root)
        if not image_url or not str(image_url).strip():
            missing_rows.append(row)
        elif local_path is None or local_path.is_file():
            return False, []
        else:
            missing_rows.append(row)
    return bool(missing_rows), missing_rows


def _category_for_place(place: dict[str, Any]) -> tuple[str, str]:
    categories = " ".join(
        str(place.get(key) or "").lower()
        for key in ("category_slugs", "category_names")
    )
    mappings = (
        (("restaurant", "food", "dining", "مطعم", "مطاعم"), "restaurant", "restaurant"),
        (("cafe", "coffee", "مقهى", "كافيه", "قهوة"), "cafe", "coffee shop cafe"),
        (("hotel", "resort", "فندق", "منتجع"), "hotel", "hotel lobby"),
        (("park", "garden", "حديقة", "منتزه"), "park", "public park garden"),
        (("shopping", "mall", "market", "سوق", "مول"), "shopping", "shopping mall"),
        (("museum", "متحف"), "museum", "museum architecture"),
        (("tourism", "attraction", "landmark", "معلم", "سياحة"), "tourist", "tourist attraction jordan"),
        (("entertainment", "activity", "recreation", "ترفيه"), "entertainment", "amusement park recreation"),
    )
    for needles, key, query in mappings:
        if any(needle in categories for needle in needles):
            return key, query
    return "general", "amman jordan city"


def _is_pixabay_url(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url)
    hostname = parsed.hostname or ""
    return parsed.scheme == "https" and (
        hostname == "pixabay.com" or hostname.endswith(".pixabay.com")
    )


def _image_extension(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    raise ValueError("Pixabay returned an unsupported image format")


def _pixabay_search(query: str, api_key: str) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({
        "key": api_key,
        "q": query,
        "image_type": "photo",
        "orientation": "horizontal",
        "per_page": MAX_POOL_IMAGES,
        "safesearch": "true",
    })
    request = urllib.request.Request(
        f"{PIXABAY_API}?{params}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.loads(response.read())
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Pixabay API returned HTTP {error.code}") from None
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError(f"Pixabay API request failed ({type(error).__name__})") from None
    if data.get("error"):
        raise RuntimeError("Pixabay API rejected the request")
    return data.get("hits", [])[:MAX_POOL_IMAGES]


def _download_pixabay_image(hit: dict[str, Any]) -> dict[str, Any]:
    image_url = hit.get("largeImageURL") or hit.get("webformatURL")
    if not image_url or not _is_pixabay_url(str(image_url)):
        raise ValueError("Pixabay returned an invalid image URL")
    request = urllib.request.Request(
        str(image_url),
        headers={"User-Agent": USER_AGENT, "Accept": "image/*"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if not _is_pixabay_url(response.geturl()):
                raise ValueError("Image redirect left Pixabay")
            content_type = response.headers.get_content_type()
            data = response.read(MAX_IMAGE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Pixabay image returned HTTP {error.code}") from None
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError(f"Pixabay image download failed ({type(error).__name__})") from None
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Pixabay image exceeds the 15 MB download limit")
    extension = _image_extension(data)
    expected_type = {
        ".jpg": {"image/jpeg", "image/jpg"},
        ".png": {"image/png"},
        ".webp": {"image/webp"},
    }
    if content_type not in expected_type[extension]:
        raise ValueError(f"Unexpected Pixabay image content type: {content_type}")
    return {
        "content": data,
        "extension": extension,
        "title": str(hit.get("tags") or "Pixabay category photo")[:255],
        "artist": str(hit.get("user") or "Pixabay")[:100],
        "license": "Pixabay",
    }


def _pool_files(category: str) -> list[Path]:
    pattern = re.compile(rf"cat_{re.escape(category)}_(\d+)\.(?:jpg|png|webp)$", re.IGNORECASE)
    files = []
    if not POOL_ROOT.is_dir():
        return files
    for path in POOL_ROOT.iterdir():
        match = pattern.fullmatch(path.name)
        if path.is_file() and match and 1 <= int(match.group(1)) <= MAX_POOL_IMAGES:
            files.append(path)
    return sorted(files, key=lambda path: int(pattern.fullmatch(path.name).group(1)))


def _load_category_pool(category: str) -> list[dict[str, Any]]:
    pool = []
    seen = set()
    for path in _pool_files(category):
        data = path.read_bytes()
        try:
            extension = _image_extension(data)
        except ValueError:
            continue
        if extension != path.suffix.lower():
            continue
        digest = hashlib.sha256(data).digest()
        if digest in seen:
            continue
        seen.add(digest)
        pool.append({
            "content": data,
            "extension": extension,
            "title": f"Pixabay {category} photo",
            "artist": "Pixabay",
            "license": "Pixabay",
        })
    return pool[:MAX_POOL_IMAGES]


def _fetch_category_pool(
    category: str,
    query: str,
    api_key: str,
) -> tuple[list[dict[str, Any]], int, int]:
    POOL_ROOT.mkdir(parents=True, exist_ok=True)
    pool = _load_category_pool(category)
    if pool:
        return pool, 0, 0

    occupied = {
        int(match.group(1))
        for path in _pool_files(category)
        if (match := re.fullmatch(
            rf"cat_{re.escape(category)}_(\d+)\.(?:jpg|png|webp)",
            path.name,
            re.IGNORECASE,
        ))
    }
    slots = [slot for slot in range(1, MAX_POOL_IMAGES + 1) if slot not in occupied]
    if not slots:
        return pool, 0, 0
    hits = _pixabay_search(query, api_key)
    seen_ids = set()
    unique_hits = []
    for hit in hits:
        image_id = hit.get("id")
        if image_id in seen_ids:
            continue
        seen_ids.add(image_id)
        unique_hits.append(hit)

    failed = 0
    fetched = 0
    seen_digests = {hashlib.sha256(image["content"]).digest() for image in pool}
    tasks = list(zip(slots, unique_hits))
    with ThreadPoolExecutor(max_workers=min(8, len(tasks) or 1)) as executor:
        futures = {
            executor.submit(_download_pixabay_image, hit): (slot, hit)
            for slot, hit in tasks
        }
        for future in as_completed(futures):
            slot, hit = futures[future]
            try:
                image = future.result()
                digest = hashlib.sha256(image["content"]).digest()
                if digest in seen_digests:
                    continue
                path = POOL_ROOT / f"cat_{category}_{slot}{image['extension']}"
                with path.open("xb") as file:
                    file.write(image["content"])
                seen_digests.add(digest)
                fetched += 1
            except Exception:
                failed += 1
    return _load_category_pool(category), fetched, failed


def _build_category_pools(
    places: list[dict[str, Any]],
    api_key: str,
) -> tuple[dict[str, list[dict[str, Any]]], dict[int, str]]:
    queries = {}
    category_by_place = {}
    for place in places:
        category, query = _category_for_place(place)
        queries.setdefault(category, query)
        category_by_place[int(place["place_id"])] = category

    pools = {}
    ordered_categories = list(queries.items())
    for index, (category, query) in enumerate(ordered_categories, start=1):
        try:
            pool, fetched, image_failures = _fetch_category_pool(category, query, api_key)
        except Exception as error:
            pool, fetched, image_failures = _load_category_pool(category), 0, 1
            print(f"[pool {index}/{len(ordered_categories)}] {category}: {type(error).__name__}")
        pools[category] = pool
        print(
            f"[pool {index}/{len(ordered_categories)}] {category}: "
            f"{len(pool)} local image(s), fetched={fetched}, failed={image_failures}"
        )
        if index < len(ordered_categories):
            time.sleep(0.5)

    missing_categories = [category for category, pool in pools.items() if not pool]
    if missing_categories and "general" not in pools:
        try:
            general_pool, fetched, image_failures = _fetch_category_pool(
                "general", "amman jordan city", api_key
            )
        except Exception as error:
            general_pool, fetched, image_failures = _load_category_pool("general"), 0, 1
            print(f"[pool fallback] general: {type(error).__name__}")
        pools["general"] = general_pool
        print(
            f"[pool fallback] general: {len(general_pool)} local image(s), "
            f"fetched={fetched}, failed={image_failures}"
        )

    general_pool = pools.get("general", [])
    for category in missing_categories:
        pools[category] = general_pool
        if general_pool:
            for place_id, place_category in category_by_place.items():
                if place_category == category:
                    category_by_place[place_id] = "general"
    return pools, category_by_place


def _filename_base(place: dict[str, Any]) -> str:
    external_id = str(place.get("external_id") or "")
    if re.fullmatch(r"[A-Za-z0-9_-]+", external_id):
        return external_id
    return f"place_{place['place_id']}"


def _next_pool_image(
    category: str,
    pools: dict[str, list[dict[str, Any]]],
    pool_indices: dict[str, int],
) -> dict[str, Any] | None:
    pool = pools.get(category, [])
    if not pool:
        return None
    index = pool_indices.get(category, 0)
    pool_indices[category] = index + 1
    return pool[index % len(pool)]


def _choose_filename(
    place: dict[str, Any],
    image_rows: list[dict[str, Any]],
    missing_rows: list[dict[str, Any]],
    image_root: Path,
) -> tuple[str, dict[str, Any] | None]:
    base = _filename_base(place)
    reserved_slots = set()
    broken_by_slot: dict[str, dict[str, Any]] = {}
    for row in image_rows:
        local_path = _local_image_path(row.get("image_url"), image_root)
        filename = local_path.name if local_path else ""
        match = re.fullmatch(re.escape(base) + r"_([12])\.(?:jpe?g|png|webp)", filename, re.IGNORECASE)
        if not match:
            continue
        slot = match.group(1)
        if row.get("deleted_at") or (local_path and local_path.exists()):
            reserved_slots.add(slot)
        else:
            broken_by_slot.setdefault(slot, row)

    for slot in ("1", "2"):
        if slot in reserved_slots or any(image_root.glob(f"{base}_{slot}.*")):
            continue
        replacement = broken_by_slot.get(slot)
        if replacement is None and missing_rows:
            replacement = missing_rows[0]
        return f"{base}_{slot}", replacement
    raise FileExistsError(f"No unused image filename slots for place {place['place_id']}")


def _display_alt_text(image: dict[str, str]) -> str:
    credit = f"Photo by {image['artist']}" if image["artist"] else "Pixabay photo"
    if image["license"]:
        credit += f" ({image['license']})"
    return f"{credit}. {image['title']}"[:255]


def _load_candidates(cursor: Any) -> tuple[list[dict[str, Any]], dict[int, list[dict[str, Any]]]]:
    cursor.execute(
        "SELECT p.place_id, p.external_id, p.name_ar, p.name_en, p.city_name_en, "
        "GROUP_CONCAT(DISTINCT c.slug ORDER BY c.slug SEPARATOR ',') AS category_slugs, "
        "GROUP_CONCAT(DISTINCT c.name_en ORDER BY c.name_en SEPARATOR ',') AS category_names "
        "FROM v_active_places AS p "
        "LEFT JOIN place_categories AS pc ON pc.place_id=p.place_id "
        "LEFT JOIN categories AS c ON c.category_id=pc.category_id AND c.is_active=TRUE "
        "WHERE NOT EXISTS (SELECT 1 FROM place_images i WHERE i.place_id=p.place_id) "
        "OR EXISTS (SELECT 1 FROM place_images i WHERE i.place_id=p.place_id "
        "AND i.deleted_at IS NULL AND (i.image_url IS NULL OR TRIM(i.image_url)='')) "
        "OR EXISTS (SELECT 1 FROM place_images i WHERE i.place_id=p.place_id "
        "AND i.deleted_at IS NULL AND i.image_url LIKE '/places_images/%') "
        "GROUP BY p.place_id, p.external_id, p.name_ar, p.name_en, p.city_name_en "
        "ORDER BY p.place_id"
    )
    places = cursor.fetchall()
    if not places:
        return [], {}

    place_ids = [int(place["place_id"]) for place in places]
    placeholders = ",".join(["%s"] * len(place_ids))
    cursor.execute(
        "SELECT image_id, place_id, image_url, display_order, is_primary, deleted_at "
        f"FROM place_images WHERE place_id IN ({placeholders}) "
        "ORDER BY place_id, display_order, image_id",
        place_ids,
    )
    rows_by_place: dict[int, list[dict[str, Any]]] = {}
    for row in cursor.fetchall():
        rows_by_place.setdefault(int(row["place_id"]), []).append(row)
    return places, rows_by_place


def _write_and_link(
    connection: Any,
    cursor: Any,
    place: dict[str, Any],
    image_rows: list[dict[str, Any]],
    missing_rows: list[dict[str, Any]],
    image: dict[str, str],
    content: bytes,
    image_root: Path,
) -> str:
    filename_base, replacement = _choose_filename(place, image_rows, missing_rows, image_root)
    filename = filename_base + image["extension"]
    target = image_root / filename
    image_root.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with target.open("xb") as file:
            created = True
            file.write(content)
        cursor.execute(
            "UPDATE place_images SET is_primary=FALSE WHERE place_id=%s AND deleted_at IS NULL",
            (place["place_id"],),
        )
        if replacement:
            cursor.execute(
                "UPDATE place_images SET image_url=%s, storage_key=%s, title=%s, alt_text=%s, "
                "display_order=0, is_primary=TRUE WHERE image_id=%s AND deleted_at IS NULL",
                (
                    f"/places_images/{filename}", filename, image["title"],
                    _display_alt_text(image), replacement["image_id"],
                ),
            )
        else:
            cursor.execute(
                "INSERT INTO place_images "
                "(place_id, image_url, storage_key, title, alt_text, display_order, is_primary) "
                "VALUES (%s, %s, %s, %s, %s, 0, TRUE)",
                (
                    place["place_id"], f"/places_images/{filename}", filename,
                    image["title"], _display_alt_text(image),
                ),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        if created:
            target.unlink(missing_ok=True)
        raise
    return filename


def main() -> int:
    try:
        from dotenv import load_dotenv
        import mysql.connector
    except ModuleNotFoundError as error:
        print(f"Missing Python dependency ({error.name}). Install python-dotenv and mysql-connector-python.")
        return 1

    load_dotenv(BACKEND / ".env")
    required = ("DB_HOST", "DB_USER", "DB_NAME")
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        print("Missing database settings in Daleelak_Backend/.env: " + ", ".join(missing))
        return 1
    api_key = os.environ.get("PIXABAY_API_KEY")
    if not api_key:
        print("Missing PIXABAY_API_KEY in Daleelak_Backend/.env.")
        return 1
    if os.environ["DB_NAME"] != "dalilak_db":
        print("Refusing to connect: DB_NAME must be dalilak_db.")
        return 1

    try:
        connection = mysql.connector.connect(
            host=os.environ["DB_HOST"],
            port=int(os.environ.get("DB_PORT", "3306")),
            user=os.environ["DB_USER"],
            password=os.environ.get("DB_PASSWORD", ""),
            database="dalilak_db",
        )
    except mysql.connector.Error as error:
        print(f"Could not connect to dalilak_db: {error}")
        return 1

    cursor = connection.cursor(dictionary=True)
    downloaded = skipped = failed = 0
    try:
        places, rows_by_place = _load_candidates(cursor)
        candidates = []
        missing_by_place = {}
        for place in places:
            place_id = int(place["place_id"])
            rows = rows_by_place.get(place_id, [])
            needs_photo, missing_rows = _needs_photo(rows, IMAGE_ROOT)
            if needs_photo:
                candidates.append(place)
                missing_by_place[place_id] = missing_rows
        connection.commit()
        total = len(candidates)
        print(f"Found {total} published place(s) missing a local photo.")
        if not total:
            print("Summary: updated=0, skipped=0, failed=0")
            return 0

        pools, category_by_place = _build_category_pools(candidates, api_key)
        pool_indices: dict[str, int] = {}
        for index, place in enumerate(candidates, start=1):
            name = place.get("name_en") or place.get("name_ar") or f"place {place['place_id']}"
            try:
                category = category_by_place[int(place["place_id"])]
                image = _next_pool_image(category, pools, pool_indices)
                if image is None:
                    failed += 1
                    print(f"[{index}/{total}] Failed {name}: no Pixabay images available for {category}")
                    continue
                connection.start_transaction()
                cursor.execute(
                    "SELECT image_id, place_id, image_url, display_order, is_primary, deleted_at "
                    "FROM place_images WHERE place_id=%s FOR UPDATE",
                    (place["place_id"],),
                )
                current_rows = cursor.fetchall()
                needs_photo, current_missing = _needs_photo(current_rows, IMAGE_ROOT)
                if not needs_photo:
                    connection.rollback()
                    skipped += 1
                    print(f"[{index}/{total}] Skipped {name}: a photo was linked during this run")
                    continue

                filename = _write_and_link(
                    connection,
                    cursor,
                    place,
                    current_rows,
                    current_missing or missing_by_place.get(int(place["place_id"]), []),
                    image,
                    image["content"],
                    IMAGE_ROOT,
                )
                downloaded += 1
                print(f"[{index}/{total}] Saved photo for {name} (source: pixabay/{category}, file: {filename})")
            except Exception as error:
                failed += 1
                connection.rollback()
                print(f"[{index}/{total}] Failed {name}: {type(error).__name__}: {error}")
    finally:
        cursor.close()
        connection.close()

    print(f"Summary: updated={downloaded}, skipped={skipped}, failed={failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
