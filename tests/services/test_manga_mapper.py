import unittest

from app.services.manga_mapper import map_mangadex_manga


class TestMapMangaDexManga(unittest.TestCase):
    def test_maps_deduplicated_authors_and_year_without_chapter_inference(self):
        item = {
            "id": "manga-1",
            "attributes": {
                "title": {"en": "Example"},
                "year": 2005,
                "lastChapter": "2",
            },
            "relationships": [
                {"type": "author", "attributes": {"name": "Writer"}},
                {"type": "artist", "attributes": {"name": "Artist"}},
                {"type": "author", "attributes": {"name": "Writer"}},
            ],
        }

        mapped = map_mangadex_manga(item)

        self.assertEqual(mapped["authors"], ["Writer"])
        self.assertEqual(mapped["startYear"], 2005)
        self.assertIsNone(mapped["chapters"])
        self.assertIsNone(mapped["malId"])

    def test_malformed_optional_metadata_is_ignored(self):
        item = {
            "id": "manga-1",
            "attributes": {"title": {"en": "Example"}, "year": "unknown"},
            "relationships": [None, {"type": "author", "attributes": {}}],
        }

        mapped = map_mangadex_manga(item)

        self.assertEqual(mapped["authors"], [])
        self.assertIsNone(mapped["startYear"])

    def test_malformed_nested_tag_metadata_is_ignored(self):
        item = {
            "id": "manga-1",
            "attributes": {
                "title": {"en": "Example"},
                "tags": [
                    {"attributes": "malformed"},
                    {"attributes": {"group": "genre", "name": None}},
                    {
                        "attributes": {
                            "group": "genre",
                            "name": {"en": "Action"},
                        }
                    },
                ],
            },
            "relationships": [],
        }

        mapped = map_mangadex_manga(item)

        self.assertEqual(mapped["genres"], ["Action"])
