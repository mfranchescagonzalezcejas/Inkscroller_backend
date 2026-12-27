import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.cache import SimpleCache
from app.core.config import settings
from app.models.manga import Manga
from app.services.manga_mapper import apply_statistics
from app.services.manga_service import MangaService


def _distribution(**overrides: int) -> dict[str, int]:
    result = {str(score): 0 for score in range(1, 11)}
    result.update(overrides)
    return result


class TestApplyMangaDexStatistics(unittest.TestCase):
    def test_one_piece_kids_keeps_bayesian_without_inventing_average_or_votes(self):
        manga = {"score": None, "rank": None, "popularity": None, "members": None}
        stats = {
            "rating": {
                "average": None,
                "bayesian": 8.04959183829508,
                "distribution": _distribution(),
            },
            "follows": 20,
        }

        apply_statistics(manga, stats)

        self.assertIsNone(manga["ratingAverage"])
        self.assertEqual(manga["ratingBayesian"], 8.04959183829508)
        self.assertEqual(manga["ratingVotes"], 0)
        self.assertEqual(manga["score"], 8.04959183829508)
        self.assertEqual(
            (manga["follows"], manga["popularity"], manga["favorites"]), (20, 20, 20)
        )
        self.assertIsNone(manga["rank"])
        self.assertIsNone(manga["members"])

    def test_death_note_counts_complete_distribution_and_preserves_legacy_score(self):
        distribution = _distribution(**{"8": 600, "9": 1700, "10": 527})
        manga = {"score": None, "popularity": None, "favorites": None}

        apply_statistics(
            manga,
            {
                "rating": {
                    "average": 8.9491,
                    "bayesian": 8.912837140611414,
                    "distribution": distribution,
                },
                "follows": 15717,
            },
        )

        self.assertEqual(manga["ratingAverage"], 8.9491)
        self.assertEqual(manga["ratingBayesian"], 8.912837140611414)
        self.assertEqual(manga["ratingVotes"], 2827)
        self.assertEqual(manga["score"], 8.912837140611414)
        self.assertEqual(manga["follows"], 15717)
        self.assertEqual(manga["popularity"], 15717)
        self.assertEqual(manga["favorites"], 15717)

    def test_missing_and_invalid_values_do_not_erase_existing_statistics(self):
        manga = {
            "score": 7.5,
            "ratingAverage": 7.5,
            "ratingBayesian": 7.4,
            "ratingVotes": 20,
            "follows": 5,
            "popularity": 5,
            "favorites": 5,
        }

        apply_statistics(
            manga,
            {
                "rating": {
                    "average": float("nan"),
                    "bayesian": True,
                    "distribution": {"1": -1},
                },
                "follows": False,
            },
        )

        self.assertEqual(manga["score"], 7.5)
        self.assertEqual(manga["ratingAverage"], 7.5)
        self.assertEqual(manga["ratingBayesian"], 7.4)
        self.assertEqual(manga["ratingVotes"], 20)
        self.assertEqual(manga["follows"], 5)
        self.assertEqual(manga["popularity"], 5)
        self.assertEqual(manga["favorites"], 5)

    def test_invalid_or_partial_distribution_has_no_votes(self):
        valid_rating = {"average": 6.0, "bayesian": 6.1}
        distributions = (
            None,
            {"1": 0},
            _distribution(**{"1": -1}),
            _distribution(**{"1": True}),
            {**_distribution(), "11": 0},
            [0] * 10,
        )
        for distribution in distributions:
            with self.subTest(distribution=distribution):
                manga: dict = {"score": None}
                apply_statistics(
                    manga,
                    {"rating": {**valid_rating, "distribution": distribution}},
                )
                self.assertIsNone(manga["ratingVotes"])

    def test_scores_reject_non_numbers_non_finite_and_values_outside_range(self):
        invalid_values = (True, "8.0", "bad", float("nan"), float("inf"), -1, 0, 10.1)
        for value in invalid_values:
            with self.subTest(value=value):
                manga: dict = {"score": None}
                apply_statistics(
                    manga,
                    {"rating": {"average": value, "bayesian": value}},
                )
                self.assertIsNone(manga["ratingAverage"])
                self.assertIsNone(manga["ratingBayesian"])
                self.assertIsNone(manga["score"])

    def test_zero_follows_is_preserved_and_absence_is_not_zero(self):
        manga: dict = {}
        apply_statistics(manga, {"follows": 0})
        self.assertEqual(manga["follows"], 0)
        self.assertEqual(manga["popularity"], 0)
        self.assertEqual(manga["favorites"], 0)

        missing: dict = {}
        apply_statistics(missing, {})
        self.assertIsNone(missing["follows"])
        self.assertNotIn("popularity", missing)
        self.assertNotIn("favorites", missing)

    def test_valid_average_is_legacy_fallback_when_bayesian_is_invalid(self):
        manga: dict = {"score": None}
        apply_statistics(
            manga,
            {"rating": {"average": 7.25, "bayesian": "invalid"}},
        )
        self.assertEqual(manga["ratingAverage"], 7.25)
        self.assertIsNone(manga["ratingBayesian"])
        self.assertEqual(manga["score"], 7.25)


