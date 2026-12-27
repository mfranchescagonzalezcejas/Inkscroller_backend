import unittest
from uuid import NAMESPACE_URL, uuid5
from unittest.mock import AsyncMock

from app.core.cache import SimpleCache
from app.services.chapter_catalog_service import ChapterCatalogService


def _chapter(
    volume: str,
    chapter: str | None,
    release_id: str,
    *,
    others: list[str] | None = None,
    unavailable: object = False,
    count: int | None = None,
) -> dict:
    release_ids = [
        str(uuid5(NAMESPACE_URL, item)) for item in [release_id, *(others or [])]
    ]
    return {
        "chapter": chapter,
        "id": release_ids[0],
        "isUnavailable": unavailable,
        "others": release_ids[1:],
        "count": len(release_ids) if count is None else count,
    }


def _volume(volume: str, chapters: dict | list) -> dict:
    return {"volume": volume, "count": 0, "chapters": chapters}


def _payload(volumes: dict | list) -> dict:
    return {"result": "ok", "volumes": volumes}


async def _get_catalog(
    payload: object,
    *,
    reset: bool | None = None,
    limit: int = 200,
    offset: int = 0,
) -> tuple[object, AsyncMock]:
    client = AsyncMock()
    client.get_manga_aggregate.return_value = payload
    service = ChapterCatalogService(client, SimpleCache(ttl_seconds=300))
    metadata = {
        "lastChapter": "108",
        "lastVolume": "12",
        "chapterNumbersResetOnNewVolume": reset,
    }
    result = await service.get_catalog(
        "75ee72ab-c6bf-4b87-badd-de839156934c",
        metadata,
        limit=limit,
        offset=offset,
    )
    return result, client


