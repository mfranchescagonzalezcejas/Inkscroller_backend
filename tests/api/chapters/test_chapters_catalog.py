import unittest
from importlib.util import find_spec
from unittest.mock import AsyncMock

if find_spec("fastapi") is None:
    raise unittest.SkipTest("fastapi is not installed")

from app.core.age import can_access_content, can_access_demographic
from app.core.dependencies import (
    get_chapter_catalog_service,
    get_manga_service,
    get_user_age,
)
from app.core.cache import SimpleCache
from app.models.chapter_catalog import (
    CatalogChapter,
    ChapterCatalogCoverage,
    ChapterCatalogEditorialMetadata,
    ChapterCatalogIdentity,
    ChapterCatalogResponse,
    ChapterCatalogSourceProvenance,
    RelatedMangaWork,
    RelatedMangaWorksResponse,
)
from app.services.chapter_catalog_service import (
    ChapterCatalogService,
    RelatedMangaSourceAccessError,
)
from fastapi.testclient import TestClient
from tests.api.helpers import create_hermetic_test_app


MANGA_ID = "75ee72ab-c6bf-4b87-badd-de839156934c"


def _catalog_response(manga_id: str) -> ChapterCatalogResponse:
    return ChapterCatalogResponse(
        mangaId=manga_id,
        data=[
            CatalogChapter(
                catalogKey="mdx-cat-v1:stable-key",
                volume=None,
                chapter="0",
                isUnavailable=True,
                releaseCount=1,
                identityConfidence="aggregate_bucket",
            )
        ],
        limit=200,
        offset=0,
        hasMore=False,
        nextOffset=None,
        provisionalCatalogEntryCount=1,
        editorialMetadata=ChapterCatalogEditorialMetadata(
            lastChapter="0",
            lastVolume=None,
            chapterNumbersResetOnNewVolume=False,
        ),
        sourceProvenance=ChapterCatalogSourceProvenance(
            provider="mangadex",
            endpoint=f"/manga/{manga_id}/aggregate",
            languageIndependent=True,
            includeUnavailable=True,
        ),
        coverage=ChapterCatalogCoverage(
            status="complete",
            observedAggregateEntries=1,
            malformedEntryCount=0,
            unknownAvailabilityCount=0,
        ),
        identity=ChapterCatalogIdentity(
            resolvedLogicalChapterCount=1,
            ambiguousEntryCount=0,
            unresolvedEntryCount=0,
        ),
    )


class _FakeMangaService:
    def __init__(self, mangas: dict[str, dict]) -> None:
        self.mangas = mangas
        self.calls: list[tuple[str, int | None, bool]] = []

    async def get_by_id(
        self,
        manga_id: str,
        user_age: int | None = None,
        skip_age_filter: bool = False,
        language: str | None = None,
        skip_enrichment: bool = False,
    ) -> dict | None:
        self.calls.append((manga_id, user_age, skip_age_filter))
        manga = self.mangas.get(manga_id)
        if manga is None:
            return None
        if not skip_age_filter and not (
            can_access_demographic(
                manga.get("demographic"), user_age, manga.get("contentRating")
            )
            and can_access_content(manga.get("contentRating"), user_age)
        ):
            return None
        return dict(manga)


class _FakeChapterCatalogService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict, int, int, str | None]] = []
        self.related_calls: list[tuple[str, int | None]] = []

    async def get_catalog(
        self,
        manga_id: str,
        editorial_metadata: dict,
        limit: int = 200,
        offset: int = 0,
        language: str | None = None,
    ) -> ChapterCatalogResponse:
        self.calls.append((manga_id, editorial_metadata, limit, offset, language))
        return _catalog_response(manga_id)

    async def get_related_works(
        self, manga_id: str, user_age: int | None
    ) -> RelatedMangaWorksResponse:
        self.related_calls.append((manga_id, user_age))
        return RelatedMangaWorksResponse(
            mangaId=manga_id,
            coverage="complete",
            data=[
                RelatedMangaWork(
                    relationResourceId="8f1c3683-df8f-47de-a59a-e64c7dd36f6a",
                    mangaId="a1c7c817-4e59-43b7-9365-09675a149a6f",
                    relationType="adapted_from",
                    direction="source_to_related",
                    title="One Piece",
                    contentRating="safe",
                )
            ],
        )


