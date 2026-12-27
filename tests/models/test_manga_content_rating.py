import unittest

from app.models.manga import Manga
from app.services.manga_mapper import map_mangadex_manga


class MangaModelContentRatingTests(unittest.TestCase):
    def test_api_model_exposes_additive_mangadex_metadata(self):
        manga = Manga(
            **map_mangadex_manga(
                {
                    "id": "manga-1",
                    "attributes": {
                        "title": {"en": "Example"},
                        "originalLanguage": "ja",
                        "altTitles": [{"ja": "別題"}],
                        "availableTranslatedLanguages": ["en"],
                        "latestUploadedChapter": "12.5",
                        "tags": [
                            {
                                "attributes": {
                                    "group": "genre",
                                    "name": {"en": "Action"},
                                }
                            },
                            {
                                "attributes": {
                                    "group": "theme",
                                    "name": {"en": "Survival"},
                                }
                            },
                            {
                                "attributes": {
                                    "group": "format",
                                    "name": {"en": "Anthology"},
                                }
                            },
                            {
                                "attributes": {
                                    "group": "content",
                                    "name": {"en": "Gore"},
                                }
                            },
                        ],
                        "links": {"al": "456"},
                    },
                    "relationships": [
                        {"type": "author", "attributes": {"name": "Writer"}},
                        {"type": "artist", "attributes": {"name": "Artist"}},
                    ],
                }
            )
        )

        response = manga.model_dump()

        self.assertEqual(response["originalLanguage"], "ja")
        self.assertEqual(response["altTitles"], [{"ja": "別題"}])
        self.assertEqual(response["availableTranslatedLanguages"], ["en"])
        self.assertEqual(response["latestUploadedChapter"], "12.5")
        self.assertEqual(response["authors"], ["Writer"])
        self.assertEqual(response["artists"], ["Artist"])
        self.assertEqual(response["genres"], ["Action"])
        self.assertEqual(response["themes"], ["Survival"])
        self.assertEqual(response["formats"], ["Anthology"])
        self.assertEqual(response["content"], ["Gore"])
        self.assertEqual(response["externalIds"], {"al": "456"})
        self.assertEqual(response["officialLinks"], {})

    def test_new_native_metadata_fields_default_safely(self):
        response = Manga(id="1", title="Test").model_dump()

        self.assertIsNone(response["originalLanguage"])
        self.assertEqual(response["altTitles"], [])
        self.assertEqual(response["availableTranslatedLanguages"], [])
        self.assertEqual(response["artists"], [])
        self.assertEqual(response["themes"], [])
        self.assertEqual(response["formats"], [])
        self.assertEqual(response["content"], [])
        self.assertEqual(response["externalIds"], {})
        self.assertEqual(response["officialLinks"], {})
        self.assertIsNone(response["latestUploadedChapter"])

    def test_manga_has_content_rating_field(self):
        manga = Manga(id="1", title="Test", contentRating="suggestive")
        self.assertEqual(manga.contentRating, "suggestive")

    def test_manga_content_rating_defaults_to_none(self):
        manga = Manga(id="1", title="Test")
        self.assertIsNone(manga.contentRating)

    def test_manga_content_rating_accepts_all_values(self):
        for rating in ["safe", "suggestive", "erotica", "pornographic"]:
            manga = Manga(id="1", title="Test", contentRating=rating)
            self.assertEqual(manga.contentRating, rating)

    def test_manga_content_rating_none_explicit(self):
        manga = Manga(id="1", title="Test", contentRating=None)
        self.assertIsNone(manga.contentRating)


if __name__ == "__main__":
    unittest.main()
