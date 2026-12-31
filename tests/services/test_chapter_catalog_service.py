import asyncio
import unittest
from uuid import NAMESPACE_URL, uuid5
from unittest.mock import AsyncMock, patch

from app.core.cache import SimpleCache
from app.models.chapter_catalog import CatalogChapter, ChapterCatalogResponse
from app.services.chapter_catalog_service import (
    ChapterCatalogService,
    _MAX_CACHE_ENTRY_BYTES,
    _associate_releases,
    _canonical_json,
    _normalize_release,
)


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


def _release(
    release_id: str,
    *,
    volume: str | None = None,
    chapter: str | None = "1",
    pages: int = 0,
    external_url: str | None = None,
    language: str = "es",
    group_id: str | None = None,
    group_name: str | None = None,
    unavailable: bool | None = False,
) -> dict:
    relationships = []
    if group_id is not None:
        relationships.append(
            {
                "id": group_id,
                "type": "scanlation_group",
                "attributes": {"name": group_name},
            }
        )
    return {
        "id": release_id,
        "attributes": {
            "volume": volume,
            "chapter": chapter,
            "pages": pages,
            "externalUrl": external_url,
            "translatedLanguage": language,
            "isUnavailable": unavailable,
        },
        "relationships": relationships,
    }


async def _get_catalog(
    payload: object,
    *,
    reset: bool | None = None,
    limit: int = 200,
    offset: int = 0,
    language: str | None = None,
    releases: list[dict] | None = None,
    feed_total: int | None = None,
) -> tuple[object, AsyncMock]:
    client = AsyncMock()
    client.get_manga_aggregate.return_value = payload
    client.get_chapters.return_value = {
        "data": releases or [],
        "total": len(releases or []) if feed_total is None else feed_total,
    }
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
        language=language,
    )
    return result, client


def _release_catalog_keys_by_id(
    result: ChapterCatalogResponse,
) -> dict[str, list[str]]:
    catalog_keys_by_release: dict[str, list[str]] = {}
    for entry in result.data:
        availability = entry.releaseAvailability
        if availability is None:
            continue
        options = [*availability.internalReleases, *availability.externalReleases]
        for option in options:
            catalog_keys_by_release.setdefault(option.releaseId, []).append(
                entry.catalogKey
            )
    return catalog_keys_by_release


def _sanitized_id(name: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"ink298-sanitized:{name}"))


def _membership_record(
    chapter: str, release_ids: list[str], unavailable: object
) -> dict:
    return {
        "chapter": chapter,
        "id": release_ids[0],
        "isUnavailable": unavailable,
        "others": release_ids[1:],
        "count": len(release_ids),
    }


def _death_note_membership_fixture(
    language: str,
) -> tuple[dict, list[dict], dict[str, tuple[str | None, str]]]:
    chapters = (
        [(str(index), "1") for index in range(1, 4)]
        + [(str(index), "12") for index in range(102, 109)]
        if language == "es"
        else [(str(index), "1") for index in range(1, 5)] + [("108", "12")]
    )
    missing_volume: dict[str, dict] = {}
    explicit_volumes: dict[str, dict[str, dict]] = {"1": {}, "12": {}}
    releases: list[dict] = []
    expected_release_pairs: dict[str, tuple[str | None, str]] = {}
    for chapter, explicit_volume in chapters:
        release_id = _sanitized_id(f"death-note-{language}-release-{chapter}")
        missing_volume[chapter] = _membership_record(chapter, [release_id], False)
        expected_release_pairs[release_id] = (None, chapter)
        other_id = _sanitized_id(
            f"death-note-{language}-volume-{explicit_volume}-{chapter}"
        )
        explicit_volumes[explicit_volume][chapter] = _membership_record(
            chapter, [other_id], False
        )
        releases.append(
            _release(
                release_id,
                chapter=chapter,
                external_url=f"https://publisher.example/death-note/{language}/{chapter}",
                language=language,
            )
        )
    volumes = {"none": _volume("none", missing_volume)}
    volumes.update(
        {
            label: _volume(label, bucket_chapters)
            for label, bucket_chapters in explicit_volumes.items()
        }
    )
    return _payload(volumes), releases, expected_release_pairs


def _solo_leveling_membership_fixture() -> tuple[dict, list[dict]]:
    release_counts = (41, 42, 35, 30, 25, 25, 22, 23, 21, 20, 17, 15, 14, 14, 14, 14)
    unavailable_values = (
        True,
        True,
        True,
        True,
        True,
        False,
        True,
        True,
        True,
        False,
        True,
        True,
        True,
        True,
        True,
        True,
    )
    releases_per_chapter = (3, 3, 3, 3, *(1 for _ in range(12)))
    explicit_chapters: dict[str, dict] = {}
    missing_chapters: dict[str, dict] = {}
    releases: list[dict] = []
    for chapter_number, (aggregate_count, unavailable, release_count) in enumerate(
        zip(release_counts, unavailable_values, releases_per_chapter, strict=True)
    ):
        chapter = str(chapter_number)
        feed_ids = [
            _sanitized_id(f"solo-leveling-en-feed-{chapter}-{index}")
            for index in range(release_count)
        ]
        filler_ids = [
            _sanitized_id(f"solo-leveling-aggregate-{chapter}-{index}")
            for index in range(aggregate_count - len(feed_ids))
        ]
        explicit_chapters[chapter] = _membership_record(
            chapter, [*feed_ids, *filler_ids], unavailable
        )
        if chapter_number > 0:
            missing_id = _sanitized_id(f"solo-leveling-missing-volume-{chapter}")
            missing_chapters[chapter] = _membership_record(chapter, [missing_id], False)
        releases.extend(
            _release(
                release_id,
                volume="1",
                chapter=chapter,
                external_url=f"https://publisher.example/solo-leveling/{chapter}/{index}",
                language="en",
            )
            for index, release_id in enumerate(feed_ids)
        )
    return (
        _payload(
            {
                "none": _volume("none", missing_chapters),
                "1": _volume("1", explicit_chapters),
            }
        ),
        releases,
    )


