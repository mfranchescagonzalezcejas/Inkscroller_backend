"""Read-only server policy resolution for the public Latest Chapters feed."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from app.core.age import compute_age
from app.core.db_adapter import DatabaseAdapter
from app.core.firebase_auth import FirebaseTokenPayload

_SAFE: frozenset[str] = frozenset({"safe"})
_SUGGESTIVE: frozenset[str] = frozenset({"safe", "suggestive"})
_ALL_RATINGS: frozenset[str] = frozenset(
    {"safe", "suggestive", "erotica", "pornographic"}
)


@dataclass(frozen=True, slots=True)
class LatestChaptersPolicy:
    """Effective, non-identifying authorization dimensions for one request."""

    user_age: int | None
    eligibility: str
    allowed_content_ratings: frozenset[str]

    @property
    def cache_scope(self) -> str:
        """Return a stable policy label without a user identifier or PII."""
        ratings = ",".join(sorted(self.allowed_content_ratings))
        return f"{self.eligibility}:ratings={ratings}"

    @property
    def age_tier(self) -> str:
        """Return the coarsest age dimension needed by existing demographic gates."""
        if self.user_age is None:
            return "unknown"
        if self.user_age < 16:
            return "under-16"
        if self.user_age < 18:
            return "16-17"
        return "adult"


class LatestChaptersPolicyResolver:
    """Resolve Latest Chapters permissions without bootstrapping profile rows."""

    def __init__(self, db: DatabaseAdapter) -> None:
        """Create a resolver backed only by the existing database abstraction."""
        self._db = db

    async def resolve(self, user: FirebaseTokenPayload | None) -> LatestChaptersPolicy:
        """Resolve public, optional-auth policy from current claims and persisted data.

        A missing profile, an unverified claim, incomplete profile fields, and
        malformed persisted preference data are restrictive Safe-only states.
        Database exceptions are deliberately allowed to reach the existing
        application error handler instead of being mistaken for NULL.
        """
        if user is None:
            return self._safe_policy("guest")
        if not user.email_verified:
            return self._safe_policy("unverified")
        if not user.uid:
            return self._safe_policy("incomplete-profile")

        profile = await self._db.fetchone(
            "SELECT firebase_uid, username, birth_date "
            "FROM users WHERE firebase_uid = ?",
            user.uid,
        )
        if profile is None or profile.get("firebase_uid") != user.uid:
            return self._safe_policy("incomplete-profile")

        username = profile.get("username")
        if not isinstance(username, str) or not username.strip():
            return self._safe_policy("incomplete-profile")

        birth_date = self._parse_birth_date(profile.get("birth_date"))
        age = compute_age(birth_date)
        if age is None:
            return self._safe_policy("unknown-age")
        if age < 16:
            return self._safe_policy("under-16", age)

        preferences = await self._db.fetchone(
            "SELECT content_rating_filter "
            "FROM reading_preferences WHERE firebase_uid = ?",
            user.uid,
        )
        # A successful no-row read and an explicit SQL NULL both confirm no
        # selection. An omitted or malformed field is not authoritative NULL.
        if preferences is None:
            return self._default_policy(age)
        if "content_rating_filter" not in preferences:
            return self._safe_policy(self._eligible_class(age), age)

        stored = preferences["content_rating_filter"]
        if stored is None:
            return self._default_policy(age)
        if stored == "safe":
            return self._safe_policy(self._eligible_class(age), age)
        if stored == "suggestive":
            return self._suggestive_policy(age)
        if stored == "all":
            if age >= 18:
                return LatestChaptersPolicy(age, "eligible-adult", _ALL_RATINGS)
            return self._safe_policy("eligible-teen", age)

        # Includes non-string values and unknown/malformed stored tokens.
        return self._safe_policy(self._eligible_class(age), age)

    @staticmethod
    def _parse_birth_date(value: object) -> date | None:
        """Parse only an authoritative date value; malformed data stays unknown."""
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None

    @staticmethod
    def _eligible_class(age: int) -> str:
        return "eligible-teen" if age < 18 else "eligible-adult"

    @classmethod
    def _default_policy(cls, age: int) -> LatestChaptersPolicy:
        if age < 18:
            return cls._suggestive_policy(age)
        return LatestChaptersPolicy(age, "eligible-adult", _SUGGESTIVE)

    @classmethod
    def _suggestive_policy(cls, age: int) -> LatestChaptersPolicy:
        return LatestChaptersPolicy(age, cls._eligible_class(age), _SUGGESTIVE)

    @staticmethod
    def _safe_policy(
        eligibility: str, user_age: int | None = None
    ) -> LatestChaptersPolicy:
        return LatestChaptersPolicy(user_age, eligibility, _SAFE)
