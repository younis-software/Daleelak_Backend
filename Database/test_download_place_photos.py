import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import download_place_photos as downloader
from download_place_photos import (
    USER_AGENT,
    _category_for_place,
    _build_category_pools,
    _choose_filename,
    _fetch_category_pool,
    _needs_photo,
    _next_pool_image,
    _write_and_link,
)


class DownloaderTests(unittest.TestCase):
    def test_only_missing_local_photos_are_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            image_root = Path(directory)
            self.assertTrue(_needs_photo([], image_root)[0])
            self.assertTrue(_needs_photo(
                [{"image_url": "/places_images/missing_1.jpg"}], image_root
            )[0])
            existing = image_root / "existing_1.jpg"
            existing.write_bytes(b"existing")
            self.assertFalse(_needs_photo(
                [{"image_url": "/places_images/existing_1.jpg"}], image_root
            )[0])
            self.assertFalse(_needs_photo(
                [{"image_url": "https://example.com/photo.jpg"}], image_root
            )[0])
            self.assertFalse(_needs_photo(
                [{"image_url": "/places_images/deleted.jpg", "deleted_at": "2026-01-01"}],
                image_root,
            )[0])

    def test_category_mapping_and_pool_cycles_images(self):
        self.assertEqual(
            _category_for_place({"category_slugs": "cafe", "category_names": ""}),
            ("cafe", "coffee shop cafe"),
        )
        self.assertEqual(_category_for_place({}), ("general", "amman jordan city"))

        first = {"content": b"first"}
        second = {"content": b"second"}
        pools = {"cafe": [first, second]}
        indices = {}
        self.assertIs(_next_pool_image("cafe", pools, indices), first)
        self.assertIs(_next_pool_image("cafe", pools, indices), second)
        self.assertIs(_next_pool_image("cafe", pools, indices), first)
        self.assertIsNone(_next_pool_image("unknown", pools, indices))

    def test_empty_category_pool_falls_back_to_general_pixabay_pool(self):
        general_image = {"content": b"general"}
        with (
            patch.object(
                downloader,
                "_fetch_category_pool",
                side_effect=[([], 0, 0), ([general_image], 1, 0)],
            ) as fetch,
            patch.object(downloader.time, "sleep"),
            patch("builtins.print"),
        ):
            pools, category_by_place = _build_category_pools(
                [{"place_id": 12, "category_slugs": "cafe"}], "test-key"
            )

        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(fetch.call_args_list[1].args[:2], ("general", "amman jordan city"))
        self.assertEqual(category_by_place[12], "general")
        self.assertIs(pools["cafe"][0], general_image)

    def test_pixabay_query_uses_category_parameters_and_user_agent(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def read(self):
                return json.dumps({"hits": [{"id": 1}]}).encode()

        with patch("urllib.request.urlopen", return_value=Response()) as urlopen:
            result = downloader._pixabay_search("coffee shop cafe", "test-key")
        request = urlopen.call_args.args[0]
        params = parse_qs(urlsplit(request.full_url).query)
        self.assertEqual(params["key"], ["test-key"])
        self.assertEqual(params["q"], ["coffee shop cafe"])
        self.assertEqual(params["image_type"], ["photo"])
        self.assertEqual(params["orientation"], ["horizontal"])
        self.assertEqual(params["per_page"], ["30"])
        self.assertEqual(params["safesearch"], ["true"])
        self.assertEqual(request.get_header("User-agent"), USER_AGENT)
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 10)
        self.assertEqual(result, [{"id": 1}])

    def test_category_pool_downloads_once_and_reuses_local_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            pool_root = Path(directory)
            hits = [{"id": 1}, {"id": 2}]
            images = [
                {"content": b"\xff\xd8\xffphoto-one", "extension": ".jpg",
                 "title": "coffee", "artist": "Pixabay", "license": "Pixabay"},
                {"content": b"\xff\xd8\xffphoto-two", "extension": ".jpg",
                 "title": "coffee", "artist": "Pixabay", "license": "Pixabay"},
            ]
            with (
                patch.object(downloader, "POOL_ROOT", pool_root),
                patch.object(downloader, "_pixabay_search", return_value=hits) as search,
                patch.object(downloader, "_download_pixabay_image", side_effect=images),
            ):
                pool, fetched, failures = _fetch_category_pool("cafe", "coffee shop cafe", "key")
                cached_pool, cached_fetched, cached_failures = _fetch_category_pool(
                    "cafe", "coffee shop cafe", "key"
                )

            self.assertEqual(len(pool), 2)
            self.assertEqual(fetched, 2)
            self.assertEqual(failures, 0)
            self.assertEqual(cached_fetched, 0)
            self.assertEqual(cached_failures, 0)
            self.assertEqual(len(cached_pool), 2)
            search.assert_called_once_with("coffee shop cafe", "key")
            self.assertEqual(len(list(pool_root.iterdir())), 2)

    def test_filename_selection_and_database_link_never_overwrite_existing_file(self):
        class Connection:
            def commit(self):
                pass

            def rollback(self):
                raise AssertionError("Unexpected rollback")

        class Cursor:
            def __init__(self):
                self.statements = []

            def execute(self, query, params):
                self.statements.append((query, params))

        with tempfile.TemporaryDirectory() as directory:
            image_root = Path(directory)
            existing = image_root / "place_key_1.jpg"
            existing.write_bytes(b"original")
            rows = [{"image_id": 7, "image_url": "/places_images/place_key_1.jpg"}]
            place = {"place_id": 42, "external_id": "place_key"}
            name, replacement = _choose_filename(place, rows, [], image_root)
            self.assertEqual(name, "place_key_2")
            self.assertIsNone(replacement)

            cursor = Cursor()
            filename = _write_and_link(
                Connection(),
                cursor,
                place,
                rows,
                [],
                {"extension": ".jpg", "title": "coffee", "artist": "Pixabay", "license": "Pixabay"},
                b"new image",
                image_root,
            )
            self.assertEqual(filename, "place_key_2.jpg")
            self.assertEqual(existing.read_bytes(), b"original")
            self.assertEqual((image_root / filename).read_bytes(), b"new image")
            self.assertIn("/places_images/place_key_2.jpg", str(cursor.statements))

    def test_main_requires_pixabay_key_without_logging_a_secret(self):
        class Cursor:
            def close(self):
                pass

        class Connection:
            def cursor(self, *, dictionary):
                return Cursor()

            def commit(self):
                pass

            def close(self):
                pass

        connector = types.ModuleType("mysql.connector")
        connector.Error = RuntimeError
        connector.connect = lambda **kwargs: Connection()
        mysql = types.ModuleType("mysql")
        mysql.__path__ = []
        mysql.connector = connector
        dotenv = types.ModuleType("dotenv")
        dotenv.load_dotenv = lambda path: None
        output = []

        with (
            patch.dict(os.environ, {
                "DB_HOST": "localhost",
                "DB_USER": "test",
                "DB_NAME": "dalilak_db",
                "PIXABAY_API_KEY": "",
            }, clear=True),
            patch.dict(sys.modules, {"mysql": mysql, "mysql.connector": connector, "dotenv": dotenv}),
            patch("builtins.print", side_effect=lambda *args: output.append(" ".join(map(str, args)))),
        ):
            self.assertEqual(downloader.main(), 1)
        self.assertIn("PIXABAY_API_KEY", " ".join(output))
        self.assertNotIn("secret", " ".join(output))


if __name__ == "__main__":
    unittest.main()
