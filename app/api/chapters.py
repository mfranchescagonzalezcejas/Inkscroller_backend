"""Chapter and chapter-page route handlers with age-gated access."""

from typing import cast

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.age import CONTENT_AGE_LIMITS, can_access_content, can_access_demographic
from app.core.dependencies import (
    get_chapter_catalog_service,
    get_chapter_pages_service,
    get_chapter_service,
    get_manga_service,
    get_user_age,
    get_user_language,
    get_latest_chapters_policy,
)
from app.models.chapter_catalog import (
    ChapterCatalogResponse,
    RelatedMangaWorksResponse,
)
from app.models.chapter import Chapter, ChapterLanguagesResponse
from app.models.home_chapter import HomeChapter
from app.services.chapter_pages_service import ChapterPagesService
from app.services.chapter_catalog_service import (
    ChapterCatalogService,
    RelatedMangaSourceAccessError,
)
from app.services.chapter_service import ChapterService
from app.services.latest_chapters_policy import LatestChaptersPolicy
from app.services.manga_service import MangaService

router = APIRouter(prefix="/chapters", tags=["Chapters"])


@router.get("/latest", response_model=list[HomeChapter])
async def get_latest_home_chapters(
    limit: int = 10,
    lang: str = "en",
    chapter_service: ChapterService = Depends(get_chapter_service),
    policy: LatestChaptersPolicy = Depends(get_latest_chapters_policy),
) -> list[HomeChapter]:
    """Return the latest chapters across all manga for the home feed."""
    return cast(
        "list[HomeChapter]",
        await chapter_service.get_latest_home_chapters(
            language=lang,
            limit=limit,
            user_age=policy.user_age,
            effective_content_ratings=policy.allowed_content_ratings,
            policy_scope=policy.cache_scope,
        ),
    )


async def _require_manga_access(
    manga_id: str,
    manga_service: MangaService,
    user_age: int | None,
) -> dict:
    """Resolve manga and enforce age gate, returning the accessible manga.

    Raises HTTPException 403 or 404 for denied or unknown manga.
    """
    manga = await manga_service.get_by_id(
        manga_id, user_age=user_age, skip_enrichment=True
    )
    if manga is None:
        full_manga = await manga_service.get_by_id(
            manga_id, skip_age_filter=True, skip_enrichment=True
        )
        if full_manga is None:
            raise HTTPException(status_code=404, detail="Manga not found")

        if not can_access_content(
            cast("str | None", full_manga.get("contentRating")), user_age
        ):
            rating = cast("str | None", full_manga.get("contentRating"))
            min_age = CONTENT_AGE_LIMITS.get(rating) if rating is not None else None
            raise HTTPException(
                status_code=403,
                detail=(
                    f"This content is age-restricted (requires {min_age}+)"
                    if min_age is not None
                    else "This content has an unrecognized rating and cannot be accessed"
                ),
            )

        if not can_access_demographic(
            full_manga.get("demographic"),
            user_age,
            full_manga.get("contentRating"),
        ):
            raise HTTPException(
                status_code=403,
                detail="This manga is age-restricted due to its demographic content",
            )

        raise HTTPException(status_code=404, detail="Manga not found")
    return manga


@router.get("/manga/{manga_id}", response_model=list[Chapter])
async def get_manga_chapters(
    manga_id: str,
    language: str = Depends(get_user_language),
    chapter_service: ChapterService = Depends(get_chapter_service),
    manga_service: MangaService = Depends(get_manga_service),
    user_age: int | None = Depends(get_user_age),
) -> list[Chapter]:
    """Return the chapter list for a manga, gated by the caller's age."""
    await _require_manga_access(manga_id, manga_service, user_age)
    chapters = await chapter_service.get_chapters(manga_id, language=language)
    return cast("list[Chapter]", chapters)


@router.get("/manga/{manga_id}/languages", response_model=ChapterLanguagesResponse)
async def get_manga_chapter_languages(
    manga_id: str,
    preferred_lang: str | None = Query(None),
    chapter_service: ChapterService = Depends(get_chapter_service),
    manga_service: MangaService = Depends(get_manga_service),
    user_age: int | None = Depends(get_user_age),
    resolved_lang: str = Depends(get_user_language),
) -> ChapterLanguagesResponse:
    """Discover available languages and return chapters in the best match.

    ``preferred_lang`` is the frontend-driven language preference. When
    omitted, ``get_user_language`` resolves from the user's saved preferences
    (or defaults to ``"en"`` for guests). Returns available languages, the
    matched language code, and chapters in that matched language — all in
    one call so the frontend doesn't need a second round-trip.
    """
    await _require_manga_access(manga_id, manga_service, user_age)
    available = await chapter_service.get_available_languages(manga_id)

    lang = preferred_lang.strip() if preferred_lang else resolved_lang
    matched = _match_language(lang, available)
    chapters = cast(
        "list[Chapter]",
        await chapter_service.get_chapters(manga_id, language=matched),
    )

    return ChapterLanguagesResponse(
        available=available,
        matched=matched,
        chapters=chapters,
    )


