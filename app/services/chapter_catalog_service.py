"""Normalize and cache MangaDex's language-independent chapter aggregate."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from uuid import UUID

from app.core.cache import SimpleCache
from app.models.chapter_catalog import (
    CatalogChapter,
    ChapterCatalogCoverage,
    ChapterCatalogEditorialMetadata,
    ChapterCatalogIdentity,
    ChapterCatalogResponse,
    ChapterCatalogSourceProvenance,
)
from app.sources.mangadex_client import MangaDexClient

_CACHE_PREFIX = "chapter-catalog:v1:global:"
_MAX_PAGE_SIZE = 500
_CATALOG_VERSION = "mdx-cat-v1"
_UNRESOLVED_VERSION = "mdx-unresolved-v1"
_MAX_CACHE_ENTRY_BYTES = 2 * 1024 * 1024


@dataclass(slots=True)
class _AggregateRecord:
    volume: str | None
    chapter: str | None
    unavailable: bool | None
    release_ids: tuple[str, ...]
    release_count: int | None
    membership_complete: bool
    malformed_count: int
    fingerprint: str
    contradictory: bool = False


@dataclass(slots=True)
class _LogicalBucket:
    volume: str | None
    chapter: str
    unavailable: bool | None
    release_ids: tuple[str, ...]
    release_count: int | None
    membership_complete: bool
    aggregate_record_count: int
    confidence: Literal[
        "aggregate_bucket", "release_membership", "ambiguous", "unresolved"
    ] = "aggregate_bucket"


@dataclass(frozen=True, slots=True)
class _CatalogSnapshot:
    entries: tuple[CatalogChapter, ...]
    coverage: ChapterCatalogCoverage
    identity: ChapterCatalogIdentity


def _label(value: object) -> tuple[str | None, bool]:
    """Normalize a chapter label without parsing or coercing numeric-looking text."""
    if value is None:
        return None, False
    if not isinstance(value, str):
        return None, True
    cleaned = value.strip()
    return (cleaned or None), False


def _volume_label(value: object) -> tuple[str | None, bool]:
    """Normalize MangaDex's `none` volume sentinel to a missing volume."""
    cleaned, malformed = _label(value)
    if cleaned is not None and cleaned.casefold() == "none":
        return None, malformed
    return cleaned, malformed


def _numeric_sort_key(value: str | None) -> tuple[int, Decimal | str, str]:
    if value is None:
        return (2, "", "")
    try:
        number = Decimal(value)
        if number.is_finite():
            return (0, number, value)
    except InvalidOperation:
        pass
    return (1, value.casefold(), value)