class TestChapterCatalogNormalization(unittest.IsolatedAsyncioTestCase):
    def _assert_exact_release_catalog_keys(
        self,
        actual: dict[str, list[str]],
        expected: dict[str, str],
    ) -> None:
        self.assertEqual(set(actual), set(expected))
        for release_id, expected_catalog_key in expected.items():
            self.assertEqual(actual[release_id], [expected_catalog_key])

    async def test_sanitized_evidence_targets_associate_ambiguous_membership(
        self,
    ) -> None:
        catalog_keys_by_language: dict[
            str, dict[tuple[str | None, str | None], str]
        ] = {}
        fixtures = (
            ("death-note-es", 10, "es"),
            ("death-note-en", 5, "en"),
            ("solo-leveling-en", 24, "en"),
        )
        for fixture_name, expected_count, language in fixtures:
            with self.subTest(fixture=fixture_name):
                if fixture_name == "solo-leveling-en":
                    aggregate, releases = _solo_leveling_membership_fixture()
                    expected_release_pairs: dict[str, tuple[str | None, str]] = {}
                else:
                    aggregate, releases, expected_release_pairs = (
                        _death_note_membership_fixture(language)
                    )
                result, _ = await _get_catalog(
                    aggregate, language=language, releases=releases
                )

                self.assertEqual(
                    result.availabilityCoverage.matchedReleaseCount,
                    expected_count,
                )
                self.assertEqual(
                    sum(
                        len(entry.releaseAvailability.internalReleases)
                        + len(entry.releaseAvailability.externalReleases)
                        for entry in result.data
                    ),
                    expected_count,
                )
                if fixture_name.startswith("death-note"):
                    catalog_by_pair = {
                        (entry.volume, entry.chapter): entry for entry in result.data
                    }
                    catalog_by_key = {entry.catalogKey: entry for entry in result.data}
                    self.assertEqual(len(catalog_by_pair), len(result.data))
                    self.assertEqual(len(catalog_by_key), len(result.data))
                    expected_catalog_keys = {
                        release_id: catalog_by_pair[pair].catalogKey
                        for release_id, pair in expected_release_pairs.items()
                    }
                    actual_catalog_keys = _release_catalog_keys_by_id(result)
                    self._assert_exact_release_catalog_keys(
                        actual_catalog_keys, expected_catalog_keys
                    )
                    for release_id, expected_pair in expected_release_pairs.items():
                        actual_catalog_key = actual_catalog_keys[release_id][0]
                        actual_entry = catalog_by_key[actual_catalog_key]
                        self.assertEqual(
                            (actual_entry.volume, actual_entry.chapter), expected_pair
                        )
                    catalog_keys_by_language[language] = {
                        pair: entry.catalogKey
                        for pair, entry in catalog_by_pair.items()
                    }
                    self.assertTrue(
                        all(
                            entry.identityConfidence == "ambiguous"
                            for entry in result.data
                        )
                    )
                    self.assertEqual(
                        result.provisionalCatalogEntryCount, expected_count * 2
                    )
                    chapters = (
                        [str(index) for index in range(1, 4)]
                        + [str(index) for index in range(102, 109)]
                        if language == "es"
                        else ["1", "2", "3", "4", "108"]
                    )
                    expected_pairs = {(None, chapter) for chapter in chapters} | {
                        ("1" if int(chapter) <= 4 else "12", chapter)
                        for chapter in chapters
                    }
                    self.assertEqual(
                        {(entry.volume, entry.chapter) for entry in result.data},
                        expected_pairs,
                    )
                else:
                    chapter_zero = [
                        entry
                        for entry in result.data
                        if entry.volume == "1" and entry.chapter == "0"
                    ]
                    self.assertEqual(len(chapter_zero), 1)
                    self.assertEqual(chapter_zero[0].releaseCount, 41)
                    self.assertIs(chapter_zero[0].isUnavailable, True)
                    self.assertEqual(
                        len(chapter_zero[0].releaseAvailability.externalReleases), 3
                    )
                    self.assertEqual(result.provisionalCatalogEntryCount, 31)
                    self.assertTrue(
                        all(
                            entry.identityConfidence == "ambiguous"
                            for entry in result.data
                            if entry.chapter != "0"
                        )
                    )
                    volume_one = {
                        entry.chapter: entry
                        for entry in result.data
                        if entry.volume == "1"
                    }
                    self.assertEqual(
                        tuple(
                            volume_one[str(index)].releaseCount for index in range(16)
                        ),
                        (
                            41,
                            42,
                            35,
                            30,
                            25,
                            25,
                            22,
                            23,
                            21,
                            20,
                            17,
                            15,
                            14,
                            14,
                            14,
                            14,
                        ),
                    )
                    self.assertEqual(
                        tuple(
                            len(
                                volume_one[
                                    str(index)
                                ].releaseAvailability.externalReleases
                            )
                            for index in range(16)
                        ),
                        (3, 3, 3, 3, *(1 for _ in range(12))),
                    )

        expected_shared_pairs = {
            (None, "1"),
            (None, "2"),
            (None, "3"),
            (None, "108"),
            ("1", "1"),
            ("1", "2"),
            ("1", "3"),
            ("12", "108"),
        }
        spanish_keys = catalog_keys_by_language["es"]
        english_keys = catalog_keys_by_language["en"]
        self.assertEqual(set(spanish_keys) & set(english_keys), expected_shared_pairs)
        for pair in expected_shared_pairs:
            self.assertEqual(spanish_keys[pair], english_keys[pair])

    def test_exact_release_assertions_reject_association_mutations(self) -> None:
        expected = {
            "release-es-1": "catalog-missing-volume-1",
            "release-es-2": "catalog-missing-volume-2",
        }
        correct = {
            "release-es-1": ["catalog-missing-volume-1"],
            "release-es-2": ["catalog-missing-volume-2"],
        }
        self._assert_exact_release_catalog_keys(correct, expected)

        mutations = (
            (
                "swapped releases",
                {
                    "release-es-1": ["catalog-missing-volume-2"],
                    "release-es-2": ["catalog-missing-volume-1"],
                },
            ),
            (
                "duplicate UUID",
                {
                    "release-es-1": [
                        "catalog-missing-volume-1",
                        "catalog-missing-volume-1",
                    ],
                    "release-es-2": ["catalog-missing-volume-2"],
                },
            ),
            (
                "wrong volume or chapter",
                {
                    "release-es-1": ["catalog-volume-1-chapter-1"],
                    "release-es-2": ["catalog-missing-volume-2"],
                },
            ),
            (
                "omitted release",
                {"release-es-2": ["catalog-missing-volume-2"]},
            ),
            (
                "unexpected release",
                {
                    "release-es-1": ["catalog-missing-volume-1"],
                    "release-es-2": ["catalog-missing-volume-2"],
                    "release-es-extra": ["catalog-missing-volume-3"],
                },
            ),
        )
        for mutation_name, mutated in mutations:
            with self.subTest(mutation=mutation_name):
                with self.assertRaises(AssertionError):
                    self._assert_exact_release_catalog_keys(mutated, expected)

    async def test_missing_volume_reconciliation_uses_chapter_index(self) -> None:
        release_id = _sanitized_id("large-reconciliation-shared")
        chapter = "1"
        shared_record = _membership_record(chapter, [release_id], False)
        aggregate = _payload(
            {
                "none": _volume("none", {chapter: shared_record}),
                "1": _volume("1", {chapter: shared_record}),
            }
        )
        target = CatalogChapter(
            catalogKey="reconciled-key",
            volume="1",
            chapter=chapter,
            identityConfidence="release_membership",
        )
        unrelated = [
            CatalogChapter(
                catalogKey=f"unrelated-{index}",
                volume=str(index + 2),
                chapter=str(index),
                identityConfidence="aggregate_bucket",
            )
            for index in range(250)
        ]

        class CountingEntries(tuple):
            iteration_count = 0

            def __iter__(self):
                type(self).iteration_count += 1
                return super().__iter__()

        entries = CountingEntries((target, *unrelated))
        CountingEntries.iteration_count = 0
        release = {
            "id": release_id,
            "volume": None,
            "chapter": chapter,
            "pages": 0,
            "internalEligible": True,
            "externalUrl": "https://publisher.example/reconciled",
            "associationLabelsMalformed": False,
            "scanlationGroupId": None,
            "scanlationGroupName": None,
        }

        availability, coverage = _associate_releases(
            entries, aggregate, [release], "en", "complete", 0, 1
        )

        self.assertEqual(availability["reconciled-key"].status, "available")
        self.assertEqual(coverage.matchedReleaseCount, 1)
        self.assertEqual(CountingEntries.iteration_count, 3)

    async def test_uuid_conflict_includes_ambiguous_final_catalog_entry(self) -> None:
        shared_id = str(uuid5(NAMESPACE_URL, "resolved-and-ambiguous-conflict"))
        payload = _payload(
            {
                "1": _volume("1", {"1": _chapter("1", "1", "resolved-conflict")}),
                "2": _volume("2", {"2": _chapter("2", "2", "ambiguous-conflict")}),
            }
        )
        resolved = CatalogChapter(
            catalogKey="resolved-key",
            volume="1",
            chapter="1",
            identityConfidence="aggregate_bucket",
        )
        ambiguous = CatalogChapter(
            catalogKey="ambiguous-key",
            volume="2",
            chapter="2",
            identityConfidence="ambiguous",
        )
        payload["volumes"]["1"]["chapters"]["1"]["id"] = shared_id
        payload["volumes"]["2"]["chapters"]["2"]["id"] = shared_id
        normalized = {
            "id": shared_id,
            "volume": "1",
            "chapter": "1",
            "pages": 5,
            "internalEligible": True,
            "externalUrl": None,
            "associationLabelsMalformed": False,
            "scanlationGroupId": None,
            "scanlationGroupName": None,
        }

        availability, coverage = _associate_releases(
            (resolved, ambiguous), payload, [normalized], "en", "complete", 0, 1
        )

        self.assertNotEqual(availability["resolved-key"].status, "available")
        self.assertNotEqual(availability["ambiguous-key"].status, "available")
        self.assertEqual(coverage.status, "partial")
        self.assertEqual(coverage.matchedReleaseCount, 0)
        self.assertEqual(coverage.unmatchedReleaseCount, 1)

    async def test_associated_release_without_readable_option_is_not_available(
        self,
    ) -> None:
        release_id = str(uuid5(NAMESPACE_URL, "associated-not-readable"))
        payload = _payload(
            {"1": _volume("1", [_chapter("1", "1", "associated-not-readable")])}
        )
        result, _ = await _get_catalog(
            payload,
            language="en",
            releases=[_release(release_id, volume="1", pages=0, language="en")],
        )

        self.assertEqual(result.availabilityCoverage.matchedReleaseCount, 1)
        self.assertEqual(result.data[0].releaseAvailability.status, "unavailable")
        self.assertEqual(result.data[0].releaseAvailability.internalReleases, [])
        self.assertEqual(result.data[0].releaseAvailability.externalReleases, [])

    async def test_ambiguous_associated_unreadable_release_needs_complete_feed(
        self,
    ) -> None:
        release_id = _sanitized_id("ambiguous-associated-unreadable")
        aggregate = _payload(
            {
                "none": _volume(
                    "none",
                    {"1": _membership_record("1", [_sanitized_id("other")], False)},
                ),
                "1": _volume("1", {"1": _membership_record("1", [release_id], False)}),
            }
        )
        release = _release(release_id, volume="1", pages=0, language="en")

        complete, _ = await _get_catalog(aggregate, language="en", releases=[release])
        partial, _ = await _get_catalog(
            aggregate, language="en", releases=[release], feed_total=101
        )

        ambiguous_entry = next(
            item for item in complete.data if item.volume == "1" and item.chapter == "1"
        )
        partial_entry = next(
            item for item in partial.data if item.volume == "1" and item.chapter == "1"
        )
        self.assertEqual(ambiguous_entry.identityConfidence, "ambiguous")
        self.assertEqual(complete.availabilityCoverage.matchedReleaseCount, 1)
        self.assertEqual(ambiguous_entry.releaseAvailability.status, "unavailable")
        self.assertEqual(partial.availabilityCoverage.status, "partial")
        self.assertEqual(partial.availabilityCoverage.matchedReleaseCount, 1)
        self.assertEqual(partial_entry.releaseAvailability.status, "unknown")

    async def test_malformed_aggregate_availability_does_not_invalidate_exact_membership(
        self,
    ) -> None:
        release_id = _sanitized_id("malformed-aggregate-availability")
        aggregate = _payload(
            {
                "1": _volume(
                    "1",
                    {"1": _membership_record("1", [release_id], "not-a-boolean")},
                )
            }
        )
        release = _release(
            release_id,
            volume="1",
            pages=0,
            external_url="https://publisher.example/known-membership",
            language="en",
        )

        result, _ = await _get_catalog(aggregate, language="en", releases=[release])

        self.assertEqual(result.coverage.status, "partial")
        self.assertEqual(result.availabilityCoverage.matchedReleaseCount, 1)
        self.assertEqual(result.data[0].identityConfidence, "ambiguous")
        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        self.assertEqual(len(result.data[0].releaseAvailability.externalReleases), 1)

    async def test_language_absence_preserves_global_catalog_and_skips_release_feed(
        self,
    ):
        result, client = await _get_catalog(
            _payload({"none": _volume("none", [_chapter("none", "1", "global")])})
        )

        self.assertTrue(result.data[0].catalogKey.startswith("mdx-cat-v1:"))
        self.assertIsNone(result.availabilityCoverage)
        client.get_chapters.assert_not_awaited()

    async def test_internal_external_both_and_external_only_options(self):
        first_id = str(uuid5(NAMESPACE_URL, "both-release"))
        external_id = str(uuid5(NAMESPACE_URL, "external-release"))
        group_id = str(uuid5(NAMESPACE_URL, "group"))
        payload = _payload(
            {
                "1": _volume(
                    "1",
                    [
                        _chapter("1", "1", "both-release"),
                        _chapter("1", "2", "external-release"),
                    ],
                )
            }
        )
        releases = [
            _release(
                first_id,
                volume="1",
                chapter="1",
                pages=20,
                external_url="https://reader.example/ch/1",
                group_id=group_id,
                group_name="Example scans",
            ),
            _release(
                external_id,
                volume="1",
                chapter="2",
                external_url="https://publisher.example/ch/2",
            ),
        ]
        result, client = await _get_catalog(payload, language="es", releases=releases)

        first, second = result.data
        self.assertEqual(first.releaseAvailability.status, "available")
        self.assertEqual(len(first.releaseAvailability.internalReleases), 1)
        self.assertEqual(len(first.releaseAvailability.externalReleases), 1)
        self.assertEqual(
            first.releaseAvailability.internalReleases[0].scanlationGroupName,
            "Example scans",
        )
        self.assertEqual(second.releaseAvailability.internalReleases, [])
        self.assertEqual(len(second.releaseAvailability.externalReleases), 1)
        self.assertEqual(result.availabilityCoverage.status, "complete")
        client.get_chapters.assert_awaited_once_with(
            manga_id="75ee72ab-c6bf-4b87-badd-de839156934c",
            language="es",
            limit=100,
            offset=0,
        )

    async def test_internal_only_and_confirmed_unavailable(self):
        internal_id = str(uuid5(NAMESPACE_URL, "internal-only"))
        payload = _payload(
            {
                "1": _volume(
                    "1",
                    [_chapter("1", "1", "internal-only"), _chapter("1", "2", "absent")],
                )
            }
        )
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[_release(internal_id, volume="1", pages=12)],
        )

        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        self.assertEqual(len(result.data[0].releaseAvailability.internalReleases), 1)
        self.assertEqual(result.data[1].releaseAvailability.status, "unavailable")

    async def test_incomplete_feed_preserves_positive_and_marks_absence_unknown(self):
        release_id = str(uuid5(NAMESPACE_URL, "partial-positive"))
        payload = _payload(
            {
                "1": _volume(
                    "1",
                    [
                        _chapter("1", "1", "partial-positive"),
                        _chapter("1", "2", "absent"),
                    ],
                )
            }
        )
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[_release(release_id, volume="1", pages=3)],
            feed_total=101,
        )

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        self.assertEqual(result.data[1].releaseAvailability.status, "unknown")

    async def test_provider_failure_returns_unknown_and_is_not_cached(self):
        for failure in (
            "provider timeout",
            "429 rate limited",
            "503 upstream unavailable",
        ):
            aggregate = _payload(
                {"1": _volume("1", [_chapter("1", "1", f"failure-{failure}")])}
            )
            client = AsyncMock()
            client.get_manga_aggregate.return_value = aggregate
            client.get_chapters.side_effect = RuntimeError(failure)
            cache = SimpleCache(ttl_seconds=300)
            service = ChapterCatalogService(client, cache)

            first = await service.get_catalog("manga-1", {}, language="es")
            second = await service.get_catalog("manga-1", {}, language="es")

            self.assertEqual(first.availabilityCoverage.status, "unknown")
            self.assertEqual(first.data[0].releaseAvailability.status, "unknown")
            self.assertEqual(second.availabilityCoverage.status, "unknown")
            self.assertEqual(client.get_chapters.await_count, 2)
            self.assertIsNone(cache.get("chapter-catalog:v1:language:manga-1:es"))

    async def test_duplicate_release_uuid_is_deduplicated_and_conflicts_are_unknown(
        self,
    ):
        same_id = str(uuid5(NAMESPACE_URL, "deduplicate"))
        conflict_id = str(uuid5(NAMESPACE_URL, "conflict"))
        payload = _payload(
            {
                "1": _volume(
                    "1",
                    [_chapter("1", "1", "deduplicate"), _chapter("1", "2", "conflict")],
                )
            }
        )
        duplicate = _release(same_id, volume="1", pages=5)
        conflict_a = _release(conflict_id, volume="1", chapter="2", pages=0)
        conflict_b = _release(
            conflict_id,
            volume="1",
            chapter="2",
            external_url="https://publisher.example/2",
        )
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[duplicate, duplicate, conflict_a, conflict_b],
        )

        self.assertEqual(len(result.data[0].releaseAvailability.internalReleases), 1)
        self.assertEqual(result.data[1].releaseAvailability.status, "unknown")
        self.assertEqual(result.availabilityCoverage.status, "partial")

    async def test_uuid_membership_wins_and_conflicting_membership_is_not_attached(
        self,
    ):
        shared = str(uuid5(NAMESPACE_URL, "shared-release"))
        payload = _payload(
            {
                "1": _volume("1", [_chapter("1", "1", "shared-release")]),
                "2": _volume("2", [_chapter("2", "1", "shared-release")]),
            }
        )
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[_release(shared, volume="1", chapter="1", pages=20)],
        )

        self.assertTrue(
            all(item.releaseAvailability.status == "unknown" for item in result.data)
        )
        self.assertEqual(result.availabilityCoverage.unmatchedReleaseCount, 1)

    async def test_uuid_match_with_contradictory_labels_is_unknown(self):
        release_id = str(uuid5(NAMESPACE_URL, "contradictory-release-label"))
        payload = _payload(
            {"1": _volume("1", [_chapter("1", "1", "contradictory-release-label")])}
        )
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[_release(release_id, volume="1", chapter="2", pages=20)],
        )

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "unknown")

    async def test_volume_and_chapter_fallback_never_matches_chapter_alone(self):
        release_id = str(uuid5(NAMESPACE_URL, "snapshot-different-id"))
        payload = _payload({"1": _volume("1", [_chapter("1", "1", "catalog-id")])})
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[_release(release_id, volume="2", chapter="1", pages=10)],
        )

        self.assertEqual(result.data[0].releaseAvailability.status, "unavailable")

    async def test_unique_exact_volume_chapter_fallback_and_decimal_label(self):
        payload = _payload(
            {"1.5": _volume("1.5", [_chapter("1.5", "1.25", "aggregate-id")])}
        )
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[
                _release(
                    str(uuid5(NAMESPACE_URL, "different-snapshot-id")),
                    volume="1.5",
                    chapter="1.25",
                    pages=8,
                )
            ],
        )

        self.assertEqual(result.provisionalCatalogEntryCount, 1)
        self.assertEqual(result.data[0].chapter, "1.25")
        self.assertEqual(result.data[0].releaseAvailability.status, "available")

    async def test_unmatched_release_is_counted_without_inventing_catalog_entry(self):
        payload = _payload({"1": _volume("1", [_chapter("1", "1", "known")])})
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[
                _release(
                    str(uuid5(NAMESPACE_URL, "not-in-catalog")),
                    volume="2",
                    chapter="99",
                    pages=4,
                )
            ],
        )

        self.assertEqual(result.provisionalCatalogEntryCount, 1)
        self.assertEqual(result.availabilityCoverage.unmatchedReleaseCount, 1)
        self.assertEqual(result.data[0].releaseAvailability.status, "unavailable")

    async def test_snapshot_difference_with_same_chapter_but_missing_volume_is_unknown(
        self,
    ):
        payload = _payload({"1": _volume("1", [_chapter("1", "1", "catalog-release")])})
        result, _ = await _get_catalog(
            payload,
            language="es",
            releases=[
                _release(
                    str(uuid5(NAMESPACE_URL, "snapshot-release")),
                    volume=None,
                    chapter="1",
                    pages=0,
                )
            ],
        )

        self.assertEqual(result.availabilityCoverage.unmatchedReleaseCount, 1)
        self.assertEqual(result.data[0].releaseAvailability.status, "unknown")

    async def test_invalid_external_urls_are_not_exposed_and_make_coverage_partial(
        self,
    ):
        release_id = str(uuid5(NAMESPACE_URL, "unsafe-url"))
        payload = _payload({"1": _volume("1", [_chapter("1", "1", "unsafe-url")])})
        for unsafe in (
            "javascript:alert(1)",
            "https://user:pass@example.org/read",
            "https://example.org:bad/read",
            "https:///missing-host",
        ):
            result, _ = await _get_catalog(
                payload,
                language="es",
                releases=[_release(release_id, volume="1", external_url=unsafe)],
            )
            self.assertEqual(result.availabilityCoverage.status, "partial")
            self.assertEqual(result.data[0].releaseAvailability.status, "unknown")
            self.assertEqual(result.data[0].releaseAvailability.externalReleases, [])

    async def test_pagination_and_language_specific_cache_isolation(self):
        payload = _payload(
            {
                "1": _volume(
                    "1", [_chapter("1", str(i), f"page-{i}") for i in range(101)]
                )
            }
        )
        client = AsyncMock()
        client.get_manga_aggregate.return_value = payload
        first_page = [
            _release(
                str(uuid5(NAMESPACE_URL, f"page-{index}")),
                volume="1",
                chapter=str(index),
            )
            for index in range(100)
        ]
        second_page = [
            _release(str(uuid5(NAMESPACE_URL, "page-100")), volume="1", chapter="100")
        ]
        client.get_chapters.side_effect = [
            {"data": first_page, "total": 101},
            {"data": second_page, "total": 101},
            {"data": [], "total": 0},
        ]
        cache = SimpleCache(ttl_seconds=300)
        service = ChapterCatalogService(client, cache)

        await service.get_catalog("manga-1", {}, language="es")
        warm_es = await service.get_catalog("manga-1", {}, language="es")
        french = await service.get_catalog("manga-1", {}, language="fr")

        self.assertEqual(client.get_chapters.await_count, 3)
        offsets = [
            call.kwargs["offset"] for call in client.get_chapters.await_args_list
        ]
        self.assertEqual(offsets, [0, 100, 0])
        self.assertEqual(
            [item.catalogKey for item in warm_es.data],
            [item.catalogKey for item in french.data],
        )
        client.get_manga_aggregate.assert_awaited_once_with("manga-1")
        self.assertIsNotNone(cache.get("chapter-catalog:v1:language:manga-1:es"))
        self.assertIsNotNone(cache.get("chapter-catalog:v1:language:manga-1:fr"))

    async def test_feed_page_cap_preserves_positive_evidence_and_unknown_absence(self):
        matching_id = str(uuid5(NAMESPACE_URL, "bounded-positive"))
        aggregate = _payload(
            {
                "1": _volume(
                    "1",
                    [
                        _chapter("1", "1", "bounded-positive"),
                        _chapter("1", "2", "not-returned"),
                    ],
                )
            }
        )
        pages = []
        for page_number in range(20):
            records = [
                _release(
                    matching_id
                    if page_number == 0 and index == 0
                    else str(uuid5(NAMESPACE_URL, f"bounded-{page_number}-{index}")),
                    volume="1",
                    chapter="1" if page_number == 0 and index == 0 else str(index + 3),
                    pages=2,
                )
                for index in range(100)
            ]
            pages.append({"data": records, "total": 2500})
        client = AsyncMock()
        client.get_manga_aggregate.return_value = aggregate
        client.get_chapters.side_effect = pages
        service = ChapterCatalogService(client, SimpleCache(ttl_seconds=300))

        result = await service.get_catalog("manga-1", {}, limit=500, language="es")

        self.assertEqual(client.get_chapters.await_count, 20)
        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        self.assertEqual(result.data[1].releaseAvailability.status, "unknown")

    async def test_repeated_page_and_inconsistent_total_are_partial(self):
        release_id = str(uuid5(NAMESPACE_URL, "repeated-page-positive"))
        repeated_page = [
            _release(
                release_id
                if index == 0
                else str(uuid5(NAMESPACE_URL, f"repeat-{index}")),
                volume="1",
                chapter="1" if index == 0 else str(index + 1),
                pages=2,
            )
            for index in range(100)
        ]
        aggregate = _payload(
            {"1": _volume("1", [_chapter("1", "1", "repeated-page-positive")])}
        )
        client = AsyncMock()
        client.get_manga_aggregate.return_value = aggregate
        client.get_chapters.side_effect = [
            {"data": repeated_page, "total": 200},
            {"data": repeated_page, "total": 200},
        ]
        service = ChapterCatalogService(client, SimpleCache(ttl_seconds=300))

        result = await service.get_catalog("manga-1", {}, language="es")

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        cache_value = service._cache.get("chapter-catalog:v1:language:manga-1:es")
        self.assertIsNone(cache_value)

    async def test_inconsistent_page_totals_are_partial_and_not_cached(self):
        release_id = str(uuid5(NAMESPACE_URL, "inconsistent-total-positive"))
        first_page = [
            _release(
                release_id
                if index == 0
                else str(uuid5(NAMESPACE_URL, f"total-{index}")),
                volume="1",
                chapter="1" if index == 0 else str(index + 1),
                pages=2,
            )
            for index in range(100)
        ]
        aggregate = _payload(
            {"1": _volume("1", [_chapter("1", "1", "inconsistent-total-positive")])}
        )
        client = AsyncMock()
        client.get_manga_aggregate.return_value = aggregate
        client.get_chapters.side_effect = [
            {"data": first_page, "total": 200},
            {
                "data": [
                    _release(
                        str(uuid5(NAMESPACE_URL, "total-100")),
                        volume="1",
                        chapter="101",
                    )
                ],
                "total": 101,
            },
        ]
        cache = SimpleCache(ttl_seconds=300)
        service = ChapterCatalogService(client, cache)

        result = await service.get_catalog("manga-1", {}, language="es")

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        self.assertIsNone(cache.get("chapter-catalog:v1:language:manga-1:es"))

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

    async def test_identical_duplicate_records_do_not_confirm_missing_release(self):
        duplicate_id = str(uuid5(NAMESPACE_URL, "duplicate-record"))
        other_id = str(uuid5(NAMESPACE_URL, "other-observed-record"))
        payload = _payload(
            {
                "1": _volume(
                    "1",
                    [
                        _chapter("1", "1", "duplicate-record"),
                        _chapter("1", "2", "missing-release"),
                    ],
                )
            }
        )
        releases = [
            _release(duplicate_id, volume="1", chapter="1", pages=5),
            _release(duplicate_id, volume="1", chapter="1", pages=5),
            _release(other_id, volume="1", chapter="9", pages=0),
        ]

        result, _ = await _get_catalog(
            payload, language="es", releases=releases, feed_total=3
        )

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.availabilityCoverage.observedReleaseCount, 3)
        self.assertEqual(result.availabilityCoverage.uniqueReleaseCount, 2)
        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        self.assertEqual(result.data[1].releaseAvailability.status, "unknown")

    async def test_overlapping_pages_with_different_fingerprints_are_partial(self):
        release_ids = [str(uuid5(NAMESPACE_URL, f"overlap-{i}")) for i in range(100)]
        aggregate = _payload(
            {
                "1": _volume(
                    "1",
                    [
                        _chapter("1", "1", "overlap-0"),
                        _chapter("1", "2", "overlap-unmatched"),
                    ],
                )
            }
        )
        first_page = [
            _release(
                release_id,
                volume="1",
                chapter="1" if index == 0 else str(index + 2),
                pages=5,
            )
            for index, release_id in enumerate(release_ids)
        ]
        client = AsyncMock()
        client.get_manga_aggregate.return_value = aggregate
        client.get_chapters.side_effect = [
            {"data": first_page, "total": 101, "offset": 0, "limit": 100},
            {"data": [first_page[0]], "total": 101, "offset": 100, "limit": 100},
        ]
        service = ChapterCatalogService(client, SimpleCache(ttl_seconds=300))

        result = await service.get_catalog("manga-1", {}, language="es")

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        self.assertEqual(result.data[1].releaseAvailability.status, "unknown")

    async def test_page_larger_than_requested_limit_is_not_accepted(self):
        releases = [
            _release(
                str(uuid5(NAMESPACE_URL, f"oversized-page-{index}")),
                volume="1",
                chapter=str(index),
            )
            for index in range(101)
        ]
        result, _ = await _get_catalog(
            _payload({"1": _volume("1", [_chapter("1", "1", "no-match")])}),
            language="es",
            releases=releases,
            feed_total=101,
        )

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.availabilityCoverage.observedReleaseCount, 101)
        self.assertEqual(result.availabilityCoverage.uniqueReleaseCount, 100)
        self.assertEqual(result.data[0].releaseAvailability.status, "unknown")

    async def test_optional_upstream_page_metadata_is_validated_when_present(self):
        release = _release(str(uuid5(NAMESPACE_URL, "bad-metadata")), pages=5)
        client = AsyncMock()
        client.get_manga_aggregate.return_value = _payload(
            {"1": _volume("1", [_chapter("1", "1", "not-matched")])}
        )
        client.get_chapters.return_value = {
            "result": "error",
            "data": [release],
            "total": 1,
            "offset": 4,
            "limit": 101,
        }
        service = ChapterCatalogService(client, SimpleCache(ttl_seconds=300))

        result = await service.get_catalog("manga-1", {}, language="es")

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "unknown")

    async def test_conflicting_duplicate_feed_is_refetched_after_correction(self):
        release_id = str(uuid5(NAMESPACE_URL, "corrected-feed"))
        aggregate = _payload(
            {"1": _volume("1", [_chapter("1", "1", "corrected-feed")])}
        )
        first = _release(release_id, volume="1", chapter="1", pages=1)
        conflict = _release(release_id, volume="1", chapter="1", pages=9)
        corrected = _release(release_id, volume="1", chapter="1", pages=9)
        client = AsyncMock()
        client.get_manga_aggregate.return_value = aggregate
        client.get_chapters.side_effect = [
            {"data": [first, conflict], "total": 2},
            {"data": [corrected], "total": 1},
        ]
        cache = SimpleCache(ttl_seconds=300)
        service = ChapterCatalogService(client, cache)

        first_result = await service.get_catalog("manga-1", {}, language="es")
        second_result = await service.get_catalog("manga-1", {}, language="es")

        self.assertEqual(first_result.availabilityCoverage.status, "partial")
        self.assertEqual(second_result.availabilityCoverage.status, "complete")
        self.assertEqual(second_result.data[0].releaseAvailability.status, "available")
        self.assertEqual(client.get_chapters.await_count, 2)
        self.assertIsNotNone(cache.get("chapter-catalog:v1:language:manga-1:es"))

    async def test_language_cache_size_includes_stored_wrapper(self):
        release_id = str(uuid5(NAMESPACE_URL, "wrapper-bound"))
        base = _normalize_release(_release(release_id, chapter="x"), "es", "manga-1")
        self.assertIsNotNone(base)
        list_size = len(_canonical_json([base]).encode("utf-8"))
        wrapper_size = len(
            _canonical_json({"status": "complete", "releases": [base]}).encode("utf-8")
        )
        wrapper_overhead = wrapper_size - list_size
        chapter_length = 1 + _MAX_CACHE_ENTRY_BYTES - list_size - wrapper_overhead // 2
        release = _release(release_id, chapter="x" * chapter_length)
        normalized = _normalize_release(release, "es", "manga-1")
        self.assertIsNotNone(normalized)
        self.assertLessEqual(
            len(_canonical_json([normalized]).encode("utf-8")),
            _MAX_CACHE_ENTRY_BYTES,
        )
        self.assertGreater(
            len(
                _canonical_json(
                    {"status": "complete", "releases": [normalized]}
                ).encode("utf-8")
            ),
            _MAX_CACHE_ENTRY_BYTES,
        )
        client = AsyncMock()
        client.get_manga_aggregate.return_value = _payload(
            {"1": _volume("1", [_chapter("1", "1", "wrapper-bound")])}
        )
        client.get_chapters.return_value = {"data": [release], "total": 1}
        cache = SimpleCache(ttl_seconds=300)
        service = ChapterCatalogService(client, cache)

        await service.get_catalog("manga-1", {}, language="es")

        self.assertIsNone(cache.get("chapter-catalog:v1:language:manga-1:es"))

    async def test_url_validation_rejects_malformed_authority_and_raw_whitespace(self):
        release_id = str(uuid5(NAMESPACE_URL, "malformed-url"))
        payload = _payload({"1": _volume("1", [_chapter("1", "1", "malformed-url")])})
        unsafe_urls = (
            " https://example.org/read",
            "https://example.org/read ",
            "https://example.org/read\x01",
            "https://exa mple.org/read",
            "https://example.org\\read",
            "https://example.org:/read",
            "https://example.org/read\x7f",
            "https://bad..example/read",
            "https://example.org:99999/read",
            "ftp://example.org/read",
            "https://user@example.org/read",
        )

        for unsafe in unsafe_urls:
            with self.subTest(url=repr(unsafe)):
                result, _ = await _get_catalog(
                    payload,
                    language="es",
                    releases=[
                        _release(
                            release_id,
                            volume="1",
                            chapter="1",
                            external_url=unsafe,
                        )
                    ],
                )
                self.assertEqual(result.availabilityCoverage.status, "partial")
                self.assertEqual(result.data[0].releaseAvailability.status, "unknown")
                self.assertEqual(
                    result.data[0].releaseAvailability.externalReleases, []
                )

    async def test_valid_idn_ip_literals_and_encoded_path_urls_are_preserved(self):
        valid_urls = (
            "https://bücher.example/chapter/1%2F2",
            "http://192.0.2.1:8080/read",
            "https://[2001:db8::1]/read",
        )
        for index, external_url in enumerate(valid_urls):
            with self.subTest(url=external_url):
                release_id = str(uuid5(NAMESPACE_URL, f"valid-url-{index}"))
                result, _ = await _get_catalog(
                    _payload(
                        {"1": _volume("1", [_chapter("1", "1", f"valid-url-{index}")])}
                    ),
                    language="es",
                    releases=[
                        _release(
                            release_id,
                            volume="1",
                            chapter="1",
                            external_url=external_url,
                        )
                    ],
                )
                self.assertEqual(result.availabilityCoverage.status, "complete")
                self.assertEqual(
                    result.data[0].releaseAvailability.externalReleases[0].externalUrl,
                    external_url,
                )

    async def test_malformed_association_labels_cannot_enable_pair_fallback(self):
        release_id = str(uuid5(NAMESPACE_URL, "malformed-label-fallback"))
        release = _release(release_id, volume="1", chapter="1", pages=8)
        release["attributes"]["volume"] = 1
        aggregate = _payload(
            {"none": _volume("none", [_chapter("none", "1", "aggregate-only")])}
        )

        result, _ = await _get_catalog(aggregate, language="es", releases=[release])

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "unknown")

        malformed_chapter = _release(
            str(uuid5(NAMESPACE_URL, "malformed-chapter-fallback")),
            volume="1",
            chapter="1",
            pages=8,
        )
        malformed_chapter["attributes"]["chapter"] = 1
        chapter_result, _ = await _get_catalog(
            aggregate, language="es", releases=[malformed_chapter]
        )
        self.assertEqual(chapter_result.availabilityCoverage.status, "partial")
        self.assertEqual(chapter_result.data[0].releaseAvailability.status, "unknown")

    async def test_contradictory_resource_type_or_manga_owner_cannot_authorize_reading(
        self,
    ):
        release_id = str(uuid5(NAMESPACE_URL, "wrong-owner"))
        aggregate = _payload({"1": _volume("1", [_chapter("1", "1", "wrong-owner")])})
        wrong_type = _release(release_id, volume="1", pages=5)
        wrong_type["type"] = "manga"
        wrong_owner = _release(release_id, volume="1", pages=5)
        wrong_owner["relationships"] = [
            {
                "id": str(uuid5(NAMESPACE_URL, "another-manga")),
                "type": "manga",
            }
        ]
        matching_owner = _release(release_id, volume="1", pages=5)
        matching_owner["type"] = "chapter"
        matching_owner["relationships"] = [
            {"id": "75ee72ab-c6bf-4b87-badd-de839156934c", "type": "manga"}
        ]

        for release in (wrong_type, wrong_owner):
            with self.subTest(release=release):
                result, _ = await _get_catalog(
                    aggregate, language="es", releases=[release]
                )
                self.assertEqual(result.availabilityCoverage.status, "partial")
                self.assertEqual(result.data[0].releaseAvailability.status, "unknown")

        matching, _ = await _get_catalog(
            aggregate, language="es", releases=[matching_owner]
        )
        self.assertEqual(matching.availabilityCoverage.status, "complete")
        self.assertEqual(matching.data[0].releaseAvailability.status, "available")

    async def test_feed_deadline_after_first_page_preserves_positive_evidence(self):
        matching_id = str(uuid5(NAMESPACE_URL, "deadline-positive"))
        aggregate = _payload(
            {"1": _volume("1", [_chapter("1", "1", "deadline-positive")])}
        )
        first_page = [
            _release(
                matching_id
                if index == 0
                else str(uuid5(NAMESPACE_URL, f"deadline-{index}")),
                volume="1",
                chapter="1" if index == 0 else str(index + 1),
                pages=5,
            )
            for index in range(100)
        ]
        client = AsyncMock()
        client.get_manga_aggregate.return_value = aggregate

        async def fetch_page(**kwargs):
            if kwargs["offset"] == 0:
                return {"data": first_page, "total": 101}
            await asyncio.Event().wait()

        client.get_chapters.side_effect = fetch_page
        service = ChapterCatalogService(client, SimpleCache(ttl_seconds=300))

        with patch(
            "app.services.chapter_catalog_service._RELEASE_FEED_TIMEOUT_SECONDS",
            0.005,
            create=True,
        ):
            result = await asyncio.wait_for(
                service.get_catalog("manga-1", {}, language="es"), timeout=0.1
            )

        self.assertEqual(result.availabilityCoverage.status, "partial")
        self.assertEqual(result.data[0].releaseAvailability.status, "available")
        self.assertIsNone(service._cache.get("chapter-catalog:v1:language:manga-1:es"))

    async def test_feed_deadline_before_first_page_returns_unknown_without_cache(self):
        client = AsyncMock()
        client.get_manga_aggregate.return_value = _payload(
            {"1": _volume("1", [_chapter("1", "1", "deadline-empty")])}
        )

        async def wait_forever(**kwargs):
            await asyncio.Event().wait()

        client.get_chapters.side_effect = wait_forever
        cache = SimpleCache(ttl_seconds=300)
        service = ChapterCatalogService(client, cache)

        with patch(
            "app.services.chapter_catalog_service._RELEASE_FEED_TIMEOUT_SECONDS",
            0.005,
            create=True,
        ):
            result = await asyncio.wait_for(
                service.get_catalog("manga-1", {}, language="es"), timeout=0.1
            )

        self.assertEqual(result.availabilityCoverage.status, "unknown")
        self.assertEqual(result.data[0].releaseAvailability.status, "unknown")
        self.assertIsNone(cache.get("chapter-catalog:v1:language:manga-1:es"))

    async def test_caller_cancellation_propagates_from_feed_request(self):
        client = AsyncMock()
        client.get_manga_aggregate.return_value = _payload(
            {"1": _volume("1", [_chapter("1", "1", "cancelled-feed")])}
        )
        client.get_chapters.side_effect = asyncio.CancelledError
        service = ChapterCatalogService(client, SimpleCache(ttl_seconds=300))

        with self.assertRaises(asyncio.CancelledError):
            await service.get_catalog("manga-1", {}, language="es")

    async def test_large_catalog_association_uses_exact_release_membership(self):
        chapters = [
            _chapter("1", str(index), f"large-catalog-{index}") for index in range(300)
        ]
        target_id = str(uuid5(NAMESPACE_URL, "large-catalog-299"))
        release = _release(target_id, volume="1", chapter="299", pages=5)
        result, client = await _get_catalog(
            _payload({"1": _volume("1", chapters)}),
            limit=500,
            language="es",
            releases=[release],
        )

        self.assertEqual(result.provisionalCatalogEntryCount, 300)
        self.assertEqual(result.data[-1].chapter, "299")
        self.assertEqual(result.data[-1].releaseAvailability.status, "available")
        self.assertEqual(client.get_chapters.await_count, 1)

    async def test_cached_feed_is_reassociated_with_current_aggregate_snapshot(self):
        release_id = str(uuid5(NAMESPACE_URL, "changed-aggregate"))
        first_aggregate = _payload(
            {
                "1": _volume("1", [_chapter("1", "1", "changed-aggregate")]),
                "2": _volume("2", [_chapter("2", "2", "other-chapter")]),
            }
        )
        changed_aggregate = _payload(
            {
                "1": _volume("1", [_chapter("1", "1", "other-chapter")]),
                "2": _volume("2", [_chapter("2", "2", "changed-aggregate")]),
            }
        )
        client = AsyncMock()
        client.get_manga_aggregate.return_value = first_aggregate
        client.get_chapters.return_value = {
            "data": [_release(release_id, volume="1", chapter="1", pages=5)],
            "total": 1,
        }
        cache = SimpleCache(ttl_seconds=300)
        service = ChapterCatalogService(client, cache)

        await service.get_catalog("manga-1", {}, limit=500, language="es")
        cache.set("chapter-catalog:v1:global:manga-1", changed_aggregate)
        result = await service.get_catalog("manga-1", {}, limit=500, language="es")

        self.assertEqual(client.get_chapters.await_count, 1)
        self.assertEqual(result.data[0].releaseAvailability.status, "unknown")
        self.assertEqual(result.data[1].releaseAvailability.status, "unknown")
        self.assertEqual(result.availabilityCoverage.status, "partial")


if __name__ == "__main__":
    unittest.main()
