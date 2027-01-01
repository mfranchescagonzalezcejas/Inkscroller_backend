"""Service for fetching and caching MangaDex chapter data."""

import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime

from app.core.age import CONTENT_AGE_LIMITS, can_access_content, can_access_demographic
from app.core.cache import SimpleCache
from app.services.chapter_mapper import map_mangadex_chapter
from app.services.manga_mapper import COVER_BASE_URL
from app.sources.mangadex_client import MangaDexClient


class ChapterService:
    """Fetches and caches chapter data from MangaDex, including home-page latest chapters."""

    def __init__(self, client: MangaDexClient, cache: SimpleCache):
        """Initialise with a MangaDex client and a shared cache instance."""
        self._client = client
        self._cache = cache

    async def get_manga_id_for_chapter(self, chapter_id: str) -> str | None:
        """Resolve the manga ID that owns a given chapter.

        Uses a dedicated cache key so repeated lookups for the same
        chapter (e.g. page loads) are served from cache.
        """
        cache_key = f"chapter-manga:{chapter_id}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        payload = await self._client.get_chapter(chapter_id)
        data = payload.get("data", {})
        rels = data.get("relationships", [])
        manga_rel = next((r for r in rels if r.get("type") == "manga"), None)
        manga_id = manga_rel.get("id") if manga_rel else None

        if manga_id:
            self._cache.set(cache_key, manga_id)

        return manga_id

    async def get_chapters(
        self,
        manga_id: str,
        language: str | None = "en",
    ) -> list[dict]:
        """Return the chapter list for a manga, filtered to readable/external entries."""
        cache_key = f"chapters:{manga_id}:{language}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        items: list[dict] = []
        offset = 0
        while True:
            payload = await self._client.get_chapters(
                manga_id=manga_id,
                language=language,
                limit=100,
                offset=offset,
            )
            page_items = payload.get("data", [])
            items.extend(page_items)
            if not page_items or offset + 100 >= payload.get("total", len(items)):
                break
            offset += 100

        result = [
            map_mangadex_chapter(item)
            for item in items
            if (
                item.get("attributes", {}).get("pages", 0) > 0
                or item.get("attributes", {}).get("externalUrl") is not None
            )
        ]

        self._cache.set(cache_key, result)
        return result

    async def get_available_languages(self, manga_id: str) -> list[str]:
        """Return sorted unique languages that have at least one readable or external chapter.

        Paginates all pages (limit=100) without language filter so no
        language is missed. Cached under ``chapters:languages:{manga_id}``.
        Only includes languages whose chapters pass the same eligibility
        filter as ``get_chapters`` (pages > 0 or externalUrl).
        """
        cache_key = f"chapters:languages:{manga_id}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        items: list[dict] = []
        offset = 0
        while True:
            payload = await self._client.get_chapters(
                manga_id=manga_id,
                language=None,
                limit=100,
                offset=offset,
            )
            page_items = payload.get("data", [])
            items.extend(page_items)
            if not page_items or offset + 100 >= payload.get("total", len(items)):
                break
            offset += 100

        languages = {
            item.get("attributes", {}).get("translatedLanguage")
            for item in items
            if (
                item.get("attributes", {}).get("pages", 0) > 0
                or item.get("attributes", {}).get("externalUrl") is not None
            )
            and item.get("attributes", {}).get("translatedLanguage")
        }
        result = sorted(languages)
        self._cache.set(cache_key, result)
        return result

    async def get_latest_home_chapters(
        self,
        language: str = "en",
        limit: int = 10,
        user_age: int | None = None,
        effective_content_ratings: Iterable[str] | None = None,
        policy_scope: str | None = None,
    ) -> list[dict]:
        """Return the latest chapters for the home feed, deduplicated (max 2 per manga)."""
        if effective_content_ratings is None:
            allowed_ratings = frozenset(
                rating
                for rating in CONTENT_AGE_LIMITS
                if can_access_content(rating, user_age)
            )
            resolved_scope = f"age-only:{self._age_tier(user_age)}"
        else:
            allowed_ratings = frozenset(
                rating
                for rating in effective_content_ratings
                if isinstance(rating, str) and rating in CONTENT_AGE_LIMITS
            )
            if not allowed_ratings:
                allowed_ratings = frozenset({"safe"})
            resolved_scope = policy_scope or "resolved-policy"

        cache_dimensions = {
            "version": "home-latest-policy-v5",
            "language": language,
            "limit": limit,
            "age_tier": self._age_tier(user_age),
            "policy_scope": resolved_scope,
            "ratings": sorted(allowed_ratings),
        }
        cache_digest = hashlib.sha256(
            json.dumps(cache_dimensions, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        cache_key = f"chapters:latest:home:v5:{cache_digest}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        fetch_limit = min(max(limit * 5, 50), 100)
        payload = await self._client.get_latest_chapters(
            language=language,
            limit=fetch_limit,
        )
        chapter_items = payload.get("data", [])

        # Keep only readable/external entries to match reader behavior.
        chapter_items = [
            item
            for item in chapter_items
            if (
                item.get("attributes", {}).get("pages", 0) > 0
                or item.get("attributes", {}).get("externalUrl") is not None
            )
        ]

        # Filter out future-dated chapters from upstream.
        now_utc = datetime.now(UTC)
        chapter_items = [
            item
            for item in chapter_items
            if _chapter_publish_at(item) is None or _chapter_publish_at(item) <= now_utc
        ]

        manga_ids: list[str] = []
        chapter_to_manga: dict[str, str] = {}
        for item in chapter_items:
            chapter_id = item.get("id")
            rels = item.get("relationships", [])
            manga_rel = next((r for r in rels if r.get("type") == "manga"), None)
            manga_id = manga_rel.get("id") if manga_rel else None
            if chapter_id and manga_id:
                chapter_to_manga[chapter_id] = manga_id
                if manga_id not in manga_ids:
                    manga_ids.append(manga_id)

        manga_payload = await self._client.get_manga_list_by_ids(manga_ids)
        manga_items = manga_payload.get("data", [])

        manga_map: dict[str, dict] = {}
        for manga in manga_items:
            if not isinstance(manga, dict):
                continue
            manga_id = manga.get("id")
            attributes = manga.get("attributes")
            if not isinstance(attributes, dict):
                continue
            demographic = attributes.get("publicationDemographic")
            if demographic == "none":
                demographic = None
            content_rating = attributes.get("contentRating")
            if (
                not isinstance(content_rating, str)
                or content_rating not in CONTENT_AGE_LIMITS
                or content_rating not in allowed_ratings
            ):
                continue
            if not (
                can_access_demographic(demographic, user_age, content_rating)
                and can_access_content(content_rating, user_age)
            ):
                continue
            titles = attributes.get("title", {})
            title = titles.get("en") or next(iter(titles.values()), "Unknown")

            cover_file = None
            for rel in manga.get("relationships", []):
                if rel.get("type") == "cover_art":
                    cover_file = rel.get("attributes", {}).get("fileName")
                    break

            cover_url = (
                f"{COVER_BASE_URL}/{manga_id}/{cover_file}.256.jpg"
                if cover_file
                else None
            )

            if manga_id:
                manga_map[manga_id] = {
                    "title": title,
                    "coverUrl": cover_url,
                    "contentRating": content_rating,
                }

        raw_result: list[dict] = []
        for chapter_item in chapter_items:
            chapter_base = map_mangadex_chapter(chapter_item)
            chapter_id = chapter_base.get("id")
            if not chapter_id:
                continue

            manga_id = chapter_to_manga.get(chapter_id)
            if not manga_id:
                continue

            manga_info = manga_map.get(manga_id)
            if not manga_info:
                continue

            raw_result.append(
                {
                    "chapterId": chapter_id,
                    "mangaId": manga_id,
                    "mangaTitle": manga_info["title"],
                    "mangaCoverUrl": manga_info["coverUrl"],
                    "contentRating": manga_info["contentRating"],
                    "chapterNumber": chapter_base.get("number"),
                    "chapterTitle": chapter_base.get("title"),
                    "scanlation_group": chapter_base.get("scanlation_group"),
                    "publishAt": chapter_base.get("date"),
                    "readable": chapter_base.get("readable", False),
                    "external": chapter_base.get("external", False),
                }
            )

        # Cap repeated entries per manga to preserve variety in Home feed.
        max_per_manga = 2
        deduped: list[dict] = []
        per_manga_count: dict[str, int] = {}

        for item in raw_result:
            manga_id = item.get("mangaId")
            if not manga_id:
                continue

            current = per_manga_count.get(manga_id, 0)
            if current >= max_per_manga:
                continue

            deduped.append(item)
            per_manga_count[manga_id] = current + 1

            if len(deduped) >= limit:
                break

        self._cache.set(cache_key, deduped)
        return deduped

    @staticmethod
    def _age_tier(user_age: int | None) -> str:
        """Return only a non-identifying tier used by demographic authorization."""
        if user_age is None:
            return "unknown"
        if user_age < 16:
            return "under-16"
        if user_age < 18:
            return "16-17"
        return "adult"


def _chapter_publish_at(item: dict) -> datetime | None:
    """Extract and parse the ``publishAt`` datetime from a raw MangaDex chapter item."""
    value = item.get("attributes", {}).get("publishAt")
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
