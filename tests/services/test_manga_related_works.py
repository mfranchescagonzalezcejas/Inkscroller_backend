import asyncio
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.core.age import can_access_content, can_access_demographic
from app.core.cache import SimpleCache
from app.services.chapter_catalog_service import (
    ChapterCatalogService,
    RelatedMangaSourceAccessError,
)


SOURCE_ID = "a1c7c817-4e59-43b7-9365-09675a149a6f"
TARGET_ID = "8f1c3683-df8f-47de-a59a-e64c7dd36f6a"
RELATION_ID = "4a7734b0-8d69-4a1f-a0de-f6523eaf2a77"
ONE_PIECE_KIDS_ID = "ab9fe9e8-e065-4ab4-a48c-252fe3678789"
ONE_PIECE_ID = "a1c7c817-4e59-43b7-9365-09675a149a6f"
_MISSING = object()


def _relation(
    target_id: str = TARGET_ID,
    relation_type: str = "adapted_from",
    relation_id: str = RELATION_ID,
) -> dict:
    return {
        "id": relation_id,
        "type": "manga_relation",
        "attributes": {"relation": relation_type},
        "relationships": [{"id": target_id, "type": "manga"}],
    }


def _manga(
    manga_id: str,
    title: str,
    rating: object = "safe",
    demographic: object = "shounen",
    **attribute_overrides: object,
) -> dict:
    attributes: dict[str, object] = {
        "title": {"en": title},
        "contentRating": rating,
        "status": "completed",
    }
    if demographic is not _MISSING:
        attributes["publicationDemographic"] = demographic
    attributes.update(attribute_overrides)
    return {
        "id": manga_id,
        "type": "manga",
        "attributes": attributes,
        "relationships": [],
    }


def _source() -> dict:
    return _manga(SOURCE_ID, "Source")