class TestMangaStatisticsDetail(unittest.IsolatedAsyncioTestCase):
    async def test_detail_fetches_individual_statistics_once_and_caches_them(self):
        client = MagicMock()
        client.get_manga = AsyncMock(
            return_value={
                "data": {
                    "id": "manga-1",
                    "attributes": {"title": {"en": "Example"}, "contentRating": "safe"},
                }
            }
        )
        client.get_manga_statistics = AsyncMock(
            return_value={
                "statistics": {
                    "manga-1": {
                        "rating": {
                            "average": 8.0,
                            "bayesian": 7.9,
                            "distribution": _distribution(**{"8": 2}),
                        },
                        "follows": 3,
                    }
                }
            }
        )
        client.get_statistics = AsyncMock()
        jikan = MagicMock()
        jikan.get_manga_by_id = AsyncMock()
        cache = SimpleCache(ttl_seconds=60)
        service = MangaService(client, jikan, cache)

        with patch.object(settings, "enable_jikan_enrichment", False):
            cold = await service.get_by_id("manga-1", user_age=18)
            warm = await service.get_by_id("manga-1", user_age=18)

        self.assertEqual(cold["ratingVotes"], 2)
        self.assertEqual(warm["ratingVotes"], 2)
        client.get_manga_statistics.assert_awaited_once_with("manga-1")
        client.get_statistics.assert_not_awaited()
        client.get_manga.assert_awaited_once_with("manga-1")
        jikan.get_manga_by_id.assert_not_awaited()

    async def test_bulk_without_distribution_does_not_block_complete_detail_statistics(
        self,
    ):
        client = MagicMock()
        client.get_statistics = AsyncMock(
            return_value={
                "statistics": {
                    "manga-1": {
                        "rating": {"average": 8.0, "bayesian": 7.9},
                        "follows": 3,
                    }
                }
            }
        )
        client.get_manga = AsyncMock(
            return_value={
                "data": {
                    "id": "manga-1",
                    "attributes": {"title": {"en": "Example"}, "contentRating": "safe"},
                }
            }
        )
        client.get_manga_statistics = AsyncMock(
            return_value={
                "statistics": {
                    "manga-1": {
                        "rating": {
                            "average": 8.0,
                            "bayesian": 7.9,
                            "distribution": _distribution(**{"8": 4}),
                        },
                        "follows": 3,
                    }
                }
            }
        )
        service = MangaService(client, MagicMock(), SimpleCache(ttl_seconds=60))
        collection_item = {"id": "manga-1", "score": None}

        await service._fetch_statistics([collection_item])
        with patch.object(settings, "enable_jikan_enrichment", False):
            detail = await service.get_by_id("manga-1", user_age=18)

        self.assertIsNone(collection_item["ratingVotes"])
        self.assertEqual(detail["ratingVotes"], 4)
        client.get_statistics.assert_awaited_once_with(["manga-1"])
        client.get_manga_statistics.assert_awaited_once_with("manga-1")

    async def test_optional_jikan_cannot_replace_mangadex_canonical_statistics(self):
        client = MagicMock()
        client.get_manga = AsyncMock(
            return_value={
                "data": {
                    "id": "manga-1",
                    "attributes": {
                        "title": {"en": "Example"},
                        "contentRating": "safe",
                        "links": {"mal": "42"},
                    },
                }
            }
        )
        client.get_manga_statistics = AsyncMock(
            return_value={
                "statistics": {
                    "manga-1": {
                        "rating": {
                            "average": 8.0,
                            "bayesian": 7.9,
                            "distribution": _distribution(**{"8": 2}),
                        },
                        "follows": 3,
                    }
                }
            }
        )
        jikan = MagicMock()
        jikan.get_manga_by_id = AsyncMock(
            return_value={"data": {"mal_id": 42, "synopsis": "Jikan"}}
        )
        service = MangaService(client, jikan, SimpleCache(ttl_seconds=60))

        with (
            patch.object(settings, "enable_jikan_enrichment", True),
            patch(
                "app.services.manga_service.map_jikan_detail",
                return_value={
                    "description": "Jikan",
                    "ratingAverage": 2.0,
                    "ratingBayesian": 2.1,
                    "ratingVotes": 99,
                    "follows": 100,
                },
            ),
        ):
            result = await service.get_by_id("manga-1", user_age=18)

        self.assertEqual(result["ratingAverage"], 8.0)
        self.assertEqual(result["ratingBayesian"], 7.9)
        self.assertEqual(result["ratingVotes"], 2)
        self.assertEqual(result["follows"], 3)
        self.assertEqual(result["description"], "Jikan")

    async def test_malformed_record_does_not_block_other_bulk_statistics(self):
        client = MagicMock()
        client.get_statistics = AsyncMock(
            return_value={
                "statistics": {
                    "bad": {"rating": ["malformed"], "follows": True},
                    "good": {
                        "rating": {
                            "average": 8.0,
                            "bayesian": 7.9,
                            "distribution": _distribution(**{"8": 4}),
                        },
                        "follows": 0,
                    },
                }
            }
        )
        service = MangaService(client, MagicMock(), SimpleCache(ttl_seconds=60))
        items = [
            {"id": "bad", "score": 6.5, "follows": 5},
            {"id": "good", "score": None},
        ]

        result = await service._fetch_statistics(items)

        self.assertEqual(result[0]["score"], 6.5)
        self.assertEqual(result[0]["follows"], 5)
        self.assertEqual(result[1]["ratingVotes"], 4)
        self.assertEqual(result[1]["follows"], 0)
        client.get_statistics.assert_awaited_once_with(["bad", "good"])


