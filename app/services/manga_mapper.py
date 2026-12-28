"""Map raw MangaDex manga API items to internal dict format and apply statistics."""

from __future__ import annotations

import math
import re
from numbers import Real
from typing import Any
from urllib.parse import urlsplit

COVER_BASE_URL = "https://uploads.mangadex.org/covers"

# Type mapping from MangaDex originalLanguage values
_ORIGINAL_LANGUAGE_TO_TYPE: dict[str, str] = {
    "ja": "manga",
    "ko": "manhwa",
    "zh": "manhua",
    "zh-hk": "manhua",
}

# MangaDex link enums mix provider IDs, slugs/ASINs, and direct URLs.
_NUMERIC_MANGADEX_LINK_FIELDS = {"al", "kt", "mal"}
_SLUG_MANGADEX_LINK_FIELDS = {"ap", "bw", "mu", "nu", "ebj", "cdj"}
_AMAZON_MANGADEX_LINK_FIELDS = {"amz"}
_DIRECT_MANGADEX_LINK_FIELDS = {"raw", "engtl"}
_SUPPORTED_MANGADEX_LINK_FIELDS = (
    _NUMERIC_MANGADEX_LINK_FIELDS
    | _SLUG_MANGADEX_LINK_FIELDS
    | _AMAZON_MANGADEX_LINK_FIELDS
    | _DIRECT_MANGADEX_LINK_FIELDS
)
_SLUG_IDENTIFIER = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._~-]*(?:/[A-Za-z0-9][A-Za-z0-9._~-]*)*"
)
_ASIN_IDENTIFIER = re.compile(r"[A-Za-z0-9]{10}")


def _localized_text(values: object, preferred_languages: list[str]) -> str | None:
    """Return the first non-empty text in precedence order, ignoring bad fields."""
    if not isinstance(values, dict):
        return None

    seen_languages: set[str] = set()
    for locale in preferred_languages:
        if locale in seen_languages:
            continue
        seen_languages.add(locale)
        value = values.get(locale)
        if isinstance(value, str) and value.strip():
            return value

    for value in values.values():
        if isinstance(value, str) and value.strip():
            return value
    return None


def _is_http_url(value: str) -> bool:
    """Validate a provided URL without resolving hosts or making network calls."""
    if not value or value != value.strip() or "\\" in value:
        return False
    if any(ord(character) < 32 or character.isspace() for character in value):
        return False
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return False
    if port is None and parsed.netloc.endswith(":"):
        return False
    return (
        parsed.scheme.lower() in {"http", "https"}
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
    )


def _valid_external_identifier(field: str, value: str) -> bool:
    """Check only MangaDex provider identifier formats, never URL-shaped data."""
    if field in _NUMERIC_MANGADEX_LINK_FIELDS:
        return value.isascii() and value.isdigit()
    if field in _AMAZON_MANGADEX_LINK_FIELDS:
        return _ASIN_IDENTIFIER.fullmatch(value) is not None
    if field in _SLUG_MANGADEX_LINK_FIELDS:
        return _SLUG_IDENTIFIER.fullmatch(value) is not None
    return False


