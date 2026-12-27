"""Service for manga catalogue queries, union-scans, age gating, caching, and Jikan enrichment."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import unicodedata
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, cast

from pydantic import ValidationError

from app.core.age import can_access_content, can_access_demographic
from app.core.cache import SimpleCache
from app.core.config import settings
from app.core.manga_tags import GENRE_TAG_UUIDS
from app.models.manga import Manga
from app.services.jikan_mapper import map_jikan_detail
from app.services.manga_mapper import apply_statistics, map_mangadex_manga
from app.sources.jikan_client import JikanClient
from app.sources.mangadex_client import MangaDexClient

logger = logging.getLogger(__name__)
JIKAN_ENRICHMENT_TIMEOUT = 5.0
_MANGADEX_STATISTICS_FIELDS = frozenset(
    {"ratingAverage", "ratingBayesian", "ratingVotes", "follows"}
)


class MangaService:
    """Orchestrates manga catalogue queries, union-scans, age gating, caching, and Jikan enrichment."""

    def __init__(
        self,
        client: MangaDexClient,
        jikan: JikanClient,
        cache: SimpleCache,
        worker_client: MangaDexClient | None = None,
    ) -> None:
        """Initialise with MangaDex client, optional worker client for unspecified-demographic scans, Jikan client, and shared cache."""
        self._client = client
        self._worker_client = worker_client
        self._jikan = jikan
        self._cache = cache
        self._snapshots: dict[str, tuple[str, list[dict]]] = {}

    @staticmethod
    def _matches_demographic(manga: dict, demographics: list[str]) -> bool:
        """Return whether a mapped title belongs to the requested OR-union."""
        return (
            manga.get("demographic") is None and "unspecified" in demographics
        ) or manga.get("demographic") in demographics

    async def _map_and_filter(
        self, items: list[dict], user_age: int | None, skip_statistics: bool = False
    ) -> list[dict]:
        """Map MangaDex items and apply the existing age gates once."""
        result = [map_mangadex_manga(item) for item in items]
        if result and not skip_statistics:
            try:
                statistics = await self._client.get_statistics(
                    [manga["id"] for manga in result]
                )
                for manga in result:
                    apply_statistics(
                        manga, statistics.get("statistics", {}).get(manga["id"], {})
                    )
            except Exception:
                logger.warning("Failed to fetch manga statistics", exc_info=True)
        return self._filter_by_age(result, user_age)

    async def _scan_fetch(
        self,
        fetch: Callable[[int], Awaitable[dict]],
        max_offset: int,
        user_age: int | None,
    ) -> list[dict]:
        """Scan one demographic group and return all mapped items (no dedup).

        If the upstream call fails, logs a warning and returns whatever items
        were collected so far — one failed demographic does not block the
        entire union scan.
        """
        items: list[dict] = []
        offset = 0
        while True:
            try:
                payload = await fetch(offset)
            except Exception:
                logger.warning(
                    "Union scan fetch failed at offset %d — returning %d items",
                    offset,
                    len(items),
                    exc_info=True,
                )
                return items
            raw_items = payload.get("data", []) if isinstance(payload, dict) else []
            # ponytail: skip statistics during scan — full stats are fetched
            # later for the page the user actually requests.
            mapped = await self._map_and_filter(
                raw_items, user_age, skip_statistics=True
            )
            items.extend(mapped)
            offset += len(raw_items)
            if (
                not raw_items
                or offset >= payload.get("total", offset)
                or offset >= max_offset
            ):
                break
        return items

    async def _scan_union(
        self,
        fetches: list,
        demographics: list[str],
        user_age: int | None,
        order: str | None = None,
        max_offset: int = 100,
    ) -> list[dict]:
        """Build the complete authorized union before exposing its first page.

        Runs all demographic fetches in parallel (typically named + ``none``)
        and deduplicates by manga ID. Scans up to ``max_offset`` items per
        fetch (default 100 = 1 page) so the endpoint responds in < 2s even
        with broad demographic+content-rating filters.
        """
        all_fetch_results = await asyncio.gather(
            *[self._scan_fetch(fetch, max_offset, user_age) for fetch in fetches],
            return_exceptions=True,
        )

        merged: dict[str, dict] = {}
        for item_list in all_fetch_results:
            if isinstance(item_list, BaseException):
                logger.warning(
                    "Union scan fetch failed entirely — skipping its results",
                    exc_info=item_list,
                )
                continue
            for manga in item_list:
                if (
                    self._matches_demographic(manga, demographics)
                    and manga["id"] not in merged
                ):
                    merged[manga["id"]] = manga
        items = list(merged.values())
        if order:
            _order_fields = {
                "popular": ("popularity", True),
                "rating": ("score", True),
                "title": ("title", False),
                "latest": ("latestUploadedChapter", True),
            }
            entry = _order_fields.get(order)
            if entry:
                key, reverse = entry
                # latestUploadedChapter is a nullable string — use "" not 0
                # to avoid TypeError comparing int vs str in Python 3
                if key == "latestUploadedChapter":
                    items.sort(key=lambda m: m.get(key) or "", reverse=reverse)
                else:
                    items.sort(key=lambda m: m.get(key) or 0, reverse=reverse)
        return items

    @staticmethod
    def _snapshot_cache_key(snapshot_id: str) -> str:
        """Build the cache key for a union-scan snapshot by its UUID."""
        return f"manga:snapshot:{snapshot_id}"

    def _snapshot_page(
        self, items: list[dict], limit: int, offset: int, fingerprint: str
    ) -> dict:
        """Slice a page from the union-scan result and persist the full snapshot in the shared cache."""
        snapshot_id = uuid.uuid4().hex
        self._snapshots[snapshot_id] = (fingerprint, items)
        self._cache.set(self._snapshot_cache_key(snapshot_id), (fingerprint, items))
        page = items[offset : offset + limit]
        next_cursor = None
        if offset + len(page) < len(items):
            token = self._cursor_token(snapshot_id, offset + len(page), fingerprint)
            if token:
                next_cursor = token
        return {
            "data": page,
            "limit": limit,
            "offset": offset,
            "total": len(items),
            "has_more": offset + len(page) < len(items),
            "next_cursor": next_cursor,
        }

    @classmethod
    def _cursor_token(cls, snapshot_id: str, offset: int, fingerprint: str) -> str:
        """Sign a cursor token with HMAC-SHA256 for tamper-proof union-scan pagination."""
        secret = settings.cursor_secret
        if not secret:
            return ""
        payload = f"{snapshot_id}:{offset}:{fingerprint}".encode()
        signature = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        return f"{snapshot_id}:{offset}:{signature}"

    async def _cursor_page(self, cursor: str, limit: int, fingerprint: str) -> dict:
        """Read a verified page from a live snapshot without rescanning upstream."""
        try:
            snapshot_id, raw_offset, signature = cursor.rsplit(":", 2)
            offset = int(raw_offset)
            snapshot = self._cache.get(self._snapshot_cache_key(snapshot_id))
            if not isinstance(snapshot, tuple):
                snapshot = self._snapshots[snapshot_id]
            saved_fingerprint, items = snapshot
        except (KeyError, TypeError, ValueError):
            raise ValueError("Unknown snapshot cursor") from None
        if saved_fingerprint != fingerprint:
            raise ValueError("Snapshot cursor does not match this request")
        expected = self._cursor_token(snapshot_id, offset, fingerprint).rsplit(":", 1)[
            1
        ]
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Invalid snapshot cursor")
        page = items[offset : offset + limit]
        page = await self._fetch_statistics(page)
        next_offset = offset + len(page)
        has_more = next_offset < len(items)
        next_cursor = None
        if has_more:
            token = self._cursor_token(snapshot_id, next_offset, fingerprint)
            if token:
                next_cursor = token
        return {
            "data": page,
            "limit": limit,
            "offset": offset,
            "total": len(items),
            "has_more": has_more,
            "next_cursor": next_cursor,
        }

    @staticmethod
    def _age_allowed_content_ratings(user_age: int | None) -> list[str]:
        """Content ratings the user can access, so we only ask MangaDex for those."""
        if user_age is None or user_age < 16:
            return ["safe"]
        if user_age < 18:
            return ["safe", "suggestive"]
        return ["safe", "suggestive", "erotica", "pornographic"]

    def _filter_by_age(
        self, manga_list: list[dict], user_age: int | None
    ) -> list[dict]:
        """Remove manga the user cannot access based on demographic and content rating gates.

        Applies two gates:
        1. Demographic: titles without a publication demographic (doujinshi/self-published)
           are restricted to registered adults (18+), unless the content rating is already
           ``safe`` — in which case the demographic gate is skipped (#128).
        2. Content rating: standard age-tiered access (safe/suggestive/erotica/pornographic).
        """
        return [
            m
            for m in manga_list
            if can_access_demographic(
                m.get("demographic"), user_age, m.get("contentRating")
            )
            and can_access_content(m.get("contentRating"), user_age)
        ]

    @staticmethod
    def _content_rating_to_mangadex(content_rating: str | None) -> list[str]:
        """Map frontend aggregate content_rating to MangaDex content rating values.

        ``None`` and unknown values fall back to ``["safe"]`` — the most
        restrictive option — so the backend never broadens access on an
        unrecognised wire value.
        """
        mapping = {
            "safe": ["safe"],
            "suggestive": ["safe", "suggestive"],
            "all": ["safe", "suggestive", "erotica", "pornographic"],
        }
        if content_rating is None:
            return ["safe"]
        return mapping.get(content_rating, ["safe"])

    def _resolve_content_ratings(
        self, user_age: int | None, content_rating: str | None
    ) -> list[str]:
        """Determine the MangaDex content ratings to request, intersecting explicit preference with age gate.

        When the caller provides an explicit ``content_rating`` preference,
        use it — but always intersect with the age-allowed set so that
        a minor cannot escalate their access via the query parameter.
        When ``content_rating`` is ``None``, fall back to the age-based
        default.
        """
        age_allowed = self._age_allowed_content_ratings(user_age)

        if content_rating is None:
            return age_allowed

        explicit = self._content_rating_to_mangadex(content_rating)
        return [r for r in explicit if r in age_allowed]

    async def _fetch_statistics(self, items: list[dict]) -> list[dict]:
        """Fetch and merge statistics once for a final merged list."""
        if not items:
            return items
        try:
            manga_ids = [m["id"] for m in items]
            stats = await self._client.get_statistics(manga_ids)
            stats_dict = stats.get("statistics", {})
            for manga in items:
                apply_statistics(manga, stats_dict.get(manga["id"], {}))
        except Exception:
            logger.warning("Failed to fetch statistics for merged list", exc_info=True)
        return items

    async def search(
        self,
        query: str,
        limit: int = 10,
        offset: int = 0,
        user_age: int | None = None,
        content_rating: str | None = None,
        demographic: list[str] | None = None,
        cursor: str | None = None,
    ) -> dict:
        """Search manga by title query through MangaDex.

        Args:
            query: Title search string.
            limit: Max results per page (default 10, max 100).
            offset: Pagination offset (default 0).
            user_age: Authenticated user age for content gating, or ``None`` for guests.
            content_rating: Explicit content rating override (safe/suggestive/all).
            demographic: Demographic filter list. Use ``["unspecified"]`` to
                include titles without a demographic (requires 18+).
            cursor: Cursor token for union-scan pagination.

        Returns:
            Paginated result dict with ``data``, ``limit``, ``offset``,
            ``total``, ``has_more``, and optionally ``next_cursor``.

        """
        if demographic and "unspecified" in demographic:
            fingerprint = (
                f"search:{query}:{user_age}:{content_rating}:{sorted(demographic)}"
            )
            if cursor is not None:
                return await self._cursor_page(cursor, limit, fingerprint)
            named = [d for d in demographic if d != "unspecified"]
            fetches: list = []
            if named:
                fetches.append(
                    lambda page_offset: self._client.search_manga(
                        query=query,
                        limit=100,
                        offset=page_offset,
                        content_ratings=self._resolve_content_ratings(
                            user_age, content_rating
                        ),
                        demographic=named,
                    )
                )
            worker = self._worker_client or self._client
            fetches.append(
                lambda page_offset: worker.search_manga(
                    query=query,
                    limit=100,
                    offset=page_offset,
                    content_ratings=self._resolve_content_ratings(
                        user_age, content_rating
                    ),
                    demographic=["none"],
                )
            )
            items = await self._scan_union(
                fetches,
                demographic,
                user_age,
            )
            result = self._snapshot_page(items, limit, offset, fingerprint)
            result["data"] = await self._fetch_statistics(result["data"])
            return result
        if cursor is not None:
            raise ValueError("Cursor does not match this request")
        cr_key = content_rating or "default"
        age_key = "none" if user_age is None else str(user_age)
        demo_key = ":".join(sorted(demographic)) if demographic else "none"
        cache_key = (
            f"search:{query}:{limit}:{offset}:age:{age_key}:cr:{cr_key}:demo:{demo_key}"
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cast("dict", cached)

        search_kwargs = {
            "query": query,
            "limit": limit,
            "offset": offset,
            "content_ratings": self._resolve_content_ratings(user_age, content_rating),
        }
        if demographic is not None:
            search_kwargs["demographic"] = demographic
        payload = await self._client.search_manga(**search_kwargs)
        items = payload.get("data", []) if isinstance(payload, dict) else []
        mapped: list[dict] = [map_mangadex_manga(item) for item in items]

        # Fetch statistics (ratings/scores) for search results
        if mapped:
            try:
                manga_ids = [m["id"] for m in mapped]
                stats_payload = await self._client.get_statistics(manga_ids)
                stats_dict = stats_payload.get("statistics", {})
                for manga in mapped:
                    manga_stats = stats_dict.get(manga["id"], {})
                    apply_statistics(manga, manga_stats)
            except Exception:
                logger.warning(
                    "Failed to fetch statistics for search results, continuing without ratings",
                    exc_info=True,
                )

        filtered = self._filter_by_age(mapped, user_age)

        response = {
            "data": filtered,
            "limit": limit,
            "offset": offset,
            "total": len(filtered),
        }

        self._cache.set(cache_key, response)
        return response

    async def list_manga(
        self,
        limit: int = 20,
        offset: int = 0,
        title: str | None = None,
        demographic: list[str] | None = None,
        status: str | None = None,
        order: str | None = None,
        genre: str | None = None,
        user_age: int | None = None,
        content_rating: str | None = None,
        cursor: str | None = None,
    ) -> dict:
        """List manga from the MangaDex catalogue with filters.

        Supports demographic union scans (named + ``unspecified``) via
        cursor-based pagination. Sorts by ``popular``, ``rating``,
        ``title``, or ``latest`` (uploaded chapter).

        Args:
            limit: Results per page (default 20).
            offset: Pagination offset (default 0).
            title: Filter by title substring.
            demographic: Demographic filter list.
            status: Publication status filter.
            order: Sort order key.
            genre: Genre tag filter.
            user_age: User age for content gating.
            content_rating: Content rating override.
            cursor: Cursor token for union pagination.

        Returns:
            Paginated result dict.

        """
        included_tags: list[str] | None = None
        if demographic and "unspecified" in demographic:
            fingerprint = f"list:{title}:{status}:{order}:{genre}:{user_age}:{content_rating}:{sorted(demographic)}"
            if cursor is not None:
                return await self._cursor_page(cursor, limit, fingerprint)
            if genre:
                tag_uuid = GENRE_TAG_UUIDS.get(genre.lower())
                if tag_uuid:
                    included_tags = [tag_uuid]
            named = [d for d in demographic if d != "unspecified"]
            fetches: list = []
            if named:
                fetches.append(
                    lambda page_offset: self._client.list_manga(
                        limit=100,
                        offset=page_offset,
                        title=title,
                        demographic=named,
                        status=status,
                        order=order,
                        included_tags=included_tags,
                        content_ratings=self._resolve_content_ratings(
                            user_age, content_rating
                        ),
                    )
                )
            worker = self._worker_client or self._client
            fetches.append(
                lambda page_offset: worker.list_manga(
                    limit=100,
                    offset=page_offset,
                    title=title,
                    demographic=["none"],
                    status=status,
                    order=order,
                    included_tags=included_tags,
                    content_ratings=self._resolve_content_ratings(
                        user_age, content_rating
                    ),
                )
            )
            items = await self._scan_union(
                fetches,
                demographic,
                user_age,
                order=order,
            )
            # ponytail: popular/rating need full stats for correct global sort
            if order in ("popular", "rating"):
                items = await self._fetch_statistics(items)
                key = "popularity" if order == "popular" else "score"
                items.sort(key=lambda m: m.get(key, 0) or 0, reverse=True)
                result = self._snapshot_page(items, limit, offset, fingerprint)
            else:
                result = self._snapshot_page(items, limit, offset, fingerprint)
                result["data"] = await self._fetch_statistics(result["data"])
            return result
        if cursor is not None:
            raise ValueError("Cursor does not match this request")
        cr_key = content_rating or "default"
        age_key = "none" if user_age is None else str(user_age)
        demo_key = ":".join(sorted(demographic)) if demographic else "none"
        cache_key = (
            f"manga:list:{limit}:{offset}:{title}:{demo_key}:"
            f"{status}:{order}:{genre}:age:{age_key}:cr:{cr_key}"
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cast("dict", cached)

        # Resolve genre name to MangaDex tag UUID
        if genre:
            tag_uuid = GENRE_TAG_UUIDS.get(genre.lower())
            if tag_uuid:
                included_tags = [tag_uuid]

        payload = await self._client.list_manga(
            limit=limit,
            offset=offset,
            title=title,
            demographic=demographic,
            status=status,
            order=order,
            included_tags=included_tags,
            content_ratings=self._resolve_content_ratings(user_age, content_rating),
        )

        items = payload.get("data", [])

        mapped: list[dict] = [map_mangadex_manga(item) for item in items]

        # Always fetch statistics to get rating for all manga lists
        if mapped:
            try:
                manga_ids = [m["id"] for m in mapped]
                stats_payload = await self._client.get_statistics(manga_ids)
                stats_dict = stats_payload.get("statistics", {})

                # Apply statistics to each manga
                for manga in mapped:
                    manga_stats = stats_dict.get(manga["id"], {})
                    apply_statistics(manga, manga_stats)
            except Exception:
                logger.warning(
                    "Failed to fetch statistics for manga list, continuing without ratings",
                    exc_info=True,
                )

        filtered = self._filter_by_age(mapped, user_age)

        response = {
            "data": filtered,
            "limit": limit,
            "offset": offset,
            "total": len(filtered),
        }

        self._cache.set(cache_key, response)
        return response

    async def get_by_id(
        self,
        manga_id: str,
        user_age: int | None = None,
        skip_age_filter: bool = False,
        language: str | None = None,
        skip_enrichment: bool = False,
    ) -> dict | None:
        """Get a single manga by MangaDex ID with optional Jikan enrichment.

        Results are cached for the configured TTL. Age gating is applied
        on every read so a prior ``skip_age_filter`` call cannot poison
        the shared cache.

        Args:
            manga_id: MangaDex UUID.
            user_age: User age for content/demographic gating.
            skip_age_filter: Bypass age checks (internal use only).
            language: Language code for title/description resolution.
            skip_enrichment: Return essential MangaDex metadata without awaiting Jikan.

        Returns:
            Mapped manga dict, or ``None`` if age-restricted or not found.

        """
        lang_suffix = f":{language}" if language else ""
        base_cache_key = f"manga:base:{manga_id}{lang_suffix}"
        enriched_cache_key = f"manga:enriched:{manga_id}{lang_suffix}"
        cached_base = self._cache.get(base_cache_key)
        base: dict[str, Any] | None = None
        if cached_base is not None:
            try:
                base = self._validated_manga_data(cast("dict[str, Any]", cached_base))
            except ValidationError:
                logger.warning(
                    "Cached MangaDex metadata failed response validation for %s; refreshing",
                    manga_id,
                )

        if base is None:
            payload = await self._client.get_manga(manga_id)
            item = payload.get("data")
            if not item:
                return None

            try:
                base = self._validated_manga_data(
                    map_mangadex_manga(item, language=language)
                )
            except ValidationError:
                logger.warning(
                    "MangaDex metadata failed response validation for %s",
                    manga_id,
                )
                return None
            mapped_base = dict(base)

            # Statistics belong to the MangaDex base record and are shared
            # across enrichment modes.
            try:
                stats = await self._client.get_manga_statistics(manga_id)
                stats_dict = (stats or {}).get("statistics", {})
                entry_stats = stats_dict.get(manga_id, {})
                if entry_stats:
                    apply_statistics(base, entry_stats)
            except Exception:
                logger.warning("Failed to fetch manga statistics for %s", manga_id)

            try:
                base = self._validated_manga_data(base)
            except ValidationError:
                logger.warning(
                    "MangaDex statistics failed response validation for %s; ignoring them",
                    manga_id,
                )
                base = mapped_base

            self._cache.set(base_cache_key, base)

        # Authorization always uses MangaDex's base values. Optional provider
        # metadata must never change whether a caller can access a manga.
        if not skip_age_filter and not self._can_access_manga(base, user_age):
            return None

        if skip_enrichment or not settings.enable_jikan_enrichment:
            return dict(base)

        base_fingerprint = self._base_fingerprint(base)
        cached_enrichment = self._cache.get(enriched_cache_key)
        if isinstance(cached_enrichment, dict):
            cached_fingerprint = cached_enrichment.get("base_fingerprint")
            cached_fields = cached_enrichment.get("fields")
            if cached_fingerprint == base_fingerprint and isinstance(
                cached_fields, dict
            ):
                cached_result = dict(base)
                cached_result.update(cached_fields)
                try:
                    return self._validated_manga_data(cached_result)
                except ValidationError:
                    logger.warning(
                        "Cached enrichment failed response validation for %s; refreshing",
                        manga_id,
                    )

        result = dict(base)
        try:
            jikan_data: dict[str, Any] | None = None
            mal_id = base.get("malId")
            if mal_id is not None:
                jikan_payload = await asyncio.wait_for(
                    self._jikan.get_manga_by_id(mal_id),
                    timeout=JIKAN_ENRICHMENT_TIMEOUT,
                )
                provider_manga = (
                    jikan_payload.get("data")
                    if isinstance(jikan_payload, dict)
                    else None
                )
                if not isinstance(provider_manga, dict):
                    raise ValueError("Invalid Jikan manga response")
                if provider_manga.get("mal_id") != mal_id:
                    raise ValueError("Jikan manga ID did not match")
                jikan_data = map_jikan_detail({"data": provider_manga})
            else:
                jikan_payload = await asyncio.wait_for(
                    self._jikan.search_manga(base["title"]),
                    timeout=JIKAN_ENRICHMENT_TIMEOUT,
                )
                search_data = (
                    jikan_payload.get("data")
                    if isinstance(jikan_payload, dict)
                    else None
                )
                if not isinstance(search_data, list) or not all(
                    isinstance(candidate, dict) for candidate in search_data
                ):
                    raise ValueError("Invalid Jikan search response")
                matching = [
                    candidate
                    for candidate in search_data
                    if self._titles_match(base["title"], candidate)
                ]
                if len(search_data) == 1 and len(matching) == 1:
                    provider_manga = search_data[0]
                    provider_mal_id = provider_manga.get("mal_id")
                    if isinstance(provider_mal_id, int) and not isinstance(
                        provider_mal_id, bool
                    ):
                        jikan_data = map_jikan_detail({"data": provider_manga})

            if jikan_data is not None:
                provider_candidate = dict(base)
                for key, value in jikan_data.items():
                    if (
                        key not in {"contentRating", "demographic"}
                        and key not in _MANGADEX_STATISTICS_FIELDS
                    ):
                        provider_candidate[key] = value
                validated_provider = self._validated_manga_data(provider_candidate)

                enrichment_fields: dict[str, Any] = {}
                for key, value in jikan_data.items():
                    # MangaDex owns the fields used for content-access decisions.
                    if (
                        key not in {"contentRating", "demographic"}
                        and key not in _MANGADEX_STATISTICS_FIELDS
                        and base.get(key) in (None, [], "")
                        and value not in (None, [], "")
                    ):
                        validated_value = validated_provider.get(key, value)
                        result[key] = validated_value
                        enrichment_fields[key] = validated_value

                result = self._validated_manga_data(result)
                self._cache.set(
                    enriched_cache_key,
                    {
                        "base_fingerprint": base_fingerprint,
                        "fields": enrichment_fields,
                    },
                )
        except ValidationError:
            logger.warning(
                "Optional Jikan enrichment returned invalid metadata for %s; using base data",
                manga_id,
            )
        except Exception:
            logger.warning(
                "Optional Jikan enrichment failed for manga %s; returning base metadata",
                manga_id,
            )

        return result

    @staticmethod
    def _can_access_manga(manga: dict[str, Any], user_age: int | None) -> bool:
        """Apply access policy exclusively to MangaDex-owned authorization fields."""
        rating = manga.get("contentRating")
        return (
            (user_age is not None or rating == "safe")
            and can_access_content(rating, user_age)
            and can_access_demographic(manga.get("demographic"), user_age, rating)
        )

    @staticmethod
    def _validated_manga_data(manga_data: dict[str, Any]) -> dict[str, Any]:
        """Return contract-normalized Manga fields while preserving internal extras."""
        validated = Manga.model_validate(manga_data)
        normalized = dict(manga_data)
        normalized.update(validated.model_dump(exclude_unset=True))
        return normalized

    @staticmethod
    def _base_fingerprint(manga: dict[str, Any]) -> str:
        """Identify the current Manga response-contract fields for cache binding."""
        validated = Manga.model_validate(manga)
        canonical = json.dumps(
            validated.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _titles_match(mangadex_title: str, candidate: dict[str, Any]) -> bool:
        """Require an exact normalized title match before associating search data."""

        def normalize(value: object) -> str:
            if not isinstance(value, str):
                return ""
            normalized = unicodedata.normalize("NFKC", value).casefold()
            return "".join(character for character in normalized if character.isalnum())

        target = normalize(mangadex_title)
        titles = [candidate.get("title"), candidate.get("title_english")]
        aliases = candidate.get("titles")
        if isinstance(aliases, list):
            titles.extend(
                alias.get("title") for alias in aliases if isinstance(alias, dict)
            )
        matches = {normalize(title) for title in titles if normalize(title)}
        return bool(target and target in matches)