class TestMangaStatisticsModel(unittest.TestCase):
    def test_new_fields_are_optional_and_legacy_fields_keep_their_types(self):
        manga = Manga(id="1", title="Example")
        self.assertIsNone(manga.ratingAverage)
        self.assertIsNone(manga.ratingBayesian)
        self.assertIsNone(manga.ratingVotes)
        self.assertIsNone(manga.follows)
        self.assertEqual(manga.score, None)
        self.assertEqual(manga.popularity, None)
        self.assertEqual(manga.favorites, None)

    def test_fields_serialize_and_are_present_in_openapi_schema(self):
        manga = Manga(
            id="1",
            title="Example",
            ratingAverage=8.5,
            ratingBayesian=8.25,
            ratingVotes=12,
            follows=4,
        )
        data = manga.model_dump()
        schema = Manga.model_json_schema()

        self.assertEqual(data["ratingAverage"], 8.5)
        self.assertEqual(data["ratingBayesian"], 8.25)
        self.assertEqual(data["ratingVotes"], 12)
        self.assertEqual(data["follows"], 4)
        for field in ("ratingAverage", "ratingBayesian", "ratingVotes", "follows"):
            self.assertIn(field, schema["properties"])

    def test_native_statistics_survive_http_response_model_serialization(self):
        app = FastAPI()

        @app.get("/manga", response_model=Manga)
        def get_manga() -> Manga:
            return Manga(
                id="1",
                title="Example",
                score=8.0,
                popularity=4,
                favorites=4,
                ratingAverage=8.5,
                ratingBayesian=8.25,
                ratingVotes=12,
                follows=4,
            )

        response = TestClient(app).get("/manga")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["ratingAverage"], 8.5)
        self.assertEqual(response.json()["ratingBayesian"], 8.25)
        self.assertEqual(response.json()["ratingVotes"], 12)
        self.assertEqual(response.json()["follows"], 4)
        self.assertEqual(response.json()["score"], 8.0)
        self.assertEqual(response.json()["popularity"], 4)
        self.assertEqual(response.json()["favorites"], 4)
        openapi = app.openapi()
        self.assertIn(
            "ratingVotes",
            openapi["components"]["schemas"]["Manga"]["properties"],
        )


def test_rating_overflow_isolated_from_valid_statistics():
    result = apply_statistics(
        {"score": None},
        {
            "rating": {
                "average": 10**400,
                "bayesian": 8.5,
            },
            "follows": 12,
        },
    )

    assert result["ratingAverage"] is None
    assert result["ratingBayesian"] == 8.5
    assert result["score"] == 8.5
    assert result["follows"] == 12
    assert result["popularity"] == 12
    assert result["favorites"] == 12
