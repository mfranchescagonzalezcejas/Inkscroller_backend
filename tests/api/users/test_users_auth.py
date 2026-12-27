"""Tests for Firebase-auth user/preferences/library endpoints.

Strategy:
- `get_current_user` dependency is overridden with a fake that returns a
  `FirebaseTokenPayload` directly, so no real Firebase Admin SDK call is made.
- An in-memory SQLite database is used via a `get_db` override so tests are
  hermetic and fast.
- `init_db(":memory:")` is used so the schema is always in sync with production
  DDL — no hardcoded table definitions in tests.
- Tests cover: valid token flow, missing/invalid token rejection, first-request
  bootstrap, default preferences, preference update persistence, and the full
  library add/list/remove lifecycle.
"""

import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from importlib.util import find_spec
from unittest.mock import AsyncMock, patch

if find_spec("fastapi") is None or find_spec("dotenv") is None:
    raise unittest.SkipTest("fastapi/python-dotenv not installed")

from app.core.database import init_db
from app.core.db_adapter import DatabaseAdapter
from app.core.dependencies import (
    get_current_user,
    get_current_user_no_bootstrap,
    get_current_user_verified,
    get_db,
    get_manga_service,
    get_user_age,
)
from app.core.exceptions import ProfileConflictError
from app.core.firebase_auth import FirebaseTokenPayload
from app.services.user_service import UserService
from fastapi.testclient import TestClient
from firebase_admin import auth as firebase_auth_sdk
from tests.api.helpers import create_hermetic_test_app

# ---------------------------------------------------------------------------
# Shared test fixtures
# ---------------------------------------------------------------------------

_FAKE_PAYLOAD = FirebaseTokenPayload(
    uid="test-uid-001",
    email="user@example.com",
    display_name="Test User",
)

_FAKE_MANGA = {
    "id": "manga-abc-123",
    "title": "Test Manga",
    "description": "A test manga",
    "coverUrl": "https://cdn.example/cover.jpg",
    "demographic": "shounen",
    "status": "reading",
    "score": 8.5,
    "rank": 12,
    "popularity": 150,
    "members": 2000,
    "favorites": 80,
    "authors": ["Test Author"],
    "serialization": "Weekly Shonen Jump",
    "genres": ["Action", "Adventure"],
    "chapters": 42,
    "startYear": 2020,
    "endYear": 2022,
    "contentRating": "safe",
    "malId": 12345,
}

_FAKE_MANGA_EROTICA = {
    "id": "manga-erotica-001",
    "title": "Erotica Manga",
    "description": "Age-restricted manga",
    "coverUrl": None,
    "demographic": "seinen",
    "status": "completed",
    "score": 7.5,
    "rank": 50,
    "popularity": 500,
    "members": 5000,
    "favorites": 200,
    "authors": ["Erotica Author"],
    "serialization": "Adult Magazine",
    "genres": ["Drama"],
    "chapters": 10,
    "startYear": 2019,
    "endYear": 2020,
    "contentRating": "erotica",
    "malId": 67890,
}

_FAKE_MANGA_SUGGESTIVE = {
    "id": "manga-suggestive-001",
    "title": "Suggestive Manga",
    "description": "Suggestive manga",
    "coverUrl": None,
    "demographic": "shounen",
    "status": "reading",
    "score": 7.0,
    "rank": 100,
    "popularity": 1000,
    "members": 10000,
    "favorites": 500,
    "authors": ["Suggestive Author"],
    "serialization": "Young Magazine",
    "genres": ["Comedy"],
    "chapters": 25,
    "startYear": 2021,
    "endYear": None,
    "contentRating": "suggestive",
    "malId": 11111,
}


async def _make_test_db() -> DatabaseAdapter:
    """Create an in-memory SQLite DB using the real production DDL via init_db."""
    return await init_db(":memory:")