class TestMangaRelatedWorks(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.client = AsyncMock()
        self.client.get_manga.return_value = {"data": _source()}
        self.cache = SimpleCache()
        self.service = ChapterCatalogService(self.client, self.cache)

    async def test_related_works_normalize_target_and_keep_directed_relation(
        self,
    ) -> None:
        self.client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(TARGET_ID, "One Piece")]
        }

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(len(response.data), 1)
        item = response.data[0]
        self.assertEqual(item.mangaId, TARGET_ID)
        self.assertEqual(item.relationType, "adapted_from")
        self.assertEqual(item.direction, "source_to_related")
        self.assertEqual(item.title, "One Piece")
        self.assertEqual(item.relationResourceId, RELATION_ID)

    async def test_embedded_manga_relationship_shape_keeps_uuid_roles_distinct(
        self,
    ) -> None:
        self.client.get_manga_relations.return_value = {
            "result": "ok",
            "response": "entity",
            "data": {
                "id": SOURCE_ID,
                "type": "manga",
                "relationships": [
                    {
                        "id": "4dce88de-4975-436c-87df-9bb0dde5b9fb",
                        "type": "author",
                    },
                    {"id": TARGET_ID, "type": "manga", "related": "adapted_from"},
                ],
            },
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(TARGET_ID, "One Piece")]
        }

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(response.coverage, "complete")
        self.assertEqual(response.data[0].mangaId, TARGET_ID)
        self.assertIsNone(response.data[0].relationResourceId)
        self.assertEqual(response.data[0].relationType, "adapted_from")

    async def test_recorded_one_piece_kids_relation_resource_identity(self) -> None:
        resource_id = "8f1c3683-df8f-47de-a59a-e64c7dd36f6a"
        self.client.get_manga.return_value = {
            "data": _manga(ONE_PIECE_KIDS_ID, "One Piece Kids")
        }
        self.client.get_manga_relations.return_value = {
            "result": "ok",
            "response": "collection",
            "total": 1,
            "data": [
                {
                    "id": resource_id,
                    "type": "manga_relation",
                    "attributes": {"relation": "adapted_from"},
                    "relationships": [{"id": ONE_PIECE_ID, "type": "manga"}],
                }
            ],
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(ONE_PIECE_ID, "One Piece")]
        }

        response = await self.service.get_related_works(ONE_PIECE_KIDS_ID, 18)

        self.assertEqual(response.data[0].mangaId, ONE_PIECE_ID)
        self.assertEqual(response.data[0].relationResourceId, resource_id)
        self.assertEqual(response.data[0].relationType, "adapted_from")

    async def test_source_authorization_precedes_relation_cache_access(self) -> None:
        class _RecordingCache(SimpleCache):
            reads: list[str]

            def __init__(self) -> None:
                super().__init__()
                self.reads = []

            def get(self, key: str):
                self.reads.append(key)
                return super().get(key)

        self.client.get_manga.return_value = {
            "data": _manga(SOURCE_ID, "Source", "erotica")
        }
        cache = _RecordingCache()
        cache.set(f"chapter-catalog:v1:related:{SOURCE_ID}", {"data": []})
        service = ChapterCatalogService(self.client, cache)

        with self.assertRaises(RelatedMangaSourceAccessError) as raised:
            await service.get_related_works(SOURCE_ID, user_age=12)

        self.assertEqual(raised.exception.status_code, 403)
        self.assertNotIn(f"chapter-catalog:v1:related:{SOURCE_ID}", cache.reads)
        self.client.get_manga_relations.assert_not_awaited()

    async def test_malformed_source_authorization_metadata_fails_closed(self) -> None:
        malformed = _source()
        del malformed["attributes"]["publicationDemographic"]
        self.client.get_manga.return_value = {"data": malformed}

        with self.assertRaises(RelatedMangaSourceAccessError) as raised:
            await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(raised.exception.status_code, 404)
        self.client.get_manga_relations.assert_not_awaited()

    async def test_destination_access_is_reapplied_after_warm_relation_cache(
        self,
    ) -> None:
        self.client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        self.client.get_manga_list_by_ids.side_effect = [
            {"data": [_manga(TARGET_ID, "One Piece")]},
            {"data": [_manga(TARGET_ID, "One Piece", "erotica")]},
        ]

        allowed = await self.service.get_related_works(SOURCE_ID, user_age=18)
        denied = await self.service.get_related_works(SOURCE_ID, user_age=12)

        self.assertEqual(len(allowed.data), 1)
        self.assertEqual(denied.data, [])
        self.client.get_manga_relations.assert_awaited_once_with(SOURCE_ID)
        self.assertEqual(self.client.get_manga_list_by_ids.await_count, 2)

    async def test_denied_then_allowed_users_do_not_share_authorization_decisions(
        self,
    ) -> None:
        self.client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        self.client.get_manga_list_by_ids.side_effect = [
            {"data": [_manga(TARGET_ID, "One Piece", "erotica")]},
            {"data": [_manga(TARGET_ID, "One Piece", "erotica")]},
        ]

        denied = await self.service.get_related_works(SOURCE_ID, user_age=12)
        allowed = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(denied.data, [])
        self.assertEqual(len(allowed.data), 1)
        self.assertEqual(self.client.get_manga_list_by_ids.await_count, 2)

    async def test_relation_payload_over_cache_bound_is_not_admitted(self) -> None:
        relation = _relation()
        relation["unrelated"] = "x" * (2 * 1024 * 1024)
        self.client.get_manga_relations.return_value = {
            "data": [relation],
            "total": 1,
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(TARGET_ID, "One Piece")]
        }

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(response.coverage, "complete")
        self.assertEqual(len(response.data), 1)
        self.assertIsNone(self.cache.get(f"chapter-catalog:v1:related:{SOURCE_ID}"))

    async def test_http_429_and_5xx_relation_errors_fail_closed(self) -> None:
        import httpx

        for status_code in (429, 500, 503):
            request = httpx.Request("GET", "https://api.mangadex.org/manga/relation")
            response = httpx.Response(status_code, request=request)
            self.client.get_manga_relations.side_effect = httpx.HTTPStatusError(
                "upstream", request=request, response=response
            )

            with self.subTest(status_code=status_code):
                result = await self.service.get_related_works(SOURCE_ID, user_age=18)
                self.assertEqual(result.data, [])
                self.assertEqual(result.coverage, "unknown")

    async def test_failed_or_partial_upstream_does_not_claim_complete(self) -> None:
        self.client.get_manga_relations.side_effect = TimeoutError

        timeout = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(timeout.coverage, "unknown")
        self.client.get_manga_list_by_ids.assert_not_awaited()

        self.client.get_manga_relations.side_effect = None
        self.client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 2,
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(TARGET_ID, "One Piece")]
        }

        partial = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(partial.coverage, "partial")
        self.assertEqual(len(partial.data), 1)

    async def test_destination_bulk_failure_fails_closed(self) -> None:
        self.client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        self.client.get_manga_list_by_ids.side_effect = RuntimeError("upstream")

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(response.data, [])
        self.assertEqual(response.coverage, "unknown")

    async def test_missing_destinations_are_omitted_without_a_placeholder(self) -> None:
        self.client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        self.client.get_manga_list_by_ids.return_value = {"data": []}

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(response.data, [])
        self.assertNotIn(TARGET_ID, response.model_dump_json())
        self.assertNotIn("Unknown", response.model_dump_json())

    async def test_candidate_limit_is_one_bounded_bulk_hydration(self) -> None:
        targets = [str(uuid4()) for _ in range(101)]
        relations = [_relation(target, relation_id=str(uuid4())) for target in targets]
        self.client.get_manga_relations.return_value = {
            "data": relations,
            "total": len(relations),
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [
                _manga(target, f"Work {index}")
                for index, target in enumerate(targets[:100])
            ]
        }

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(response.coverage, "partial")
        self.assertEqual(len(response.data), 100)
        self.client.get_manga_list_by_ids.assert_awaited_once()
        self.assertEqual(len(self.client.get_manga_list_by_ids.await_args.args[0]), 100)
        self.client.get_manga_relations.assert_awaited_once_with(SOURCE_ID)
        self.client.get_manga_statistics.assert_not_awaited()
        self.client.get_chapters.assert_not_awaited()

    async def test_one_piece_reverse_relation_is_not_inferred(self) -> None:
        kids_id = ONE_PIECE_KIDS_ID
        one_piece_id = ONE_PIECE_ID
        self.client.get_manga_relations.return_value = {
            "data": [_relation(kids_id, "spin_off")],
            "total": 1,
        }
        self.client.get_manga.return_value = {"data": _manga(one_piece_id, "One Piece")}
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(kids_id, "One Piece Kids")]
        }

        response = await self.service.get_related_works(one_piece_id, user_age=18)

        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0].relationType, "spin_off")
        self.assertEqual(response.data[0].mangaId, kids_id)

    async def test_same_target_different_types_are_preserved_and_duplicates_removed(
        self,
    ) -> None:
        self.client.get_manga_relations.return_value = {
            "data": [
                _relation(relation_id=RELATION_ID),
                _relation(relation_id="d2c19a90-5b58-47fc-9fc8-8ee63c9e64c8"),
                _relation(
                    relation_type="spin_off",
                    relation_id="d2c19a90-5b58-47fc-9fc8-8ee63c9e64c8",
                ),
            ],
            "total": 3,
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(TARGET_ID, "One Piece")]
        }

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(
            {(item.mangaId, item.relationType) for item in response.data},
            {(TARGET_ID, "adapted_from"), (TARGET_ID, "spin_off")},
        )
        self.client.get_manga_list_by_ids.assert_awaited_once_with([TARGET_ID])

    async def test_invalid_records_are_omitted_and_coverage_is_partial(self) -> None:
        self.client.get_manga_relations.return_value = {
            "data": [
                _relation(target_id="not-a-uuid"),
                _relation(target_id=SOURCE_ID),
                _relation(relation_type="unknown_relation"),
                {**_relation(), "type": "manga"},
            ],
            "total": 4,
        }
        self.client.get_manga_list_by_ids.return_value = {"data": []}

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(response.data, [])
        self.assertEqual(response.coverage, "partial")
        self.client.get_manga_list_by_ids.assert_not_awaited()

    async def test_restricted_and_malformed_destinations_are_not_serialized(
        self,
    ) -> None:
        denied_id = "9f60e26d-aa27-4c36-ab48-697d4ff2071d"
        malformed_id = "e56666bd-e0af-48f0-81d0-b00b126ff79f"
        self.client.get_manga_relations.return_value = {
            "data": [
                _relation(denied_id),
                _relation(
                    malformed_id, relation_id="48cf1656-9add-4056-84e8-7aa0bbf9d519"
                ),
            ],
            "total": 2,
        }
        bad = _manga(malformed_id, "Must not leak")
        del bad["attributes"]["contentRating"]
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(denied_id, "Restricted title", "erotica"), bad]
        }

        response = await self.service.get_related_works(SOURCE_ID, user_age=12)
        serialized = response.model_dump_json()

        self.assertEqual(response.data, [])
        self.assertNotIn(denied_id, serialized)
        self.assertNotIn("Restricted title", serialized)
        self.assertNotIn(malformed_id, serialized)
        self.assertNotIn('"total"', serialized)

    async def test_relation_cache_is_warm_but_destinations_are_rehydrated_each_time(
        self,
    ) -> None:
        self.client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [_manga(TARGET_ID, "One Piece")]
        }

        await self.service.get_related_works(SOURCE_ID, user_age=18)
        await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.client.get_manga_relations.assert_awaited_once_with(SOURCE_ID)
        self.assertEqual(self.client.get_manga_list_by_ids.await_count, 2)

    async def test_distinct_king_avatar_targets_are_not_coalesced(self) -> None:
        king_avatar_2015_id = "83d08adf-6118-4859-a0e7-082f3707604b"
        king_avatar_2020_id = "1930d635-b170-417f-b8a8-f84b881bcc7d"
        self.client.get_manga_relations.return_value = {
            "data": [
                _relation(king_avatar_2015_id),
                _relation(
                    king_avatar_2020_id,
                    relation_type="prequel",
                    relation_id="48cf1656-9add-4056-84e8-7aa0bbf9d519",
                ),
            ],
            "total": 2,
        }
        self.client.get_manga_list_by_ids.return_value = {
            "data": [
                _manga(king_avatar_2015_id, "King's Avatar 2015"),
                _manga(king_avatar_2020_id, "King's Avatar 2020"),
            ]
        }

        response = await self.service.get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(
            {item.title for item in response.data},
            {"King's Avatar 2015", "King's Avatar 2020"},
        )

    async def test_conflicting_destination_ratings_are_order_independent(self) -> None:
        records = [
            _manga(TARGET_ID, "One Piece", "safe"),
            _manga(TARGET_ID, "One Piece", "erotica"),
        ]
        for ordered_records in (records, list(reversed(records))):
            with self.subTest(
                order=[item["attributes"]["contentRating"] for item in ordered_records]
            ):
                client = AsyncMock()
                client.get_manga.return_value = {"data": _source()}
                client.get_manga_relations.return_value = {
                    "data": [_relation()],
                    "total": 1,
                }
                client.get_manga_list_by_ids.return_value = {
                    "data": ordered_records,
                }

                response = await ChapterCatalogService(
                    client, SimpleCache()
                ).get_related_works(SOURCE_ID, user_age=18)

                self.assertEqual(response.data, [])
                self.assertNotIn(TARGET_ID, response.model_dump_json())
                self.assertNotIn(RELATION_ID, response.model_dump_json())

    async def test_conflicting_demographics_and_malformed_duplicates_fail_closed(
        self,
    ) -> None:
        conflict = [
            _manga(TARGET_ID, "One Piece", "safe", None),
            _manga(TARGET_ID, "One Piece", "safe", "shounen"),
        ]
        malformed = _manga(TARGET_ID, "One Piece", "safe")
        del malformed["attributes"]["contentRating"]
        cases = (
            conflict,
            list(reversed(conflict)),
            [_manga(TARGET_ID, "One Piece", "safe"), malformed],
            [malformed, _manga(TARGET_ID, "One Piece", "safe")],
        )
        for ordered_records in cases:
            with self.subTest(records=ordered_records):
                client = AsyncMock()
                client.get_manga.return_value = {"data": _source()}
                client.get_manga_relations.return_value = {
                    "data": [_relation()],
                    "total": 1,
                }
                client.get_manga_list_by_ids.return_value = {
                    "data": ordered_records,
                }

                response = await ChapterCatalogService(
                    client, SimpleCache()
                ).get_related_works(SOURCE_ID, user_age=18)

                self.assertEqual(response.data, [])

    async def test_explicit_null_demographic_uses_existing_age_policy_matrix(
        self,
    ) -> None:
        ages = (None, 12, 16, 18)
        ratings = ("safe", "suggestive", "erotica", "pornographic")
        for age in ages:
            for rating in ratings:
                for demographic in (None, "none"):
                    with self.subTest(age=age, rating=rating, demographic=demographic):
                        client = AsyncMock()
                        client.get_manga.return_value = {"data": _source()}
                        client.get_manga_relations.return_value = {
                            "data": [_relation()],
                            "total": 1,
                        }
                        client.get_manga_list_by_ids.return_value = {
                            "data": [
                                _manga(TARGET_ID, "One Piece", rating, demographic)
                            ],
                        }
                        expected = can_access_content(
                            rating, age
                        ) and can_access_demographic(None, age, rating)

                        response = await ChapterCatalogService(
                            client, SimpleCache()
                        ).get_related_works(SOURCE_ID, user_age=age)

                        self.assertEqual(bool(response.data), expected)

    async def test_named_demographic_uses_content_policy_for_every_age_tier(
        self,
    ) -> None:
        for age in (None, 12, 16, 18):
            for rating in ("safe", "suggestive", "erotica", "pornographic"):
                with self.subTest(age=age, rating=rating):
                    client = AsyncMock()
                    client.get_manga.return_value = {"data": _source()}
                    client.get_manga_relations.return_value = {
                        "data": [_relation()],
                        "total": 1,
                    }
                    client.get_manga_list_by_ids.return_value = {
                        "data": [_manga(TARGET_ID, "One Piece", rating, "seinen")],
                    }

                    response = await ChapterCatalogService(
                        client, SimpleCache()
                    ).get_related_works(SOURCE_ID, user_age=age)

                    self.assertEqual(
                        bool(response.data), can_access_content(rating, age)
                    )

    async def test_source_null_demographic_uses_existing_age_policy_matrix(
        self,
    ) -> None:
        ages = (None, 12, 16, 18)
        ratings = ("safe", "suggestive", "erotica", "pornographic")
        for age in ages:
            for rating in ratings:
                for demographic in (None, "none"):
                    with self.subTest(age=age, rating=rating, demographic=demographic):
                        source = _manga(SOURCE_ID, "Source", rating, demographic)
                        client = AsyncMock()
                        client.get_manga.return_value = {"data": source}
                        client.get_manga_relations.return_value = {
                            "data": [],
                            "total": 0,
                        }
                        expected = can_access_content(
                            rating, age
                        ) and can_access_demographic(None, age, rating)

                        try:
                            response = await ChapterCatalogService(
                                client, SimpleCache()
                            ).get_related_works(SOURCE_ID, user_age=age)
                        except RelatedMangaSourceAccessError:
                            self.assertFalse(expected)
                        else:
                            self.assertTrue(expected)
                            self.assertEqual(response.data, [])

    async def test_null_none_named_missing_and_malformed_demographics_are_distinct(
        self,
    ) -> None:
        cases = (
            (None, True),
            ("none", True),
            ("seinen", True),
            (_MISSING, False),
            ("unknown", False),
            (17, False),
        )
        for age in (None, 12, 16, 18):
            for rating in ("safe", "suggestive", "erotica", "pornographic"):
                for demographic, expected_metadata in cases:
                    expected = expected_metadata and can_access_content(rating, age)
                    if demographic in (None, "none"):
                        expected = expected and can_access_demographic(
                            None, age, rating
                        )
                    with self.subTest(age=age, rating=rating, demographic=demographic):
                        client = AsyncMock()
                        client.get_manga.return_value = {"data": _source()}
                        client.get_manga_relations.return_value = {
                            "data": [_relation()],
                            "total": 1,
                        }
                        client.get_manga_list_by_ids.return_value = {
                            "data": [
                                _manga(TARGET_ID, "One Piece", rating, demographic),
                            ]
                        }

                        response = await ChapterCatalogService(
                            client, SimpleCache()
                        ).get_related_works(SOURCE_ID, user_age=age)

                        self.assertEqual(bool(response.data), expected)

    async def test_failed_source_envelope_blocks_warm_relation_cache(self) -> None:
        class _RecordingCache(SimpleCache):
            def __init__(self) -> None:
                super().__init__()
                self.reads: list[str] = []

            def get(self, key: str):
                self.reads.append(key)
                return super().get(key)

        cache_key = f"chapter-catalog:v1:related:{SOURCE_ID}"
        cache = _RecordingCache()
        cache.set(cache_key, {"data": [_relation()], "total": 1})
        client = AsyncMock()
        client.get_manga.return_value = {
            "result": "error",
            "response": "entity",
            "data": _source(),
        }

        response = await ChapterCatalogService(
            cache=cache, client=client
        ).get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(response.data, [])
        self.assertEqual(response.coverage, "unknown")
        self.assertNotIn(cache_key, cache.reads)
        client.get_manga_relations.assert_not_awaited()

    async def test_failed_relation_envelope_is_not_hydrated_or_cached(self) -> None:
        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.return_value = {
            "result": "error",
            "response": "collection",
            "total": 1,
            "data": [_relation()],
        }
        cache = SimpleCache()

        response = await ChapterCatalogService(
            cache=cache, client=client
        ).get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(response.data, [])
        self.assertEqual(response.coverage, "unknown")
        self.assertIsNone(cache.get(f"chapter-catalog:v1:related:{SOURCE_ID}"))
        client.get_manga_list_by_ids.assert_not_awaited()

    async def test_failed_destination_envelope_is_not_serialized(self) -> None:
        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        client.get_manga_list_by_ids.return_value = {
            "result": "error",
            "response": "collection",
            "total": 1,
            "offset": 0,
            "limit": 1,
            "data": [_manga(TARGET_ID, "One Piece")],
        }

        response = await ChapterCatalogService(client, SimpleCache()).get_related_works(
            SOURCE_ID, user_age=18
        )

        self.assertEqual(response.data, [])
        self.assertEqual(response.coverage, "unknown")
        self.assertNotIn(TARGET_ID, response.model_dump_json())

    async def test_inconsistent_bulk_coverage_is_not_reported_complete(self) -> None:
        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        client.get_manga_list_by_ids.return_value = {
            "result": "ok",
            "response": "collection",
            "total": 2,
            "offset": 0,
            "limit": 1,
            "data": [_manga(TARGET_ID, "One Piece")],
        }

        response = await ChapterCatalogService(client, SimpleCache()).get_related_works(
            SOURCE_ID, user_age=18
        )

        self.assertEqual(response.coverage, "partial")
        self.assertEqual(response.data, [])

    async def test_bulk_metadata_and_hydration_count_are_bounded(self) -> None:
        invalid_payloads = (
            {
                "result": "ok",
                "response": "collection",
                "total": 1,
                "offset": 1,
                "limit": 1,
                "data": [_manga(TARGET_ID, "One Piece")],
            },
            {
                "result": "ok",
                "response": "collection",
                "total": 1,
                "offset": 0,
                "limit": 101,
                "data": [_manga(TARGET_ID, "One Piece")],
            },
            {
                "result": "ok",
                "response": "collection",
                "total": 101,
                "offset": 0,
                "limit": 101,
                "data": [_manga(TARGET_ID, "One Piece")] * 101,
            },
        )
        for bulk_payload in invalid_payloads:
            with self.subTest(
                total=bulk_payload.get("total"),
                offset=bulk_payload.get("offset"),
                limit=bulk_payload.get("limit"),
            ):
                client = AsyncMock()
                client.get_manga.return_value = {"data": _source()}
                client.get_manga_relations.return_value = {
                    "data": [_relation()],
                    "total": 1,
                }
                client.get_manga_list_by_ids.return_value = bulk_payload

                response = await ChapterCatalogService(
                    client, SimpleCache()
                ).get_related_works(SOURCE_ID, user_age=18)

                self.assertNotEqual(response.coverage, "complete")
                self.assertEqual(response.data, [])
                client.get_manga_list_by_ids.assert_awaited_once_with([TARGET_ID])

    async def test_malformed_destination_metadata_does_not_abort_valid_results(
        self,
    ) -> None:
        malformed_id = "9f60e26d-aa27-4c36-ab48-697d4ff2071d"
        valid_id = "e56666bd-e0af-48f0-81d0-b00b126ff79f"
        invalid_title = _manga(malformed_id, "Broken title")
        invalid_title["attributes"]["title"] = []
        malformed_cases = (
            (_manga(malformed_id, "Broken status", status=[]), False),
            (invalid_title, False),
            (_manga(malformed_id, "Broken alt titles", altTitles={"en": "bad"}), False),
            (_manga(malformed_id, "Broken tags", tags={"bad": "shape"}), False),
            (_manga(malformed_id, "Broken description", description=["bad"]), False),
            (_manga(malformed_id, "Broken language", originalLanguage=7), False),
            (_manga(malformed_id, "Broken links", links=["bad"]), False),
            (
                _manga(
                    malformed_id,
                    "Broken translated languages",
                    availableTranslatedLanguages="en",
                ),
                False,
            ),
            (
                _manga(malformed_id, "Broken latest chapter", latestUploadedChapter=7),
                True,
            ),
            (
                _manga(
                    malformed_id, "Broken last chapter", lastChapter={"bad": "label"}
                ),
                True,
            ),
            (_manga(malformed_id, "Broken last volume", lastVolume=7), True),
            (
                _manga(
                    malformed_id,
                    "Broken reset flag",
                    chapterNumbersResetOnNewVolume={"bad": True},
                ),
                True,
            ),
            (_manga(malformed_id, "Broken year", year=True), True),
            (
                {
                    **_manga(malformed_id, "Broken cover"),
                    "relationships": [
                        {
                            "id": "4dce88de-4975-436c-87df-9bb0dde5b9fb",
                            "type": "cover_art",
                            "attributes": {"fileName": ["bad"]},
                        }
                    ],
                },
                False,
            ),
        )
        for malformed, expected_visible in malformed_cases:
            with self.subTest(attributes=malformed["attributes"]):
                client = AsyncMock()
                client.get_manga.return_value = {"data": _source()}
                client.get_manga_relations.return_value = {
                    "data": [
                        _relation(
                            malformed_id,
                            relation_id="48cf1656-9add-4056-84e8-7aa0bbf9d519",
                        ),
                        _relation(
                            valid_id, relation_id="8f1c3683-df8f-47de-a59a-e64c7dd36f6a"
                        ),
                    ],
                    "total": 2,
                }
                client.get_manga_list_by_ids.return_value = {
                    "data": [malformed, _manga(valid_id, "Valid work")],
                }

                response = await ChapterCatalogService(
                    client, SimpleCache()
                ).get_related_works(SOURCE_ID, user_age=18)

                expected_ids = (
                    {valid_id, malformed_id} if expected_visible else {valid_id}
                )
                self.assertEqual({item.mangaId for item in response.data}, expected_ids)
                if not expected_visible:
                    self.assertNotIn(malformed_id, response.model_dump_json())
                self.assertNotEqual(response.data[0].title, "Unknown")

    async def test_missing_and_restricted_destinations_have_same_coverage_shape(
        self,
    ) -> None:
        missing_client = AsyncMock()
        missing_client.get_manga.return_value = {"data": _source()}
        missing_client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        missing_client.get_manga_list_by_ids.return_value = {
            "result": "ok",
            "response": "collection",
            "total": 0,
            "offset": 0,
            "limit": 1,
            "data": [],
        }
        restricted_client = AsyncMock()
        restricted_client.get_manga.return_value = {"data": _source()}
        restricted_client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        restricted_client.get_manga_list_by_ids.return_value = {
            "result": "ok",
            "response": "collection",
            "total": 1,
            "offset": 0,
            "limit": 1,
            "data": [_manga(TARGET_ID, "Restricted title", "erotica")],
        }

        missing = await ChapterCatalogService(
            missing_client, SimpleCache()
        ).get_related_works(SOURCE_ID, user_age=12)
        restricted = await ChapterCatalogService(
            restricted_client, SimpleCache()
        ).get_related_works(SOURCE_ID, user_age=12)

        self.assertEqual(missing.model_dump(), restricted.model_dump())
        self.assertEqual(missing.coverage, "complete")
        self.assertNotIn(TARGET_ID, missing.model_dump_json())
        self.assertNotIn("Restricted title", restricted.model_dump_json())

    async def test_optional_phase_uses_one_monotonic_deadline(self) -> None:
        times = iter((100.0, 100.0, 103.0))
        timeouts: list[float] = []

        class _ControlledAsyncio:
            @staticmethod
            def get_running_loop():
                return type("Clock", (), {"time": staticmethod(lambda: next(times))})()

            @staticmethod
            async def wait_for(awaitable, timeout: float):
                timeouts.append(timeout)
                return await awaitable

        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.return_value = {"data": [_relation()], "total": 1}
        client.get_manga_list_by_ids.return_value = {
            "data": [_manga(TARGET_ID, "One Piece")],
        }
        with unittest.mock.patch(
            "app.services.chapter_catalog_service.asyncio", _ControlledAsyncio()
        ):
            response = await ChapterCatalogService(
                client, SimpleCache()
            ).get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(len(response.data), 1)
        self.assertEqual(timeouts, [8.0, 5.0])

    async def test_optional_phase_timeout_is_partial_after_relation_and_not_cached_as_complete(
        self,
    ) -> None:
        time_values = iter((20.0, 20.0, 21.0))

        class _ControlledAsyncio:
            calls = 0

            @staticmethod
            def get_running_loop():
                return type(
                    "Clock", (), {"time": staticmethod(lambda: next(time_values))}
                )()

            async def wait_for(self, awaitable, timeout: float):
                self.calls += 1
                if self.calls == 2:
                    awaitable.close()
                    raise TimeoutError
                return await awaitable

        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        cache = SimpleCache()
        with unittest.mock.patch(
            "app.services.chapter_catalog_service.asyncio", _ControlledAsyncio()
        ):
            response = await ChapterCatalogService(client, cache).get_related_works(
                SOURCE_ID, user_age=18
            )

        self.assertEqual(response.data, [])
        self.assertEqual(response.coverage, "partial")
        self.assertIsNotNone(cache.get(f"chapter-catalog:v1:related:{SOURCE_ID}"))

    async def test_caller_cancellation_propagates_from_optional_phase(self) -> None:
        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.side_effect = asyncio.CancelledError

        with self.assertRaises(asyncio.CancelledError):
            await ChapterCatalogService(client, SimpleCache()).get_related_works(
                SOURCE_ID, user_age=18
            )

    async def test_source_error_and_missing_source_have_distinct_outcomes(self) -> None:
        client = AsyncMock()
        client.get_manga.return_value = {
            "result": "error",
            "response": "entity",
            "data": None,
        }

        operational = await ChapterCatalogService(
            client, SimpleCache()
        ).get_related_works(SOURCE_ID, user_age=18)
        self.assertEqual(operational.coverage, "unknown")
        self.assertEqual(operational.data, [])
        client.get_manga_relations.assert_not_awaited()

        client.get_manga.return_value = {
            "result": "ok",
            "response": "entity",
            "data": None,
        }
        with self.assertRaises(RelatedMangaSourceAccessError) as raised:
            await ChapterCatalogService(client, SimpleCache()).get_related_works(
                SOURCE_ID, user_age=18
            )
        self.assertEqual(raised.exception.status_code, 404)

    async def test_error_or_malformed_envelopes_do_not_authorize_relations(
        self,
    ) -> None:
        cases = (
            {
                "result": "error",
                "response": "collection",
                "data": [_relation()],
                "total": 1,
            },
            {"result": "ok", "response": "entity", "data": [_relation()], "total": 1},
        )
        for relation_payload in cases:
            with self.subTest(payload=relation_payload):
                client = AsyncMock()
                client.get_manga.return_value = {"data": _source()}
                client.get_manga_relations.return_value = relation_payload
                cache = SimpleCache()

                response = await ChapterCatalogService(client, cache).get_related_works(
                    SOURCE_ID, user_age=18
                )

                self.assertEqual(response.data, [])
                self.assertEqual(response.coverage, "unknown")
                self.assertIsNone(cache.get(f"chapter-catalog:v1:related:{SOURCE_ID}"))
                client.get_manga_list_by_ids.assert_not_awaited()

    async def test_explicit_error_source_status_preserves_403_404(self) -> None:
        class _StatusError(Exception):
            def __init__(self, status_code: int) -> None:
                self.response = type("Response", (), {"status_code": status_code})()

        for status_code in (403, 404):
            with self.subTest(status_code=status_code):
                client = AsyncMock()
                client.get_manga.side_effect = _StatusError(status_code)
                with self.assertRaises(RelatedMangaSourceAccessError) as raised:
                    await ChapterCatalogService(
                        client, SimpleCache()
                    ).get_related_works(SOURCE_ID, user_age=18)
                self.assertEqual(raised.exception.status_code, status_code)

    async def test_missing_and_restricted_destinations_keep_same_public_coverage(
        self,
    ) -> None:
        def make_client(destination_data: list[dict], total: int) -> AsyncMock:
            client = AsyncMock()
            client.get_manga.return_value = {"data": _source()}
            client.get_manga_relations.return_value = {
                "data": [_relation()],
                "total": 1,
            }
            client.get_manga_list_by_ids.return_value = {
                "result": "ok",
                "response": "collection",
                "total": total,
                "offset": 0,
                "limit": 1,
                "data": destination_data,
            }
            return client

        missing_client = make_client([], total=0)
        restricted_client = make_client(
            [_manga(TARGET_ID, "Restricted title", "erotica")], total=1
        )
        missing = await ChapterCatalogService(
            missing_client, SimpleCache()
        ).get_related_works(SOURCE_ID, user_age=12)
        restricted = await ChapterCatalogService(
            restricted_client, SimpleCache()
        ).get_related_works(SOURCE_ID, user_age=12)

        self.assertEqual(missing.model_dump(), restricted.model_dump())
        self.assertEqual(missing.coverage, "complete")
        self.assertNotIn(TARGET_ID, missing.model_dump_json())
        self.assertNotIn("Restricted title", restricted.model_dump_json())

    async def test_adult_warm_cache_does_not_change_guest_coverage(self) -> None:
        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        client.get_manga_list_by_ids.return_value = {
            "result": "ok",
            "response": "collection",
            "total": 1,
            "offset": 0,
            "limit": 1,
            "data": [_manga(TARGET_ID, "Restricted title", "erotica")],
        }
        cache = SimpleCache()
        service = ChapterCatalogService(client, cache)

        adult = await service.get_related_works(SOURCE_ID, user_age=18)
        guest = await service.get_related_works(SOURCE_ID, user_age=None)

        self.assertEqual(adult.coverage, guest.coverage)
        self.assertEqual(guest.data, [])
        self.assertNotIn(TARGET_ID, guest.model_dump_json())
        self.assertNotIn("Restricted title", guest.model_dump_json())
        self.assertEqual(client.get_manga_relations.await_count, 1)
        self.assertEqual(client.get_manga_list_by_ids.await_count, 2)

    async def test_candidate_count_is_bounded_without_trusting_an_oversized_prefix(
        self,
    ) -> None:
        targets = [str(uuid4()) for _ in range(101)]
        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.return_value = {
            "data": [_relation(target, relation_id=str(uuid4())) for target in targets],
            "total": len(targets),
        }
        client.get_manga_list_by_ids.return_value = {
            "result": "ok",
            "response": "collection",
            "total": 101,
            "offset": 0,
            "limit": 101,
            "data": [
                _manga(target, f"Work {index}") for index, target in enumerate(targets)
            ],
        }

        response = await ChapterCatalogService(client, SimpleCache()).get_related_works(
            SOURCE_ID, user_age=18
        )

        self.assertEqual(response.data, [])
        self.assertNotEqual(response.coverage, "complete")
        client.get_manga_list_by_ids.assert_awaited_once()
        self.assertLessEqual(len(client.get_manga_list_by_ids.await_args.args[0]), 100)

    async def test_optional_phase_single_deadline_is_capped_by_app_timeout(
        self,
    ) -> None:
        times = iter((12.0, 12.0, 13.0))
        timeouts: list[float] = []

        class _ControlledAsyncio:
            @staticmethod
            def get_running_loop():
                return type("Clock", (), {"time": staticmethod(lambda: next(times))})()

            @staticmethod
            async def wait_for(awaitable, timeout: float):
                timeouts.append(timeout)
                return await awaitable

        client = AsyncMock()
        client.get_manga.return_value = {"data": _source()}
        client.get_manga_relations.return_value = {
            "data": [_relation()],
            "total": 1,
        }
        client.get_manga_list_by_ids.return_value = {
            "data": [_manga(TARGET_ID, "One Piece")],
        }
        with (
            patch("app.services.chapter_catalog_service.asyncio", _ControlledAsyncio()),
            patch(
                "app.services.chapter_catalog_service.settings.request_timeout_seconds",
                3,
            ),
        ):
            response = await ChapterCatalogService(
                client, SimpleCache()
            ).get_related_works(SOURCE_ID, user_age=18)

        self.assertEqual(len(response.data), 1)
        self.assertEqual(timeouts, [3.0, 2.0])

    async def test_source_identity_mismatch_fails_before_cold_or_warm_cache_access(
        self,
    ) -> None:
        unexpected_ids = (
            "9f60e26d-aa27-4c36-ab48-697d4ff2071d",
            None,
            "not-a-uuid",
            SOURCE_ID.upper(),
        )
        relation_payload = {"data": [_relation()], "total": 1}
        for warm in (False, True):
            for upstream_id in unexpected_ids:
                with self.subTest(warm=warm, upstream_id=upstream_id):

                    class _RecordingCache(SimpleCache):
                        def __init__(self) -> None:
                            super().__init__()
                            self.related_reads = 0

                        def get(self, key: str):
                            if key == f"chapter-catalog:v1:related:{SOURCE_ID}":
                                self.related_reads += 1
                            return super().get(key)

                    source = _source()
                    if upstream_id is None:
                        del source["id"]
                    else:
                        source["id"] = upstream_id
                    client = AsyncMock()
                    client.get_manga.return_value = {
                        "result": "ok",
                        "response": "entity",
                        "data": source,
                    }
                    client.get_manga_relations.return_value = relation_payload
                    client.get_manga_list_by_ids.return_value = {
                        "data": [_manga(TARGET_ID, "One Piece")],
                    }
                    cache = _RecordingCache()
                    if warm:
                        cache.set(
                            f"chapter-catalog:v1:related:{SOURCE_ID}",
                            relation_payload,
                        )

                    response = await ChapterCatalogService(
                        client, cache
                    ).get_related_works(SOURCE_ID, user_age=18)

                    self.assertEqual(response.data, [])
                    self.assertEqual(response.coverage, "unknown")
                    self.assertEqual(response.mangaId, SOURCE_ID)
                    if isinstance(upstream_id, str) and upstream_id != SOURCE_ID:
                        self.assertNotIn(upstream_id, response.model_dump_json())
                    self.assertEqual(cache.related_reads, 0)
                    client.get_manga_relations.assert_not_awaited()
                    client.get_manga_list_by_ids.assert_not_awaited()

    async def test_matching_canonical_source_identity_retains_valid_control(
        self,
    ) -> None:
        client = AsyncMock()
        client.get_manga.return_value = {
            "result": "ok",
            "response": "entity",
            "data": _source(),
        }
        client.get_manga_relations.return_value = {
            "result": "ok",
            "response": "collection",
            "data": [_relation()],
            "total": 1,
        }
        client.get_manga_list_by_ids.return_value = {
            "result": "ok",
            "response": "collection",
            "data": [_manga(TARGET_ID, "One Piece")],
            "total": 1,
            "offset": 0,
            "limit": 1,
        }

        response = await ChapterCatalogService(client, SimpleCache()).get_related_works(
            SOURCE_ID, user_age=18
        )

        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.mangaId, SOURCE_ID)
        self.assertEqual(response.data[0].mangaId, TARGET_ID)


if __name__ == "__main__":
    unittest.main()