class TestMangaChapterCatalogRoute(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_hermetic_test_app()
        self.catalog_service = _FakeChapterCatalogService()
        self.manga_service = _FakeMangaService(
            {
                MANGA_ID: {
                    "id": MANGA_ID,
                    "title": "Example",
                    "contentRating": "safe",
                    "demographic": "shounen",
                    "lastChapter": "0",
                    "lastVolume": None,
                    "chapterNumbersResetOnNewVolume": False,
                }
            }
        )
        self.user_age: int | None = 18
        self.app.dependency_overrides[get_chapter_catalog_service] = lambda: (
            self.catalog_service
        )
        self.app.dependency_overrides[get_manga_service] = lambda: self.manga_service
        self.app.dependency_overrides[get_user_age] = lambda: self.user_age

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    def test_catalog_route_serializes_global_catalog_and_openapi(self):
        with TestClient(self.app) as client:
            response = client.get(
                f"/chapters/manga/{MANGA_ID}/catalog?limit=10&offset=0"
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["mangaId"], MANGA_ID)
        self.assertEqual(body["data"][0]["chapter"], "0")
        self.assertTrue(body["data"][0]["isUnavailable"])
        self.assertEqual(body["editorialMetadata"]["lastChapter"], "0")
        self.assertTrue(body["sourceProvenance"]["languageIndependent"])
        self.assertTrue(body["sourceProvenance"]["includeUnavailable"])
        self.assertEqual(self.catalog_service.calls[0][2:], (10, 0, None))

        operation = self.app.openapi()["paths"]["/chapters/manga/{manga_id}/catalog"][
            "get"
        ]
        self.assertIn("limit", {item["name"] for item in operation["parameters"]})
        self.assertIn(
            "ChapterCatalogResponse",
            str(operation["responses"]["200"]["content"]["application/json"]),
        )
        schema = self.app.openapi()["components"]["schemas"]["ChapterCatalogCoverage"]
        self.assertIn("editorialCompleteness", schema["properties"])
        parameter_names = {item["name"] for item in operation["parameters"]}
        self.assertIn("language", parameter_names)
        self.assertNotIn("translatedLanguage[]", parameter_names)

    def test_explicit_language_enriches_catalog_without_replacing_global_entries(self):
        with TestClient(self.app) as client:
            response = client.get(
                f"/chapters/manga/{MANGA_ID}/catalog?language=es&limit=10"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.catalog_service.calls[0][4], "es")
        self.assertIn(
            "language",
            {
                item["name"]
                for item in self.app.openapi()["paths"][
                    "/chapters/manga/{manga_id}/catalog"
                ]["get"]["parameters"]
            },
        )
        self.assertEqual(
            response.json()["data"][0]["catalogKey"], "mdx-cat-v1:stable-key"
        )

    def test_access_is_rechecked_before_catalog_cache_service_on_every_request(self):
        self.manga_service.mangas[MANGA_ID]["contentRating"] = "erotica"

        with TestClient(self.app) as client:
            allowed = client.get(f"/chapters/manga/{MANGA_ID}/catalog")
            self.user_age = None
            denied = client.get(f"/chapters/manga/{MANGA_ID}/catalog")

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(len(self.catalog_service.calls), 1)

    def test_unknown_manga_remains_404_and_invalid_id_is_422(self):
        with TestClient(self.app) as client:
            missing = client.get(
                "/chapters/manga/00000000-0000-0000-0000-000000000000/catalog"
            )
            invalid = client.get("/chapters/manga/not-a-uuid/catalog")

        self.assertEqual(missing.status_code, 404)
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(self.catalog_service.calls, [])

    def test_catalog_limit_is_bounded_by_route_contract(self):
        with TestClient(self.app) as client:
            too_large = client.get(f"/chapters/manga/{MANGA_ID}/catalog?limit=501")
            too_small = client.get(f"/chapters/manga/{MANGA_ID}/catalog?limit=0")

        self.assertEqual(too_large.status_code, 422)
        self.assertEqual(too_small.status_code, 422)
        self.assertEqual(self.catalog_service.calls, [])

    def test_related_works_route_is_additive_and_serializes_direction(self):
        with TestClient(self.app) as client:
            response = client.get(f"/chapters/manga/{MANGA_ID}/related-works")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"][0]["relationType"], "adapted_from")
        self.assertEqual(response.json()["data"][0]["direction"], "source_to_related")
        self.assertEqual(self.catalog_service.related_calls, [(MANGA_ID, 18)])
        self.assertIn(
            "/chapters/manga/{manga_id}/related-works",
            self.app.openapi()["paths"],
        )

    def test_related_works_source_denial_happens_before_service(self):
        self.catalog_service.get_related_works = AsyncMock(
            side_effect=RelatedMangaSourceAccessError(403)
        )

        with TestClient(self.app) as client:
            response = client.get(f"/chapters/manga/{MANGA_ID}/related-works")

        self.assertEqual(response.status_code, 403)
        self.catalog_service.get_related_works.assert_awaited_once_with(MANGA_ID, 18)

    def test_explicit_language_is_validated_without_fallback(self):
        with TestClient(self.app) as client:
            invalid = client.get(
                f"/chapters/manga/{MANGA_ID}/catalog?language=not_a_language_code"
            )
            normalized = client.get(
                f"/chapters/manga/{MANGA_ID}/catalog?language=ES_la"
            )

        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(normalized.status_code, 200)
        self.assertEqual(self.catalog_service.calls[0][4], "es-la")


class TestRelatedWorksHttpWarmCache(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_hermetic_test_app()
        self.user_age: int | None = 18
        self.client = AsyncMock()
        self.client.get_manga.return_value = {
            "result": "ok",
            "response": "entity",
            "data": {
                "id": MANGA_ID,
                "type": "manga",
                "attributes": {
                    "title": {"en": "Source"},
                    "contentRating": "safe",
                    "publicationDemographic": "shounen",
                },
                "relationships": [],
            },
        }
        self.client.get_manga_relations.return_value = {
            "result": "ok",
            "response": "collection",
            "total": 1,
            "data": [
                {
                    "id": "8f1c3683-df8f-47de-a59a-e64c7dd36f6a",
                    "type": "manga_relation",
                    "attributes": {"relation": "adapted_from"},
                    "relationships": [
                        {"id": "a1c7c817-4e59-43b7-9365-09675a149a6f", "type": "manga"}
                    ],
                }
            ],
        }
        self.client.get_manga_list_by_ids.return_value = {
            "result": "ok",
            "response": "collection",
            "total": 1,
            "offset": 0,
            "limit": 1,
            "data": [
                {
                    "id": "a1c7c817-4e59-43b7-9365-09675a149a6f",
                    "type": "manga",
                    "attributes": {
                        "title": {"en": "Restricted destination title"},
                        "contentRating": "erotica",
                        "publicationDemographic": "shounen",
                        "status": "completed",
                    },
                    "relationships": [],
                }
            ],
        }
        cache = SimpleCache()
        self.catalog_service = ChapterCatalogService(self.client, cache)
        self.manga_service = _FakeMangaService(
            {
                MANGA_ID: {
                    "id": MANGA_ID,
                    "title": "Source",
                    "contentRating": "safe",
                    "demographic": "shounen",
                }
            }
        )
        self.app.dependency_overrides[get_chapter_catalog_service] = lambda: (
            self.catalog_service
        )
        self.app.dependency_overrides[get_manga_service] = lambda: self.manga_service
        self.app.dependency_overrides[get_user_age] = lambda: self.user_age

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    def test_allowed_then_guest_warm_cache_isolation_and_coverage_privacy(self) -> None:
        with TestClient(self.app) as client:
            adult = client.get(f"/chapters/manga/{MANGA_ID}/related-works")
            self.user_age = None
            guest = client.get(f"/chapters/manga/{MANGA_ID}/related-works")

        self.assertEqual(adult.status_code, 200)
        self.assertEqual(len(adult.json()["data"]), 1)
        self.assertEqual(guest.status_code, 200)
        self.assertEqual(guest.json()["data"], [])
        self.assertEqual(adult.json()["coverage"], guest.json()["coverage"])
        self.assertEqual(guest.json()["coverage"], "complete")
        guest_json = guest.text
        self.assertNotIn("a1c7c817-4e59-43b7-9365-09675a149a6f", guest_json)
        self.assertNotIn("8f1c3683-df8f-47de-a59a-e64c7dd36f6a", guest_json)
        self.assertNotIn("adapted_from", guest_json)
        self.assertNotIn("Restricted destination title", guest_json)
        self.client.get_manga_relations.assert_awaited_once()
        self.assertEqual(self.client.get_manga_list_by_ids.await_count, 2)


class TestWarmCatalogCacheAccessIsolation(unittest.TestCase):
    def test_denied_request_cannot_read_or_return_a_warm_global_catalog(self):
        app = create_hermetic_test_app()
        cache = SimpleCache(ttl_seconds=300)
        client = AsyncMock()
        client.get_manga_aggregate.return_value = {
            "result": "ok",
            "volumes": {
                "none": {
                    "volume": "none",
                    "chapters": {
                        "1": {
                            "chapter": "1",
                            "id": "00000000-0000-4000-8000-000000000001",
                            "others": [],
                            "count": 1,
                            "isUnavailable": False,
                        }
                    },
                }
            },
        }
        client.get_chapters.return_value = {"data": [], "total": 0}
        catalog_service = ChapterCatalogService(client, cache)
        manga_service = _FakeMangaService(
            {
                MANGA_ID: {
                    "id": MANGA_ID,
                    "title": "Restricted example",
                    "contentRating": "erotica",
                    "demographic": "seinen",
                    "lastChapter": "1",
                }
            }
        )
        user_age: int | None = 18
        app.dependency_overrides[get_chapter_catalog_service] = lambda: catalog_service
        app.dependency_overrides[get_manga_service] = lambda: manga_service
        app.dependency_overrides[get_user_age] = lambda: user_age

        try:
            with TestClient(app) as test_client:
                allowed = test_client.get(
                    f"/chapters/manga/{MANGA_ID}/catalog?language=es"
                )
                self.assertEqual(allowed.status_code, 200)
                self.assertIsNotNone(cache.get(f"chapter-catalog:v1:global:{MANGA_ID}"))
                warm = test_client.get(
                    f"/chapters/manga/{MANGA_ID}/catalog?language=es"
                )
                self.assertEqual(warm.status_code, 200)
                client.get_manga_aggregate.assert_awaited_once_with(MANGA_ID)
                client.get_chapters.assert_awaited_once()

                user_age = None
                denied = test_client.get(
                    f"/chapters/manga/{MANGA_ID}/catalog?language=es"
                )

            self.assertEqual(denied.status_code, 403)
            client.get_manga_aggregate.assert_awaited_once_with(MANGA_ID)
            client.get_chapters.assert_awaited_once()
            self.assertIsNotNone(cache.get(f"chapter-catalog:v1:global:{MANGA_ID}"))
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