def map_mangadex_manga(
    item: dict[str, Any],
    language: str | None = None,
) -> dict[str, Any]:
    """Map a raw MangaDex API item to a standardised manga dict.

    Extracts title, description, demographic, status, cover URL, content
    rating, and genre tags. Statistics fields are left as ``None`` and
    filled later by :func:`apply_statistics`.

    When ``language`` is provided, resolves title and description in that
    language, falling back to ``en`` then to the first available value.
    """
    attributes = item.get("attributes", {})
    relationships = item.get("relationships", [])
    if not isinstance(attributes, dict):
        attributes = {}
    if not isinstance(relationships, list):
        relationships = []

    original_language = attributes.get("originalLanguage")
    if isinstance(original_language, str):
        original_language = original_language.strip() or None
    else:
        original_language = None

    preferred_languages = []
    if isinstance(language, str) and language.strip():
        preferred_languages.append(language.strip())
    preferred_languages.append("en")
    if original_language is not None:
        preferred_languages.append(original_language)

    # Title: requested → English → original language → first valid text.
    titles = attributes.get("title", {})
    title = _localized_text(titles, preferred_languages) or "Unknown"

    # Description uses the same language preference, with a None fallback.
    description = _localized_text(
        attributes.get("description", {}), preferred_languages
    )

    # Demographic
    demographic = attributes.get("publicationDemographic")
    if demographic == "none":
        demographic = None

    # Latest upload
    raw_latest_uploaded_chapter = attributes.get("latestUploadedChapter")
    latest_uploaded_chapter = (
        raw_latest_uploaded_chapter.strip()
        if isinstance(raw_latest_uploaded_chapter, str)
        and raw_latest_uploaded_chapter.strip()
        else None
    )

    # Chapter and volume labels are opaque strings, not numeric totals.
    raw_last_chapter = attributes.get("lastChapter")
    last_chapter = (
        raw_last_chapter.strip()
        if isinstance(raw_last_chapter, str) and raw_last_chapter.strip()
        else None
    )
    raw_last_volume = attributes.get("lastVolume")
    last_volume = (
        raw_last_volume.strip()
        if isinstance(raw_last_volume, str) and raw_last_volume.strip()
        else None
    )
    raw_chapter_numbers_reset = attributes.get("chapterNumbersResetOnNewVolume")
    chapter_numbers_reset = (
        raw_chapter_numbers_reset
        if isinstance(raw_chapter_numbers_reset, bool)
        else None
    )

    # Status
    status = attributes.get("status")

    # Cover
    cover_file = None
    authors: list[str] = []
    artists: list[str] = []
    seen_authors: set[str] = set()
    seen_artists: set[str] = set()
    for rel in relationships:
        if not isinstance(rel, dict):
            continue
        rel_attributes = rel.get("attributes")
        if not isinstance(rel_attributes, dict):
            rel_attributes = {}
        if rel.get("type") == "cover_art":
            cover_file = rel_attributes.get("fileName")
        elif rel.get("type") == "author":
            name = rel_attributes.get("name")
            if isinstance(name, str) and name and name not in seen_authors:
                authors.append(name)
                seen_authors.add(name)
        elif rel.get("type") == "artist":
            name = rel_attributes.get("name")
            if isinstance(name, str) and name and name not in seen_artists:
                artists.append(name)
                seen_artists.add(name)

    cover_url = (
        f"{COVER_BASE_URL}/{item['id']}/{cover_file}.256.jpg" if cover_file else None
    )

    # MAL ID from MangaDex links (used by Jikan enrichment)
    links = attributes.get("links") or {}
    if not isinstance(links, dict):
        links = {}
    mal_id = links.get("mal")
    if mal_id is not None:
        try:
            mal_id = int(mal_id)
        except (ValueError, TypeError):
            mal_id = None
    external_ids: dict[str, str] = {}
    official_links: dict[str, str] = {}
    for field, raw_value in links.items():
        if (
            not isinstance(field, str)
            or field not in _SUPPORTED_MANGADEX_LINK_FIELDS
            or not isinstance(raw_value, str)
            or not raw_value
        ):
            continue
        if _is_http_url(raw_value):
            official_links[field] = raw_value
        elif _valid_external_identifier(field, raw_value):
            external_ids[field] = raw_value

    # Content rating
    content_rating = attributes.get("contentRating")

    # Available translated languages (from GET /manga/{id})
    raw_translated_languages = attributes.get("availableTranslatedLanguages")
    available_translated_languages: list[str] = []
    seen_languages: set[str] = set()
    if isinstance(raw_translated_languages, list):
        for language_code in raw_translated_languages:
            if (
                isinstance(language_code, str)
                and language_code
                and language_code == language_code.strip()
                and language_code not in seen_languages
            ):
                available_translated_languages.append(language_code)
                seen_languages.add(language_code)
    manga_type = (
        _ORIGINAL_LANGUAGE_TO_TYPE.get(original_language) if original_language else None
    )

    # Alternate titles retain MangaDex's language-to-title entries.
    raw_alt_titles = attributes.get("altTitles")
    alt_titles: list[dict[str, str]] = []
    seen_alt_titles: set[tuple[tuple[str, str], ...]] = set()
    if isinstance(raw_alt_titles, list):
        for alternate_title in raw_alt_titles:
            if not isinstance(alternate_title, dict):
                continue
            valid_title = {
                locale: value
                for locale, value in alternate_title.items()
                if isinstance(locale, str)
                and locale
                and isinstance(value, str)
                and value.strip()
            }
            title_key = tuple(sorted(valid_title.items()))
            if valid_title and title_key not in seen_alt_titles:
                alt_titles.append(valid_title)
                seen_alt_titles.add(title_key)

    # Tags - keep genre semantics and expose the other MangaDex tag groups.
    tags = attributes.get("tags", [])
    if not isinstance(tags, list):
        tags = []
    genre_names: list[str] = []
    theme_names: list[str] = []
    format_names: list[str] = []
    content_names: list[str] = []
    tag_groups = {
        "genre": genre_names,
        "theme": theme_names,
        "format": format_names,
        "content": content_names,
    }
    seen_tag_names: dict[str, set[str]] = {group: set() for group in tag_groups}
    for tag in tags:
        if not isinstance(tag, dict):
            continue
        tag_attributes = tag.get("attributes")
        if not isinstance(tag_attributes, dict):
            continue
        group = tag_attributes.get("group")
        if not isinstance(group, str):
            continue
        group_names = tag_groups.get(group)
        if group_names is None:
            continue
        names = tag_attributes.get("name")
        if not isinstance(names, dict):
            continue
        genre_name = names.get("en")
        if (
            isinstance(genre_name, str)
            and genre_name.strip()
            and genre_name not in seen_tag_names[group]
        ):
            group_names.append(genre_name)
            seen_tag_names[group].add(genre_name)
    year = attributes.get("year")
    if isinstance(year, bool) or not isinstance(year, int):
        year = None

    return {
        "id": item.get("id"),
        "title": title,
        "type": manga_type,
        "description": description,
        "coverUrl": cover_url,
        "demographic": demographic,
        "latestUploadedChapter": latest_uploaded_chapter,
        "lastChapter": last_chapter,
        "lastVolume": last_volume,
        "chapterNumbersResetOnNewVolume": chapter_numbers_reset,
        "status": status,
        "contentRating": content_rating,
        "originalLanguage": original_language,
        "altTitles": alt_titles,
        "availableTranslatedLanguages": available_translated_languages,
        "genres": genre_names,
        "themes": theme_names,
        "formats": format_names,
        "content": content_names,
        "externalIds": external_ids,
        "officialLinks": official_links,
        "malId": mal_id,
        # ponytail: chapters always None from MangaDex, Jikan enrichment fills it
        "chapters": None,
        # ⬇️ Statistics (filled by get_statistics in service)
        "score": None,
        "rank": None,
        "popularity": None,
        "members": None,
        "favorites": None,
        "ratingAverage": None,
        "ratingBayesian": None,
        "ratingVotes": None,
        "follows": None,
        "authors": authors,
        "artists": artists,
        "serialization": None,
        "startYear": year,
        "endYear": None,
    }


