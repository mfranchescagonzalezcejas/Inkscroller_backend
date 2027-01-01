"""Hermetic RED coverage for INK-310 Latest Chapters authorization and cache isolation."""

import asyncio
import unittest
from datetime import date
from typing import Final
from unittest.mock import AsyncMock, patch

from app.core.cache import SimpleCache
from app.core.database import init_db
from app.core.dependencies import (
    get_chapter_service,
    get_current_user_optional,
    get_db,
)
from app.core.exceptions import UpstreamServiceError
from app.core.firebase_auth import AuthenticationError, FirebaseTokenPayload
from app.services.chapter_service import ChapterService
from fastapi.testclient import TestClient
from tests.api.helpers import create_hermetic_test_app

_MISSING: Final = object()


class _FailingPreferenceReadDatabase:
    """Inject a preference SELECT failure while preserving profile reads."""

    def __init__(self, delegate) -> None:
        self._delegate = delegate

    async def fetchone(self, query: str, *args):
        if "FROM reading_preferences" in query:
            raise RuntimeError("Synthetic preference database failure")
        return await self._delegate.fetchone(query, *args)


class _OmittedPreferenceFieldDatabase:
    """Return a malformed row shape without replacing policy resolution."""

    def __init__(self, delegate) -> None:
        self._delegate = delegate

    async def fetchone(self, query: str, *args):
        row = await self._delegate.fetchone(query, *args)
        if "FROM reading_preferences" in query and row is not None:
            return {"unexpected": True}
        return row


def _chapter(
    chapter_id: str,
    manga_id: str,
    *,
    number: str = "1",
    pages: int = 1,
    external_url: str | None = None,
    publish_at: str = "2024-01-01T00:00:00Z",
) -> dict:
    return {
        "id": chapter_id,
        "attributes": {
            "chapter": number,
            "title": None,
            "translatedLanguage": "en",
            "pages": pages,
            "publishAt": publish_at,
            "externalUrl": external_url,
        },
        "relationships": [{"type": "manga", "id": manga_id}],
    }


def _manga(
    manga_id: str, rating: object = "safe", demographic: str | None = "shounen"
) -> dict:
    attributes: dict[str, object] = {
        "title": {"en": f"Manga {manga_id}"},
        "publicationDemographic": demographic,
    }
    if rating is not _MISSING:
        attributes["contentRating"] = rating
    return {"id": manga_id, "attributes": attributes, "relationships": []}


