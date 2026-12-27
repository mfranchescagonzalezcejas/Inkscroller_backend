"""Response models for the language-independent MangaDex chapter catalog."""

from typing import Literal

from pydantic import BaseModel


class CatalogChapter(BaseModel):
    """One provisional logical chapter derived from a MangaDex aggregate bucket."""

    catalogKey: str
    volume: str | None = None
    chapter: str | None = None
    isUnavailable: bool | None = None
    releaseCount: int | None = None
    identityConfidence: Literal[
        "aggregate_bucket", "release_membership", "ambiguous", "unresolved"
    ]
    aggregateRecordCount: int = 1


class ChapterCatalogEditorialMetadata(BaseModel):
    """Editorial values reported by the MangaDex manga record, not inferred."""

    lastChapter: str | None = None
    lastVolume: str | None = None
    chapterNumbersResetOnNewVolume: bool | None = None


class ChapterCatalogSourceProvenance(BaseModel):
    """Upstream scope for the normalized chapter catalog."""

    provider: Literal["mangadex"] = "mangadex"
    endpoint: str
    languageIndependent: bool = True
    includeUnavailable: bool = True


class ChapterCatalogCoverage(BaseModel):
    """Structural coverage; editorial totals are intentionally not inferred."""

    status: Literal["complete", "partial", "empty", "unknown"]
    observedAggregateEntries: int = 0
    malformedEntryCount: int = 0
    unknownAvailabilityCount: int = 0
    editorialCompleteness: Literal["unknown"] = "unknown"


class ChapterCatalogIdentity(BaseModel):
    """Counts distinguish observed provisional keys from confident identities."""

    provisionalCatalogEntryCount: int = 0
    resolvedLogicalChapterCount: int = 0
    ambiguousEntryCount: int = 0
    unresolvedEntryCount: int = 0


class ChapterCatalogResponse(BaseModel):
    """Paged chapter catalog with source scope and explicit identity limitations."""

    mangaId: str
    data: list[CatalogChapter]
    limit: int
    offset: int
    hasMore: bool
    nextOffset: int | None = None
    provisionalCatalogEntryCount: int
    editorialMetadata: ChapterCatalogEditorialMetadata
    sourceProvenance: ChapterCatalogSourceProvenance
    coverage: ChapterCatalogCoverage
    identity: ChapterCatalogIdentity
