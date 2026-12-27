import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.models.chapter import Chapter
from app.models.manga import Manga
from app.services.chapter_mapper import map_mangadex_chapter
from app.services.manga_mapper import map_mangadex_manga


class TestMangaChapterCatalogMetadata(unittest.TestCase):
    def test_manga_mapper_preserves_string_labels_and_boolean_reset_flag(self):
        result = map_mangadex_manga(
            {
                "id": "manga-1",
                "attributes": {
                    "title": {"en": "Example"},
                    "lastChapter": "0",
                    "lastVolume": "1.5",
                    "chapterNumbersResetOnNewVolume": True,
                },
            }
        )

        self.assertEqual(result["lastChapter"], "0")
        self.assertEqual(result["lastVolume"], "1.5")
        self.assertIs(result["chapterNumbersResetOnNewVolume"], True)
        self.assertIsNone(result["chapters"])
        self.assertIsNone(result["latestUploadedChapter"])

    def test_manga_mapper_normalizes_missing_empty_and_malformed_values(self):
        cases = [
            {},
            {"lastChapter": None, "lastVolume": None},
            {"lastChapter": "", "lastVolume": "   "},
            {"lastChapter": 0, "lastVolume": {"value": "2"}},
        ]

        for attributes in cases:
            with self.subTest(attributes=attributes):
                result = map_mangadex_manga(
                    {
                        "id": "manga-1",
                        "attributes": {"title": {"en": "Example"}, **attributes},
                    }
                )
                self.assertIsNone(result["lastChapter"])
                self.assertIsNone(result["lastVolume"])

        for reset_value in (None, "true", 1, {}):
            with self.subTest(reset_value=reset_value):
                result = map_mangadex_manga(
                    {
                        "id": "manga-1",
                        "attributes": {
                            "title": {"en": "Example"},
                            "chapterNumbersResetOnNewVolume": reset_value,
                        },
                    }
                )
                self.assertIsNone(result["chapterNumbersResetOnNewVolume"])

    def test_chapter_mapper_preserves_zero_and_decimal_volume_labels(self):
        result = map_mangadex_chapter(
            {
                "id": "release-1",
                "attributes": {
                    "chapter": "0",
                    "volume": "2.5",
                    "translatedLanguage": "en",
                    "pages": 1,
                },
            }
        )

        self.assertEqual(result["number"], "0")
        self.assertEqual(result["volume"], "2.5")

    def test_chapter_mapper_normalizes_absent_empty_and_malformed_volume(self):
        for attributes in (
            {},
            {"volume": None},
            {"volume": ""},
            {"volume": "  "},
            {"volume": 0},
            {"volume": ["1"]},
        ):
            with self.subTest(attributes=attributes):
                result = map_mangadex_chapter(
                    {"id": "release-1", "attributes": attributes}
                )
                self.assertIsNone(result["volume"])

    def test_legacy_models_default_new_metadata_to_none(self):
        manga = Manga(id="manga-1", title="Example")
        chapter = Chapter(
            id="release-1",
            number="1",
            title=None,
            date=None,
            language="en",
            readable=True,
            external=False,
            externalUrl=None,
        )

        self.assertIsNone(manga.lastChapter)
        self.assertIsNone(manga.lastVolume)
        self.assertIsNone(manga.chapterNumbersResetOnNewVolume)
        self.assertIsNone(chapter.volume)

    def test_http_and_openapi_serialize_new_metadata_additively(self):
        app = FastAPI()

        @app.get("/manga", response_model=Manga)
        def manga_response() -> Manga:
            return Manga(
                id="manga-1",
                title="Example",
                chapters=42,
                latestUploadedChapter="release-1",
                lastChapter="0",
                lastVolume="1.5",
                chapterNumbersResetOnNewVolume=False,
            )

        @app.get("/chapter", response_model=Chapter)
        def chapter_response() -> Chapter:
            return Chapter(
                id="release-1",
                number="0",
                volume="1.5",
                title=None,
                date=None,
                language="en",
                readable=True,
                external=False,
                externalUrl=None,
            )

        with TestClient(app) as client:
            manga_response = client.get("/manga")
            chapter_response = client.get("/chapter")

        self.assertEqual(manga_response.status_code, 200)
        self.assertEqual(manga_response.json()["lastChapter"], "0")
        self.assertEqual(manga_response.json()["lastVolume"], "1.5")
        self.assertIs(manga_response.json()["chapterNumbersResetOnNewVolume"], False)
        self.assertEqual(manga_response.json()["chapters"], 42)
        self.assertEqual(manga_response.json()["latestUploadedChapter"], "release-1")
        self.assertEqual(chapter_response.status_code, 200)
        self.assertEqual(chapter_response.json()["number"], "0")
        self.assertEqual(chapter_response.json()["volume"], "1.5")

        schemas = app.openapi()["components"]["schemas"]
        self.assertIn("lastChapter", schemas["Manga"]["properties"])
        self.assertIn("lastVolume", schemas["Manga"]["properties"])
        self.assertIn("chapterNumbersResetOnNewVolume", schemas["Manga"]["properties"])
        self.assertIn("volume", schemas["Chapter"]["properties"])


if __name__ == "__main__":
    unittest.main()