class UsersEndpointTests(unittest.TestCase):
    """Authenticated /users/me and /users/me/preferences endpoint tests."""

    def setUp(self):
        self.app = create_hermetic_test_app()
        self.db = asyncio.run(_make_test_db())
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.app.dependency_overrides[get_current_user] = self._fake_auth
        self.app.dependency_overrides[get_current_user_verified] = self._fake_auth

    def tearDown(self):
        self.app.dependency_overrides.clear()
        asyncio.run(self.db.close())

    @staticmethod
    async def _fake_auth() -> FirebaseTokenPayload:
        return _FAKE_PAYLOAD

    # -- GET /users/me --------------------------------------------------------

    def test_get_me_bootstraps_user_on_first_request(self):
        with TestClient(self.app) as client:
            response = client.get(
                "/users/me",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["firebase_uid"], _FAKE_PAYLOAD.uid)
        self.assertEqual(data["email"], _FAKE_PAYLOAD.email)
        self.assertIsNone(data["username"])
        self.assertIsNone(data["birth_date"])

    def test_get_me_returns_same_user_on_second_request(self):
        with TestClient(self.app) as client:
            client.get("/users/me", headers={"Authorization": "Bearer fake-token"})
            response = client.get(
                "/users/me",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["firebase_uid"], _FAKE_PAYLOAD.uid)

    # -- PATCH /users/me ------------------------------------------------------

    def test_patch_me_updates_username_and_birth_date(self):
        with TestClient(self.app) as client:
            response = client.patch(
                "/users/me",
                json={"username": "Reader_16", "birth_date": "2008-06-15"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["username"], "reader_16")
        self.assertEqual(data["birth_date"], "2008-06-15")
        self.assertEqual(data["firebase_uid"], _FAKE_PAYLOAD.uid)

    def test_patch_me_subsequent_get_returns_profile_metadata(self):
        with TestClient(self.app) as client:
            client.patch(
                "/users/me",
                json={"username": "reader-two", "birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.get(
                "/users/me",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["username"], "reader-two")
        self.assertEqual(data["birth_date"], "2001-01-20")

    def test_patch_me_empty_payload_preserves_profile_metadata(self):
        with TestClient(self.app) as client:
            client.patch(
                "/users/me",
                json={"username": "reader-three", "birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.patch(
                "/users/me",
                json={},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["username"], "reader-three")
        self.assertEqual(data["birth_date"], "2001-01-20")

    def test_patch_me_null_username_clears_only_username(self):
        with TestClient(self.app) as client:
            client.patch(
                "/users/me",
                json={"username": "reader-four", "birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.patch(
                "/users/me",
                json={"username": None},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data["username"])
        self.assertEqual(data["birth_date"], "2001-01-20")

    def test_patch_me_rejects_birth_date_change_after_initial_set(self):
        """Birth date is immutable once set — changing it should return 409."""
        with TestClient(self.app) as client:
            client.patch(
                "/users/me",
                json={"username": "reader-five", "birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.patch(
                "/users/me",
                json={"birth_date": "1990-06-15"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 409)
        data = response.json()
        self.assertEqual(data["error"], "profile_conflict")

    def test_patch_me_rejects_birth_date_clear_after_initial_set(self):
        """Clearing birth_date to None after it was set should return 409."""
        with TestClient(self.app) as client:
            client.patch(
                "/users/me",
                json={"username": "reader-six", "birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.patch(
                "/users/me",
                json={"birth_date": None},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 409)
        data = response.json()
        self.assertEqual(data["error"], "profile_conflict")

    def test_patch_me_same_birth_date_is_idempotent(self):
        """Setting the same birth_date value again should still work."""
        with TestClient(self.app) as client:
            client.patch(
                "/users/me",
                json={"username": "reader-seven", "birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.patch(
                "/users/me",
                json={"birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["birth_date"], "2001-01-20")

    def test_patch_me_rejects_invalid_username(self):
        with TestClient(self.app) as client:
            response = client.patch(
                "/users/me",
                json={"username": "no spaces", "birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 422)

    def test_patch_me_rejects_future_birth_date(self):
        with TestClient(self.app) as client:
            response = client.patch(
                "/users/me",
                json={"username": "reader_future", "birth_date": "2999-01-01"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 422)

    def test_patch_me_rejects_duplicate_username(self):
        other_payload = FirebaseTokenPayload(
            uid="test-uid-002",
            email="other@example.com",
            display_name="Other User",
        )
        asyncio.run(UserService(self.db).get_or_create_user(other_payload))

        with TestClient(self.app) as client:
            client.patch(
                "/users/me",
                json={"username": "taken-name", "birth_date": "2001-01-20"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.app.dependency_overrides[get_current_user] = lambda: other_payload

        with TestClient(self.app) as client:
            response = client.patch(
                "/users/me",
                json={"username": "taken-name", "birth_date": "2002-02-21"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 409)

    def test_existing_sqlite_users_schema_migrates_profile_metadata(self):
        fd, db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = sqlite3.connect(db_path)
            conn.execute(
                """CREATE TABLE users (
                    firebase_uid TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    display_name TEXT,
                    created_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE reading_preferences (
                    firebase_uid TEXT PRIMARY KEY REFERENCES users(firebase_uid),
                    default_reader_mode TEXT NOT NULL DEFAULT 'vertical',
                    default_language TEXT NOT NULL DEFAULT 'en',
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE user_library (
                    firebase_uid TEXT NOT NULL REFERENCES users(firebase_uid),
                    manga_id TEXT NOT NULL,
                    added_at TEXT NOT NULL,
                    PRIMARY KEY (firebase_uid, manga_id)
                )"""
            )
            conn.commit()
            conn.close()

            migrated_db = asyncio.run(init_db(db_path))
            try:
                profile = asyncio.run(
                    UserService(migrated_db).get_or_create_user(_FAKE_PAYLOAD)
                )
                asyncio.run(
                    UserService(migrated_db).update_profile_metadata(
                        profile.firebase_uid,
                        username="migrated_reader",
                        birth_date="2000-01-01",
                    )
                )
                index_row = asyncio.run(
                    migrated_db.fetchone(
                        "SELECT name FROM sqlite_master WHERE type = ? AND name = ?",
                        "index",
                        "idx_users_username_unique",
                    )
                )
            finally:
                asyncio.run(migrated_db.close())

            self.assertEqual(profile.firebase_uid, _FAKE_PAYLOAD.uid)
            self.assertIsNotNone(index_row)
        finally:
            os.remove(db_path)

    def test_profile_update_maps_db_unique_constraint_to_conflict(self):
        class RaceConflictDb(DatabaseAdapter):
            async def execute(self, query, *args):
                if query.startswith("UPDATE users SET username"):
                    raise sqlite3.IntegrityError(
                        "UNIQUE constraint failed: users.username"
                    )
                return 1

            async def fetchone(self, query, *args):
                if "WHERE firebase_uid = ?" in query:
                    return {
                        "firebase_uid": _FAKE_PAYLOAD.uid,
                        "email": _FAKE_PAYLOAD.email,
                        "display_name": _FAKE_PAYLOAD.display_name,
                        "username": None,
                        "birth_date": None,
                        "created_at": "2026-01-01T00:00:00+00:00",
                    }
                return None

            async def fetchall(self, query, *args):
                return []

            async def commit(self):
                return None

            async def close(self):
                return None

        with self.assertRaises(ProfileConflictError):
            asyncio.run(
                UserService(RaceConflictDb()).update_profile_metadata(
                    _FAKE_PAYLOAD.uid,
                    username="raced_reader",
                    birth_date="2000-01-01",
                )
            )

    def test_profile_update_maps_postgres_unique_constraint_to_conflict(self):
        class UniqueViolationError(Exception):
            sqlstate = "23505"

        class PostgresRaceConflictDb(DatabaseAdapter):
            async def execute(self, query, *args):
                if query.startswith("UPDATE users SET username"):
                    raise UniqueViolationError(
                        "duplicate key value violates unique constraint"
                    )
                return 1

            async def fetchone(self, query, *args):
                if "WHERE firebase_uid = ?" in query:
                    return {
                        "firebase_uid": _FAKE_PAYLOAD.uid,
                        "email": _FAKE_PAYLOAD.email,
                        "display_name": _FAKE_PAYLOAD.display_name,
                        "username": None,
                        "birth_date": None,
                        "created_at": "2026-01-01T00:00:00+00:00",
                    }
                return None

            async def fetchall(self, query, *args):
                return []

            async def commit(self):
                return None

            async def close(self):
                return None

        with self.assertRaises(ProfileConflictError):
            asyncio.run(
                UserService(PostgresRaceConflictDb()).update_profile_metadata(
                    _FAKE_PAYLOAD.uid,
                    username="raced_reader",
                    birth_date=date(2000, 1, 1),
                )
            )

    def test_profile_update_keeps_birth_date_as_date_for_postgres_adapters(self):
        class CapturingPostgresDb(DatabaseAdapter):
            def __init__(self):
                self.birth_date_value = None

            async def execute(self, query, *args):
                if query.startswith("UPDATE users SET username"):
                    self.birth_date_value = args[1]
                return 1

            async def fetchone(self, query, *args):
                if "WHERE firebase_uid = ?" in query:
                    return {
                        "firebase_uid": _FAKE_PAYLOAD.uid,
                        "email": _FAKE_PAYLOAD.email,
                        "display_name": _FAKE_PAYLOAD.display_name,
                        "username": None,
                        "birth_date": None,
                        "created_at": "2026-01-01T00:00:00+00:00",
                    }
                return None

            async def fetchall(self, query, *args):
                return []

            async def commit(self):
                return None

            async def close(self):
                return None

        db = CapturingPostgresDb()

        asyncio.run(
            UserService(db).update_profile_metadata(
                _FAKE_PAYLOAD.uid,
                username="postgres_reader",
                birth_date=date(2000, 1, 1),
            )
        )

        self.assertEqual(db.birth_date_value, date(2000, 1, 1))

    # -- GET /users/me/preferences --------------------------------------------

    def test_get_preferences_returns_defaults_on_first_request(self):
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        with TestClient(self.app) as client:
            response = client.get(
                "/users/me/preferences",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["default_reader_mode"], "vertical")
        self.assertEqual(data["default_language"], "en")

    def test_get_preferences_returns_null_demographic_filter_on_first_request(self):
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        with TestClient(self.app) as client:
            response = client.get(
                "/users/me/preferences",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data.get("demographic_filter"))

    # -- PUT /users/me/preferences --------------------------------------------

    def test_update_preferences_persists_and_returns_updated_values(self):
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        with TestClient(self.app) as client:
            response = client.put(
                "/users/me/preferences",
                json={"default_reader_mode": "paged", "default_language": "es"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["default_reader_mode"], "paged")
        self.assertEqual(data["default_language"], "es")

    def test_update_preferences_persists_demographic_filter(self):
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        with TestClient(self.app) as client:
            response = client.put(
                "/users/me/preferences",
                json={"demographic_filter": ["shounen", "shoujo"]},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["demographic_filter"], ["shounen", "shoujo"])

    def test_update_preferences_subsequent_get_returns_updated_values(self):
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        with TestClient(self.app) as client:
            client.put(
                "/users/me/preferences",
                json={"default_reader_mode": "paged"},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.get(
                "/users/me/preferences",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["default_reader_mode"], "paged")

    def test_update_demographic_filter_subsequent_get_returns_same_value(self):
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        with TestClient(self.app) as client:
            client.put(
                "/users/me/preferences",
                json={"demographic_filter": ["seinen", "josei"]},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.get(
                "/users/me/preferences",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["demographic_filter"], ["seinen", "josei"])

    def test_update_preferences_without_demographic_filter_preserves_existing(self):
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        with TestClient(self.app) as client:
            client.put(
                "/users/me/preferences",
                json={"demographic_filter": ["shounen"]},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.put(
                "/users/me/preferences",
                json={"default_reader_mode": "paged"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["demographic_filter"], ["shounen"])

    def test_update_preferences_rejects_invalid_demographic(self):
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        with TestClient(self.app) as client:
            response = client.put(
                "/users/me/preferences",
                json={"demographic_filter": ["unknown", "shounen"]},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 422)

    # -- Auth rejection -------------------------------------------------------

    def test_missing_token_returns_401(self):
        self.app.dependency_overrides.pop(get_current_user, None)
        self.app.dependency_overrides.pop(get_current_user_verified, None)

        with TestClient(self.app) as client:
            response = client.get("/users/me")

        self.assertEqual(response.status_code, 401)

    def test_invalid_token_returns_401(self):
        self.app.dependency_overrides.pop(get_current_user, None)
        self.app.dependency_overrides.pop(get_current_user_verified, None)

        with TestClient(self.app) as client:
            response = client.get(
                "/users/me",
                headers={"Authorization": "Bearer not-a-real-token"},
            )

        self.assertEqual(response.status_code, 401)


class LibraryEndpointTests(unittest.TestCase):
    """Authenticated /users/me/library endpoint tests."""

    def setUp(self):
        self.app = create_hermetic_test_app()
        self.db = asyncio.run(_make_test_db())
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.app.dependency_overrides[get_current_user] = self._fake_auth
        self.app.dependency_overrides[get_current_user_verified] = self._fake_auth

        # Bootstrap user row required by FK constraint.
        asyncio.run(UserService(self.db).get_or_create_user(_FAKE_PAYLOAD))

        # Fake MangaService that returns _FAKE_MANGA for any ID.
        fake_manga_service = AsyncMock()
        fake_manga_service.get_by_id = AsyncMock(return_value=_FAKE_MANGA)
        self.app.dependency_overrides[get_manga_service] = lambda: fake_manga_service

    def tearDown(self):
        self.app.dependency_overrides.clear()
        asyncio.run(self.db.close())

    @staticmethod
    async def _fake_auth() -> FirebaseTokenPayload:
        return _FAKE_PAYLOAD

    def assert_response_key_absent(self, value: object, forbidden_key: str) -> None:
        if isinstance(value, dict):
            self.assertNotIn(forbidden_key, value)
            for nested in value.values():
                self.assert_response_key_absent(nested, forbidden_key)
        elif isinstance(value, list):
            for nested in value:
                self.assert_response_key_absent(nested, forbidden_key)

    # -- GET /users/me/library ------------------------------------------------

    def test_get_library_empty_on_new_user(self):
        with TestClient(self.app) as client:
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_get_library_returns_manga_after_add(self):
        asyncio.run(
            UserService(self.db).update_profile_metadata(
                _FAKE_PAYLOAD.uid,
                username="private_reader",
                birth_date="2000-05-10",
            )
        )

        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], _FAKE_MANGA["id"])
        self.assertIn("library", data[0])
        self.assert_response_key_absent(data[0], "username")
        self.assert_response_key_absent(data[0], "birth_date")
        self.assertEqual(data[0]["library"]["library_status"], "reading")
        self.assertIn("added_at", data[0]["library"])
        self.assertIn("updated_at", data[0]["library"])
        self.assertEqual(data[0]["title"], _FAKE_MANGA["title"])
        self.assertEqual(data[0]["description"], _FAKE_MANGA["description"])
        self.assertEqual(data[0]["coverUrl"], _FAKE_MANGA["coverUrl"])
        self.assertEqual(data[0]["demographic"], _FAKE_MANGA["demographic"])
        self.assertEqual(data[0]["status"], _FAKE_MANGA["status"])
        self.assertEqual(data[0]["score"], _FAKE_MANGA["score"])
        self.assertEqual(data[0]["rank"], _FAKE_MANGA["rank"])
        self.assertEqual(data[0]["popularity"], _FAKE_MANGA["popularity"])
        self.assertEqual(data[0]["members"], _FAKE_MANGA["members"])
        self.assertEqual(data[0]["favorites"], _FAKE_MANGA["favorites"])
        self.assertEqual(data[0]["authors"], _FAKE_MANGA["authors"])
        self.assertEqual(data[0]["serialization"], _FAKE_MANGA["serialization"])
        self.assertEqual(data[0]["genres"], _FAKE_MANGA["genres"])
        self.assertEqual(data[0]["chapters"], _FAKE_MANGA["chapters"])
        self.assertEqual(data[0]["startYear"], _FAKE_MANGA["startYear"])
        self.assertEqual(data[0]["endYear"], _FAKE_MANGA["endYear"])
        self.assertEqual(data[0]["contentRating"], _FAKE_MANGA["contentRating"])
        self.assertEqual(data[0]["malId"], _FAKE_MANGA["malId"])
        self.assert_response_key_absent(data[0], "totalChaptersCount")

    # -- POST /users/me/library/{manga_id} ------------------------------------

    def test_add_to_library_returns_204(self):
        with TestClient(self.app) as client:
            response = client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 204)

    def test_add_to_library_stores_fetched_metadata(self):
        fetched_manga = {
            **_FAKE_MANGA,
            "title": "Authoritative Title",
            "coverUrl": "https://cdn.example/cover.jpg",
            "authors": ["Author One"],
        }
        fake_manga_service = AsyncMock()
        fake_manga_service.get_by_id = AsyncMock(return_value=fetched_manga)
        self.app.dependency_overrides[get_manga_service] = lambda: fake_manga_service

        with TestClient(self.app) as client:
            response = client.post(
                "/users/me/library/manga-abc-123",
                json={
                    "title": "Client Title",
                    "cover_url": "https://client.example/cover.jpg",
                    "authors": ["Client Author"],
                },
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 204)
        row = asyncio.run(
            self.db.fetchone(
                "SELECT title, cover_url, authors FROM user_library WHERE manga_id = ?",
                "manga-abc-123",
            )
        )
        self.assertEqual(row["title"], "Authoritative Title")
        self.assertEqual(row["cover_url"], "https://cdn.example/cover.jpg")
        self.assertEqual(json.loads(row["authors"]), ["Author One"])

    def test_add_same_manga_twice_is_idempotent(self):
        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 204)

    # -- PATCH /users/me/library/{manga_id} -----------------------------------

    def test_patch_library_status_returns_200_and_metadata(self):
        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.patch(
                "/users/me/library/manga-abc-123",
                json={"library_status": "completed"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["library_status"], "completed")
        self.assertIn("added_at", data)
        self.assertIn("updated_at", data)

    def test_patch_library_status_reflected_in_get_library(self):
        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            client.patch(
                "/users/me/library/manga-abc-123",
                json={"library_status": "paused"},
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data[0]["library"]["library_status"], "paused")

    def test_patch_nonexistent_library_item_returns_404(self):
        with TestClient(self.app) as client:
            response = client.patch(
                "/users/me/library/does-not-exist",
                json={"library_status": "completed"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 404)

    def test_patch_library_status_invalid_value_returns_422(self):
        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.patch(
                "/users/me/library/manga-abc-123",
                json={"library_status": "dropped"},
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 422)

    # -- DELETE /users/me/library/{manga_id} ----------------------------------

    def test_remove_from_library_returns_204(self):
        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.delete(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 204)

    def test_remove_from_library_then_get_returns_empty(self):
        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            client.delete(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_remove_nonexistent_returns_404(self):
        with TestClient(self.app) as client:
            response = client.delete(
                "/users/me/library/does-not-exist",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 404)

    # -- Library content_rating storage ---------------------------------------

    def test_add_to_library_stores_content_rating(self):
        """add_to_library should fetch and store content_rating from MangaService."""
        fake_manga_service = AsyncMock()
        fake_manga_service.get_by_id = AsyncMock(return_value=_FAKE_MANGA_EROTICA)
        self.app.dependency_overrides[get_manga_service] = lambda: fake_manga_service

        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-erotica-001",
                headers={"Authorization": "Bearer fake-token"},
            )

        # Verify content_rating is stored in DB
        row = asyncio.run(
            self.db.fetchone(
                "SELECT content_rating FROM user_library WHERE manga_id = ?",
                "manga-erotica-001",
            )
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["content_rating"], "erotica")

    def test_add_to_library_passes_content_rating_to_service(self):
        """add_to_library route should pass content_rating to UserService."""
        fake_manga_service = AsyncMock()
        fake_manga_service.get_by_id = AsyncMock(return_value=_FAKE_MANGA_SUGGESTIVE)
        self.app.dependency_overrides[get_manga_service] = lambda: fake_manga_service

        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-suggestive-001",
                headers={"Authorization": "Bearer fake-token"},
            )

        row = asyncio.run(
            self.db.fetchone(
                "SELECT content_rating FROM user_library WHERE manga_id = ?",
                "manga-suggestive-001",
            )
        )
        self.assertEqual(row["content_rating"], "suggestive")

    def test_service_add_to_library_accepts_full_metadata(self):
        """UserService.add_to_library accepts and stores all metadata fields."""
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-full-001",
                title="Full Manga",
                description="A full manga",
                demographic="shounen",
                status="completed",
                score=8.5,
                rank=10,
                popularity=100,
                members=1000,
                favorites=50,
                serialization="Magazine X",
                genres=["Action", "Adventure"],
                chapters=42,
                start_year=2020,
                end_year=2022,
                mal_id=12345,
            )
        )

        row = asyncio.run(
            self.db.fetchone(
                "SELECT title, description, demographic, status, score, rank, "
                "popularity, members, favorites, serialization, genres, chapters, "
                "start_year, end_year, mal_id FROM user_library WHERE manga_id = ?",
                "manga-full-001",
            )
        )
        self.assertEqual(row["title"], "Full Manga")
        self.assertEqual(row["description"], "A full manga")
        self.assertEqual(row["demographic"], "shounen")
        self.assertEqual(row["status"], "completed")
        self.assertEqual(row["score"], 8.5)
        self.assertEqual(row["rank"], 10)
        self.assertEqual(row["popularity"], 100)
        self.assertEqual(row["members"], 1000)
        self.assertEqual(row["favorites"], 50)
        self.assertEqual(row["serialization"], "Magazine X")
        self.assertEqual(json.loads(row["genres"]), ["Action", "Adventure"])
        self.assertEqual(row["chapters"], 42)
        self.assertEqual(row["start_year"], 2020)
        self.assertEqual(row["end_year"], 2022)
        self.assertEqual(row["mal_id"], 12345)

    def test_service_get_library_entries_return_full_metadata(self):
        """UserService.get_library_entries returns all metadata fields."""
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-full-002",
                title="Full Manga 2",
                description="Another full manga",
                demographic="seinen",
                status="reading",
                score=9.0,
                rank=5,
                popularity=50,
                members=500,
                favorites=25,
                serialization="Magazine Y",
                genres=["Drama"],
                chapters=20,
                start_year=2021,
                end_year=None,
                mal_id=67890,
            )
        )

        entries = asyncio.run(
            UserService(self.db).get_library_entries(_FAKE_PAYLOAD.uid)
        )
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["title"], "Full Manga 2")
        self.assertEqual(entry["description"], "Another full manga")
        self.assertEqual(entry["demographic"], "seinen")
        self.assertEqual(entry["status"], "reading")
        self.assertEqual(entry["score"], 9.0)
        self.assertEqual(entry["rank"], 5)
        self.assertEqual(entry["popularity"], 50)
        self.assertEqual(entry["members"], 500)
        self.assertEqual(entry["favorites"], 25)
        self.assertEqual(entry["serialization"], "Magazine Y")
        self.assertEqual(entry["genres"], ["Drama"])
        self.assertEqual(entry["chapters"], 20)
        self.assertEqual(entry["start_year"], 2021)
        self.assertIsNone(entry["end_year"])
        self.assertEqual(entry["mal_id"], 67890)

    def test_add_to_library_round_trip_returns_full_metadata(self):
        """POST adds manga with all metadata, GET returns it without upstream calls."""
        with TestClient(self.app) as client:
            post = client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            self.assertEqual(post.status_code, 204)
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        entry = data[0]
        self.assertEqual(entry["id"], _FAKE_MANGA["id"])
        self.assertEqual(entry["title"], _FAKE_MANGA["title"])
        self.assertEqual(entry["description"], _FAKE_MANGA["description"])
        self.assertEqual(entry["coverUrl"], _FAKE_MANGA["coverUrl"])
        self.assertEqual(entry["demographic"], _FAKE_MANGA["demographic"])
        self.assertEqual(entry["status"], _FAKE_MANGA["status"])
        self.assertEqual(entry["score"], _FAKE_MANGA["score"])
        self.assertEqual(entry["rank"], _FAKE_MANGA["rank"])
        self.assertEqual(entry["popularity"], _FAKE_MANGA["popularity"])
        self.assertEqual(entry["members"], _FAKE_MANGA["members"])
        self.assertEqual(entry["favorites"], _FAKE_MANGA["favorites"])
        self.assertEqual(entry["authors"], _FAKE_MANGA["authors"])
        self.assertEqual(entry["serialization"], _FAKE_MANGA["serialization"])
        self.assertEqual(entry["genres"], _FAKE_MANGA["genres"])
        self.assertEqual(entry["chapters"], _FAKE_MANGA["chapters"])
        self.assertEqual(entry["startYear"], _FAKE_MANGA["startYear"])
        self.assertEqual(entry["endYear"], _FAKE_MANGA["endYear"])
        self.assertEqual(entry["contentRating"], _FAKE_MANGA["contentRating"])
        self.assertEqual(entry["malId"], _FAKE_MANGA["malId"])
        self.assert_response_key_absent(entry, "totalChaptersCount")

    def test_add_to_library_re_add_refreshes_metadata_preserves_state(self):
        """Re-adding refreshes non-null metadata but keeps status, progress, timestamps."""
        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )
            client.patch(
                "/users/me/library/manga-abc-123",
                json={"library_status": "completed"},
                headers={"Authorization": "Bearer fake-token"},
            )
            client.patch(
                "/users/me/library/manga-abc-123/progress",
                json={"chapters_read": 10},
                headers={"Authorization": "Bearer fake-token"},
            )

        before = asyncio.run(
            self.db.fetchone(
                "SELECT added_at, updated_at, library_status, chapters_read "
                "FROM user_library WHERE manga_id = ?",
                "manga-abc-123",
            )
        )

        updated_manga = {
            **_FAKE_MANGA,
            "title": "Updated Title",
            "description": "Updated description",
            "score": 9.5,
            "genres": ["Action", "Fantasy"],
        }
        updated_service = AsyncMock()
        updated_service.get_by_id = AsyncMock(return_value=updated_manga)
        self.app.dependency_overrides[get_manga_service] = lambda: updated_service

        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-abc-123",
                headers={"Authorization": "Bearer fake-token"},
            )

        after = asyncio.run(
            self.db.fetchone(
                "SELECT title, description, score, genres, library_status, "
                "chapters_read, added_at, updated_at "
                "FROM user_library WHERE manga_id = ?",
                "manga-abc-123",
            )
        )
        self.assertEqual(after["title"], "Updated Title")
        self.assertEqual(after["description"], "Updated description")
        self.assertEqual(after["score"], 9.5)
        self.assertEqual(json.loads(after["genres"]), ["Action", "Fantasy"])
        self.assertEqual(after["library_status"], "completed")
        self.assertEqual(after["chapters_read"], 10)
        self.assertEqual(after["added_at"], before["added_at"])
        self.assertEqual(after["updated_at"], before["updated_at"])

    def test_add_to_library_absent_manga_creates_valid_entry(self):
        """When MangaService returns None, POST still creates a valid library entry."""
        no_manga_service = AsyncMock()
        no_manga_service.get_by_id = AsyncMock(return_value=None)
        self.app.dependency_overrides[get_manga_service] = lambda: no_manga_service

        with TestClient(self.app) as client:
            client.post(
                "/users/me/library/manga-missing-001",
                headers={"Authorization": "Bearer fake-token"},
            )
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        entry = data[0]
        self.assertEqual(entry["id"], "manga-missing-001")
        self.assertEqual(entry["title"], "manga-missing-001")
        self.assertIsNone(entry["description"])
        self.assertIsNone(entry["coverUrl"])
        self.assertIsNone(entry["demographic"])
        self.assertIsNone(entry["status"])
        self.assertIsNone(entry["score"])
        self.assertIsNone(entry["rank"])
        self.assertIsNone(entry["popularity"])
        self.assertIsNone(entry["members"])
        self.assertIsNone(entry["favorites"])
        self.assertEqual(entry["authors"], [])
        self.assertIsNone(entry["serialization"])
        self.assertEqual(entry["genres"], [])
        self.assertIsNone(entry["chapters"])
        self.assertIsNone(entry["startYear"])
        self.assertIsNone(entry["endYear"])
        self.assertIsNone(entry["contentRating"])
        self.assertIsNone(entry["malId"])
        self.assertIn("library", entry)
        self.assertEqual(entry["library"]["library_status"], "reading")

    def test_get_library_partial_legacy_row_returns_valid_manga(self):
        """Legacy rows get lazy-enriched on read; stored fields preserved."""
        asyncio.run(
            self.db.execute(
                "INSERT INTO user_library (firebase_uid, manga_id, added_at, "
                "library_status, updated_at, title, cover_url, authors, chapters_read, "
                "content_rating, genres) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                _FAKE_PAYLOAD.uid,
                "manga-legacy-001",
                "2024-01-01T00:00:00+00:00",
                "reading",
                "2024-01-01T00:00:00+00:00",
                None,
                None,
                "[]",
                0,
                "safe",
                "[]",
            )
        )
        asyncio.run(self.db.commit())

        with TestClient(self.app) as client:
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        entry = data[0]
        # Stored fields preserved (not overwritten by lazy enrichment).
        self.assertEqual(entry["id"], "manga-legacy-001")
        self.assertIsNone(entry["coverUrl"])
        self.assertEqual(entry["contentRating"], "safe")
        # Lazy enrichment filled metadata from _FAKE_MANGA mock.
        self.assertEqual(entry["title"], "Test Manga")
        self.assertEqual(entry["description"], "A test manga")
        self.assertEqual(entry["demographic"], "shounen")
        self.assertEqual(entry["status"], "reading")
        self.assertEqual(entry["score"], 8.5)
        self.assertEqual(entry["rank"], 12)
        self.assertEqual(entry["popularity"], 150)
        self.assertEqual(entry["members"], 2000)
        self.assertEqual(entry["favorites"], 80)
        self.assertEqual(entry["authors"], ["Test Author"])
        self.assertEqual(entry["serialization"], "Weekly Shonen Jump")
        self.assertEqual(entry["genres"], ["Action", "Adventure"])
        self.assertEqual(entry["chapters"], 42)
        self.assertEqual(entry["startYear"], 2020)
        self.assertEqual(entry["endYear"], 2022)
        self.assertEqual(entry["malId"], 12345)
        self.assertIsNone(entry["originalLanguage"])
        self.assertEqual(entry["altTitles"], [])
        self.assertEqual(entry["availableTranslatedLanguages"], [])
        self.assertEqual(entry["artists"], [])
        self.assertEqual(entry["themes"], [])
        self.assertEqual(entry["formats"], [])
        self.assertEqual(entry["content"], [])
        self.assertEqual(entry["externalIds"], {})
        self.assertEqual(entry["officialLinks"], {})
        self.assertIsNone(entry["latestUploadedChapter"])
        # Library metadata preserved.
        self.assertEqual(entry["library"]["library_status"], "reading")

    def test_get_library_no_upstream_calls_no_n_plus_one(self):
        """GET for already-enriched entries performs zero get_by_id calls."""
        no_manga_service = AsyncMock()
        no_manga_service.get_by_id = AsyncMock(return_value=None)
        self.app.dependency_overrides[get_manga_service] = lambda: no_manga_service

        # Simulate already-enriched rows by setting score to non-NULL.
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-no-upstream-001",
                title="No Upstream",
                content_rating="safe",
                score=8.0,
            )
        )
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-no-upstream-002",
                title="No Upstream 2",
                content_rating="safe",
                score=7.5,
            )
        )

        with TestClient(self.app) as client:
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 2)
        self.assertEqual(no_manga_service.get_by_id.await_count, 0)

    def test_sqlite_migration_adds_new_columns(self):
        """A legacy SQLite file gets all new columns after init_db."""
        fd, db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = sqlite3.connect(db_path)
            conn.execute(
                """CREATE TABLE user_library (
                    firebase_uid TEXT NOT NULL,
                    manga_id TEXT NOT NULL,
                    added_at TEXT NOT NULL,
                    PRIMARY KEY (firebase_uid, manga_id)
                )"""
            )
            conn.execute(
                "INSERT INTO user_library (firebase_uid, manga_id, added_at) "
                "VALUES (?, ?, ?)",
                (_FAKE_PAYLOAD.uid, "legacy-manga", "2024-01-01T00:00:00+00:00"),
            )
            conn.commit()
            conn.close()

            migrated_db = asyncio.run(init_db(db_path))
            try:
                rows = asyncio.run(
                    migrated_db.fetchall("PRAGMA table_info(user_library)")
                )
                columns = {row["name"]: row for row in rows}
                expected = [
                    "description",
                    "demographic",
                    "status",
                    "score",
                    "rank",
                    "popularity",
                    "members",
                    "favorites",
                    "serialization",
                    "genres",
                    "chapters",
                    "start_year",
                    "end_year",
                    "mal_id",
                ]
                for col in expected:
                    self.assertIn(col, columns)

                self.assertEqual(columns["genres"]["notnull"], 1)
                self.assertEqual(columns["genres"]["dflt_value"], "'[]'")

                legacy_row = asyncio.run(
                    migrated_db.fetchone(
                        "SELECT * FROM user_library WHERE manga_id = ?",
                        "legacy-manga",
                    )
                )
                self.assertIsNotNone(legacy_row)
            finally:
                asyncio.run(migrated_db.close())

            # Repeated init must be idempotent.
            migrated_db2 = asyncio.run(init_db(db_path))
            try:
                rows2 = asyncio.run(
                    migrated_db2.fetchall("PRAGMA table_info(user_library)")
                )
                columns2 = {row["name"] for row in rows2}
                for col in expected:
                    self.assertIn(col, columns2)
                legacy_row2 = asyncio.run(
                    migrated_db2.fetchone(
                        "SELECT * FROM user_library WHERE manga_id = ?",
                        "legacy-manga",
                    )
                )
                self.assertIsNotNone(legacy_row2)
            finally:
                asyncio.run(migrated_db2.close())
        finally:
            os.remove(db_path)

    # -- Library age filtering ------------------------------------------------

    def test_get_library_filters_by_age(self):
        """Library should filter out age-restricted manga for underage users."""
        # Set user birth_date so age = 15 (under 16)
        asyncio.run(
            UserService(self.db).update_profile_metadata(
                _FAKE_PAYLOAD.uid,
                username="young_reader",
                birth_date="2011-06-15",
            )
        )

        # Add a safe manga and an erotica manga
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-safe-001",
                title="Safe Manga",
                content_rating="safe",
            )
        )
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-erotica-001",
                title="Erotica Manga",
                content_rating="erotica",
            )
        )

        self.app.dependency_overrides[get_user_age] = lambda: 15

        with TestClient(self.app) as client:
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        entry = data[0]
        self.assertEqual(entry["id"], "manga-safe-001")
        # Assert complete Manga response shape on filtered results.
        for field in (
            "description",
            "demographic",
            "status",
            "score",
            "rank",
            "popularity",
            "members",
            "favorites",
            "serialization",
            "chapters",
            "startYear",
            "endYear",
            "malId",
        ):
            self.assertIn(field, entry)
        for coll in ("authors", "genres"):
            self.assertIn(coll, entry)
            self.assertIsInstance(entry[coll], list)
        self.assertIn("library", entry)
        self.assertIn("contentRating", entry)
        self.assertIn("coverUrl", entry)
        self.assertNotIn("totalChaptersCount", entry)

    def test_get_library_allows_age_appropriate_content(self):
        """Library should show age-appropriate manga for users of sufficient age."""
        # Set user birth_date so age = 20 (over 18)
        asyncio.run(
            UserService(self.db).update_profile_metadata(
                _FAKE_PAYLOAD.uid,
                username="adult_reader",
                birth_date="2006-06-15",
            )
        )

        # Add safe and erotica manga
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-safe-001",
                title="Safe Manga",
                content_rating="safe",
            )
        )
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-erotica-001",
                title="Erotica Manga",
                content_rating="erotica",
            )
        )

        self.app.dependency_overrides[get_user_age] = lambda: 20

        with TestClient(self.app) as client:
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 2)
        ids = {m["id"] for m in data}
        self.assertIn("manga-safe-001", ids)
        self.assertIn("manga-erotica-001", ids)
        # Assert complete Manga response shape on filtered results.
        for entry in data:
            for field in (
                "description",
                "demographic",
                "status",
                "score",
                "rank",
                "popularity",
                "members",
                "favorites",
                "serialization",
                "chapters",
                "startYear",
                "endYear",
                "malId",
            ):
                self.assertIn(field, entry)
            for coll in ("authors", "genres"):
                self.assertIn(coll, entry)
                self.assertIsInstance(entry[coll], list)
            self.assertIn("library", entry)
            self.assertIn("contentRating", entry)
            self.assertNotIn("totalChaptersCount", entry)

    def test_get_library_guest_sees_only_safe(self):
        """Guest users (no birth_date) should only see safe manga in library."""
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-safe-001",
                title="Safe Manga",
                content_rating="safe",
            )
        )
        asyncio.run(
            UserService(self.db).add_to_library(
                _FAKE_PAYLOAD.uid,
                "manga-erotica-001",
                title="Erotica Manga",
                content_rating="erotica",
            )
        )

        # get_user_age returns None for guest
        self.app.dependency_overrides[get_user_age] = lambda: None

        with TestClient(self.app) as client:
            response = client.get(
                "/users/me/library",
                headers={"Authorization": "Bearer fake-token"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        entry = data[0]
        self.assertEqual(entry["id"], "manga-safe-001")
        # Assert complete Manga response shape on guest-filtered results.
        for field in (
            "description",
            "demographic",
            "status",
            "score",
            "rank",
            "popularity",
            "members",
            "favorites",
            "serialization",
            "chapters",
            "startYear",
            "endYear",
            "malId",
        ):
            self.assertIn(field, entry)
        for coll in ("authors", "genres"):
            self.assertIn(coll, entry)
            self.assertIsInstance(entry[coll], list)
        self.assertIn("library", entry)
        self.assertIn("contentRating", entry)
        self.assertNotIn("totalChaptersCount", entry)

    def test_openapi_library_item_route_includes_patch(self):
        with TestClient(self.app) as client:
            response = client.get("/openapi.json")

        self.assertEqual(response.status_code, 200)
        path_item = response.json()["paths"]["/users/me/library/{manga_id}"]
        self.assertIn("post", path_item)
        self.assertIn("patch", path_item)
        self.assertIn("delete", path_item)

    def test_openapi_me_route_includes_patch_contract(self):
        with TestClient(self.app) as client:
            response = client.get("/openapi.json")

        self.assertEqual(response.status_code, 200)
        openapi = response.json()
        path_item = openapi["paths"]["/users/me"]
        self.assertIn("get", path_item)
        self.assertIn("patch", path_item)
        patch_operation = path_item["patch"]
        self.assertEqual(
            patch_operation["requestBody"]["content"]["application/json"]["schema"][
                "$ref"
            ],
            "#/components/schemas/UpdateUserProfileRequest",
        )
        self.assertEqual(
            patch_operation["responses"]["200"]["content"]["application/json"][
                "schema"
            ]["$ref"],
            "#/components/schemas/UserProfile",
        )
        request_schema = openapi["components"]["schemas"]["UpdateUserProfileRequest"][
            "properties"
        ]
        response_schema = openapi["components"]["schemas"]["UserProfile"]["properties"]
        self.assertIn("username", request_schema)
        self.assertIn("birth_date", request_schema)
        self.assertIn("username", response_schema)
        self.assertIn("birth_date", response_schema)

    # -- PATCH /users/me/library/{manga_id}/progress ---------------------------

    def test_update_progress_returns_200(self):
        """PATCH progress with valid chapters_read returns updated metadata."""
        with TestClient(self.app) as client:
            client.post("/users/me/library/manga-1")
            response = client.patch(
                "/users/me/library/manga-1/progress",
                json={"chapters_read": 5},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["chapters_read"], 5)
        self.assertEqual(data["library_status"], "reading")
        self.assertIn("added_at", data)
        self.assertIn("updated_at", data)

    def test_update_progress_updates_in_get_library(self):
        """chapters_read persists and reflects in library response."""
        with TestClient(self.app) as client:
            client.post("/users/me/library/manga-1")
            client.patch(
                "/users/me/library/manga-1/progress",
                json={"chapters_read": 10},
            )
            response = client.get("/users/me/library")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["library"]["chapters_read"], 10)

    def test_update_progress_defaults_to_zero(self):
        """New library entries have chapters_read = 0."""
        with TestClient(self.app) as client:
            client.post("/users/me/library/manga-1")
            response = client.get("/users/me/library")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["library"]["chapters_read"], 0)

    def test_update_progress_nonexistent_returns_404(self):
        """PATCH progress for a manga not in library returns 404."""
        with TestClient(self.app) as client:
            response = client.patch(
                "/users/me/library/manga-nonexistent/progress",
                json={"chapters_read": 5},
            )

        self.assertEqual(response.status_code, 404)

    def test_update_progress_negative_returns_422(self):
        """PATCH progress with negative chapters_read returns 422."""
        with TestClient(self.app) as client:
            client.post("/users/me/library/manga-1")
            response = client.patch(
                "/users/me/library/manga-1/progress",
                json={"chapters_read": -1},
            )

        self.assertEqual(response.status_code, 422)

    def test_update_progress_unauthenticated_returns_401(self):
        """Anonymous users cannot update reading progress."""
        self.app.dependency_overrides.pop(get_current_user, None)
        self.app.dependency_overrides.pop(get_current_user_verified, None)
        with TestClient(self.app) as client:
            response = client.patch(
                "/users/me/library/manga-1/progress",
                json={"chapters_read": 5},
            )

        self.assertEqual(response.status_code, 401)

    def test_openapi_includes_progress_route(self):
        """OpenAPI schema includes the progress sub-path."""
        with TestClient(self.app) as client:
            response = client.get("/openapi.json")

        self.assertEqual(response.status_code, 200)
        path_item = response.json()["paths"]["/users/me/library/{manga_id}/progress"]
        self.assertIn("patch", path_item)


