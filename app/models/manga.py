"""Pydantic models for manga data and library metadata."""

from pydantic import BaseModel, Field


class LibraryMetadata(BaseModel):
    """Metadata for a manga saved in the user's library."""

    library_status: str
    chapters_read: int = 0
    added_at: str
    updated_at: str


class Manga(BaseModel):
    """Manga model combining MangaDex fields with optional Jikan enrichment.

    The ``contentRating`` field drives age-gated access control.
    The ``library`` field is only present on authenticated library responses.
    """

    id: str
    title: str

    # Format type (from MangaDex originalLanguage mapping)
    type: str | None = None

    description: str | None = None
    coverUrl: str | None = None
    latestUploadedChapter: str | None = None
    lastChapter: str | None = None
    lastVolume: str | None = None
    chapterNumbersResetOnNewVolume: bool | None = None

    demographic: str | None = None
    status: str | None = None

    # Editorial / social (Jikan)
    score: float | None = None
    rank: int | None = None
    popularity: int | None = None
    members: int | None = None
    favorites: int | None = None

    # Native MangaDex rating and follow statistics.
    ratingAverage: float | None = None
    ratingBayesian: float | None = None
    ratingVotes: int | None = None
    follows: int | None = None

    authors: list[str] = Field(default_factory=list)
    artists: list[str] = Field(default_factory=list)
    serialization: str | None = None

    genres: list[str] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)
    formats: list[str] = Field(default_factory=list)
    content: list[str] = Field(default_factory=list)

    # Native MangaDex metadata; absent upstream values remain empty/None.
    originalLanguage: str | None = None
    altTitles: list[dict[str, str]] = Field(default_factory=list)
    availableTranslatedLanguages: list[str] = Field(default_factory=list)
    externalIds: dict[str, str] = Field(default_factory=dict)
    officialLinks: dict[str, str] = Field(default_factory=dict)

    # Lectura (MangaDex)
    chapters: int | None = None

    # Fechas
    startYear: int | None = None
    endYear: int | None = None

    # Content rating (MangaDex)
    contentRating: str | None = None

    # MAL cross-reference (from MangaDex links or Jikan enrichment)
    malId: int | None = None

    # User-library metadata (only present on authenticated library responses)
    library: LibraryMetadata | None = None
