import unittest

from app.services.manga_mapper import map_mangadex_manga


class TestMapMangaDexManga(unittest.TestCase):
    def test_maps_native_metadata_without_losing_existing_fields(self):
        item = {
            "id": "manga-native-1",
            "attributes": {
                "title": {"en": "Example"},
                "originalLanguage": "ja",
                "altTitles": [
                    {"ja": "別題", "en": "Alternate"},
                    {"ja": "別題", "en": "Alternate"},
                    {"en": "Second title"},
                    None,
                    {"en": None, "es": "Título"},
                    "malformed",
                ],
                "availableTranslatedLanguages": [
                    "en",
                    "es",
                    "en",
                    None,
                    7,
                    "",
                ],
                "latestUploadedChapter": "12.5",
                "contentRating": "safe",
                "tags": [
                    {"attributes": {"group": "genre", "name": {"en": "Action"}}},
                    {"attributes": {"group": "theme", "name": {"en": "Survival"}}},
                    {"attributes": {"group": "theme", "name": {"en": "Survival"}}},
                    {"attributes": {"group": "format", "name": {"en": "Anthology"}}},
                    {"attributes": {"group": "format", "name": {"en": "Anthology"}}},
                    {"attributes": {"group": "content", "name": {"en": "Gore"}}},
                    {"attributes": {"group": "content", "name": {"en": "Gore"}}},
                    {"attributes": {"group": "genre", "name": {"en": "Action"}}},
                    {"attributes": {"group": "unknown", "name": {"en": "Skip"}}},
                    {"attributes": "malformed"},
                ],
                "links": {
                    "mal": "123",
                    "al": "456",
                    "mu": "a-title-slug",
                    "amz": "B012345678",
                    "raw": "http://example.com/raw/title",
                    "engtl": "https://example.com/official/title",
                    "ap": "series/one-piece",
                    "mal-bad": "not-an-id",
                    "invalid": None,
                    "unknown-provider": "unknown-id",
                    5: "invalid-key",
                },
            },
            "relationships": [
                {"type": "author", "attributes": {"name": "Writer"}},
                {"type": "artist", "attributes": {"name": "Artist"}},
                {"type": "author", "attributes": {"name": "Writer"}},
                {"type": "artist", "attributes": {"name": "Artist"}},
                {"type": "artist", "attributes": {"name": 12}},
                None,
            ],
        }

        mapped = map_mangadex_manga(item)

        self.assertEqual(mapped["title"], "Example")
        self.assertEqual(mapped["originalLanguage"], "ja")
        self.assertEqual(
            mapped["altTitles"],
            [
                {"ja": "別題", "en": "Alternate"},
                {"en": "Second title"},
                {"es": "Título"},
            ],
        )
        self.assertEqual(mapped["availableTranslatedLanguages"], ["en", "es"])
        self.assertEqual(mapped["authors"], ["Writer"])
        self.assertEqual(mapped["artists"], ["Artist"])
        self.assertEqual(mapped["genres"], ["Action"])
        self.assertEqual(mapped["themes"], ["Survival"])
        self.assertEqual(mapped["formats"], ["Anthology"])
        self.assertEqual(mapped["content"], ["Gore"])
        self.assertEqual(
            mapped["externalIds"],
            {
                "mal": "123",
                "al": "456",
                "mu": "a-title-slug",
                "ap": "series/one-piece",
                "amz": "B012345678",
            },
        )
        self.assertEqual(
            mapped["officialLinks"],
            {
                "raw": "http://example.com/raw/title",
                "engtl": "https://example.com/official/title",
            },
        )
        self.assertEqual(mapped["latestUploadedChapter"], "12.5")
        self.assertEqual(mapped["malId"], 123)
        self.assertEqual(mapped["contentRating"], "safe")

    def test_external_identifiers_and_official_links_reject_malformed_values(self):
        mapped = map_mangadex_manga(
            {
                "id": "manga-native-links",
                "attributes": {
                    "title": {"en": "Example"},
                    "links": {
                        "mal": "12?bad",
                        "al": "https://example.com/123",
                        "ap": "slug with spaces",
                        "raw": "javascript:alert(1)",
                        "engtl": "https:///missing-host",
                        "mu": "https://user:pass@example.com/series",
                        "nu": "https://example.com:99999/series",
                        "unknown": "valid-slug",
                    },
                    "latestUploadedChapter": 12,
                },
            }
        )

        self.assertEqual(mapped["externalIds"], {})
        self.assertEqual(mapped["officialLinks"], {"al": "https://example.com/123"})
        self.assertIsNone(mapped["malId"])
        self.assertIsNone(mapped["latestUploadedChapter"])

    def test_rejects_http_url_with_empty_port(self):
        item = {
            "id": "manga-empty-port",
            "attributes": {
                "title": {"en": "Example"},
                "links": {"raw": "https://example.com:"},
            },
            "relationships": [],
        }

        manga = map_mangadex_manga(item)

        self.assertEqual(manga["officialLinks"], {})

    def test_latest_uploaded_chapter_rejects_empty_or_non_string_values(self):
        for value in (None, "", "  ", 3, True, [], {}):
            with self.subTest(value=value):
                mapped = map_mangadex_manga(
                    {
                        "id": "manga-native-chapter",
                        "attributes": {
                            "title": {"en": "Example"},
                            "latestUploadedChapter": value,
                        },
                    }
                )

                self.assertIsNone(mapped["latestUploadedChapter"])

    def test_malformed_native_metadata_uses_empty_or_none_defaults(self):
        item = {
            "id": "manga-native-2",
            "attributes": {
                "title": {"en": "Example"},
                "originalLanguage": ["ja"],
                "altTitles": [None, {"ja": 10}, "invalid"],
                "availableTranslatedLanguages": "en",
                "links": ["invalid"],
                "tags": [
                    {"attributes": {"group": "genre", "name": "invalid"}},
                    {"attributes": {"group": "theme", "name": {"en": 2}}},
                ],
            },
            "relationships": [
                {"type": "author", "attributes": "invalid"},
                {"type": "artist", "attributes": {"name": ""}},
            ],
        }

        mapped = map_mangadex_manga(item)

        self.assertIsNone(mapped["originalLanguage"])
        self.assertEqual(mapped["altTitles"], [])
        self.assertEqual(mapped["availableTranslatedLanguages"], [])
        self.assertEqual(mapped["authors"], [])
        self.assertEqual(mapped["artists"], [])
        self.assertEqual(mapped["genres"], [])
        self.assertEqual(mapped["themes"], [])
        self.assertEqual(mapped["formats"], [])
        self.assertEqual(mapped["content"], [])
        self.assertEqual(mapped["externalIds"], {})
        self.assertIsNone(mapped["malId"])

    def test_unknown_original_language_is_preserved_without_type_inference(self):
        mapped = map_mangadex_manga(
            {
                "id": "manga-native-3",
                "attributes": {
                    "title": {"en": "Example"},
                    "originalLanguage": "xx",
                },
            }
        )

        self.assertEqual(mapped["originalLanguage"], "xx")
        self.assertIsNone(mapped["type"])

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