class UserAccountDeletionTests(unittest.TestCase):
    """Tests for DELETE /users/me account deletion."""

    def setUp(self):
        self.app = create_hermetic_test_app()
        self.db = asyncio.run(_make_test_db())
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.app.dependency_overrides[get_current_user_no_bootstrap] = self._fake_auth

        # Bootstrap user + library entry + preferences.
        svc = UserService(self.db)
        asyncio.run(svc.get_or_create_user(_FAKE_PAYLOAD))
        asyncio.run(svc.add_to_library(_FAKE_PAYLOAD.uid, "manga-1"))
        asyncio.run(svc.get_preferences(_FAKE_PAYLOAD.uid))

    def tearDown(self):
        self.app.dependency_overrides.clear()
        asyncio.run(self.db.close())

    @staticmethod
    async def _fake_auth() -> FirebaseTokenPayload:
        return _FAKE_PAYLOAD

    # -- Happy path ----------------------------------------------------------

    def test_delete_me_removes_user_and_data(self):
        with (
            patch("app.services.user_service.firebase_admin._apps", [True]),
            patch(
                "app.services.user_service.firebase_admin.auth.delete_user"
            ) as mock_delete_user,
        ):
            mock_delete_user.return_value = None
            with TestClient(self.app) as client:
                response = client.delete(
                    "/users/me",
                    headers={"Authorization": "Bearer fake-token"},
                )

        self.assertEqual(response.status_code, 204)
        mock_delete_user.assert_called_once_with(_FAKE_PAYLOAD.uid)

        # Verify local data is gone.
        user = asyncio.run(
            self.db.fetchone(
                "SELECT firebase_uid FROM users WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        self.assertIsNone(user)

    def test_delete_me_cleans_library_and_preferences(self):
        with (
            patch("app.services.user_service.firebase_admin._apps", [True]),
            patch("app.services.user_service.firebase_admin.auth.delete_user"),
        ):
            with TestClient(self.app) as client:
                client.delete(
                    "/users/me",
                    headers={"Authorization": "Bearer fake-token"},
                )

        library = asyncio.run(
            self.db.fetchall(
                "SELECT * FROM user_library WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        prefs = asyncio.run(
            self.db.fetchone(
                "SELECT * FROM reading_preferences WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        user = asyncio.run(
            self.db.fetchone(
                "SELECT * FROM users WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        self.assertEqual(len(library), 0)
        self.assertIsNone(prefs)
        self.assertIsNone(user)

    # -- Idempotency ---------------------------------------------------------

    def test_delete_me_idempotent_repeat(self):
        with (
            patch("app.services.user_service.firebase_admin._apps", [True]),
            patch(
                "app.services.user_service.firebase_admin.auth.delete_user",
                side_effect=firebase_auth_sdk.UserNotFoundError("not found"),
            ),
        ):
            with TestClient(self.app) as client:
                # First call.
                response1 = client.delete(
                    "/users/me",
                    headers={"Authorization": "Bearer fake-token"},
                )
                self.assertEqual(response1.status_code, 204)

                # Second call — same behavior, user already gone.
                response2 = client.delete(
                    "/users/me",
                    headers={"Authorization": "Bearer fake-token"},
                )

        self.assertEqual(response2.status_code, 204)

        # Verify data was still cleaned up.
        user = asyncio.run(
            self.db.fetchone(
                "SELECT firebase_uid FROM users WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        self.assertIsNone(user)

    # -- Firebase failure ----------------------------------------------------

    def test_delete_me_firebase_failure_aborts(self):
        with (
            patch("app.services.user_service.firebase_admin._apps", [True]),
            patch(
                "app.services.user_service.firebase_admin.auth.delete_user",
                side_effect=RuntimeError("Firebase timeout"),
            ),
        ):
            with TestClient(self.app) as client:
                response = client.delete(
                    "/users/me",
                    headers={"Authorization": "Bearer fake-token"},
                )

        self.assertEqual(response.status_code, 502)

        # Verify ALL local data is preserved (no partial cleanup).
        user = asyncio.run(
            self.db.fetchone(
                "SELECT firebase_uid FROM users WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        self.assertIsNotNone(user)

        library = asyncio.run(
            self.db.fetchall(
                "SELECT * FROM user_library WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        self.assertEqual(len(library), 1)

        prefs = asyncio.run(
            self.db.fetchone(
                "SELECT * FROM reading_preferences WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        self.assertIsNotNone(prefs)

    # -- CI/test mode (Firebase not initialized) -----------------------------

    def test_delete_me_skips_firebase_when_not_initialized(self):
        with patch("app.services.user_service.firebase_admin._apps", []):
            with TestClient(self.app) as client:
                response = client.delete(
                    "/users/me",
                    headers={"Authorization": "Bearer fake-token"},
                )

        self.assertEqual(response.status_code, 204)

        # Verify local data is gone despite no Firebase init.
        user = asyncio.run(
            self.db.fetchone(
                "SELECT firebase_uid FROM users WHERE firebase_uid = ?",
                _FAKE_PAYLOAD.uid,
            )
        )
        self.assertIsNone(user)

    # -- Unauthenticated -----------------------------------------------------

    def test_delete_me_unauthenticated(self):
        # Temporarily remove the auth override so real auth is enforced.
        self.app.dependency_overrides.pop(get_current_user_no_bootstrap, None)
        with TestClient(self.app) as client:
            response = client.delete("/users/me")

        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