class TestLatestChaptersContentRatingRed(unittest.TestCase):
    """Use the real route/service and in-memory DB with deterministic provider data."""

    def setUp(self) -> None:
        self.app = create_hermetic_test_app()
        self.db = asyncio.run(init_db(":memory:"))
        self.current_user: FirebaseTokenPayload | None = None
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.app.dependency_overrides[get_current_user_optional] = self._current_user
        self._configure_upstream([("safe-manga", "safe")])

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()
        asyncio.run(self.db.close())

    async def _current_user(self) -> FirebaseTokenPayload | None:
        return self.current_user

    @staticmethod
    def _birth_date_for_age(age: int) -> date:
        today = date.today()
        year = today.year - age
        try:
            return date(year, today.month, today.day)
        except ValueError:
            return date(year, 2, 28)

    def _seed_user(
        self,
        user_id: str,
        age: int | None,
        preference: str | None | object = _MISSING,
        *,
        verified: bool = True,
        username: str | None | object = _MISSING,
    ) -> FirebaseTokenPayload:
        payload = FirebaseTokenPayload(
            uid=user_id,
            email=f"{user_id}@example.test",
            display_name="Synthetic Reader",
            email_verified=verified,
        )
        birth_date = (
            self._birth_date_for_age(age).isoformat() if age is not None else None
        )
        profile_username = f"reader-{user_id}" if username is _MISSING else username

        async def seed() -> None:
            await self.db.execute(
                "INSERT INTO users "
                "(firebase_uid, email, display_name, username, birth_date, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                payload.uid,
                payload.email,
                payload.display_name,
                profile_username,
                birth_date,
                "2026-01-01T00:00:00+00:00",
            )
            if preference is not _MISSING:
                await self.db.execute(
                    "INSERT INTO reading_preferences "
                    "(firebase_uid, default_reader_mode, default_language, "
                    "content_rating_filter, demographic_filter, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    payload.uid,
                    "vertical",
                    "en",
                    preference,
                    None,
                    "2026-01-01T00:00:00+00:00",
                )
            await self.db.commit()

        asyncio.run(seed())
        return payload

    def _persist_preference(self, user_id: str, preference: str | None) -> None:
        async def update() -> None:
            await self.db.execute(
                "UPDATE reading_preferences SET content_rating_filter = ? "
                "WHERE firebase_uid = ?",
                preference,
                user_id,
            )
            await self.db.commit()

        asyncio.run(update())

    def _persist_age(self, user_id: str, age: int) -> None:
        async def update() -> None:
            await self.db.execute(
                "UPDATE users SET birth_date = ? WHERE firebase_uid = ?",
                self._birth_date_for_age(age).isoformat(),
                user_id,
            )
            await self.db.commit()

        asyncio.run(update())

    def _configure_upstream(
        self,
        manga_ratings: list[tuple[str, object]],
        chapter_items: list[dict] | None = None,
    ) -> None:
        if chapter_items is None:
            chapter_items = [
                _chapter(f"chapter-{manga_id}", manga_id)
                for manga_id, _ in manga_ratings
            ]
        self.mangadex = AsyncMock()
        self.mangadex.get_latest_chapters.return_value = {"data": chapter_items}
        self.mangadex.get_manga_list_by_ids.return_value = {
            "data": [_manga(manga_id, rating) for manga_id, rating in manga_ratings]
        }
        self.cache = SimpleCache()
        self.service = ChapterService(self.mangadex, self.cache)
        self.app.dependency_overrides[get_chapter_service] = lambda: self.service

    def _get(
        self,
        client: TestClient,
        user: FirebaseTokenPayload | None,
        *,
        language: str = "en",
        limit: int = 10,
    ):
        self.current_user = user
        headers = {"Authorization": "Bearer synthetic-token"} if user else {}
        return client.get(
            "/chapters/latest",
            params={"lang": language, "limit": limit},
            headers=headers,
        )

    @staticmethod
    def _manga_ids(response) -> set[str]:
        return {entry["mangaId"] for entry in response.json()}

    def test_guest_latest_chapters_remains_safe_only(self) -> None:
        self._configure_upstream(
            [("safe-manga", "safe"), ("suggestive-manga", "suggestive")]
        )

        with TestClient(self.app) as client:
            response = self._get(client, None)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._manga_ids(response), {"safe-manga"})

    def test_unverified_authenticated_user_is_safe_only(self) -> None:
        self._configure_upstream([("safe-manga", "safe"), ("adult-manga", "erotica")])
        user = self._seed_user("unverified-reader", 30, "all", verified=False)

        with TestClient(self.app) as client:
            response = self._get(client, user)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._manga_ids(response), {"safe-manga"})

    def test_incomplete_profile_is_safe_only(self) -> None:
        self._configure_upstream([("safe-manga", "safe"), ("adult-manga", "erotica")])
        user = self._seed_user("incomplete-reader", 30, "all", username=None)

        with TestClient(self.app) as client:
            response = self._get(client, user)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._manga_ids(response), {"safe-manga"})

    def test_unknown_age_and_under_16_are_safe_only(self) -> None:
        self._configure_upstream(
            [("safe-manga", "safe"), ("suggestive-manga", "suggestive")]
        )
        unknown_age = self._seed_user("unknown-age", None, "all")
        under_16 = self._seed_user("age-15", 15, "all")

        with TestClient(self.app) as client:
            with self.subTest(profile="unknown age"):
                response = self._get(client, unknown_age)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self._manga_ids(response), {"safe-manga"})
            with self.subTest(profile="age 15"):
                response = self._get(client, under_16)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self._manga_ids(response), {"safe-manga"})

    def test_eligibility_and_persisted_preference_matrix(self) -> None:
        ratings = [
            ("safe-manga", "safe"),
            ("suggestive-manga", "suggestive"),
            ("erotica-manga", "erotica"),
            ("pornographic-manga", "pornographic"),
        ]
        cases = [
            ("age-15-null", 15, None, {"safe-manga"}),
            ("age-15-all", 15, "all", {"safe-manga"}),
            ("age-16-null", 16, None, {"safe-manga", "suggestive-manga"}),
            ("age-16-safe", 16, "safe", {"safe-manga"}),
            ("age-16-suggestive", 16, "suggestive", {"safe-manga", "suggestive-manga"}),
            ("age-16-all", 16, "all", {"safe-manga"}),
            ("age-17-safe", 17, "safe", {"safe-manga"}),
            ("age-17-suggestive", 17, "suggestive", {"safe-manga", "suggestive-manga"}),
            ("age-17-all", 17, "all", {"safe-manga"}),
            ("adult-no-row", 30, _MISSING, {"safe-manga", "suggestive-manga"}),
            ("adult-null", 30, None, {"safe-manga", "suggestive-manga"}),
            ("adult-safe", 30, "safe", {"safe-manga"}),
            ("adult-suggestive", 30, "suggestive", {"safe-manga", "suggestive-manga"}),
            (
                "adult-all",
                30,
                "all",
                {
                    "safe-manga",
                    "suggestive-manga",
                    "erotica-manga",
                    "pornographic-manga",
                },
            ),
            ("adult-invalid", 30, "invalid", {"safe-manga"}),
            ("adult-invalid-type", 30, 123, {"safe-manga"}),
        ]
        users = {
            name: self._seed_user(name, age, preference)
            for name, age, preference, _ in cases
        }

        with TestClient(self.app) as client:
            for name, _, _, expected in cases:
                with self.subTest(policy=name):
                    self._configure_upstream(ratings)
                    response = self._get(client, users[name])
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(self._manga_ids(response), expected)

    def test_same_age_safe_user_does_not_receive_warm_all_result(self) -> None:
        self._configure_upstream([("safe-manga", "safe"), ("adult-manga", "erotica")])
        all_user = self._seed_user("all-reader", 30, "all")
        safe_user = self._seed_user("safe-reader", 30, "safe")

        with TestClient(self.app) as client:
            all_response = self._get(client, all_user)
            safe_response = self._get(client, safe_user)

        # Distinct effective policies must populate distinct cache entries.
        self.assertEqual(self.mangadex.get_latest_chapters.await_count, 2)
        self.assertEqual(self.mangadex.get_manga_list_by_ids.await_count, 2)
        self.assertEqual(self._manga_ids(all_response), {"safe-manga", "adult-manga"})
        self.assertEqual(self._manga_ids(safe_response), {"safe-manga"})

    def test_persisted_all_safe_all_changes_are_separated_in_cache(self) -> None:
        self._configure_upstream([("safe-manga", "safe"), ("adult-manga", "erotica")])
        user = self._seed_user("changing-reader", 30, "all")

        with TestClient(self.app) as client:
            all_before = self._get(client, user)
        self._persist_preference(user.uid, "safe")
        with TestClient(self.app) as client:
            safe_after = self._get(client, user)
        self._persist_preference(user.uid, "all")
        with TestClient(self.app) as client:
            all_again = self._get(client, user)

        self.assertEqual(self.mangadex.get_latest_chapters.await_count, 2)
        for label, response, expected in (
            (
                "All before restrictive update",
                all_before,
                {"safe-manga", "adult-manga"},
            ),
            ("Safe after committed update", safe_after, {"safe-manga"}),
            ("All after permissive update", all_again, {"safe-manga", "adult-manga"}),
        ):
            with self.subTest(policy_transition=label):
                self.assertEqual(self._manga_ids(response), expected)

    def test_persisted_safe_all_safe_changes_are_separated_in_cache(self) -> None:
        self._configure_upstream([("safe-manga", "safe"), ("adult-manga", "erotica")])
        user = self._seed_user("safe-all-safe-reader", 30, "safe")

        with TestClient(self.app) as client:
            safe_before = self._get(client, user)
        self._persist_preference(user.uid, "all")
        with TestClient(self.app) as client:
            all_after = self._get(client, user)
        self._persist_preference(user.uid, "safe")
        with TestClient(self.app) as client:
            safe_again = self._get(client, user)

        self.assertEqual(self.mangadex.get_latest_chapters.await_count, 2)
        for label, response, expected in (
            ("Safe before permissive update", safe_before, {"safe-manga"}),
            ("All after committed update", all_after, {"safe-manga", "adult-manga"}),
            ("Safe after restrictive update", safe_again, {"safe-manga"}),
        ):
            with self.subTest(policy_transition=label):
                self.assertEqual(self._manga_ids(response), expected)

    def test_preference_update_does_not_reuse_legacy_v4_cache_entry(self) -> None:
        self._configure_upstream([("safe-manga", "safe")])
        user = self._seed_user("legacy-cache-reader", 30, "safe")
        self.cache.set(
            "chapters:latest:home:v4:en:10:age:30",
            [
                {
                    "chapterId": "legacy-adult-chapter",
                    "mangaId": "legacy-adult-manga",
                    "mangaTitle": "Legacy Adult Manga",
                    "mangaCoverUrl": None,
                    "chapterNumber": "1",
                    "chapterTitle": None,
                    "scanlation_group": None,
                    "publishAt": "2024-01-01T00:00:00+00:00",
                    "readable": True,
                    "external": False,
                }
            ],
        )

        with TestClient(self.app) as client:
            response = self._get(client, user)

        self.mangadex.get_latest_chapters.assert_awaited_once()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._manga_ids(response), {"safe-manga"})

    def test_language_and_limit_remain_cache_dimensions(self) -> None:
        self._configure_upstream([("safe-manga", "safe")])

        with TestClient(self.app) as client:
            first = self._get(client, None, language="en", limit=1)
            second = self._get(client, None, language="ja", limit=2)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.mangadex.get_latest_chapters.await_count, 2)

    def test_eligibility_change_uses_distinct_cache_scope(self) -> None:
        self._configure_upstream(
            [
                ("safe-manga", "safe"),
                ("suggestive-manga", "suggestive"),
                ("adult-manga", "erotica"),
            ]
        )
        user = self._seed_user("changing-age-reader", 30, "all")

        with TestClient(self.app) as client:
            adult_response = self._get(client, user)
        self._persist_age(user.uid, 15)
        with TestClient(self.app) as client:
            underage_response = self._get(client, user)

        self.assertEqual(
            self._manga_ids(adult_response),
            {"safe-manga", "suggestive-manga", "adult-manga"},
        )
        self.assertEqual(self._manga_ids(underage_response), {"safe-manga"})
        self.assertEqual(self.mangadex.get_latest_chapters.await_count, 2)

    def test_default_simplecache_ttl_and_lru_bounds_are_preserved(self) -> None:
        self.assertEqual(self.cache.ttl, 300)
        self.assertEqual(self.cache.maxsize, 1000)
        bounded = SimpleCache(ttl_seconds=5, maxsize=2)
        bounded.set("old-lru", "old")
        bounded.set("next-lru", "next")
        self.assertEqual(bounded.get("old-lru"), "old")
        bounded.set("new-lru", "new")
        self.assertEqual(bounded.get("old-lru"), "old")
        self.assertIsNone(bounded.get("next-lru"))
        self.assertEqual(bounded.get("new-lru"), "new")
        with patch("app.core.cache.time.time") as clock:
            clock.return_value = 100
            expiring = SimpleCache(ttl_seconds=5, maxsize=1)
            expiring.set("expires", "soon")
            clock.return_value = 106
            self.assertIsNone(expiring.get("expires"))

    def test_http_response_exposes_additive_content_rating(self) -> None:
        self._configure_upstream([("safe-manga", "safe")])

        with TestClient(self.app) as client:
            response = self._get(client, None)

        self.assertEqual(response.status_code, 200)
        item = response.json()[0]
        self.assertTrue(
            {
                "chapterId",
                "mangaId",
                "mangaTitle",
                "chapterNumber",
                "readable",
                "external",
            }.issubset(item)
        )
        parameters = {
            parameter["name"]
            for parameter in self.app.openapi()["paths"]["/chapters/latest"]["get"][
                "parameters"
            ]
        }
        self.assertTrue({"lang", "limit"}.issubset(parameters))
        self.assertNotIn("content_rating", parameters)
        self.assertEqual(item["contentRating"], "safe")

    def test_openapi_exposes_additive_content_rating(self) -> None:
        schema = self.app.openapi()["components"]["schemas"]["HomeChapter"][
            "properties"
        ]
        self.assertIn("contentRating", schema)

    def test_missing_null_malformed_invalid_and_unknown_ratings_fail_closed(
        self,
    ) -> None:
        user = self._seed_user("rating-shape-reader", 30, "all")
        cases: list[tuple[str, object]] = [
            ("missing", _MISSING),
            ("null", None),
            ("malformed-list", []),
            ("malformed-dict", {"unexpected": "rating"}),
            ("invalid-number", 123),
            ("unknown-token", "unknown"),
        ]

        with TestClient(self.app) as client:
            for label, rating in cases:
                with self.subTest(rating=label):
                    # Reset the service/cache for every shape so no earlier
                    # response can mask malformed upstream metadata.
                    self._configure_upstream([("unclassified-manga", rating)])
                    response = self._get(client, user)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json(), [])
                    self.mangadex.get_latest_chapters.assert_awaited_once()
                    self.mangadex.get_manga_list_by_ids.assert_awaited_once()

    def test_latest_does_not_bootstrap_missing_user_or_preferences(self) -> None:
        self._configure_upstream([("safe-manga", "safe")])
        user = FirebaseTokenPayload(
            uid="not-yet-profiled",
            email="new-reader@example.test",
            display_name="New Reader",
            email_verified=True,
        )

        with TestClient(self.app) as client:
            response = self._get(client, user)

        self.assertEqual(response.status_code, 200)
        user_rows = asyncio.run(
            self.db.fetchone(
                "SELECT COUNT(*) AS count FROM users WHERE firebase_uid = ?",
                user.uid,
            )
        )
        preference_rows = asyncio.run(
            self.db.fetchone(
                "SELECT COUNT(*) AS count FROM reading_preferences WHERE firebase_uid = ?",
                user.uid,
            )
        )
        self.assertEqual(preference_rows["count"], 0)
        self.assertEqual(user_rows["count"], 0)

    def test_omitted_preference_column_is_restrictive_not_authoritative_null(
        self,
    ) -> None:
        self._configure_upstream([("safe-manga", "safe"), ("adult-manga", "erotica")])
        user = self._seed_user("omitted-preference-reader", 30, "all")
        self.app.dependency_overrides[get_db] = lambda: _OmittedPreferenceFieldDatabase(
            self.db
        )

        with TestClient(self.app) as client:
            response = self._get(client, user)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._manga_ids(response), {"safe-manga"})

    def test_preference_read_failure_cannot_reuse_permissive_cache(self) -> None:
        self._configure_upstream([("safe-manga", "safe"), ("adult-manga", "erotica")])
        user = self._seed_user("preference-failure-reader", 30, "all")

        with TestClient(self.app) as client:
            cached_all = self._get(client, user)
        self.app.dependency_overrides[get_db] = lambda: _FailingPreferenceReadDatabase(
            self.db
        )
        with TestClient(self.app, raise_server_exceptions=False) as client:
            failed_read = self._get(client, user)

        self.assertEqual(self._manga_ids(cached_all), {"safe-manga", "adult-manga"})
        self.assertEqual(failed_read.status_code, 500)
        self.assertNotIn("mangaId", failed_read.text)
        self.assertEqual(self.mangadex.get_latest_chapters.await_count, 1)

    def test_existing_readability_order_limit_demographic_and_bulk_behavior(
        self,
    ) -> None:
        self._configure_upstream(
            [
                ("manga-a", "safe"),
                ("manga-b", "safe"),
                ("manga-no-demographic", "suggestive"),
            ],
            [
                _chapter("future", "manga-a", publish_at="2999-01-01T00:00:00Z"),
                _chapter("unreadable", "manga-a", pages=0),
                _chapter("a-1", "manga-a", number="1"),
                _chapter("a-2", "manga-a", number="2"),
                _chapter("a-3", "manga-a", number="3"),
                _chapter("b-1", "manga-b", number="1"),
                _chapter("no-demo", "manga-no-demographic", number="1"),
            ],
        )
        self.mangadex.get_manga_list_by_ids.return_value["data"][2]["attributes"][
            "publicationDemographic"
        ] = None
        teen = self._seed_user("demographic-teen", 17, "suggestive")

        with TestClient(self.app) as client:
            response = self._get(client, teen, limit=10)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            [(item["mangaId"], item["chapterNumber"]) for item in body],
            [("manga-a", "1"), ("manga-a", "2"), ("manga-b", "1")],
        )
        self.mangadex.get_manga_list_by_ids.assert_awaited_once_with(
            ["manga-a", "manga-b", "manga-no-demographic"]
        )

    def test_invalid_or_expired_optional_token_keeps_guest_behavior(self) -> None:
        self._configure_upstream([("safe-manga", "safe"), ("adult-manga", "erotica")])
        self.app.dependency_overrides.pop(get_current_user_optional)

        for error in (
            AuthenticationError("Invalid Firebase ID token: synthetic"),
            AuthenticationError("Firebase ID token has expired."),
        ):
            with self.subTest(error=str(error)):
                with patch(
                    "app.core.dependencies.verify_firebase_token",
                    side_effect=error,
                ):
                    with TestClient(self.app) as client:
                        response = client.get(
                            "/chapters/latest",
                            headers={"Authorization": "Bearer invalid-synthetic-token"},
                        )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self._manga_ids(response), {"safe-manga"})

    def test_upstream_service_error_keeps_existing_http_error_contract(self) -> None:
        self._configure_upstream([])
        self.mangadex.get_latest_chapters.side_effect = UpstreamServiceError(
            "MangaDex", "Synthetic provider failure"
        )

        with TestClient(self.app) as client:
            response = self._get(client, None)

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["error"], "upstream_error")
