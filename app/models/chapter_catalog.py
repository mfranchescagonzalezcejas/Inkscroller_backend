"""Response models for the language-independent MangaDex chapter catalog."""

from typing import Literal

from pydantic import BaseModel, Field


class ChapterReleaseOption(BaseModel):
    """Validated MangaDex release metadata needed to offer a reading option."""

    releaseId: str
    language: str
    mode: Literal["internal", "external"]
    scanlationGroupId: str | None = None
    scanlationGroupName: str | None = None
    externalUrl: str | None = None


class ChapterReleaseAvailability(BaseModel):
    """Language-specific release evidence; internal and external can coexist."""

    status: Literal["available", "unavailable", "unknown"]
    internalReleases: list[ChapterReleaseOption] = Field(default_factory=list)
    externalReleases: list[ChapterReleaseOption] = Field(default_factory=list)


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
    releaseAvailability: ChapterReleaseAvailability | None = None


class ChapterLanguageCoverage(BaseModel):
    """Feed record counts include duplicates; unique counts are valid distinct UUIDs."""

    language: str
    status: Literal["complete", "partial", "unknown"]
    observedReleaseCount: int = Field(
        default=0, description="Feed records observed, including duplicate UUIDs."
    )
    uniqueReleaseCount: int = Field(
        default=0, description="Distinct valid release UUIDs among observed records."
    )
    matchedReleaseCount: int = 0
    unmatchedReleaseCount: int = 0
    malformedReleaseCount: int = 0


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
    availabilityCoverage: ChapterLanguageCoverage | None = None


class RelatedMangaWork(BaseModel):
    """One authorized, directed MangaDex relationship and native target metadata."""

    relationResourceId: str | None = None
    mangaId: str
    relationType: str
    direction: Literal["source_to_related"]
    title: str
    coverUrl: str | None = None
    demographic: str | None = None
    contentRating: str
    status: str | None = None
    originalLanguage: str | None = None


class RelatedMangaWorksResponse(BaseModel):
    """Bounded related works without counts that could reveal filtered targets."""

    mangaId: str
    data: list[RelatedMangaWork]
    coverage: Literal["complete", "partial", "unknown"]