class TestChapterCatalogNormalization(unittest.IsolatedAsyncioTestCase):
    async def test_non_finite_chapter_labels_are_sorted_as_special_labels(self):
        labels = [
            "1",
            "NaN",
            "Infinity",
            "2",
            "sNaN",
            "-Infinity",
            "1.5",
            "Special",
            None,
        ]
        chapters = [
            _chapter("none", label, f"non-finite-{index}")
            for index, label in enumerate(labels)
        ]
        result, _ = await _get_catalog(
            _payload({"none": _volume("none", chapters)}), limit=500
        )

        self.assertEqual(
            [item.chapter for item in result.data],
            ["1", "1.5", "2", "-Infinity", "Infinity", "NaN", "sNaN", "Special", None],
        )
        self.assertEqual(result.provisionalCatalogEntryCount, len(labels))

    async def test_contradictory_missing_volume_membership_stays_ambiguous(self):
        shared = str(uuid5(NAMESPACE_URL, "contradictory-membership"))
        payload = _payload(
            {
                "none": _volume(
                    "none",
                    {
                        "incorrect-label": _chapter(
                            "none", "1", "contradictory-membership"
                        )
                    },
                ),
                "1": _volume(
                    "1",
                    {
                        "1": {
                            "chapter": "1",
                            "id": shared,
                            "others": [],
                            "count": 1,
                            "isUnavailable": False,
                        }
                    },
                ),
            }
        )
        result, _ = await _get_catalog(payload, reset=False, limit=500)

        self.assertEqual(len(result.data), 2)
        self.assertEqual(result.identity.ambiguousEntryCount, 2)
        self.assertTrue(
            all(item.identityConfidence == "ambiguous" for item in result.data)
        )

    async def test_pagination_does_not_change_structural_coverage(self):
        payload = _payload(
            {
                "1": _volume(
                    "1", [_chapter("1", str(i), f"page-{i}") for i in range(1, 6)]
                )
            }
        )
        pages = [
            await _get_catalog(payload, limit=2, offset=offset)
            for offset in (0, 2, 4, 8)
        ]

        self.assertEqual([len(result.data) for result, _ in pages], [2, 2, 1, 0])
        self.assertEqual(
            [result.hasMore for result, _ in pages], [True, True, False, False]
        )
        self.assertTrue(
            all(result.coverage.status == "complete" for result, _ in pages)
        )
        self.assertTrue(
            all(
                result.coverage.editorialCompleteness == "unknown"
                for result, _ in pages
            )
        )
        self.assertEqual(
            [result.provisionalCatalogEntryCount for result, _ in pages], [5] * 4
        )

    async def test_release_uuid_reuse_across_reset_volumes_is_ambiguous(self):
        shared = "reset-reused-release"
        payload = _payload(
            {
                "1": _volume("1", [_chapter("1", "1", shared)]),
                "2": _volume("2", [_chapter("2", "1", shared)]),
            }
        )
        result, _ = await _get_catalog(payload, reset=True, limit=500)

        self.assertEqual(len(result.data), 2)
        self.assertEqual(result.coverage.status, "partial")
        self.assertEqual(result.identity.ambiguousEntryCount, 2)
        self.assertTrue(
            all(item.identityConfidence == "ambiguous" for item in result.data)
        )

    async def test_oversized_aggregate_is_not_admitted_to_cache(self):
        client = AsyncMock()
        oversized_label = "x" * (2 * 1024 * 1024)
        payload = _payload(
            {"1": _volume("1", [_chapter("1", oversized_label, "large-cache")])}
        )
        client.get_manga_aggregate.return_value = payload
        cache = SimpleCache(ttl_seconds=300)
        service = ChapterCatalogService(client, cache)

        await service.get_catalog("manga-1", {}, limit=500)

        self.assertIsNone(cache.get("chapter-catalog:v1:global:manga-1"))

    async def test_numeric_labels_sort_exactly_and_keep_original_text(self):
        result, _ = await _get_catalog(
            _payload(
                {
                    "none": _volume(
                        "none",
                        [
                            _chapter("none", "10", "ten"),
                            _chapter("none", "2", "two"),
                            _chapter("none", "9007199254740993", "large-a"),
                            _chapter("none", "9007199254740992", "large-b"),
                            _chapter("none", "1.20", "decimal-a"),
                            _chapter("none", "1.2", "decimal-b"),
                            _chapter("none", "Special", "special"),
                        ],
                    )
                }
            ),
            limit=500,
        )
        labels = [item.chapter for item in result.data]
        self.assertEqual(labels[:2], ["1.2", "1.20"])
        self.assertEqual(labels[2:4], ["2", "10"])
        self.assertEqual(labels[4:6], ["9007199254740992", "9007199254740993"])
        self.assertEqual(labels[-1], "Special")

    async def test_invalid_duplicate_and_count_mismatch_release_ids_are_ambiguous(self):
        payload = _payload(
            {
                "1": _volume(
                    "1",
                    [
                        {
                            "chapter": "1",
                            "id": "not-uuid",
                            "others": [],
                            "count": 1,
                            "isUnavailable": False,
                        },
                        {
                            "chapter": "2",
                            "id": str(uuid5(NAMESPACE_URL, "same")),
                            "others": [str(uuid5(NAMESPACE_URL, "same"))],
                            "count": 2,
                            "isUnavailable": False,
                        },
                        {
                            "chapter": "3",
                            "id": str(uuid5(NAMESPACE_URL, "count")),
                            "others": [],
                            "count": 2,
                            "isUnavailable": False,
                        },
                    ],
                )
            }
        )
        result, _ = await _get_catalog(payload, limit=500)
        self.assertEqual(result.coverage.status, "partial")
        self.assertGreaterEqual(result.coverage.malformedEntryCount, 3)
        self.assertTrue(
            all(item.identityConfidence == "ambiguous" for item in result.data)
        )

    async def test_conflicting_container_identity_and_cross_chapter_uuid_are_ambiguous(
        self,
    ):
        shared = str(uuid5(NAMESPACE_URL, "shared"))
        payload = _payload(
            {
                "1": {
                    "volume": "2",
                    "chapters": {
                        "1": {
                            "chapter": "1",
                            "id": shared,
                            "others": [],
                            "count": 1,
                            "isUnavailable": False,
                        },
                        "2": {
                            "chapter": "2",
                            "id": shared,
                            "others": [],
                            "count": 1,
                            "isUnavailable": False,
                        },
                    },
                },
            }
        )
        result, _ = await _get_catalog(payload, limit=500)
        self.assertEqual(result.coverage.status, "partial")
        self.assertTrue(
            all(item.identityConfidence == "ambiguous" for item in result.data)
        )

    async def test_coverage_separates_editorial_unknown_and_partial_truncation(self):
        result, _ = await _get_catalog(
            _payload({"1": _volume("1", [_chapter("1", "1", "covered")])}),
            limit=1,
        )
        self.assertEqual(result.coverage.editorialCompleteness, "unknown")
        self.assertEqual(result.coverage.status, "complete")

    async def test_observed_dict_and_list_containers_keep_opaque_labels(self):
        payload = _payload(
            {
                "none": _volume(
                    "none",
                    {
                        "0": _chapter("none", "0", "release-zero"),
                        "special": _chapter("none", "Prologue", "release-prologue"),
                    },
                ),
                "1.5": _volume(
                    "1.5",
                    [_chapter("1.5", "2.25", "release-decimal", unavailable=True)],
                ),
                "2": _volume("", [_chapter("2", "3", "release-key-fallback")]),
            }
        )

        result, _ = await _get_catalog(payload)

        by_chapter = {item.chapter: item for item in result.data}
        self.assertIsNone(by_chapter["0"].volume)
        self.assertEqual(by_chapter["0"].chapter, "0")
        self.assertIsNone(by_chapter["Prologue"].volume)
        self.assertEqual(by_chapter["2.25"].volume, "1.5")
        self.assertEqual(by_chapter["3"].volume, "2")
        self.assertIs(by_chapter["2.25"].isUnavailable, True)
        self.assertEqual(result.editorialMetadata.lastChapter, "108")
        self.assertEqual(result.editorialMetadata.lastVolume, "12")

    async def test_death_note_shape_preserves_ambiguous_missing_volume_groups(self):
        # The saved Death Note audit has 120 aggregate buckets and 109 labels.
        # This synthetic fixture isolates its 11 repeated-label pairs.
        missing_volume = []
        explicit_volume = []
        for index in range(98):
            label = f"unique-{index:03d}"
            missing_volume.append(_chapter("none", label, f"dn-u-{index}"))
        for index in range(11):
            label = f"repeat-{index:02d}"
            missing_volume.append(_chapter("none", label, f"dn-m-{index}"))
            explicit_volume.append(_chapter("12", label, f"dn-v-{index}"))

        result, _ = await _get_catalog(
            _payload(
                [
                    _volume("none", missing_volume),
                    _volume("12", explicit_volume),
                ]
            ),
            reset=None,
            limit=500,
        )

        self.assertEqual(result.coverage.observedAggregateEntries, 120)
        self.assertEqual(result.provisionalCatalogEntryCount, 120)
        self.assertEqual(result.identity.resolvedLogicalChapterCount, 98)
        self.assertEqual(result.identity.ambiguousEntryCount, 22)
        repeated = [item for item in result.data if item.chapter.startswith("repeat-")]
        self.assertEqual(len(repeated), 22)
        self.assertTrue(
            all(item.identityConfidence == "ambiguous" for item in repeated)
        )

    async def test_solo_leveling_shape_groups_multiple_release_uuids(self):
        chapters = []
        expected_release_count = 0
        for index in range(16):
            release_count = 3 if index < 4 else 1
            ids = [f"sl-{index}-{release}" for release in range(release_count)]
            chapters.append(
                _chapter(
                    "1",
                    str(index),
                    ids[0],
                    others=ids[1:],
                    count=release_count,
                )
            )
            expected_release_count += release_count

        result, _ = await _get_catalog(
            _payload({"1": _volume("1", chapters)}), limit=500
        )

        self.assertEqual(expected_release_count, 24)
        self.assertEqual(result.coverage.observedAggregateEntries, 16)
        self.assertEqual(result.provisionalCatalogEntryCount, 16)
        self.assertEqual(result.identity.resolvedLogicalChapterCount, 16)
        self.assertEqual(sum(item.releaseCount for item in result.data), 24)
        self.assertEqual(
            sum(item.releaseCount == 3 for item in result.data),
            4,
        )

    async def test_same_label_in_different_volumes_respects_reset_flag(self):
        payload = _payload(
            {
                "1": _volume("1", [_chapter("1", "1", "release-v1")]),
                "2": _volume("2", [_chapter("2", "1", "release-v2")]),
            }
        )

        reset, _ = await _get_catalog(payload, reset=True, limit=500)
        no_reset, _ = await _get_catalog(payload, reset=False, limit=500)
        unknown, _ = await _get_catalog(payload, reset=None, limit=500)

        self.assertEqual(len(reset.data), 2)
        self.assertTrue(
            all(item.identityConfidence == "aggregate_bucket" for item in reset.data)
        )
        self.assertEqual(no_reset.identity.ambiguousEntryCount, 2)
        self.assertEqual(unknown.identity.ambiguousEntryCount, 2)
        self.assertEqual(len({item.catalogKey for item in no_reset.data}), 2)

    async def test_missing_volume_reconciles_only_exact_unique_release_membership(self):
        same_membership = _payload(
            {
                "none": _volume(
                    "none",
                    [_chapter("none", "5", "release-a", others=["release-b"])],
                ),
                "3": _volume(
                    "3",
                    [_chapter("3", "5", "release-b", others=["release-a"])],
                ),
            }
        )
        different_membership = _payload(
            {
                "none": _volume("none", [_chapter("none", "5", "release-a")]),
                "3": _volume("3", [_chapter("3", "5", "release-b")]),
            }
        )

        reconciled, _ = await _get_catalog(same_membership, reset=False, limit=500)
        ambiguous, _ = await _get_catalog(different_membership, reset=False, limit=500)

        self.assertEqual(len(reconciled.data), 1)
        self.assertEqual(reconciled.data[0].volume, "3")
        self.assertEqual(reconciled.data[0].identityConfidence, "release_membership")
        self.assertNotIn("release-a", reconciled.data[0].catalogKey)
        self.assertEqual(len(ambiguous.data), 2)
        self.assertEqual(ambiguous.identity.ambiguousEntryCount, 2)

    async def test_unnumbered_and_unknown_availability_are_explicit(self):
        result, _ = await _get_catalog(
            _payload(
                {
                    "1": _volume(
                        "1",
                        [
                            {
                                "id": "unnumbered-release",
                                "others": [],
                                "count": 1,
                            },
                            {
                                "chapter": "special",
                                "id": "unknown-availability",
                                "others": [],
                                "count": 1,
                            },
                        ],
                    )
                }
            ),
            limit=500,
        )

        unnumbered = next(item for item in result.data if item.chapter is None)
        unknown = next(item for item in result.data if item.chapter == "special")
        self.assertEqual(unnumbered.identityConfidence, "unresolved")
        self.assertIsNone(unknown.isUnavailable)
        self.assertEqual(result.identity.unresolvedEntryCount, 1)
        self.assertEqual(result.coverage.unknownAvailabilityCount, 2)

    async def test_keys_and_order_are_stable_across_container_order(self):
        first = _payload(
            {
                "2": _volume("2", [_chapter("2", "10", "release-10")]),
                "1": _volume("1", [_chapter("1", "2", "release-2")]),
                "3": _volume(
                    "3",
                    [{"id": "unnumbered-b", "others": [], "count": 1}],
                ),
            }
        )
        second = _payload(
            {
                "3": _volume(
                    "3",
                    [{"id": "unnumbered-b", "others": [], "count": 1}],
                ),
                "1": _volume("1", [_chapter("1", "2", "release-2")]),
                "2": _volume("2", [_chapter("2", "10", "release-10")]),
            }
        )

        result_a, _ = await _get_catalog(first, reset=True, limit=500)
        result_b, _ = await _get_catalog(second, reset=True, limit=500)

        self.assertEqual(
            [(item.volume, item.chapter, item.catalogKey) for item in result_a.data],
            [(item.volume, item.chapter, item.catalogKey) for item in result_b.data],
        )
        self.assertNotIn("release-", "".join(item.catalogKey for item in result_a.data))

    async def test_empty_partial_and_malformed_payloads_are_distinct(self):
        empty, _ = await _get_catalog(_payload({}))
        unknown, _ = await _get_catalog({"result": "ok", "volumes": None})
        partial, _ = await _get_catalog(
            _payload(
                {
                    "1": _volume(
                        "1",
                        [
                            _chapter("1", "1", "valid-release"),
                            "malformed-entry",
                        ],
                    )
                }
            )
        )

        self.assertEqual(empty.coverage.status, "empty")
        self.assertEqual(empty.coverage.observedAggregateEntries, 0)
        self.assertEqual(unknown.coverage.status, "unknown")
        self.assertEqual(unknown.coverage.observedAggregateEntries, 0)
        self.assertEqual(partial.coverage.status, "partial")
        self.assertEqual(partial.coverage.observedAggregateEntries, 2)
        self.assertEqual(partial.coverage.malformedEntryCount, 1)
        self.assertEqual(len(partial.data), 1)

    async def test_wrong_upstream_types_are_preserved_as_unknown_not_coerced(self):
        result, _ = await _get_catalog(
            _payload(
                [
                    {
                        "volume": 1,
                        "chapters": [
                            {
                                "chapter": 0,
                                "id": "malformed-release",
                                "others": "not-a-list",
                                "count": True,
                                "isUnavailable": "false",
                            }
                        ],
                    }
                ]
            )
        )

        self.assertEqual(result.coverage.status, "partial")
        self.assertEqual(result.coverage.observedAggregateEntries, 1)
        self.assertGreaterEqual(result.coverage.malformedEntryCount, 4)
        self.assertEqual(len(result.data), 1)
        self.assertIsNone(result.data[0].volume)
        self.assertIsNone(result.data[0].chapter)
        self.assertIsNone(result.data[0].releaseCount)
        self.assertIsNone(result.data[0].isUnavailable)
        self.assertEqual(result.data[0].identityConfidence, "unresolved")

    async def test_upstream_failure_is_not_cached_as_empty_catalog(self):
        client = AsyncMock()
        client.get_manga_aggregate.side_effect = RuntimeError("upstream failed")
        cache = SimpleCache(ttl_seconds=300)
        service = ChapterCatalogService(client, cache)

        with self.assertRaisesRegex(RuntimeError, "upstream failed"):
            await service.get_catalog("manga-1", {})

        self.assertIsNone(cache.get("chapter-catalog:v1:global:manga-1"))

    async def test_cache_is_global_and_pagination_is_bounded(self):
        payload = _payload(
            {
                "1": _volume(
                    "1",
                    [
                        _chapter("1", "1", "release-1"),
                        _chapter("1", "2", "release-2"),
                        _chapter("1", "3", "release-3"),
                    ],
                )
            }
        )
        result, client = await _get_catalog(payload, reset=True, limit=2)

        self.assertEqual(len(result.data), 2)
        self.assertTrue(result.hasMore)
        self.assertEqual(result.nextOffset, 2)
        client.get_manga_aggregate.assert_awaited_once_with(
            "75ee72ab-c6bf-4b87-badd-de839156934c"
        )

    async def test_warm_global_cache_reuses_payload_but_reapplies_reset_metadata(self):
        client = AsyncMock()
        client.get_manga_aggregate.return_value = _payload(
            {
                "1": _volume("1", [_chapter("1", "1", "release-v1")]),
                "2": _volume("2", [_chapter("2", "1", "release-v2")]),
            }
        )
        service = ChapterCatalogService(client, SimpleCache(ttl_seconds=300))

        no_reset = await service.get_catalog(
            "manga-1", {"chapterNumbersResetOnNewVolume": False}, limit=500
        )
        reset = await service.get_catalog(
            "manga-1", {"chapterNumbersResetOnNewVolume": True}, limit=500
        )

        client.get_manga_aggregate.assert_awaited_once_with("manga-1")
        self.assertEqual(no_reset.identity.ambiguousEntryCount, 2)
        self.assertEqual(reset.identity.resolvedLogicalChapterCount, 2)
        self.assertIs(reset.editorialMetadata.chapterNumbersResetOnNewVolume, True)


if __name__ == "__main__":
    unittest.main()