def apply_statistics(manga: dict[str, Any], stats: object) -> dict[str, Any]:
    """Apply statistics (rating, follows) to a manga dict."""
    for field in ("ratingAverage", "ratingBayesian", "ratingVotes", "follows"):
        manga.setdefault(field, None)

    if not isinstance(stats, dict):
        return manga

    rating = stats.get("rating", {})
    if not isinstance(rating, dict):
        rating = {}

    average = _valid_rating(rating.get("average"))
    bayesian = _valid_rating(rating.get("bayesian"))
    if average is not None:
        manga["ratingAverage"] = average
    if bayesian is not None:
        manga["ratingBayesian"] = bayesian

    distribution = rating.get("distribution")
    if isinstance(distribution, dict) and set(distribution) == {
        str(value) for value in range(1, 11)
    }:
        counts = distribution.values()
        if all(
            isinstance(count, int) and not isinstance(count, bool) and count >= 0
            for count in counts
        ):
            manga["ratingVotes"] = sum(counts)

    follows = stats.get("follows")
    if isinstance(follows, int) and not isinstance(follows, bool) and follows >= 0:
        manga["follows"] = follows
        manga["popularity"] = follows
        manga["favorites"] = follows  # Legacy alias retained for compatibility.

    score = bayesian if bayesian is not None else average
    if score is not None:
        manga["score"] = score

    return manga


def _valid_rating(value: object) -> float | None:
    """Accept only finite numeric MangaDex ratings in the documented 1–10 range."""
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    try:
        rating = float(value)
    except (OverflowError, ValueError, TypeError):
        return None

    if not math.isfinite(rating) or not 1 <= rating <= 10:
        return None
    return rating
