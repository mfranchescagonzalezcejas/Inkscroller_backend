import unittest

from app.services.manga_mapper import map_mangadex_manga


class MangaMapperContentRatingTests(unittest.TestCase):
    def test_map_mangadex_extracts_content_rating(self):
        item = {
            "id": "manga-001",
            "attributes": {
                "title": {"en": "Test Manga"},
                "contentRating": "suggestive",
                "status": "ongoing",
                "publicationDemographic": "shounen",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertEqual(result["contentRating"], "suggestive")

    def test_map_mangadex_content_rating_none_when_missing(self):
        item = {
            "id": "manga-002",
            "attributes": {
                "title": {"en": "No Rating Manga"},
                "status": "completed",
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertIsNone(result["contentRating"])

    def test_map_mangadex_content_rating_safe(self):
        item = {
            "id": "manga-003",
            "attributes": {
                "title": {"en": "Safe Manga"},
                "contentRating": "safe",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertEqual(result["contentRating"], "safe")

    def test_map_mangadex_content_rating_erotica(self):
        item = {
            "id": "manga-004",
            "attributes": {
                "title": {"en": "Erotica Manga"},
                "contentRating": "erotica",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertEqual(result["contentRating"], "erotica")

    def test_normalize_none_demographic(self):
        """'none' string is normalized to Python None."""
        item = {
            "id": "manga-010",
            "attributes": {
                "title": {"en": "No Demo"},
                "publicationDemographic": "none",
                "contentRating": "safe",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertIsNone(result["demographic"])

    def test_keeps_valid_demographic(self):
        """Valid demographic values are passed through unchanged."""
        item = {
            "id": "manga-011",
            "attributes": {
                "title": {"en": "Shounen"},
                "publicationDemographic": "shounen",
                "contentRating": "safe",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertEqual(result["demographic"], "shounen")

    def test_keeps_none_demographic(self):
        """JSON null stays Python None."""
        item = {
            "id": "manga-012",
            "attributes": {
                "title": {"en": "Null Demo"},
                "publicationDemographic": None,
                "contentRating": "safe",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertIsNone(result["demographic"])

    def test_map_mangadex_content_rating_pornographic(self):
        item = {
            "id": "manga-005",
            "attributes": {
                "title": {"en": "Pornographic Manga"},
                "contentRating": "pornographic",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertEqual(result["contentRating"], "pornographic")


class MangaTypeMappingTests(unittest.TestCase):
    """Map originalLanguage from MangaDex to type field."""

    def _make_item(self, original_language: str | None = None) -> dict:
        attrs: dict = {
            "title": {"en": "Test Manga"},
            "contentRating": "safe",
            "tags": [],
        }
        if original_language is not None:
            attrs["originalLanguage"] = original_language
        return {
            "id": "manga-type-001",
            "attributes": attrs,
            "relationships": [],
        }

    def test_japanese_is_manga(self) -> None:
        """ja → type=manga."""
        result = map_mangadex_manga(self._make_item("ja"))
        self.assertEqual(result["type"], "manga")

    def test_korean_is_manhwa(self) -> None:
        """ko → type=manhwa."""
        result = map_mangadex_manga(self._make_item("ko"))
        self.assertEqual(result["type"], "manhwa")

    def test_chinese_is_manhua(self) -> None:
        """zh → type=manhua."""
        result = map_mangadex_manga(self._make_item("zh"))
        self.assertEqual(result["type"], "manhua")

    def test_english_is_null(self) -> None:
        """en → type=None."""
        result = map_mangadex_manga(self._make_item("en"))
        self.assertIsNone(result["type"])

    def test_french_is_null(self) -> None:
        """fr → type=None."""
        result = map_mangadex_manga(self._make_item("fr"))
        self.assertIsNone(result["type"])

    def test_missing_original_language_is_null(self) -> None:
        """No originalLanguage attribute → type=None."""
        result = map_mangadex_manga(self._make_item(None))
        self.assertIsNone(result["type"])

    def test_original_language_absent_from_attributes(self) -> None:
        """Attributes dict without originalLanguage → type=None."""
        item = {
            "id": "manga-type-002",
            "attributes": {
                "title": {"en": "No Lang Manga"},
                "contentRating": "safe",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item)
        self.assertIsNone(result["type"])


class MapperLanguageAwareTests(unittest.TestCase):
    """map_mangadex_manga(language=...) resolves title/description per language."""

    def _make_item(self) -> dict:
        return {
            "id": "manga-lang-001",
            "attributes": {
                "title": {
                    "en": "Attack on Titan",
                    "es": "Ataque a los Titanes",
                    "ja": "進撃の巨人",
                },
                "description": {
                    "en": "English description",
                    "es": "Descripción en español",
                },
                "contentRating": "safe",
                "originalLanguage": "ja",
                "tags": [],
            },
            "relationships": [],
        }

    def test_title_resolves_requested_language(self) -> None:
        """language=es → title in Spanish."""
        result = map_mangadex_manga(self._make_item(), language="es")
        self.assertEqual(result["title"], "Ataque a los Titanes")

    def test_title_falls_back_to_english(self) -> None:
        """language=fr (not available) → title in English."""
        result = map_mangadex_manga(self._make_item(), language="fr")
        self.assertEqual(result["title"], "Attack on Titan")

    def test_title_defaults_to_english_when_no_language(self) -> None:
        """No language param → title in English (original behaviour)."""
        result = map_mangadex_manga(self._make_item())
        self.assertEqual(result["title"], "Attack on Titan")

    def test_title_falls_back_to_first_available(self) -> None:
        """language=de with no en → first available."""
        item = {
            "id": "manga-lang-002",
            "attributes": {
                "title": {"ja": "ワンピース", "es": "One Piece ES"},
                "contentRating": "safe",
                "originalLanguage": "ja",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item, language="de")
        self.assertEqual(result["title"], "ワンピース")

    def test_title_uses_original_language_before_first_available(self) -> None:
        item = {
            "id": "manga-lang-original",
            "attributes": {
                "title": {"fr": "Premier titre", "ja": "原題"},
                "originalLanguage": "ja",
            },
        }

        result = map_mangadex_manga(item, language="de")

        self.assertEqual(result["title"], "原題")

    def test_localization_skips_malformed_and_empty_values(self) -> None:
        item = {
            "id": "manga-lang-invalid",
            "attributes": {
                "title": {"es": " ", "en": 12, "ja": "日本語", "fr": "Titre"},
                "description": {"es": [], "en": "", "ja": "日本語の説明"},
                "originalLanguage": "ja",
            },
        }

        result = map_mangadex_manga(item, language="es")

        self.assertEqual(result["title"], "日本語")
        self.assertEqual(result["description"], "日本語の説明")

    def test_localization_uses_first_valid_value_and_safe_defaults(self) -> None:
        item = {
            "id": "manga-lang-first-valid",
            "attributes": {
                "title": {"fr": None, "zh": "中文", "ko": 5},
                "description": {"fr": [], "zh": "中文简介"},
            },
        }

        result = map_mangadex_manga(item, language="de")
        empty_result = map_mangadex_manga(
            {
                "id": "manga-lang-empty",
                "attributes": {
                    "title": {"en": "", "ja": 7},
                    "description": {"en": " ", "ja": None},
                },
            }
        )

        self.assertEqual(result["title"], "中文")
        self.assertEqual(result["description"], "中文简介")
        self.assertEqual(empty_result["title"], "Unknown")
        self.assertIsNone(empty_result["description"])

    def test_description_resolves_requested_language(self) -> None:
        """language=es → description in Spanish."""
        result = map_mangadex_manga(self._make_item(), language="es")
        self.assertEqual(result["description"], "Descripción en español")

    def test_description_falls_back_to_english(self) -> None:
        """language=fr (no description) → description in English."""
        result = map_mangadex_manga(self._make_item(), language="fr")
        self.assertEqual(result["description"], "English description")

    def test_description_defaults_to_english(self) -> None:
        """No language param → description in English."""
        result = map_mangadex_manga(self._make_item())
        self.assertEqual(result["description"], "English description")

    def test_description_falls_back_to_original_language(self) -> None:
        """No requested or English text falls back to the original language."""
        item = {
            "id": "manga-lang-003",
            "attributes": {
                "title": {"en": "Test"},
                "description": {"ja": "日本語の説明"},
                "contentRating": "safe",
                "originalLanguage": "ja",
                "tags": [],
            },
            "relationships": [],
        }
        result = map_mangadex_manga(item, language="es")
        self.assertEqual(result["description"], "日本語の説明")


if __name__ == "__main__":
    unittest.main()
