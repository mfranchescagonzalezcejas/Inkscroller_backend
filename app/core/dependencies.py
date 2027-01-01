"""FastAPI dependency-injection helpers for services, auth, and cache."""

import logging
from typing import cast

from app.core.cache import SimpleCache
from app.core.db_adapter import DatabaseAdapter
from app.core.exceptions import AuthError, EmailNotVerifiedError
from app.core.firebase_auth import (
    AuthenticationError,
    FirebaseTokenPayload,
    verify_firebase_token,
)
from app.services.chapter_pages_service import ChapterPagesService
from app.services.chapter_catalog_service import ChapterCatalogService
from app.services.chapter_service import ChapterService
from app.services.manga_service import MangaService
from app.services.latest_chapters_policy import (
    LatestChaptersPolicy,
    LatestChaptersPolicyResolver,
)
from app.services.tag_service import TagService
from app.services.user_service import UserService
from app.sources.jikan_client import JikanClient
from app.sources.mangadex_client import MangaDexClient
from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

logger = logging.getLogger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)


def get_shared_cache(request: Request) -> SimpleCache:
    """Return the shared application cache stored in ``app.state.cache``."""
    return cast(SimpleCache, request.app.state.cache)


def get_db(request: Request) -> DatabaseAdapter:
    """Return the shared database adapter stored in ``app.state.db``."""
    return cast(DatabaseAdapter, request.app.state.db)


def get_user_service(db: DatabaseAdapter = Depends(get_db)) -> UserService:
    """Construct a :class:`UserService` for the current request."""
    return UserService(db)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    user_service: UserService = Depends(get_user_service),
) -> FirebaseTokenPayload:
    """Verify the Bearer token and bootstrap / return the local user.

    Raises :class:`~app.core.exceptions.AuthError` for any authentication
    failure so the registered handler emits a consistent
    ``{"error": "authentication_error", "detail": "..."}`` 401 response.
    """
    if credentials is None:
        raise AuthError("Authentication required.")

    try:
        payload = await verify_firebase_token(credentials.credentials)
    except AuthenticationError as exc:
        raise AuthError(str(exc)) from exc

    # Bootstrap the local user row on first request for this UID.
    await user_service.get_or_create_user(payload)
    return payload


async def get_current_user_no_bootstrap(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> FirebaseTokenPayload:
    """Verify the Bearer token without bootstrapping the local user row.

    Unlike :func:`get_current_user`, this dependency does **not** bootstrap or
    look up the local user row. Use it for endpoints that only need Firebase
    identity verification (e.g. account deletion).

    Raises :class:`~app.core.exceptions.AuthError` for any authentication
    failure so the registered handler emits a consistent
    ``{"error": "authentication_error", "detail": "..."}`` 401 response.
    """
    if credentials is None:
        raise AuthError("Authentication required.")

    try:
        return await verify_firebase_token(credentials.credentials)
    except AuthenticationError as exc:
        raise AuthError(str(exc)) from exc


async def get_current_user_verified(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    user_service: UserService = Depends(get_user_service),
) -> FirebaseTokenPayload:
    """Verify the Bearer token, bootstrap the local user, and enforce email verification.

    Like :func:`get_current_user` but also checks that the Firebase account
    has a verified email address. Raises :class:`EmailNotVerifiedError` (403)
    if the email is not verified.

    Use this for sensitive endpoints that require verified accounts.
    """
    user = await get_current_user(credentials, user_service)
    if not user.email_verified:
        raise EmailNotVerifiedError("Email not verified.")
    return user


def get_manga_service(request: Request) -> MangaService:
    """Build a :class:`MangaService` with MangaDex, Jikan clients, and optional worker HTTP for the current request."""
    worker_http = getattr(request.app.state, "mangadex_worker_http", None)
    worker_client = MangaDexClient(worker_http) if worker_http else None
    return MangaService(
        client=MangaDexClient(request.app.state.mangadex_http),
        worker_client=worker_client,
        jikan=JikanClient(request.app.state.jikan_http),
        cache=get_shared_cache(request),
    )


def get_tag_service(request: Request) -> TagService:
    """Build a :class:`TagService` with the shared MangaDex client and cache for the current request."""
    return TagService(
        client=MangaDexClient(request.app.state.mangadex_http),
        cache=get_shared_cache(request),
    )


def get_chapter_service(request: Request) -> ChapterService:
    """Build a :class:`ChapterService` with the shared MangaDex client and cache for the current request."""
    return ChapterService(
        client=MangaDexClient(request.app.state.mangadex_http),
        cache=get_shared_cache(request),
    )


def get_chapter_catalog_service(request: Request) -> ChapterCatalogService:
    """Build a MangaDex catalog service with the shared cache for this request."""
    return ChapterCatalogService(
        client=MangaDexClient(request.app.state.mangadex_http),
        cache=get_shared_cache(request),
    )


def get_chapter_pages_service(request: Request) -> ChapterPagesService:
    """Build a :class:`ChapterPagesService` with the shared MangaDex client and cache for the current request."""
    return ChapterPagesService(
        client=MangaDexClient(request.app.state.mangadex_http),
        cache=get_shared_cache(request),
    )


async def get_current_user_optional(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> FirebaseTokenPayload | None:
    """Like ``get_current_user`` but returns ``None`` instead of 401.

    Used by age-resolution and other optional-auth dependencies where
    anonymous / guest access is allowed.
    """
    if credentials is None:
        return None
    try:
        return await verify_firebase_token(credentials.credentials)
    except AuthenticationError:
        return None


async def get_latest_chapters_policy(
    user: FirebaseTokenPayload | None = Depends(get_current_user_optional),
    db: DatabaseAdapter = Depends(get_db),
) -> LatestChaptersPolicy:
    """Resolve Latest Chapters policy without invoking bootstrap dependencies."""
    return await LatestChaptersPolicyResolver(db).resolve(user)


async def get_user_age(
    user: FirebaseTokenPayload | None = Depends(get_current_user_optional),
    user_service: UserService = Depends(get_user_service),
) -> int | None:
    """Resolve the current user's age from their profile birth_date.

    Returns ``None`` for guests or users without a birth_date set,
    which downstream age-gating treats as "guest-only safe content".
    """
    if user is None:
        return None
    profile = await user_service.get_or_create_user(user)
    if profile is None or profile.birth_date is None:
        return None
    from app.core.age import compute_age

    return compute_age(profile.birth_date)


async def get_user_language(
    lang: str | None = Query(None),
    user: FirebaseTokenPayload | None = Depends(get_current_user_optional),
    user_service: UserService = Depends(get_user_service),
) -> str:
    """Resolve the requested chapter language.

    Precedence: non-empty ``lang`` query param, authenticated user's
    ``ReadingPreferences.default_language``, then ``"en"`` for guests.
    """
    if lang is not None and lang.strip():
        return lang.strip()
    if user is not None:
        await user_service.get_or_create_user(user)
        preferences = await user_service.get_preferences(user.uid)
        return preferences.default_language
    return "en"