def _canonical_json(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _numbered_key(manga_id: str, volume: str | None, chapter: str) -> str:
    """Build a provisional key without language, availability or release UUIDs."""
    return (
        f"{_CATALOG_VERSION}:{_digest([_CATALOG_VERSION, manga_id, volume, chapter])}"
    )


def _release_membership(record: dict[str, Any]) -> tuple[tuple[str, ...], int]:
    """Return sorted release IDs and the number of malformed membership fields."""
    release_ids: set[str] = set()
    malformed = 0

    raw_ids = [record.get("id")]
    others = record.get("others")
    if isinstance(others, list):
        raw_ids.extend(others)
    else:
        malformed += 1
    for raw_id in raw_ids:
        try:
            canonical = str(UUID(raw_id)) if isinstance(raw_id, str) else ""
        except ValueError:
            canonical = ""
        if canonical:
            if canonical in release_ids:
                malformed += 1
            release_ids.add(canonical)
        else:
            malformed += 1

    return tuple(sorted(release_ids)), malformed


def _parse_aggregate_record(
    raw: object,
    volume: str | None,
) -> _AggregateRecord:
    if not isinstance(raw, dict):
        return _AggregateRecord(
            volume=volume,
            chapter=None,
            unavailable=None,
            release_ids=(),
            release_count=None,
            membership_complete=False,
            malformed_count=1,
            fingerprint=_canonical_json(raw),
        )

    chapter, chapter_malformed = _label(raw.get("chapter"))
    release_ids, membership_malformed = _release_membership(raw)
    raw_count = raw.get("count")
    if (
        isinstance(raw_count, int)
        and not isinstance(raw_count, bool)
        and raw_count >= 0
    ):
        release_count: int | None = raw_count
    else:
        release_count = None
        membership_malformed += 1

    unavailable = raw.get("isUnavailable")
    if isinstance(unavailable, bool):
        is_unavailable: bool | None = unavailable
    else:
        is_unavailable = None
        if unavailable is not None:
            membership_malformed += 1

    membership_complete = (
        release_count is not None
        and release_count == len(release_ids)
        and len(release_ids) > 0
        and membership_malformed == 0
    )
    if release_count is not None and release_count != len(release_ids):
        membership_malformed += 1
    fingerprint = _canonical_json(
        {
            "volume": volume,
            "chapter": chapter,
            "releaseIds": release_ids,
            "releaseCount": release_count,
        }
    )
    return _AggregateRecord(
        volume=volume,
        chapter=chapter,
        unavailable=is_unavailable,
        release_ids=release_ids,
        release_count=release_count,
        membership_complete=membership_complete,
        malformed_count=chapter_malformed + membership_malformed,
        fingerprint=fingerprint,
    )


def _collect_records(
    payload: object,
) -> tuple[
    list[_AggregateRecord], int, int, Literal["complete", "partial", "empty", "unknown"]
]:
    """Defensively read dict/list aggregate containers and report structural coverage."""
    if not isinstance(payload, dict) or payload.get("result", "ok") != "ok":
        return [], 0, 1, "unknown"

    if "volumes" not in payload:
        return [], 0, 1, "unknown"
    volumes = payload.get("volumes")
    if not isinstance(volumes, (dict, list)):
        return [], 0, 1, "unknown"

    records: list[_AggregateRecord] = []
    observed_entries = 0
    malformed_count = 0

    if isinstance(volumes, dict):
        volume_items = list(volumes.items())
    else:
        volume_items = [(None, item) for item in volumes]

    for raw_volume_key, raw_volume in volume_items:
        if not isinstance(raw_volume, dict):
            malformed_count += 1
            continue

        raw_volume_label = raw_volume.get("volume")
        volume, volume_malformed = _volume_label(raw_volume_label)
        if isinstance(volumes, dict):
            key_volume, key_malformed = _volume_label(raw_volume_key)
            malformed_count += int(key_malformed)
            if volume is None and (
                raw_volume_label is None
                or (isinstance(raw_volume_label, str) and not raw_volume_label.strip())
            ):
                volume = key_volume
        malformed_count += volume_malformed

        key_contradiction = False
        if isinstance(volumes, dict) and raw_volume_label is not None:
            key_volume, _ = _volume_label(raw_volume_key)
            key_contradiction = (
                key_volume is not None and volume is not None and key_volume != volume
            )

        chapters = raw_volume.get("chapters")
        if isinstance(chapters, dict):
            chapter_items = list(chapters.items())
        elif isinstance(chapters, list):
            chapter_items = [(None, item) for item in chapters]
        else:
            malformed_count += 1
            continue

        for raw_chapter_key, raw_chapter in chapter_items:
            observed_entries += 1
            if not isinstance(raw_chapter, dict):
                malformed_count += 1
                continue
            parsed = _parse_aggregate_record(raw_chapter, volume)
            if key_contradiction or (
                raw_chapter_key is not None
                and isinstance(raw_chapter, dict)
                and isinstance(raw_chapter.get("chapter"), str)
                and raw_chapter_key != raw_chapter.get("chapter")
            ):
                parsed.contradictory = True
                parsed.malformed_count += 1
            records.append(parsed)
            malformed_count += parsed.malformed_count

    status: Literal["complete", "partial", "empty", "unknown"]
    if observed_entries == 0 and malformed_count == 0:
        status = "empty"
    elif malformed_count:
        status = "partial"
    else:
        status = "complete"
    return records, observed_entries, malformed_count, status


def _merge_bucket_records(records: list[_AggregateRecord]) -> _LogicalBucket:
    release_sets = [set(record.release_ids) for record in records]
    all_memberships_complete = all(record.membership_complete for record in records)
    union = set().union(*release_sets) if release_sets else set()
    disjoint = sum(len(release_set) for release_set in release_sets) == len(union)
    same_membership = bool(release_sets) and all(
        release_set == release_sets[0] for release_set in release_sets
    )

    if len(records) == 1:
        merged_count = records[0].release_count
        membership_complete = records[0].membership_complete
    elif all_memberships_complete and (disjoint or same_membership):
        merged_count = len(union)
        membership_complete = True
    else:
        merged_count = None
        membership_complete = False

    unavailable_values = {record.unavailable for record in records}
    unavailable = (
        next(iter(unavailable_values)) if len(unavailable_values) == 1 else None
    )
    chapter = records[0].chapter
    volume = records[0].volume
    if chapter is None:
        raise ValueError("Unnumbered aggregate records cannot form numbered buckets")
    return _LogicalBucket(
        volume=volume,
        chapter=chapter,
        unavailable=unavailable,
        release_ids=tuple(sorted(union)),
        release_count=merged_count,
        membership_complete=membership_complete,
        aggregate_record_count=len(records),
    )


def _resolve_numbered_buckets(
    manga_id: str,
    records: list[_AggregateRecord],
    chapter_numbers_reset: bool | None,
) -> list[_LogicalBucket]:
    grouped: dict[tuple[str | None, str], list[_AggregateRecord]] = defaultdict(list)
    for record in records:
        if record.chapter is not None:
            grouped[(record.volume, record.chapter)].append(record)

    buckets = [_merge_bucket_records(group) for group in grouped.values()]
    for bucket in buckets:
        source_records = grouped[(bucket.volume, bucket.chapter)]
        if any(
            record.malformed_count or record.contradictory for record in source_records
        ):
            bucket.confidence = "ambiguous"
    release_buckets: dict[str, set[tuple[str | None, str]]] = defaultdict(set)
    for bucket in buckets:
        for release_id in bucket.release_ids:
            release_buckets[release_id].add((bucket.volume, bucket.chapter))
    contradictory_ids: set[str] = set()
    by_identity = {(bucket.volume, bucket.chapter): bucket for bucket in buckets}
    for release_id, identities in release_buckets.items():
        if len(identities) <= 1:
            continue
        pair = [by_identity[identity] for identity in identities]
        missing = [bucket for bucket in pair if bucket.volume is None]
        explicit = [bucket for bucket in pair if bucket.volume is not None]
        legitimate_missing_volume_match = (
            chapter_numbers_reset is not True
            and len(pair) == 2
            and len(missing) == len(explicit) == 1
            and missing[0].chapter == explicit[0].chapter
            and all(bucket.membership_complete for bucket in pair)
            and all(bucket.confidence != "ambiguous" for bucket in pair)
            and missing[0].release_ids == explicit[0].release_ids
        )
        if not legitimate_missing_volume_match:
            contradictory_ids.add(release_id)
    for bucket in buckets:
        if any(release_id in contradictory_ids for release_id in bucket.release_ids):
            bucket.confidence = "ambiguous"
    by_label: dict[str, list[_LogicalBucket]] = defaultdict(list)
    for bucket in buckets:
        by_label[bucket.chapter].append(bucket)

    removed: set[int] = set()
    for same_label in by_label.values():
        distinct_volumes = {bucket.volume for bucket in same_label}
        if len(distinct_volumes) <= 1:
            continue

        missing = [bucket for bucket in same_label if bucket.volume is None]
        explicit = [bucket for bucket in same_label if bucket.volume is not None]
        if (
            chapter_numbers_reset is not True
            and len(same_label) == 2
            and len(missing) == 1
            and len(explicit) == 1
            and missing[0].membership_complete
            and explicit[0].membership_complete
            and missing[0].confidence != "ambiguous"
            and explicit[0].confidence != "ambiguous"
            and missing[0].release_ids == explicit[0].release_ids
        ):
            missing_bucket = missing[0]
            explicit_bucket = explicit[0]
            explicit_bucket.unavailable = (
                explicit_bucket.unavailable
                if explicit_bucket.unavailable == missing_bucket.unavailable
                else None
            )
            explicit_bucket.release_count = len(explicit_bucket.release_ids)
            explicit_bucket.aggregate_record_count += (
                missing_bucket.aggregate_record_count
            )
            explicit_bucket.confidence = "release_membership"
            removed.add(id(missing_bucket))
            continue

        if chapter_numbers_reset is True and not missing:
            continue
        for bucket in same_label:
            bucket.confidence = "ambiguous"

    return [bucket for bucket in buckets if id(bucket) not in removed]


def _unresolved_entries(
    manga_id: str,
    records: list[_AggregateRecord],
) -> list[CatalogChapter]:
    prepared: list[tuple[str, str, _AggregateRecord]] = []
    for record in records:
        identity_source: object
        if record.release_ids:
            identity_source = {"releaseIds": record.release_ids}
        else:
            identity_source = {"record": record.fingerprint}
        material = [_UNRESOLVED_VERSION, manga_id, record.volume, identity_source]
        base_key = f"{_UNRESOLVED_VERSION}:{_digest(material)}"
        prepared.append((base_key, record.fingerprint, record))

    prepared.sort(
        key=lambda item: (
            item[0],
            item[1],
            -1 if item[2].unavailable is None else int(item[2].unavailable),
            -1 if item[2].release_count is None else item[2].release_count,
        )
    )
    occurrences: dict[str, int] = defaultdict(int)
    entries: list[CatalogChapter] = []
    for base_key, _, record in prepared:
        occurrences[base_key] += 1
        entries.append(
            CatalogChapter(
                catalogKey=f"{base_key}:{occurrences[base_key]}",
                volume=record.volume,
                chapter=None,
                isUnavailable=record.unavailable,
                releaseCount=record.release_count,
                identityConfidence="unresolved",
                aggregateRecordCount=1,
            )
        )
    return entries


def _identity_summary(entries: list[CatalogChapter]) -> ChapterCatalogIdentity:
    resolved = sum(
        item.chapter is not None
        and item.identityConfidence in {"aggregate_bucket", "release_membership"}
        for item in entries
    )
    ambiguous = sum(item.identityConfidence == "ambiguous" for item in entries)
    unresolved = sum(item.identityConfidence == "unresolved" for item in entries)
    return ChapterCatalogIdentity(
        provisionalCatalogEntryCount=len(entries),
        resolvedLogicalChapterCount=resolved,
        ambiguousEntryCount=ambiguous,
        unresolvedEntryCount=unresolved,
    )


def _normalize_editorial_metadata(value: object) -> ChapterCatalogEditorialMetadata:
    if not isinstance(value, dict):
        value = {}
    last_chapter, _ = _label(value.get("lastChapter"))
    last_volume, _ = _volume_label(value.get("lastVolume"))
    raw_reset = value.get("chapterNumbersResetOnNewVolume")
    reset = raw_reset if isinstance(raw_reset, bool) else None
    return ChapterCatalogEditorialMetadata(
        lastChapter=last_chapter,
        lastVolume=last_volume,
        chapterNumbersResetOnNewVolume=reset,
    )


def _normalize_aggregate(
    manga_id: str,
    payload: object,
    editorial_metadata: object,
) -> _CatalogSnapshot:
    records, observed, malformed, status = _collect_records(payload)
    numbered_records = [record for record in records if record.chapter is not None]
    unnumbered_records = [record for record in records if record.chapter is None]
    editorial = _normalize_editorial_metadata(editorial_metadata)
    buckets = _resolve_numbered_buckets(
        manga_id,
        numbered_records,
        editorial.chapterNumbersResetOnNewVolume,
    )
    release_labels: dict[str, set[tuple[str | None, str]]] = defaultdict(set)
    for bucket in buckets:
        for release_id in bucket.release_ids:
            release_labels[release_id].add((bucket.volume, bucket.chapter))
    if any(len(labels) > 1 for labels in release_labels.values()):
        status = "partial"

    entries: list[CatalogChapter] = []
    for bucket in buckets:
        entries.append(
            CatalogChapter(
                catalogKey=_numbered_key(manga_id, bucket.volume, bucket.chapter),
                volume=bucket.volume,
                chapter=bucket.chapter,
                isUnavailable=bucket.unavailable,
                releaseCount=bucket.release_count,
                identityConfidence=bucket.confidence,
                aggregateRecordCount=bucket.aggregate_record_count,
            )
        )
    entries.extend(_unresolved_entries(manga_id, unnumbered_records))
    entries.sort(
        key=lambda item: (
            *_numeric_sort_key(item.volume),
            *_numeric_sort_key(item.chapter),
            item.catalogKey,
        )
    )

    unknown_availability = sum(record.unavailable is None for record in records)
    identity = _identity_summary(entries)
    coverage = ChapterCatalogCoverage(
        status=status,
        observedAggregateEntries=observed,
        malformedEntryCount=malformed,
        unknownAvailabilityCount=unknown_availability,
    )
    return _CatalogSnapshot(tuple(entries), coverage, identity)


class ChapterCatalogService:
    """Fetch one global aggregate and cache normalized results independently of language."""

    def __init__(self, client: MangaDexClient, cache: SimpleCache) -> None:
        self._client = client
        self._cache = cache

    async def get_catalog(
        self,
        manga_id: str,
        editorial_metadata: dict[str, Any],
        limit: int = 200,
        offset: int = 0,
    ) -> ChapterCatalogResponse:
        """Return a bounded page after the caller has enforced manga access."""
        if not 1 <= limit <= _MAX_PAGE_SIZE:
            raise ValueError(f"limit must be between 1 and {_MAX_PAGE_SIZE}")
        if offset < 0:
            raise ValueError("offset must be non-negative")

        cache_key = f"{_CACHE_PREFIX}{manga_id}"
        cached = self._cache.get(cache_key)
        if isinstance(cached, dict):
            payload = cached
            snapshot = _normalize_aggregate(manga_id, payload, editorial_metadata)
        else:
            payload = await self._client.get_manga_aggregate(manga_id)
            snapshot = _normalize_aggregate(manga_id, payload, editorial_metadata)
            if snapshot.coverage.status in {"complete", "empty"}:
                encoded = _canonical_json(payload).encode("utf-8")
                if len(encoded) <= _MAX_CACHE_ENTRY_BYTES:
                    self._cache.set(cache_key, payload)

        page = list(snapshot.entries[offset : offset + limit])
        next_offset = offset + len(page)
        has_more = next_offset < len(snapshot.entries)
        return ChapterCatalogResponse(
            mangaId=manga_id,
            data=[item.model_copy() for item in page],
            limit=limit,
            offset=offset,
            hasMore=has_more,
            nextOffset=next_offset if has_more else None,
            provisionalCatalogEntryCount=len(snapshot.entries),
            editorialMetadata=_normalize_editorial_metadata(editorial_metadata),
            sourceProvenance=ChapterCatalogSourceProvenance(
                endpoint=f"/manga/{manga_id}/aggregate"
            ),
            coverage=snapshot.coverage.model_copy(),
            identity=snapshot.identity.model_copy(),
        )