@router.get("/manga/{manga_id}/catalog", response_model=ChapterCatalogResponse)
async def get_manga_chapter_catalog(
    manga_id: UUID,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    language: str | None = Query(None),
    catalog_service: ChapterCatalogService = Depends(get_chapter_catalog_service),
    manga_service: MangaService = Depends(get_manga_service),
    user_age: int | None = Depends(get_user_age),
) -> ChapterCatalogResponse:
    """Return the global MangaDex chapter catalog after per-request age checks."""
    manga = await _require_manga_access(str(manga_id), manga_service, user_age)
    normalized_language: str | None = None
    if language is not None:
        normalized_language = language.strip().replace("_", "-").lower()
        if not normalized_language or not _is_valid_language_code(normalized_language):
            raise HTTPException(status_code=422, detail="Invalid language code")
    return await catalog_service.get_catalog(
        str(manga_id),
        {
            "lastChapter": manga.get("lastChapter"),
            "lastVolume": manga.get("lastVolume"),
            "chapterNumbersResetOnNewVolume": manga.get(
                "chapterNumbersResetOnNewVolume"
            ),
        },
        limit=limit,
        offset=offset,
        language=normalized_language,
    )


@router.get("/manga/{manga_id}/related-works", response_model=RelatedMangaWorksResponse)
async def get_manga_related_works(
    manga_id: UUID,
    catalog_service: ChapterCatalogService = Depends(get_chapter_catalog_service),
    user_age: int | None = Depends(get_user_age),
) -> RelatedMangaWorksResponse:
    """Return only currently authorized MangaDex related works."""
    try:
        return await catalog_service.get_related_works(str(manga_id), user_age)
    except RelatedMangaSourceAccessError as error:
        if error.status_code == 403:
            raise HTTPException(
                status_code=403,
                detail="This manga is age-restricted",
            ) from error
        raise HTTPException(status_code=404, detail="Manga not found") from error


def _is_valid_language_code(language: str) -> bool:
    """Accept a base ISO-style language subtag with optional region/script tags."""
    parts = language.split("-")
    return (
        2 <= len(parts[0]) <= 3
        and parts[0].isascii()
        and parts[0].isalpha()
        and len(parts) <= 3
        and all(
            part.isascii() and part.isalnum() and 2 <= len(part) <= 8
            for part in parts[1:]
        )
    )


def _match_language(preferred: str, available: list[str]) -> str:
    """Resolve the best language match from available options.

    1. Exact match → use it.
    2. Regional variant match (e.g. ``es`` → ``es-la``, ``pt-br`` → ``pt``).
    3. No match → first available element, or fall back to preferred.
    """
    if not available:
        return preferred

    # Normalize underscores to hyphens (pt_BR → pt-br)
    preferred = preferred.replace("_", "-")
    preferred_lower = preferred.lower()

    # Exact match
    if preferred_lower in available:
        return preferred_lower

    # preferred is a short code → match regional variant (es → es-la)
    for lang in available:
        if lang.startswith(preferred_lower + "-"):
            return lang

    # preferred is a regional code → match base language (pt-br → pt)
    base = preferred_lower.split("-")[0]
    if base != preferred_lower and base in available:
        return base

    # Fallback to first available
    return available[0]


@router.get("/{chapter_id}/pages")
async def get_chapter_pages(
    chapter_id: str,
    pages_service: ChapterPagesService = Depends(get_chapter_pages_service),
    chapter_service: ChapterService = Depends(get_chapter_service),
    manga_service: MangaService = Depends(get_manga_service),
    user_age: int | None = Depends(get_user_age),
) -> dict:
    """Return MangaDex@Home page image URLs for a chapter, gated by age.

    Resolves the manga from the chapter to check age restrictions
    before returning page URLs.
    """
    chapter_id = chapter_id.strip()

    # Check age restriction by resolving the manga for this chapter
    manga_id = await chapter_service.get_manga_id_for_chapter(chapter_id)
    if not manga_id:
        raise HTTPException(status_code=404, detail="Chapter not found")

    await _require_manga_access(manga_id, manga_service, user_age)
    return await pages_service.get_pages(chapter_id)
