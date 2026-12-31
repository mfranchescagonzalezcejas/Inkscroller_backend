"""Normalize and cache MangaDex's language-independent chapter aggregate."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
from urllib.parse import urlsplit
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from uuid import UUID

from app.core.age import can_access_content, can_access_demographic
from app.core.cache import SimpleCache
from app.core.config import settings
from app.services.manga_mapper import map_mangadex_manga
from app.models.chapter_catalog import (
    CatalogChapter,
    ChapterLanguageCoverage,
    ChapterCatalogCoverage,
    ChapterCatalogEditorialMetadata,
    ChapterCatalogIdentity,
    ChapterCatalogResponse,
    ChapterCatalogSourceProvenance,
    ChapterReleaseAvailability,
    ChapterReleaseOption,
    RelatedMangaWork,
    RelatedMangaWorksResponse,
)
from app.sources.mangadex_client import MangaDexClient

_CACHE_PREFIX = "chapter-catalog:v1:global:"
_MAX_PAGE_SIZE = 500
_CATALOG_VERSION = "mdx-cat-v1"
_UNRESOLVED_VERSION = "mdx-unresolved-v1"
_MAX_CACHE_ENTRY_BYTES = 2 * 1024 * 1024
_RELEASE_CACHE_PREFIX = "chapter-catalog:v1:language:"
_RELEASE_PAGE_SIZE = 100
_MAX_RELEASE_PAGES = 20
_RELEASE_FEED_TIMEOUT_SECONDS = 8.0
_RELATED_CACHE_PREFIX = "chapter-catalog:v1:related:"
_MAX_RELATED_RECORDS = 100
_MANGA_DEMOGRAPHICS = {"shounen", "shoujo", "seinen", "josei", "none"}
_MANGA_CONTENT_RATINGS = {"safe", "suggestive", "erotica", "pornographic"}
_RELATED_PHASE_TIMEOUT_SECONDS = 8.0
_MANGA_RELATION_TYPES = {
    "adapted_from",
    "based_on",
    "colored",
    "doujinshi",
    "monochrome",
    "main_story",
    "alternate_story",
    "alternate_version",
    "prequel",
    "preserialization",
    "serialization",
    "sequel",
    "side_story",
    "shared_universe",
    "spin_off",
    "same_franchise",
}


class RelatedMangaSourceAccessError(Exception):
    """Strict source access failed after the existing route-level check."""

    def __init__(self, status_code: int) -> None:
        super().__init__("Manga source is unavailable")
        self.status_code = status_code


def _canonical_uuid(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = str(UUID(value))
    except ValueError:
        return None
    return parsed if parsed == value else None


def _successful_response_envelope(
    payload: object, accepted_responses: set[str]
) -> bool:
    if not isinstance(payload, dict):
        return False
    if "result" in payload and payload["result"] != "ok":
        return False
    if "response" in payload and payload["response"] not in accepted_responses:
        return False
    return True


def _manga_authorization_metadata(item: object) -> tuple[str, str | None] | None:
    if not isinstance(item, dict) or item.get("type") != "manga":
        return None
    attributes = item.get("attributes")
    if not isinstance(attributes, dict):
        return None
    rating = attributes.get("contentRating")
    if (
        "contentRating" not in attributes
        or not isinstance(rating, str)
        or rating not in _MANGA_CONTENT_RATINGS
    ):
        return None
    if "publicationDemographic" not in attributes:
        return None
    demographic = attributes.get("publicationDemographic")
    if demographic is None:
        return rating, None
    if not isinstance(demographic, str) or demographic not in _MANGA_DEMOGRAPHICS:
        return None
    normalized_demographic = None if demographic == "none" else demographic
    return rating, normalized_demographic


def _metadata_allows_access(
    metadata: tuple[str, str | None], user_age: int | None
) -> bool:
    rating, demographic = metadata
    return can_access_demographic(demographic, user_age, rating) and can_access_content(
        rating, user_age
    )


def _manga_item_access(item: object, user_age: int | None) -> bool | None:
    metadata = _manga_authorization_metadata(item)
    if metadata is None:
        return None
    return _metadata_allows_access(metadata, user_age)


def _map_related_manga_item(
    item: object, expected_id: str
) -> tuple[dict[str, Any] | None, tuple[str, str | None] | None, bool]:
    """Normalize mapper inputs and reject metadata that cannot be serialized safely."""
    metadata = _manga_authorization_metadata(item)
    if metadata is None or not isinstance(item, dict):
        return None, None, True
    manga_id = _canonical_uuid(item.get("id"))
    attributes = item.get("attributes")
    if manga_id != expected_id or not isinstance(attributes, dict):
        return None, None, True

    status = attributes.get("status")
    if status is not None and not isinstance(status, str):
        return None, metadata, True

    malformed = False
    safe_attributes = dict(attributes)
    raw_titles = attributes.get("title")
    if not isinstance(raw_titles, dict):
        return None, metadata, True
    safe_titles = {
        locale: title
        for locale, title in raw_titles.items()
        if isinstance(locale, str) and isinstance(title, str) and title.strip()
    }
    if not safe_titles:
        return None, metadata, True
    safe_attributes["title"] = safe_titles

    description = attributes.get("description")
    if description is not None and not isinstance(description, (str, dict)):
        safe_attributes["description"] = None
        malformed = True

    alternate_titles = attributes.get("altTitles", [])
    if not isinstance(alternate_titles, list):
        safe_attributes["altTitles"] = []
        malformed = True
    else:
        safe_alternate_titles: list[dict[str, str]] = []
        for value in alternate_titles:
            if not isinstance(value, dict):
                malformed = True
                continue
            safe_value = {
                locale: title
                for locale, title in value.items()
                if isinstance(locale, str) and isinstance(title, str) and title.strip()
            }
            if safe_value:
                safe_alternate_titles.append(safe_value)
            if len(safe_value) != len(value):
                malformed = True
        safe_attributes["altTitles"] = safe_alternate_titles

    tags = attributes.get("tags", [])
    if not isinstance(tags, list):
        safe_attributes["tags"] = []
        malformed = True
    else:
        safe_tags: list[dict[str, Any]] = []
        for tag in tags:
            tag_attributes = tag.get("attributes") if isinstance(tag, dict) else None
            if not isinstance(tag_attributes, dict):
                malformed = True
                continue
            names = tag_attributes.get("name")
            if not isinstance(names, dict):
                malformed = True
                continue
            safe_tags.append(tag)
        safe_attributes["tags"] = safe_tags

    original_language = attributes.get("originalLanguage")
    if original_language is not None and not isinstance(original_language, str):
        safe_attributes["originalLanguage"] = None
        malformed = True

    links = attributes.get("links")
    if links is not None and not isinstance(links, dict):
        safe_attributes["links"] = {}
        malformed = True
    elif isinstance(links, dict):
        safe_links = {
            key: value
            for key, value in links.items()
            if isinstance(key, str) and isinstance(value, str)
        }
        if len(safe_links) != len(links):
            malformed = True
        safe_attributes["links"] = safe_links

    translated_languages = attributes.get("availableTranslatedLanguages", [])
    if not isinstance(translated_languages, list):
        safe_attributes["availableTranslatedLanguages"] = []
        malformed = True

    raw_relationships = item.get("relationships", [])
    safe_relationships: list[dict[str, Any]] = []
    if not isinstance(raw_relationships, list):
        malformed = True
    else:
        for relationship in raw_relationships:
            if not isinstance(relationship, dict):
                malformed = True
                continue
            if relationship.get("type") != "cover_art":
                continue
            relation_attributes = relationship.get("attributes")
            file_name = (
                relation_attributes.get("fileName")
                if isinstance(relation_attributes, dict)
                else None
            )
            if (
                not isinstance(file_name, str)
                or not file_name
                or file_name != file_name.strip()
                or "/" in file_name
                or "\\" in file_name
                or any(ord(character) < 32 for character in file_name)
            ):
                malformed = True
                continue
            safe_relationships.append(
                {"type": "cover_art", "attributes": {"fileName": file_name}}
            )

    mapped = map_mangadex_manga(
        {
            "id": manga_id,
            "type": "manga",
            "attributes": safe_attributes,
            "relationships": safe_relationships,
        }
    )
    if not isinstance(mapped.get("title"), str) or mapped["title"] == "Unknown":
        return None, metadata, True
    return mapped, metadata, malformed


def _normalize_related_records(
    payload: object, source_id: str
) -> tuple[
    list[tuple[str | None, str, str]], Literal["complete", "partial", "unknown"]
]:
    if not _successful_response_envelope(payload, {"collection", "entity"}):
        return [], "unknown"
    assert isinstance(payload, dict)
    response_type = payload.get("response")
    entity_shape = response_type == "entity"
    if entity_shape:
        entity = payload.get("data")
        if (
            not isinstance(entity, dict)
            or entity.get("type") != "manga"
            or _canonical_uuid(entity.get("id")) != source_id
            or not isinstance(entity.get("relationships"), list)
        ):
            return [], "unknown"
        data = entity["relationships"]
    else:
        data = payload.get("data")
        if not isinstance(data, list):
            return [], "unknown"

    total = payload.get("total")
    status: Literal["complete", "partial", "unknown"] = "complete"
    if not entity_shape and "total" not in payload:
        status = "partial"
    elif not entity_shape and (
        not isinstance(total, int)
        or isinstance(total, bool)
        or total < 0
        or total != len(data)
    ):
        status = "partial"
    if len(data) > _MAX_RELATED_RECORDS:
        status = "partial"
    if "offset" in payload:
        offset = payload["offset"]
        if not isinstance(offset, int) or isinstance(offset, bool) or offset != 0:
            status = "partial"
    if "limit" in payload:
        limit = payload["limit"]
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= _MAX_RELATED_RECORDS
            or len(data) > limit
        ):
            status = "partial"

    normalized_by_key: dict[tuple[str, str], str | None] = {}
    seen: set[tuple[str, str]] = set()
    for relation in data[:_MAX_RELATED_RECORDS]:
        if not isinstance(relation, dict):
            status = "partial"
            continue
        if relation.get("type") == "manga_relation":
            relation_id = _canonical_uuid(relation.get("id"))
            attributes = relation.get("attributes")
            relation_type = (
                attributes.get("relation") if isinstance(attributes, dict) else None
            )
            relationships = relation.get("relationships")
            targets = (
                [
                    value
                    for value in relationships
                    if isinstance(value, dict) and value.get("type") == "manga"
                ]
                if isinstance(relationships, list)
                else []
            )
            target_id = (
                _canonical_uuid(targets[0].get("id")) if len(targets) == 1 else None
            )
        elif relation.get("type") == "manga":
            # Some observed responses embed the target with a ``related`` field.
            relation_id = None
            relation_type = relation.get("related")
            target_id = _canonical_uuid(relation.get("id"))
        else:
            relation_resource_type = relation.get("type")
            if entity_shape and relation_resource_type in {
                "author",
                "artist",
                "cover_art",
                "creator",
            }:
                continue
            status = "partial"
            continue
        if (
            (relation.get("type") == "manga_relation" and relation_id is None)
            or not isinstance(relation_type, str)
            or relation_type not in _MANGA_RELATION_TYPES
            or target_id is None
            or target_id == source_id
        ):
            status = "partial"
            continue
        key = (target_id, relation_type)
        if key in seen:
            previous_id = normalized_by_key[key]
            if relation_id is not None and (
                previous_id is None or relation_id < previous_id
            ):
                normalized_by_key[key] = relation_id
            continue
        seen.add(key)
        normalized_by_key[key] = relation_id
    normalized = [
        (relation_id, target_id, relation_type)
        for (target_id, relation_type), relation_id in normalized_by_key.items()
    ]
    normalized.sort(key=lambda value: (value[1], value[2], value[0] or ""))
    return normalized, status


def _validate_bulk_hydration(
    payload: object, requested_count: int
) -> tuple[list[object], Literal["complete", "partial", "unknown"]]:
    if not _successful_response_envelope(payload, {"collection"}):
        return [], "unknown"
    assert isinstance(payload, dict)
    items = payload.get("data")
    if not isinstance(items, list):
        return [], "unknown"
    if len(items) > _MAX_RELATED_RECORDS or len(items) > requested_count:
        return [], "partial"

    if "total" in payload:
        total = payload["total"]
        if (
            not isinstance(total, int)
            or isinstance(total, bool)
            or total < 0
            or total != len(items)
            or total > requested_count
        ):
            return [], "partial"
    if "offset" in payload:
        offset = payload["offset"]
        if not isinstance(offset, int) or isinstance(offset, bool) or offset != 0:
            return [], "partial"
    if "limit" in payload:
        limit = payload["limit"]
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or limit != requested_count
            or limit > _MAX_RELATED_RECORDS
            or len(items) > limit
        ):
            return [], "partial"
    return items, "complete"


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
    unavailable_malformed = 0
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
            unavailable_malformed = 1

    if release_count is not None and release_count != len(release_ids):
        membership_malformed += 1
    membership_complete = (
        release_count is not None
        and release_count == len(release_ids)
        and len(release_ids) > 0
        and membership_malformed == 0
    )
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
        malformed_count=(
            chapter_malformed + membership_malformed + unavailable_malformed
        ),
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

    async def get_related_works(
        self, manga_id: str, user_age: int | None
    ) -> RelatedMangaWorksResponse:
        """Return directed relations whose destinations pass current access checks.

        Relation resources are shared-cacheable; destination authorization and
        metadata are deliberately fetched and evaluated on every request. One
        monotonic deadline bounds the optional relation and bulk-hydration phase.
        """
        source_id = _canonical_uuid(manga_id)
        if source_id is None:
            return RelatedMangaWorksResponse(
                mangaId=manga_id, data=[], coverage="unknown"
            )

        try:
            source_payload = await self._client.get_manga(source_id)
        except Exception as error:
            status_code = getattr(getattr(error, "response", None), "status_code", None)
            if status_code in {403, 404}:
                raise RelatedMangaSourceAccessError(status_code) from error
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="unknown"
            )

        if not _successful_response_envelope(source_payload, {"entity"}):
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="unknown"
            )
        assert isinstance(source_payload, dict)
        if "data" not in source_payload:
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="unknown"
            )
        source_item = source_payload["data"]
        if source_item is None:
            raise RelatedMangaSourceAccessError(404)
        if not isinstance(source_item, dict):
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="unknown"
            )
        if _canonical_uuid(source_item.get("id")) != source_id:
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="unknown"
            )
        source_metadata = _manga_authorization_metadata(source_item)
        if source_metadata is None:
            raise RelatedMangaSourceAccessError(404)
        if not _metadata_allows_access(source_metadata, user_age):
            raise RelatedMangaSourceAccessError(403)

        timeout_seconds = min(
            _RELATED_PHASE_TIMEOUT_SECONDS,
            max(float(settings.request_timeout_seconds), 0.0),
        )
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_seconds
        cache_key = f"{_RELATED_CACHE_PREFIX}{source_id}"
        cached = self._cache.get(cache_key)
        cache_hit = isinstance(cached, dict)
        if cache_hit:
            relation_payload: object = cached
        else:
            remaining = deadline - loop.time()
            if remaining <= 0:
                return RelatedMangaWorksResponse(
                    mangaId=source_id, data=[], coverage="unknown"
                )
            try:
                relation_payload = await asyncio.wait_for(
                    self._client.get_manga_relations(source_id), timeout=remaining
                )
            except TimeoutError:
                return RelatedMangaWorksResponse(
                    mangaId=source_id, data=[], coverage="unknown"
                )
            except Exception:
                return RelatedMangaWorksResponse(
                    mangaId=source_id, data=[], coverage="unknown"
                )

        records, coverage = _normalize_related_records(relation_payload, source_id)
        if (
            not cache_hit
            and coverage == "complete"
            and len(_canonical_json(relation_payload).encode("utf-8"))
            <= _MAX_CACHE_ENTRY_BYTES
        ):
            self._cache.set(cache_key, relation_payload)
        if not records:
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage=coverage
            )

        target_ids = sorted({target_id for _, target_id, _ in records})
        remaining = deadline - loop.time()
        if remaining <= 0:
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="partial"
            )
        try:
            hydrated = await asyncio.wait_for(
                self._client.get_manga_list_by_ids(target_ids), timeout=remaining
            )
        except TimeoutError:
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="partial"
            )
        except Exception:
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="unknown"
            )
        raw_items, bulk_coverage = _validate_bulk_hydration(
            hydrated, requested_count=len(target_ids)
        )
        if bulk_coverage == "unknown":
            return RelatedMangaWorksResponse(
                mangaId=source_id, data=[], coverage="unknown"
            )

        allowed: dict[str, dict[str, Any]] = {}
        requested = set(target_ids)
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        integrity_partial = bulk_coverage == "partial"
        for item in raw_items:
            if not isinstance(item, dict):
                integrity_partial = True
                continue
            item_id = _canonical_uuid(item.get("id"))
            if item_id is None or item_id not in requested:
                integrity_partial = True
                continue
            grouped[item_id].append(item)

        for target_id, destination_records in grouped.items():
            normalized_records: list[tuple[tuple[str, str | None], dict[str, Any]]] = []
            malformed_destination = False
            for item in destination_records:
                mapped, authorization, malformed = _map_related_manga_item(
                    item, target_id
                )
                malformed_destination = malformed_destination or malformed
                if mapped is None or authorization is None:
                    malformed_destination = True
                    continue
                normalized_records.append((authorization, mapped))

            if malformed_destination:
                integrity_partial = True
            if not normalized_records or malformed_destination:
                continue

            authorization_values = {item[0] for item in normalized_records}
            public_values = {
                (
                    item[1].get("title"),
                    item[1].get("coverUrl"),
                    item[1].get("demographic"),
                    item[1].get("contentRating"),
                    item[1].get("status"),
                    item[1].get("originalLanguage"),
                )
                for item in normalized_records
            }
            if len(authorization_values) != 1 or len(public_values) != 1:
                integrity_partial = True
                continue
            authorization = normalized_records[0][0]
            if _metadata_allows_access(authorization, user_age):
                allowed[target_id] = normalized_records[0][1]

        result: list[RelatedMangaWork] = []
        for relation_id, target_id, relation_type in records:
            manga = allowed.get(target_id)
            if manga is None:
                continue
            result.append(
                RelatedMangaWork(
                    relationResourceId=relation_id,
                    mangaId=target_id,
                    relationType=relation_type,
                    direction="source_to_related",
                    title=manga["title"],
                    coverUrl=manga.get("coverUrl"),
                    demographic=manga.get("demographic"),
                    contentRating=manga["contentRating"],
                    status=manga.get("status"),
                    originalLanguage=manga.get("originalLanguage"),
                )
            )
        if integrity_partial:
            coverage = "partial"
        return RelatedMangaWorksResponse(
            mangaId=source_id, data=result, coverage=coverage
        )

    async def get_catalog(
        self,
        manga_id: str,
        editorial_metadata: dict[str, Any],
        limit: int = 200,
        offset: int = 0,
        language: str | None = None,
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

        release_coverage: ChapterLanguageCoverage | None = None
        if language is not None:
            (
                raw_releases,
                feed_status,
                malformed_count,
                observed_release_count,
            ) = await self._get_language_releases(manga_id, language)
            availability, release_coverage = _associate_releases(
                snapshot.entries,
                payload,
                raw_releases,
                language,
                feed_status,
                malformed_count,
                observed_release_count,
            )
            entries = tuple(
                item.model_copy(
                    update={"releaseAvailability": availability[item.catalogKey]}
                )
                for item in snapshot.entries
            )
        else:
            entries = snapshot.entries

        page = list(entries[offset : offset + limit])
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
            availabilityCoverage=release_coverage,
        )

    async def _get_language_releases(
        self, manga_id: str, language: str
    ) -> tuple[
        list[dict[str, Any]],
        Literal["complete", "partial", "unknown"],
        int,
        int,
    ]:
        cache_key = f"{_RELEASE_CACHE_PREFIX}{manga_id}:{language}"
        cached = self._cache.get(cache_key)
        if isinstance(cached, dict) and cached.get("status") == "complete":
            cached_releases = cached.get("releases")
            if isinstance(cached_releases, list) and all(
                isinstance(item, dict) for item in cached_releases
            ):
                return cached_releases, "complete", 0, len(cached_releases)

        release_items: list[dict[str, Any]] = []
        page_fingerprints: set[str] = set()
        seen_release_ids: set[str] = set()
        expected_total: int | None = None
        malformed = 0
        observed_records = 0
        status: Literal["complete", "partial", "unknown"] = "complete"
        offset = 0
        loop = asyncio.get_running_loop()
        timeout_seconds = min(
            _RELEASE_FEED_TIMEOUT_SECONDS,
            max(float(settings.request_timeout_seconds), 0.0),
        )
        deadline = loop.time() + timeout_seconds
        try:
            for _ in range(_MAX_RELEASE_PAGES):
                remaining = deadline - loop.time()
                if remaining <= 0:
                    status = "partial" if observed_records else "unknown"
                    break
                payload = await asyncio.wait_for(
                    self._client.get_chapters(
                        manga_id=manga_id,
                        language=language,
                        limit=_RELEASE_PAGE_SIZE,
                        offset=offset,
                    ),
                    timeout=remaining,
                )
                page = payload.get("data") if isinstance(payload, dict) else None
                total = payload.get("total") if isinstance(payload, dict) else None
                if (
                    not isinstance(page, list)
                    or not isinstance(total, int)
                    or isinstance(total, bool)
                    or total < 0
                ):
                    status = "partial"
                    malformed += 1
                    break
                observed_records += len(page)
                if expected_total is None:
                    expected_total = total
                elif total != expected_total:
                    status = "partial"
                if "result" in payload and payload.get("result") != "ok":
                    status = "partial"
                if "offset" in payload:
                    page_offset = payload.get("offset")
                    if (
                        not isinstance(page_offset, int)
                        or isinstance(page_offset, bool)
                        or page_offset != offset
                    ):
                        status = "partial"
                if "limit" in payload:
                    page_limit = payload.get("limit")
                    if (
                        not isinstance(page_limit, int)
                        or isinstance(page_limit, bool)
                        or page_limit != _RELEASE_PAGE_SIZE
                    ):
                        status = "partial"
                oversized_page = len(page) > _RELEASE_PAGE_SIZE
                if oversized_page:
                    status = "partial"
                fingerprint = _canonical_json(
                    [
                        item.get("id") if isinstance(item, dict) else None
                        for item in page
                    ]
                )
                repeated_page = fingerprint in page_fingerprints
                if repeated_page:
                    status = "partial"
                page_fingerprints.add(fingerprint)
                for item in page[:_RELEASE_PAGE_SIZE]:
                    normalized = _normalize_release(item, language, manga_id)
                    if normalized is None:
                        malformed += 1
                        status = "partial"
                    else:
                        if normalized.get("malformed"):
                            malformed += 1
                            status = "partial"
                        if normalized["id"] in seen_release_ids:
                            status = "partial"
                        seen_release_ids.add(normalized["id"])
                        release_items.append(normalized)
                if oversized_page or repeated_page:
                    break
                next_offset = offset + len(page)
                if next_offset >= expected_total:
                    break
                if len(page) != _RELEASE_PAGE_SIZE or next_offset <= offset:
                    status = "partial"
                    break
                offset = next_offset
            else:
                if (
                    expected_total is not None
                    and offset + _RELEASE_PAGE_SIZE < expected_total
                ):
                    status = "partial"
        except TimeoutError:
            status = "partial" if observed_records else "unknown"
        except Exception:
            return release_items, "unknown", malformed, observed_records

        if expected_total is None:
            status = "unknown"
        elif observed_records < expected_total:
            status = "partial"
        elif observed_records > expected_total:
            status = "partial"
        if status == "complete":
            cache_entry = {"status": "complete", "releases": release_items}
            encoded = _canonical_json(cache_entry).encode("utf-8")
            if len(encoded) <= _MAX_CACHE_ENTRY_BYTES:
                self._cache.set(cache_key, cache_entry)
        return release_items, status, malformed, observed_records


def _safe_external_url(value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    if value != value.strip() or any(
        char == "\\" or char.isspace() or ord(char) < 32 or ord(char) == 127
        for char in value
    ):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None
        if parsed.netloc.endswith(":"):
            return None
        hostname = parsed.hostname
        if ":" in hostname:
            ipaddress.ip_address(hostname)
        else:
            labels = hostname.rstrip(".").split(".")
            if all(label.isdecimal() for label in labels):
                ipaddress.ip_address(hostname)
            ascii_host = hostname.rstrip(".").encode("idna").decode("ascii")
            labels = ascii_host.split(".")
            if (
                not ascii_host
                or len(ascii_host) > 253
                or any(
                    not label
                    or len(label) > 63
                    or label.startswith("-")
                    or label.endswith("-")
                    or not all(char.isalnum() or char == "-" for char in label)
                    for label in labels
                )
            ):
                return None
        _ = parsed.port
    except (ValueError, UnicodeError):
        return None
    return value


def _normalize_release(
    item: object, language: str, manga_id: str
) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    if "type" in item and item.get("type") != "chapter":
        return None
    try:
        release_id = str(UUID(item.get("id")))
    except (ValueError, TypeError, AttributeError):
        return None
    attributes = item.get("attributes")
    if not isinstance(attributes, dict):
        return None
    translated = attributes.get("translatedLanguage")
    if not isinstance(translated, str) or translated.lower() != language:
        return None
    raw_pages = attributes.get("pages")
    if not isinstance(raw_pages, int) or isinstance(raw_pages, bool) or raw_pages < 0:
        return None
    unavailable = attributes.get("isUnavailable")
    volume, volume_malformed = _volume_label(attributes.get("volume"))
    chapter, chapter_malformed = _label(attributes.get("chapter"))
    malformed = (
        volume_malformed
        or chapter_malformed
        or (unavailable is not None and not isinstance(unavailable, bool))
    )
    external_url = _safe_external_url(attributes.get("externalUrl"))
    if attributes.get("externalUrl") not in (None, "") and external_url is None:
        malformed = True
    group_id: str | None = None
    group_name: str | None = None
    relationships = item.get("relationships", [])
    try:
        canonical_manga_id = str(UUID(manga_id))
    except (ValueError, TypeError, AttributeError):
        canonical_manga_id = manga_id
    manga_owner_malformed = False
    manga_owner_ids: set[str] = set()
    if not isinstance(relationships, list):
        malformed = True
        relationships = []
    for relation in relationships:
        if not isinstance(relation, dict):
            malformed = True
            continue
        if relation.get("type") == "manga":
            try:
                manga_owner_ids.add(str(UUID(relation.get("id"))))
            except (ValueError, TypeError, AttributeError):
                manga_owner_malformed = True
            continue
        if relation.get("type") != "scanlation_group":
            continue
        try:
            group_id = str(UUID(relation.get("id")))
        except (ValueError, TypeError, AttributeError):
            malformed = True
            continue
        relation_attributes = relation.get("attributes")
        if isinstance(relation_attributes, dict):
            name = relation_attributes.get("name")
            group_name = name if isinstance(name, str) and name.strip() else None
    if manga_owner_malformed or any(
        owner_id != canonical_manga_id for owner_id in manga_owner_ids
    ):
        return None
    return {
        "id": release_id,
        "language": language,
        "volume": volume,
        "chapter": chapter,
        "pages": raw_pages,
        "isUnavailable": unavailable if isinstance(unavailable, bool) else None,
        "internalEligible": unavailable is not True
        and (unavailable is None or isinstance(unavailable, bool)),
        "externalUrl": external_url,
        "associationLabelsMalformed": volume_malformed or chapter_malformed,
        "scanlationGroupId": group_id,
        "scanlationGroupName": group_name,
        "malformed": malformed,
    }


def _associate_releases(
    entries: tuple[CatalogChapter, ...],
    aggregate_payload: object,
    releases: list[dict[str, Any]],
    language: str,
    feed_status: Literal["complete", "partial", "unknown"],
    malformed_count: int,
    observed_release_count: int,
) -> tuple[dict[str, ChapterReleaseAvailability], ChapterLanguageCoverage]:
    catalogs_by_id: dict[str, set[str]] = defaultdict(set)
    aggregate_seen_ids: set[str] = set()
    catalog_by_key = {entry.catalogKey: entry for entry in entries}
    by_chapter: dict[str, list[CatalogChapter]] = defaultdict(list)
    by_pair: dict[tuple[str | None, str], list[CatalogChapter]] = defaultdict(list)
    for entry in entries:
        if entry.chapter is None:
            continue
        by_chapter[entry.chapter].append(entry)
        by_pair[(entry.volume, entry.chapter)].append(entry)

    records, _, _, _ = _collect_records(aggregate_payload)
    records_by_pair: dict[tuple[str | None, str], list[_AggregateRecord]] = defaultdict(
        list
    )
    for record in records:
        aggregate_seen_ids.update(record.release_ids)
        if record.chapter is None:
            continue
        records_by_pair[(record.volume, record.chapter)].append(record)

    blocked_membership_ids: set[str] = set()
    blocked_catalog_keys: dict[str, set[str]] = defaultdict(set)
    for record in records:
        if not record.release_ids:
            continue
        candidates = (
            by_pair.get((record.volume, record.chapter), [])
            if record.chapter is not None
            else []
        )
        if record.contradictory or not record.membership_complete:
            blocked_membership_ids.update(record.release_ids)
            for release_id in record.release_ids:
                blocked_catalog_keys[release_id].update(
                    entry.catalogKey for entry in candidates
                )
            continue

        if not candidates and record.volume is None and record.chapter is not None:
            reconciled_candidates: list[CatalogChapter] = []
            record_ids = set(record.release_ids)
            for entry in by_chapter.get(record.chapter, []):
                if (
                    entry.volume is None
                    or entry.identityConfidence != "release_membership"
                ):
                    continue
                explicit_records = records_by_pair.get(
                    (entry.volume, record.chapter), []
                )
                explicit_sets = [set(item.release_ids) for item in explicit_records]
                explicit_union = set().union(*explicit_sets) if explicit_sets else set()
                all_complete = all(
                    item.membership_complete for item in explicit_records
                )
                disjoint = sum(map(len, explicit_sets)) == len(explicit_union)
                same_membership = bool(explicit_sets) and all(
                    membership == explicit_sets[0] for membership in explicit_sets
                )
                if (
                    all_complete
                    and (disjoint or same_membership)
                    and record_ids == explicit_union
                ):
                    reconciled_candidates.append(entry)
            candidates = reconciled_candidates

        if len(candidates) != 1:
            blocked_membership_ids.update(record.release_ids)
            for release_id in record.release_ids:
                blocked_catalog_keys[release_id].update(
                    entry.catalogKey for entry in candidates
                )
            continue
        for release_id in record.release_ids:
            catalogs_by_id[release_id].add(candidates[0].catalogKey)

    unique_releases: dict[str, dict[str, Any]] = {}
    conflicted_ids: set[str] = set()
    for release in releases:
        release_id = release["id"]
        previous = unique_releases.get(release_id)
        if previous is not None and previous != release:
            conflicted_ids.add(release_id)
        else:
            unique_releases[release_id] = release
    if conflicted_ids:
        feed_status = "partial"

    internal: dict[str, list[ChapterReleaseOption]] = defaultdict(list)
    external: dict[str, list[ChapterReleaseOption]] = defaultdict(list)
    matched_ids: set[str] = set()
    associated_catalog_keys: set[str] = set()
    uncertain_catalog_keys: set[str] = set()
    unmatched = 0
    for release_id in conflicted_ids:
        uncertain_catalog_keys.update(catalogs_by_id.get(release_id, set()))
        release = unique_releases[release_id]
        chapter = release.get("chapter")
        volume = release.get("volume")
        candidates = (
            by_pair.get((volume, chapter), [])
            if isinstance(chapter, str) and (volume is None or isinstance(volume, str))
            else []
        )
        if len(candidates) == 1:
            uncertain_catalog_keys.add(candidates[0].catalogKey)
    for release_id, release in unique_releases.items():
        catalog_keys = catalogs_by_id.get(release_id, set())
        if len(catalog_keys) > 1:
            uncertain_catalog_keys.update(catalog_keys)
            feed_status = "partial"
            unmatched += 1
            continue
        catalog_key = next(iter(catalog_keys), None)
        if catalog_key is not None:
            matched_entry = catalog_by_key[catalog_key]
            label_conflict = (
                release["chapter"] is not None
                and matched_entry.chapter is not None
                and release["chapter"] != matched_entry.chapter
            ) or (
                release["volume"] is not None
                and matched_entry.volume is not None
                and release["volume"] != matched_entry.volume
            )
            if label_conflict:
                uncertain_catalog_keys.add(catalog_key)
                unmatched += 1
                feed_status = "partial"
                continue
        if (
            catalog_key is None
            and release_id not in aggregate_seen_ids
            and release_id not in blocked_membership_ids
        ):
            chapter = release.get("chapter")
            volume = release.get("volume")
            candidates = (
                by_pair.get((volume, chapter), [])
                if isinstance(chapter, str)
                and (volume is None or isinstance(volume, str))
                else []
            )
            resolved_candidates = [
                entry
                for entry in candidates
                if entry.identityConfidence
                in {"aggregate_bucket", "release_membership"}
            ]
            if len(resolved_candidates) == 1 and not release.get(
                "associationLabelsMalformed", False
            ):
                catalog_key = resolved_candidates[0].catalogKey
        if (
            catalog_key is None
            or release_id in conflicted_ids
            or release_id in blocked_membership_ids
        ):
            if release_id in blocked_membership_ids:
                feed_status = "partial"
            uncertain_catalog_keys.update(blocked_catalog_keys.get(release_id, set()))
            if catalog_key is None and release.get("chapter") is not None:
                uncertain_catalog_keys.update(
                    entry.catalogKey
                    for entry in by_chapter.get(release["chapter"], [])
                    if release.get("volume") is None
                    or entry.volume is None
                    or entry.volume == release.get("volume")
                )
            unmatched += 1
            continue
        matched_ids.add(release_id)
        associated_catalog_keys.add(catalog_key)
        option_fields = {
            "releaseId": release_id,
            "language": language,
            "scanlationGroupId": release["scanlationGroupId"],
            "scanlationGroupName": release["scanlationGroupName"],
        }
        if release["pages"] > 0 and release["internalEligible"]:
            internal[catalog_key].append(
                ChapterReleaseOption(**option_fields, mode="internal")
            )
        if release["externalUrl"] is not None:
            external[catalog_key].append(
                ChapterReleaseOption(
                    **option_fields,
                    mode="external",
                    externalUrl=release["externalUrl"],
                )
            )

    availability: dict[str, ChapterReleaseAvailability] = {}
    for entry in entries:
        internal_options = sorted(
            internal[entry.catalogKey], key=lambda option: option.releaseId
        )
        external_options = sorted(
            external[entry.catalogKey], key=lambda option: option.releaseId
        )
        if internal_options or external_options:
            availability[entry.catalogKey] = ChapterReleaseAvailability(
                status="available",
                internalReleases=internal_options,
                externalReleases=external_options,
            )
        elif (
            entry.catalogKey not in uncertain_catalog_keys
            and feed_status == "complete"
            and (
                entry.catalogKey in associated_catalog_keys
                or entry.identityConfidence
                in {"aggregate_bucket", "release_membership"}
            )
        ):
            availability[entry.catalogKey] = ChapterReleaseAvailability(
                status="unavailable"
            )
        else:
            availability[entry.catalogKey] = ChapterReleaseAvailability(
                status="unknown"
            )

    coverage = ChapterLanguageCoverage(
        language=language,
        status=feed_status,
        observedReleaseCount=observed_release_count,
        uniqueReleaseCount=len(unique_releases),
        matchedReleaseCount=len(matched_ids),
        unmatchedReleaseCount=unmatched,
        malformedReleaseCount=malformed_count,
    )
    return availability, coverage
