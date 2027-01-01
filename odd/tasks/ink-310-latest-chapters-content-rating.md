# INK-310 — Latest Chapters Content Rating and cache isolation
Branch: `fix/310-latest-chapters-content-rating` · Baseline: `50713bf65ef9a20b49476a4e478e48a2e3277c2b` / tree `d5179486e08e3865f528044999f93c26377cf567` · Delivery: WU2.4 contract freeze only · Runner: `pytest`
Scope: WU2 native ODD contract and final decision freeze; no source or test implementation. WU3 owns hermetic RED tests only; WU4 owns production implementation/GREEN.

## Specs

### S1 — Frozen Latest Chapters authorization contract
Authorized later implementation scope: `/chapters/latest` and its directly-required endpoint-local read-only auth/profile/preference resolver, chapter service, HomeChapter response model, MangaDex chapter/manga bulk client use, v5 cache behavior and hermetic backend tests. Do not change global authorization/preference/age helpers or unrelated endpoints. Latest Chapters remains public with optional authentication. Unauthenticated and authenticated-ineligible users resolve Safe, subject to existing auth error contracts; eligible authenticated users resolve effective persisted preference. Preserve existing invalid/expired-token behavior. Resolve and normalize policy for each request before any filtered-result cache lookup; requests initiated after a successful preference update see the newly persisted policy before cache lookup. A failed/malformed/invalid policy resolution yields Safe when a successful response is appropriate and never defaults to Suggestive/All. Exclude missing, malformed, invalid and unknown upstream ratings, including on explicit All. Preserve existing demographic authorization.

Reconciled proposed matrix (not yet implemented):
| Server-resolved session/profile | Stored preference result | Effective policy |
| --- | --- | --- |
| Guest/unauthenticated | Not read/any | Safe only |
| Authenticated but unverified, incomplete/non-authoritative profile, unknown age, or age <16 | Any/none | Safe only |
| Eligible age 16–17 | Successfully read `NULL`/no row (confirmed absence) | Suggestive (Safe + Suggestive) |
| Eligible age 16–17 | `safe` | Safe only |
| Eligible age 16–17 | `suggestive` | Suggestive (Safe + Suggestive) |
| Eligible age 16–17 | `all` | Safe only; All is disallowed |
| Eligible adult (18+) | Successfully read `NULL`/no row (confirmed absence) | Suggestive (Safe + Suggestive) |
| Eligible adult (18+) | `safe` | Safe only |
| Eligible adult (18+) | `suggestive` | Suggestive (Safe + Suggestive) |
| Eligible adult (18+) | `all` in a successful authoritative read | All four recognized ratings |
| Any identity with failed, malformed, omitted or invalid policy resolution | Not authoritative | Safe only when response is appropriate; otherwise preserve applicable operational/auth error |

Rating mappings are exact: `safe` → `[safe]`; `suggestive` → `[safe, suggestive]`; eligible, explicitly persisted `all` → `[safe, suggestive, erotica, pornographic]`. Stored values never exceed the age/profile ceiling. A successful DB read with no preference row or a row whose `content_rating_filter` is SQL `NULL` is confirmed absence/default; a failed read is never absence. Invalid stored data is not a default. Explicit persisted All is represented by the stored token `all`, not by null, omission, inferred age, or client pending state. The age-16/17 disallowed-All fallback to Safe is consistent with the current INK-300 ODD contract: L6 says persisted but currently disallowed ratings resolve to Safe and remain separately visible, not Suggestive (`odd/tasks/ink-300-effective-content-rating.md:383–385`).

Eligibility reconciliation: Flutter INK-300's current eligibility requires a signed-in verified user, an authoritative profile whose UID matches the auth user, non-empty username, birth date, and no auth/profile loading, profile-completion/registration pending, or profile-refresh error (`content_rating_eligibility_provider.dart:69–97`). The backend profile has `username` and `birth_date`; use equivalent server-authoritative completeness conditions for this endpoint only. Current backend `get_user_age` calls `get_or_create_user`, and current `UserService.get_preferences` creates defaults on a miss; both are incompatible with this WU's no-bootstrap-write constraint. Implement later with a separate read-only endpoint path; do not call those mutating flows or change them globally. Current `get_current_user_optional` does not enforce verified email, so the endpoint-local resolver must inspect the verified claim; absent/invalid credentials remain guest Safe.

Historical backend manga-list defaults differ: `MangaService._age_allowed_content_ratings` uses Safe below 16, Safe+Suggestive at 16–17, and all four at 18+ when no preference is passed. The new proposal intentionally defines Suggestive as the default for all eligible users and All as an adult-only explicit persisted override, matching INK-300's approved user policy. Keep this endpoint-local; do not silently alter manga listing/search or global helpers. Existing `ReadingPreferences.content_rating_filter` supports nullable persistence and configured accepted values; `model_fields_set` distinguishes omitted from explicit null on update. Its resolver does not currently feed `/chapters/latest`.

### S2 — Isolate filtering from shared chapter cache
Recommend policy-partitioned derived-result caching. Resolve policy before lookup, then use a new v5 Latest Chapters namespace; v4 keys/results are never read. Key dimensions: normalized language, requested limit, a non-identifying age eligibility tier (unknown, under-16, 16–17, adult), profile/verification readiness class where it changes demographic behavior, canonical effective rating set/policy, and any actual endpoint input that changes existing demographic filtering. Do not put exact birth date/age, UID, email or other PII in the key. This tier preserves every age-dependent authorization outcome without storing exact age. Semantically equivalent effective policies may share; incompatible policy fingerprints cannot. Latest Chapters does not currently consume persisted `demographic_filter`; do not add that filter in this WU. Preserve the existing age/content-dependent `can_access_demographic` restriction and include its policy inputs in the key. Keep the existing shared `SimpleCache` 300-second TTL and 1,000-entry LRU bounds. Preserve the single bulk manga hydration (`get_manga_list_by_ids`), existing candidate ordering, readability/future-date filters, per-manga cap and limit. Filter/classify in bulk; no per-chapter manga lookups or N+1 requests.

Raw shared candidate caching with per-request authorization can also be safe if every return path re-applies policy, but it requires a broader layering change and a complete audit of cached candidate shape/filtering. Reject it for this bounded WU absent evidence that policy partitioning cannot be done safely. Do not key by raw preference string when it does not affect output; key by a canonical complete effective policy. A restrictive resolution-failure scope must never fall back to a broader/default cache key.

### S3 — Additive Chapter response compatibility and client responsibility
Add additive `contentRating` to backend `HomeChapter` only, using the existing Manga wire spelling and type convention (`str | None` in `app/models/manga.py:74–75`); Latest Chapters must only serialize one of the four recognized non-null values after fail-closed filtering. Keep current route and request contract: `/chapters/latest?limit=...&lang=...`; do not add a client-supplied rating/auth policy parameter. Preserve response ordering, per-manga cap, readability, limits and existing fields. Prove old clients ignore the additive optional field and update backend HTTP/OpenAPI compatibility tests.

Flutter INK-300 evidence: its current Latest Chapters GET sends only `limit` (`home_remote_ds_impl.dart:14–25`); `HomeChapterModel` and domain `HomeChapter` omit `contentRating` (`home_chapter_model.dart:3–40`, `home_chapter.dart:1–24`). The backend model has no field today (`app/models/home_chapter.py:8–20`). `homeLatestChaptersProvider` currently has neither `CatalogueContext` nor `CatalogueOperationContext` (INK-300 ODD L47; lines 2995–3003). INK-300 WU2.3F remains Case C/pending until this backend contract is implemented, integrated and DEV-validated; this document does not unblock Flutter or claim compatibility. WU2.3F owns endpoint-local fail-closed handling for incompatible Latest Chapters responses, parsing/retaining the additive field, current-session/effective-rating context, immediate restrictive presentation, stale-response rejection, session isolation and refetch after preference confirmation. No global Flutter All helper change or new query parameter is authorized. Flutter's repository-local cache context is separate from backend cache keys; backend keys must not copy user IDs.

### S4 — Frozen work-unit and safety boundaries
WU2.4 changes only this ODD artifact. No backend source/tests, Flutter files/index/refs/worktrees, dependencies, DB, external systems, CI/CD, Jira/Notion/GitLab/GitHub, infrastructure, commit/push/merge/deployment, Coolify or PROD changes. No SDD/OpenSpec. Do not start RED or source implementation now. Do not start/repair/modify RDD review authority; preserve unresolved/quarantined history and make no approval claim. WU3 is hermetic RED tests only; WU4 is implementation/GREEN; WU5 independent verification, required quality gates and RDD assessment subject to current authority limitations; WU6 publication/integration; WU7 DEV deployment/acceptance; WU8 documentation and downstream dependency reconciliation. Do not infer publication/deployment permission from this plan. Keep INK-272/296/297/298 behavior intact; no other catalogue endpoints are in scope.

## Tasks
- T1 (S1-S4) — inline — completed — read-only baseline, repository contracts and prior ODD records reconciled; created this WU2 document. Risk: none for this documentation-only WU; implementation risk: item 2 (age/content authorization and cache-hit enforcement). Commit: none.
- T2 (S1-S4) — inline — completed (test-only RED captured; preference-lookup failure coverage deferred to WU4 because no policy resolver interface exists on the baseline) — WU3: hermetic tests only; no production implementation. Exact evidence is in L12.
- T3 (S1-S4) — inline — completed — WU4: endpoint-local production implementation/GREEN and full required quality gates; preserve frozen policy, v5 cache and old endpoint behavior. Exact evidence is in L16. Commit: none.
- T4 (S1-S4) — inline — completed — WU5: independent verification, required quality gates, WU5.3A/B native RDD work, and WU5.3C evidence reconciliation completed with documented historical-authority limitations. Native approval applies only to exact R2 and is burned; the pre-PR gate reports delivery unmanaged. No candidate admission or publication was performed. Evidence: L16, L18-L19.
- T5 (S1-S4) — inline — completed — WU6 integrated by GitLab MR !72 at merge commit `8543a6031c251ba76bde9697990e52d2f3ca5764`; GitHub mirror PR #148 reconciled to the same commit. Pre-merge pipeline `3270221375` and final post-merge pipeline `3270232402` both SUCCESS. GitHub Actions and redundant required checks retired; GitLab CI remains mandatory pending centralized Jenkins verification. R3/R4 were admitted under ordinary repository policy, not native RDD approval. Evidence: L20.
- T6 (S1-S4) — inline — completed with documented limitation — WU7 DEV deployment #24, UUID `ln3oaeuc9agoryceuihjzw7d`, reported at integrated baseline `8543a6031c251ba76bde9697990e52d2f3ca5764`; health checks and internal/external OpenAPI PASS; no migrations. WU7.5D.4 acceptance is `PASS_WITH_DOCUMENTED_LIMITATION`; its authenticated inventory remains INCONCLUSIVE and the live matrix is incomplete. Evidence and limits: L20.
- T7 (S1-S4) — inline — pending — WU8 documentation publication and external/downstream reconciliation remain outstanding. This WU8.1 local ODD append is not published; keep INK-300 WU2.3F acceptance PENDING and do not close INK-310.

## Log
### L1 — User request (verbatim)
INK-310 — Latest Chapters Content Rating and cache isolation

Execute WU2 only: native ODD contract definition and
implementation planning using Gentle AI 5.5.1,
OpenCode and Engram.

Do not use SDD or OpenSpec.

BASELINE

Repository: Inkscroller_backend
Branch: fix/310-latest-chapters-content-rating
HEAD: 50713bf65ef9a20b49476a4e478e48a2e3277c2b
Tree: d5179486e08e3865f528044999f93c26377cf567
Expected initial worktree: clean.

Jira: INK-310.
Blocks INK-300 Flutter WU2.3F.
INK-298 is closed with DEV
PASS_WITH_DOCUMENTED_LIMITATION.

Read AGENTS.md, native ODD instructions and previous
odd/tasks documents for INK-272, INK-296, INK-297
and INK-298.

Recover relevant project context from Engram.
Jira access is read-only.
Do not modify external systems.

VERIFIED STATIC FINDINGS

B01: GET /chapters/latest ignores the user's
Content Rating preference.

B02: latest chapter cache key contains language,
limit and age, but no effective content-rating
dimension. Cache hits return immediately.

B03: HomeChapter lacks contentRating.

B04: missing classification can pass existing
filtering.

Runtime reproduction has not yet been performed.
Do not claim a demonstrated cross-user leak
before RED evidence.

OUTCOME

Latest Chapters must expose only manga chapters
permitted by the effective user content-rating
and age/demographic policy, regardless of cache
state, request order or preference changes.

PROPOSED POLICY

Reconcile with authoritative existing contracts
before implementation:

- Guest, unverified email, incomplete profile,
  unknown age and under 16: Safe only.
- Eligible ages 16–17: default and maximum
  Safe + Suggestive; explicit Safe narrows
  the result.
- Eligible adults: default Safe + Suggestive;
  explicit Safe or Suggestive narrows accordingly;
  All permits all four recognized ratings only
  when explicitly selected and eligible.
- Missing, malformed or unknown upstream ratings
  must fail closed in Latest Chapters.
- Preference resolution failure must never
  broaden permissions.
- Preserve additional demographic restrictions.

Do not silently change other endpoints or global
authorization helpers.

Investigate conflicts with historical age-based
defaults, existing ReadingPreferences persistence,
explicit versus default preferences and Flutter
compatibility.

Report unresolved policy decisions rather than
inventing semantics.

INSPECT

app/api/chapters.py
app/services/chapter_service.py
app/models/home_chapter.py
app/core/age.py
app/core/dependencies.py
app/sources/mangadex_client.py

Existing preference models, services, repositories
and auth/profile dependencies.

Existing manga listing/search rating contract
and cache implementation.

Existing chapter, age, preference, dependency,
cache and API tests.

DESIGN REQUIREMENTS

Resolve effective policy before any filtered
cache lookup.

Compare policy-partitioned cache versus raw shared
cache with per-request authorization.

Recommend one bounded design with rationale.

Include language, limit, age/demographic and
rating dimensions where relevant.

Do not include raw user identifiers or PII
in cache keys.

Preserve TTL/LRU bounds.
Prevent old cache entries from bypassing
the new policy.

No N+1 or per-chapter manga lookups.

Preserve ordering, limits, language behavior
and existing endpoint compatibility.

Evaluate additive contentRating using existing
wire naming and validation conventions.

ACCEPTANCE AND TEST PLAN

- Guest and unverified/incomplete profiles.
- Unknown age and age boundaries 15/16/17/18.
- All preference values.
- Default versus explicit All.
- Malformed/missing ratings.
- Preference resolution failure.
- Cold/warm cache.
- All-Safe-All and reverse order.
- Same-age users with different preferences.
- Language/limit isolation.
- Bounded upstream calls.
- HTTP/OpenAPI compatibility.
- Regression protection for INK-272/296/297/298.

Hermetic RED tests must precede production
implementation in WU3/WU4.

Required final gates:

- Ruff check and format.
- mypy.
- Full pytest coverage >=75%.
- git diff --check.

Verify repository-pinned tool versions.
Do not install or upgrade dependencies.

RDD LIMITATION

Global RDD is on.

Native status reported one active historical
lineage, one invalidated lineage and eleven
quarantined historical lineages.

Repair preflight returned unsupported with
zero eligible candidates.

Do not repair, delete, resume, approve or
disable historical authority.

No RDD review is authorized in WU2.

Respect native candidate-specific consent
and provider boundaries later.

DELIVERABLE

Create only:

odd/tasks/ink-310-latest-chapters-content-rating.md

Use native ODD Specs, Tasks and append-only
Log conventions.

Include:

- Exact user request.
- Baseline and findings.
- Policy reconciliation.
- Design rationale.
- Acceptance matrix.
- RED/GREEN plan.
- Scope boundaries.
- Risk and rollback considerations.

Mark implementation tasks pending.

Report exact changed files and unresolved
decisions.

RESTRICTIONS

WU2 is documentation and read-only source
inspection only.

No source or test edits.
No dependency installs.
No live MangaDex requests.
No database writes or migrations.
No Flutter/Kotlin changes.
No CI/CD changes.
No Jira/Notion/GitLab mutations.
No commit, push, merge or deployment.
No Coolify or PROD.
No SDD.

Stop after the ODD contract and report
for user review.

### L2 — Baseline and read-only inspection
Verified with Git: branch `fix/310-latest-chapters-content-rating`; HEAD `50713bf65ef9a20b49476a4e478e48a2e3277c2b`; `HEAD^{tree}` `d5179486e08e3865f528044999f93c26377cf567`; `git status --porcelain=v1` empty. Read repository `AGENTS.md` and prior task documents INK-272, INK-296, INK-297 and INK-298. Used CodeGraph for the route/service/model/dependency/client, preference persistence and age/manga filter contracts; no live provider call or DB operation was made. Relevant Engram project context was searched. Gentle AI reports 5.5.1.

Repository-pinned dev versions in `requirements-dev.txt`: Ruff 0.15.9, mypy 2.3.0, pytest 9.0.3 and pytest-cov 7.1.0. Observed existing `venv` versions: Ruff 0.15.20, mypy 2.3.0, pytest 9.1.1; Python is 3.14.10 (project requires Python >=3.12 and targets 3.12). No install/upgrade was attempted. Therefore the currently available Ruff/pytest do not match repository pins; WU3/WU4 must use a matching already-available environment or record the exact gate limitation rather than installing/upgrading dependencies.

Verified static behavior matches B01–B04 from the supplied findings: `/chapters/latest` passes age but not `ReadingPreferences.content_rating_filter`; the service's `chapters:latest:home:v4:{language}:{limit}:age:{age}` result cache returns before fetching/filtering; Manga bulk hydration is one `get_manga_list_by_ids` call and applies existing age/demographic gates; it does not currently return contentRating in the home item. No runtime cross-user/cache leak reproduction was performed.

### L3 — Policy and cache design reconciliation
The existing age helper permits Safe only for unknown/under-16, Safe+Suggestive for 16–17, and all four MangaDex ratings for adults. Existing `MangaService._resolve_content_ratings` uses that age-based set as its default and maps explicit `safe`, `suggestive`, `all`; `all` is intersected with age eligibility. This makes the ticket proposal's adult default (Safe+Suggestive) a deliberate endpoint-local behavior difference, not current global behavior. Existing preferences persist nullable `content_rating_filter`; preference update validation is strict, and explicit-null versus omitted is distinguished during merge. Existing optional auth dependency does not itself enforce verified email, and age resolution treats missing profile/birth date as unknown; endpoint policy still needs to explicitly cap email/profile eligibility as requested.

Recommendation: make policy resolution a first-class endpoint/service input and derive a canonical policy fingerprint before cache lookup. Use a new cache namespace version and partition filtered results by language, limit, age/demographic authorization context, canonical allowed rating set and effective demographic constraints; never key by user identity. This best fits the current service, preserves bounded shared TTL/LRU and single bulk hydration, and prevents old v4 entries from returning unfiltered-for-preference output. The raw-shared-cache/per-request-auth alternative reduces cache variants but is a larger layering change and can reintroduce bypasses if any return path skips re-filtering. Cache key must reflect effective permissions rather than raw preference spelling, so semantically equivalent preferences share safely. Include a deterministic invalid/unknown-policy restrictive fingerprint if failure is represented as a result rather than an error; never fall back to a broader cache key.

### L4 — Acceptance matrix and RED/GREEN plan
| Area | Required hermetic acceptance evidence (WU3/WU4) |
| --- | --- |
| Eligibility/profile | Public unauthenticated guest; verified/unverified auth; missing/mismatched profile, empty username, missing/invalid birth date, unknown age, unresolved/loading/error profile; Safe-only for every ineligible successful response; preserve invalid/expired token handling. |
| Age/prefs | 15/16/17/18 boundaries × confirmed NULL/no-row, Safe, Suggestive, All; teen max Suggestive and disallowed All→Safe; adult default Suggestive, adult All only explicit/persisted; invalid/disallowed never broadens. Verify All→Safe and Safe→All. |
| Provenance | successful stored NULL/no-row is distinguishable from omitted/malformed response and failed DB read; no preference bootstrap INSERT/commit on cache cold or warm request. |
| Pending/sync | Request before commit resolves old committed state; a request initiated after successful preference update resolves new persisted policy before cache access. Document already-in-flight old-policy boundary. Flutter suppresses immediately, rejects stale responses, isolates sessions and refetches only after preference confirmation; no distributed coordination/version/API parameter. |
| Upstream ratings | all four known ratings; missing, null, malformed, invalid and unknown excluded, including under All. Add `HomeChapter.contentRating`, HTTP JSON and OpenAPI; legacy responses/consumers remain compatible. |
| Cache/order | cold/warm; All→Safe→All, reverse order; same-age differing preferences; preference changes; account switch; policy/profile changes; cache key has age eligibility tier, rating, existing demographic-gate inputs, language and limit; no PII; v4 never read. |
| Demographic/chapter behavior | preserve existing age/content-based `can_access_demographic` restriction; do not introduce a new persisted demographic preference filter; preserve readable/external filtering, future-date exclusion, ordering, max two per manga and request limit. No global helper/other endpoint change. |
| Efficiency | one bulk manga hydration for candidate manga; bounded candidate/input calls; zero per-chapter manga lookups/N+1. Synthetic fakes only. |
| Regression | existing chapter/age/preferences/dependency/cache/API tests plus targeted INK-272/296/297/298 backend regressions. |
| Quality | repo-pinned Ruff lint/format, mypy, full hermetic pytest coverage >=75%, `git diff --check`; no installs/upgrades. |

WU3 RED-only plan: add deterministic hermetic tests at the public route/service boundary for every matrix row; public/no-auth Safe; unverified and ineligible Safe; invalid/expired auth behavior; no-bootstrap read-only profile/preference lookup; confirmed NULL/no-row versus omitted/malformed/failed preference; All teen denial and adult explicit All; fail-closed unknown rating under All; one-bulk hydration; v5 policy partition and v4 non-read; All→Safe→All; same-age preference isolation; preference/account changes; old committed policy for pre-commit in-flight work and new policy for requests initiated after successful update; additive response/OpenAPI and old-client compatibility; existing demographic/chapter filtering and INK regressions. Use synthetic fakes, no live requests or writes. Observe actual failing assertions against baseline; a first-run pass is coverage-only. WU3 makes no production changes and reports RED evidence only.

WU4 implementation/GREEN plan: implement the minimal endpoint-local policy resolver (no bootstrap writes/global helper changes), v5 cache boundary and fail-closed rating filtering; add the additive response field; rerun the hermetic tests to GREEN, including focused cache/ordering and auth checks. Do not claim cross-user leakage absent RED evidence. WU5 then performs independent verification, repository-pinned Ruff lint/format, mypy, full hermetic pytest with >=75% coverage, and `git diff --check`; no dependency install/upgrade. RDD assessment is subject to historical authority and consent boundaries and is not authorized by this freeze.

### L5 — Boundaries, risks and rollback
Only this task document is an authorized changed path. No code, tests, dependency files, DB, external system, client, CI/CD or runtime state changed. No RDD lifecycle command was run; the supplied historical authority limitation is preserved as-is, with no review consent or review authorization inferred.

Implementation risk: item 2 (access control: age/content-rating/existing demographic policy and cache-hit authorization must fail closed). The requested optional response field is additive and is not classified as item 3 high risk by itself; keep it endpoint-local and backward-compatible. Principal rollback risk is a cached response generated under old policy; use a distinct cache namespace/version and retain existing TTL/LRU limits. If policy resolution fails, serve only a Safe-restricted response; never read a broader cache entry. No runtime cache leak is asserted absent RED evidence.

### L6 — Unresolved policy decisions for user review
1. **Explicit All vs Unknown classification:** Flutter's generic All compatibility accepts Unknown, while this backend contract excludes missing/unknown ratings even for All. Choose whether Latest Chapters relies only on server filtering or WU2.3F adds endpoint-local fail-closed handling; do not change the global helper silently.
2. **Committed preference vs pending restrictive update:** the backend can only authorize from committed server state; Flutter cannot communicate pending Safe without a new protocol. A request dispatched before All→Safe commits may be processed under persisted All. Decide whether backend committed-state authorization plus WU2.3F suppression of stale/incompatible presentation is sufficient, or whether a separately authorized coordination contract is required.
3. **Current endpoint auth classification:** backend optional auth supports guest Safe, but Flutter's Dio interceptor treats `/chapters/latest` as protected while a legal release checklist calls it public (INK-300 ODD L47). Reconcile this request-auth expectation in WU2.3F; no client query parameter is appropriate for preference policy.
4. **Flutter WU2.3F readiness:** additive response field is JSON-forward-compatible with the current client parser, but Flutter ODD explicitly says the rating contract remains Case C and asks to wait for approved API/fixture/backend evidence. This plan is not running API/OpenAPI evidence. Keep WU2.3F pending until its gate is explicitly resolved.

### L7 — User-facing completion boundary
WU2 contract and implementation plan are recorded; implementation tasks remain pending. Stop here for user review as requested. No runtime reproduction, RED/GREEN, functional test suite, or final implementation quality gates were run because WU2 authorizes read-only inspection and documentation only.

### L8 — WU2.3 current Flutter/backend contract reconciliation
Verified backend artifact integrity before edits: expected SHA-256 `05973a1171f9a8747ab746517c8cf08f1950fb469fe67d56e6a0c7227c2079e` matched; backend branch/HEAD still match the requested baseline. Flutter HEAD and branch match the supplied values. Its working tree was already heavily dirty (tracked and untracked INK-300 paths); no Flutter files, index entries, refs or worktrees were touched.

Flutter ODD evidence: INK-300 S2/L6 defines Safe for guest/unverified/unresolved/under-16; Suggestive default for eligible 16+ only after confirmed absence; Safe/Suggestive maximum for 16–17; Safe/Suggestive/All for adults; explicit disallowed stored value remains distinguishable and resolves conservatively Safe. Current `ContentRating.valuesForAge` and `effectiveForAge` implement 16/18 ceilings and Suggestive eligible default (`content_rating.dart:29–55`). `ContentRatingResolution.fromEligibility` returns Safe whenever profile or preference provenance is unresolved/pending/failed (`content_rating_resolution_provider.dart:80–108`). `ContentRatingEligibility.fromAuthState` validates verified session, profile UID, nonempty username, birth date, auth/profile loading, completion/registration and refresh error (`content_rating_eligibility_provider.dart:69–97`).

`UserPreferencesModel.fromJson` recognizes only `safe|suggestive|all`; a present null field is confirmed absence, an omitted or unknown/malformed field remains unconfirmed (`user_preferences_model.dart:26–47`). `ContentRatingResolution` distinguishes persisted, pending, resolved, failed, and effective state. Guest sync intentionally omits content-rating (`preferences_notifier.dart:321–339`). These support the server matrix in S1. Backend read-only design must treat successful no-row/SQL NULL as confirmed absence/default but never call `get_or_create_user` (`dependencies.py:168–184`) or `UserService.get_preferences` (`user_service.py:384–405`), both of which bootstrap writes on misses. `get_current_user_optional` accepts unverified identity for other optional-auth routes; `/chapters/latest` must enforce the verified-email claim itself. Profile and preference DB resolution must be endpoint-local and read-only.

Important compatibility contradiction: Flutter's existing `MangaContentRating.isCompatibleWith(ContentRating.all)` returns true even for `unknown` (`manga_content_rating.dart:34–45`; INK-300 ODD L26). This ticket requires missing/invalid/unknown upstream classifications to be excluded even for All. The backend can guarantee it never emits unknown Latest Chapters entries, but frontend All's generic compatibility behavior is broader. Do not silently change the global Flutter helper; user approval is needed on whether Latest Chapters relies exclusively on the backend's strict contract or needs an endpoint-local client fail-closed check in WU2.3F.

Pending-update limitation: backend authorization can only see committed persisted preferences; it cannot observe Flutter's local pending/failed state without a new protocol (none is authorized). A request in flight while an All→Safe write is unresolved may still be evaluated against the previously committed All. INK-300 already makes effective client state Safe during unresolved writes and has monotonic session/context operation ownership, but Latest Chapters currently has no CatalogueContext/operation owner. WU2.3F must suppress/ignore incompatible or obsolete responses and avoid showing old results while rating/profile/preferences are unresolved; that protects presentation, not an already-sent response or request ordering at the server. Confirm whether this committed-state boundary is acceptable or requires a separately authorized server protocol. Do not claim stronger guarantees.

Current request/response evidence: Flutter latest GET sends only `limit`, no content-rating/demographic/locale parameter (`home_remote_ds_impl.dart:14–25`); model/domain omit classification (`home_chapter_model.dart:3–40`, `home_chapter.dart:1–24`). Backend `/chapters/latest` accepts lang/limit and only `get_user_age`, passes age but not preferences (`app/api/chapters.py:35–48`). MangaDex latest fetch currently requests all ratings; one bulk manga hydration obtains `contentRating`/demographic, then filters with age helpers, but does not serialize classification in home output (`chapter_service.py:121–259`). Existing `HomeChapter` has no rating (`home_chapter.py:8–20`); Manga uses `contentRating: str | None` (`manga.py:74–75`). Additive wire field is technically compatible with old JSON clients because the current Flutter DTO selects known keys and ignores extras, but parsing/retaining it requires Flutter WU2.3F work. No approved deployed/OpenAPI fixture was found. INK-300 ODD L47/L48 expressly leaves WU2.3F in Case C pending approved contract evidence. This planning document is not a running backend contract; WU2.3F remains pending. Auth discrepancy: Flutter interceptor marks `/chapters` protected and tests `/chapters/latest` as protected, while release checklist says public; backend route uses optional auth. No native OpenAPI contract or live request was used to adjudicate that documentation discrepancy.

Cache recommendation remains v5 derived-result partitioning with no user identifier. Keep account identity out because chapter data is safe to share when the complete effective rating/age-tier/existing demographic policy is identical; distinguish incompatible policies. Do not introduce stored demographic filtering. Preserve 300s/1000-entry bounds. Historical L6 remains intact as an earlier checkpoint and is superseded for adult default, profile/verification, null/invalid preference and response compatibility by this current L8 reconciliation and the updated Specs. The unresolved decisions are listed in S3. RDD historical active/invalidated/quarantined state remains untouched; no repair/preflight/review action was run.

### L9 — User request (verbatim)
# INK-310 — WU2.3: ODD contract reconciliation

Use Outcome-Driven Development (ODD). Do not use SDD or initialize OpenSpec.

## Context

Backend repository:
`/home/merce/01_Projects/Inkscroller_backend`

Branch:
`fix/310-latest-chapters-content-rating`

Expected HEAD:
`50713bf65ef9a20b49476a4e478e48a2e3277c2b`

Existing ODD artifact:
`odd/tasks/ink-310-latest-chapters-content-rating.md`

Expected artifact SHA-256:
`05973a1171f9a8747ab746517c8cf08f1950fb469fe67d56e6a0c7227c2079e3`

Flutter repository (STRICTLY READ-ONLY):
`/home/merce/01_Projects/inkscroller_frontend`

Flutter branch:
`fix/300-effective-content-rating`

Flutter HEAD:
`3a4bbc94d3172b361370ceb1f31d54af684b0ed5`

Flutter contains existing tracked and untracked implementation changes belonging to INK-300. Preserve all of them.

## Outcome

Latest Chapters must enforce the effective server-side Content Rating policy and must never reuse cached results across incompatible authorization policies.

## Task

1. Read AGENTS.md, the existing INK-310 ODD artifact, relevant ODD precedents and available Engram context.

2. Verify backend baseline and artifact integrity.

3. Read the current Flutter INK-300 ODD artifact and relevant working-tree files, including untracked files. Do not rely exclusively on git show HEAD.

4. Reconcile:
   - Content Rating eligibility.
   - Authoritative profile completeness.
   - Firebase email verification.
   - Stored versus effective preferences.
   - Null, omitted and invalid preferences.
   - Explicit selection of All.
   - Preference synchronization and pending updates.
   - Latest Chapters request and response contracts.
   - Flutter session and catalogue context isolation.

5. Update only the existing INK-310 ODD artifact using the repository's Specs, Tasks and append-only Log structure.

## Proposed policy

- Guest, unverified, incomplete profile, unknown age and under 16: Safe.
- Eligible users aged 16–17: default Suggestive, maximum Suggestive.
- Eligible adults: default Suggestive, maximum All.
- All requires an explicit persisted All preference and adult eligibility.
- Stored preferences never expand authorization.
- Safe maps to safe.
- Suggestive maps to safe and suggestive.
- All maps to safe, suggestive, erotica and pornographic.
- Missing, unknown and invalid upstream ratings must be excluded.
- Preference resolution failures must never expand permissions.
- Distinguish an authoritative null preference from a failed preference lookup.
- Reconcile these proposals against INK-300 and existing backend contracts. Report contradictions instead of silently choosing a different policy.

## Technical constraints

- Server-side authorization remains authoritative.
- Prefer read-only profile and preference resolution.
- Do not introduce user or preference bootstrap writes in Latest Chapters.
- No database migration.
- No global changes to existing authentication, age-gating or preference helpers without explicit approval.
- Preserve existing demographic restrictions.
- Version the Latest Chapters cache namespace; v5 is the proposed namespace.
- Cache identity must include every dimension affecting returned results, including effective rating policy and existing age, language and limit dimensions.
- Do not include raw user identifiers or PII in cache keys.
- Do not reuse legacy v4 cached responses.
- Add an additive contentRating field to the HomeChapter contract, subject to compatibility verification.
- Preserve bulk hydration, ordering, limits, readability and existing chapter filtering.
- No N+1 upstream requests.
- Preserve INK-272, INK-296, INK-297 and INK-298 behavior.
- Do not expand scope to other catalogue endpoints.
- Identify any remaining Flutter responsibilities under INK-300.

## Acceptance criteria

Document deterministic acceptance criteria and planned hermetic RED/GREEN tests covering:

- Complete eligibility and preference matrix.
- Cold and warm cache behavior.
- All → Safe → All.
- Same-age users with different preferences.
- Account and preference changes.
- Missing, invalid and unknown upstream ratings.
- Preference lookup failures.
- Missing preferences without database writes.
- Response schema and existing client compatibility.
- Existing demographic and chapter filtering.
- Bulk request efficiency.
- Regression tests and mandatory quality gates.

Require Ruff lint and format, mypy, full hermetic pytest suite, minimum 75% coverage and git diff --check.

## RDD constraints

Historical Gentle AI review authority contains unresolved and quarantined lineages.

Do not repair, delete, invalidate, bypass or reuse historical reviews or consent. Do not start a new native review during this work unit.

Record RDD limitations accurately without claiming native review approval.

## Strict write boundary

The only permitted file modification is:

`odd/tasks/ink-310-latest-chapters-content-rating.md`

Do not modify backend source code or tests.

Do not modify any Flutter files, index entries, refs or worktrees.

No stash, reset, checkout, commit, push, merge, deployment, infrastructure changes, Jira changes or Notion changes.

Do not start RED or implementation.

## Required final report

Return:

- Baseline verification.
- Flutter INK-300 evidence with file and line references.
- Reconciled policy matrix.
- Confirmed contract decisions.
- Remaining contradictions and decisions requiring approval.
- Acceptance criteria and RED test plan.
- ODD artifact changes and new SHA-256.
- Backend and Flutter integrity verification.

Final checkpoint:

WU2_3_STATUS=PASS or BLOCKED
ODD_ARTIFACT_UPDATED=YES or NO
CONTRACT_READY_FOR_APPROVAL=YES or NO
FLUTTER_MODIFIED=NO
BACKEND_SOURCE_MODIFIED=NO
TESTS_MODIFIED=NO
RED_STARTED=NO
IMPLEMENTATION_STARTED=NO
COMMIT_CREATED=NO
PUSH_PERFORMED=NO
INFRASTRUCTURE_MODIFIED=NO

Stop after reporting. Wait for explicit approval before starting WU3.

### L10 — WU2.4 final decision register and contract freeze
D01 resolved: INK-310 server-side Latest Chapters excludes missing, malformed, invalid and unknown upstream ratings even for All. INK-300 WU2.3F owns endpoint-local fail-closed handling for incompatible responses; the global Flutter All compatibility helper is unchanged. No Flutter implementation occurs here.

D02 resolved: the server authorizes against committed persisted preferences. Requests initiated after successful preference update resolve the new persisted policy before any filtered cache lookup. Flutter owns immediate restrictive presentation, stale response rejection, session isolation and refetch after preference confirmation. Requests already in flight may have been authorized under the previously committed preference; no distributed coordination, preference version, migration or new request parameter is added. Flutter does not present incompatible/stale results.

D03 resolved: `/chapters/latest` remains public with optional authentication. Unauthenticated resolves Safe; authenticated but ineligible resolves Safe on successful policy resolution; eligible verified/authenticated users resolve effective persisted preference. Preserve existing authentication/operational error behavior, including the current optional-auth handling of invalid or expired tokens; do not introduce new auth semantics. Existing Flutter interceptor discrepancy belongs to INK-300 WU2.3F.

D04 verified: current INK-300 ODD L6 states that a persisted preference disallowed by age resolves Safe, remains separately visible, and is not replaced with Suggestive (`odd/tasks/ink-300-effective-content-rating.md:383–385`). Therefore teen persisted All→Safe is consistent and introduces no policy contradiction. Flutter WU2.3F remains Case C/pending until INK-310's implemented, integrated and DEV-validated API contract exists. This is a downstream acceptance dependency, not a blocker to backend WU3 RED-only tests. Do not claim Flutter compatibility or unblock INK-300 now.

The final policy matrix is S1. Backend contract decisions D01–D04 are resolved; no unresolved backend policy/contract decision remains. Downstream Flutter acceptance and DEV/API evidence remain pending. The exact work-unit order is T2/WU3 RED-only, T3/WU4 production/GREEN, T4/WU5 independent verification/quality gates/RDD subject to existing authority, T5/WU6 publication/integration, T6/WU7 DEV deployment/acceptance, T7/WU8 documentation/downstream reconciliation. This contract freeze does not authorize or start any of them.

### L11 — User request (verbatim)
# INK-310 — WU2.4: Final ODD contract freeze

Use Outcome-Driven Development (ODD). Do not use SDD or OpenSpec.

## Baseline

Repository: Inkscroller_backend

Branch: fix/310-latest-chapters-content-rating

Expected HEAD:
50713bf65ef9a20b49476a4e478e48a2e3277c2b

ODD artifact:
odd/tasks/ink-310-latest-chapters-content-rating.md

Expected SHA-256:
4f794a9d3610bee4803b083e9f9216e0dc217f5a914a363f6e57505542568d05

Read AGENTS.md and the current ODD artifact. Preserve the append-only Log.

## Resolve WU2.3 decisions

### D01 — Unknown ratings

INK-310 must exclude missing, malformed, invalid and unknown upstream ratings, including under All.

INK-300 WU2.3F must implement endpoint-local fail-closed handling for incompatible Latest Chapters responses.

Do not modify the global Flutter All compatibility helper.

Flutter implementation remains outside INK-310 scope.

### D02 — Pending restrictive preference updates

The backend is authoritative over committed preferences.

Flutter is responsible for immediate restrictive presentation, stale-response rejection, session isolation and refetching after preference confirmation.

Do not introduce distributed coordination, new preference versions, database migrations or additional request parameters.

Requests initiated after a successful preference update must resolve the new persisted policy before accessing the Latest Chapters cache.

Document the boundary for requests already in flight.

### D03 — Authentication

Preserve Latest Chapters as a public endpoint with optional authentication.

Unauthenticated requests resolve Safe.

Authenticated but ineligible users resolve Safe, subject to existing authentication error contracts.

Eligible authenticated users resolve their effective persisted preference.

Preserve existing invalid-token and expired-token behavior.

The Flutter interceptor discrepancy belongs to INK-300 WU2.3F.

### D04 — Contract acceptance dependency

Flutter WU2.3F remains Case C/pending until INK-310 provides an implemented, integrated and DEV-validated API contract.

This is a downstream acceptance dependency, not a blocker for backend RED/GREEN implementation.

Do not claim Flutter compatibility or unblock INK-300 prematurely.

## Final policy

- Guest, unverified, incomplete or unresolved profile, unknown age and under 16: Safe.
- Eligible ages 16–17: NULL defaults to Suggestive; Safe remains Safe; Suggestive remains Suggestive; disallowed stored All resolves Safe.
- Eligible adults: NULL defaults to Suggestive; Safe remains Safe; Suggestive remains Suggestive; persisted All permits all four recognized ratings.
- Confirmed missing preference row is equivalent to NULL.
- Failed, malformed, omitted or invalid preference resolution must not be interpreted as authoritative NULL.
- Restrictive fallback is Safe where a successful response is appropriate.
- Preserve applicable authentication and operational error contracts.
- Missing or invalid upstream ratings are always excluded.
- Preserve existing demographic authorization.

Verify that the exact disallowed-All fallback is consistent with the current INK-300 ODD contract. If it contradicts that contract, report the contradiction and stop rather than silently freezing incompatible behavior.

## Cache and architecture

Retain the reconciled v5 cache design, read-only policy resolution, no bootstrap writes, non-identifying policy dimensions, TTL/LRU bounds and bulk hydration.

Preserve all existing endpoint behavior outside the explicitly authorized changes.

## Work unit separation

WU3: hermetic RED tests only.

WU4: production implementation and GREEN.

WU5: independent verification, mandatory quality gates and RDD assessment subject to existing authority limitations.

WU6: publication and integration.

WU7: DEV deployment and acceptance.

WU8: documentation and downstream dependency reconciliation.

## Strict write boundary

Modify only the existing INK-310 ODD artifact.

Do not modify source code, tests, Flutter, infrastructure, Jira, Notion, GitLab or GitHub.

Do not start RED.

Do not start, repair or modify RDD reviews.

No commit, push, merge or deployment.

## Required output

Report the final decision register, policy matrix, acceptance criteria, RED test plan, downstream Flutter responsibilities, remaining blockers and new artifact SHA-256.

Verify baseline, whitespace and write scope.

Final checkpoint:

WU2_4_STATUS=PASS or BLOCKED
ODD_CONTRACT_FROZEN=YES or NO
UNRESOLVED_BACKEND_CONTRACT_DECISIONS=0 or count
DOWNSTREAM_FLUTTER_ACCEPTANCE=PENDING
READY_FOR_WU3=YES or NO
RED_STARTED=NO
SOURCE_MODIFIED=NO
TESTS_MODIFIED=NO
FLUTTER_MODIFIED=NO
COMMIT_CREATED=NO
PUSH_PERFORMED=NO
INFRASTRUCTURE_MODIFIED=NO

Stop and wait for approval before WU3.

### L12 — WU3 hermetic RED reproduction and positive controls
Verified entry state before test edits: branch `fix/310-latest-chapters-content-rating`; HEAD `50713bf65ef9a20b49476a4e478e48a2e3277c2b`; baseline tree `d5179486e08e3865f528044999f93c26377cf567`; ODD SHA-256 `19712c249c8790f7e0a84e6e0894a4744461c89d87962549b7ebc231d9ec0255`. All matched. No implementation/source file differed from the baseline.

Pre-change regression reference: `venv/bin/python -m pytest -q tests/services/test_chapter_service.py tests/api/chapters/test_chapters_age.py tests/api/test_routes_smoke.py` — 49 passed, one existing `PytestConfigWarning` for unknown `asyncio_mode`.

Added only `tests/api/chapters/test_latest_chapters_content_rating.py`. It uses the real `/chapters/latest` HTTP route, real `ChapterService`, `SimpleCache`, age/profile dependency and in-memory SQLite initialized through production DDL. It overrides only current-user token verification with synthetic `FirebaseTokenPayload` values and uses deterministic `AsyncMock` MangaDex payloads. No live Firebase/MangaDex/Jikan/production requests or production DB access occurred.

Targeted command: `venv/bin/python -m pytest -q --tb=short --show-capture=no --log-level=CRITICAL tests/api/chapters/test_latest_chapters_content_rating.py` — collection PASS; 21 expected RED failure assertions, 12 passing test cases, one existing `asyncio_mode` warning and 16 passing subtests. No unexpected failure or test-infrastructure error. RED detail:

| Finding/area | Exact test node and observed baseline behavior | Classification |
| --- | --- | --- |
| B01 preference ignored | Exact node `tests/api/chapters/test_latest_chapters_content_rating.py::TestLatestChaptersContentRatingRed::test_eligibility_and_persisted_preference_matrix`: failing subtests `age-16-safe`, `age-16-all`, `age-17-safe`, `age-17-all`, `adult-no-row`, `adult-null`, `adult-safe`, `adult-suggestive`, `adult-invalid` returned ratings outside the frozen effective preference. Exact nodes `...::test_unverified_authenticated_user_is_safe_only` and `...::test_incomplete_profile_is_safe_only` returned adult manga. | Confirmed functional RED; 11 assertions. |
| B02 cache policy isolation | Exact node `...::test_same_age_safe_user_does_not_receive_warm_all_result`: All user's cold request then same-age Safe user's warm request returned adult manga; the one-upstream-fetch assertion passed. `...::test_persisted_all_safe_all_changes_are_separated_in_cache` returned adult data after committed All→Safe; `...::test_persisted_safe_all_safe_changes_are_separated_in_cache` returned adult data on both Safe positions. `...::test_preference_update_does_not_reuse_legacy_v4_cache_entry` returned a seeded v4 adult entry and made zero upstream calls. | Structural identity defect plus demonstrated incompatible warm/v4 results; runtime cross-account incompatibility is proven by the same-age All→Safe test, not inferred from key shape alone. |
| B03 response classification | Exact node `...::test_http_response_exposes_additive_content_rating` raised `KeyError: 'contentRating'` on actual HTTP JSON. `...::test_openapi_exposes_additive_content_rating` showed the `HomeChapter` schema property is absent. | Confirmed HTTP/OpenAPI RED; 2 assertions. Existing fields were present before the missing-field assertion. |
| B04 upstream rating shapes | Exact node `...::test_missing_null_malformed_invalid_and_unknown_ratings_fail_closed`: subtests `missing` and `null` produced a 200 response containing the manga; both violate frozen exclusion. Subtest `malformed-unhashable` returned HTTP 500 with no chapter payload, so it is fail-closed but an existing availability/error behavior, not counted as RED. Subtests `invalid-number` and `unknown-token` were already excluded (PASS). | Confirmed inclusion RED for missing/null; malformed produces no-content error; invalid numeric and unknown string already PASS. |
| No-bootstrap/profile and policy matrix | Exact node `...::test_latest_does_not_bootstrap_missing_user_or_preferences` observed one new user row and zero preference rows; the matrix node above records remaining boundaries. | User bootstrap prohibition RED; no preference bootstrap write observed. |

All abbreviated `...::` references above share the full prefix `tests/api/chapters/test_latest_chapters_content_rating.py::TestLatestChaptersContentRatingRed::`. Passing positive-control nodes were `...::test_guest_latest_chapters_remains_safe_only`, `...::test_unknown_age_and_under_16_are_safe_only`, `...::test_language_and_limit_remain_cache_dimensions`, `...::test_eligibility_change_uses_distinct_cache_scope`, `...::test_default_simplecache_ttl_and_lru_bounds_are_preserved`, `...::test_existing_readability_order_limit_demographic_and_bulk_behavior`, and `...::test_invalid_or_expired_optional_token_keeps_guest_behavior`; the `adult-all`, eligible default/Suggestive, invalid/unknown rating and malformed-no-content subcases also passed.

Existing behavior observed PASS: guest Safe, unknown-age and under-16 Safe, eligible 16/17 default/Suggestive, eligible adult persisted All, unknown/integer-invalid upstream ratings excluded, invalid/expired optional-token behavior remains guest Safe, language/limit cache separation, eligibility-tier cache separation, existing readability/order/future filtering/two-per-manga cap/demographic gate, one bulk `get_manga_list_by_ids` call, existing `SimpleCache` 300-second/1,000-entry defaults and deterministic TTL/LRU behavior, and existing `UpstreamServiceError` HTTP 502 envelope. These are positive controls; no assertions were weakened.

Deferred acceptance: preference-lookup failure cannot be exercised as a preference resolution branch because the unchanged `/chapters/latest` production interface has no read-only preference resolver/dependency. No import/collection failure was manufactured and no fake production resolver was added. Add that failure-path test when WU4 introduces the endpoint-local read-only resolver. The current test also does not claim that an already-dispatched request can be cancelled.

Test lint/format: `venv/bin/ruff check tests/api/chapters/test_latest_chapters_content_rating.py` PASS; `venv/bin/ruff format --check tests/api/chapters/test_latest_chapters_content_rating.py` PASS. `git diff --check` PASS. `git diff --exit-code HEAD -- app/ main.py` PASS; no production source changed. Installed tools remain different from repository pins: Ruff 0.15.20 vs pinned 0.15.9; pytest 9.1.1 vs pinned 9.0.3; mypy 2.3.0 matches. Python is 3.14.10 (project requires >=3.12); no dependencies were installed/upgraded. Full suite was intentionally not required to pass under RED.

RDD history was not accessed via review lifecycle tools or modified. No commit/push/deployment/remote action occurred. WU4 implementation remains pending.

Exact failing test nodes (all in `tests/api/chapters/test_latest_chapters_content_rating.py`):
- `TestLatestChaptersContentRatingRed.test_eligibility_and_persisted_preference_matrix` — subtests `age-16-safe`, `age-16-all`, `age-17-safe`, `age-17-all`, `adult-no-row`, `adult-null`, `adult-safe`, `adult-suggestive`, `adult-invalid`.
- `TestLatestChaptersContentRatingRed.test_unverified_authenticated_user_is_safe_only`.
- `TestLatestChaptersContentRatingRed.test_incomplete_profile_is_safe_only`.
- `TestLatestChaptersContentRatingRed.test_same_age_safe_user_does_not_receive_warm_all_result`.
- `TestLatestChaptersContentRatingRed.test_persisted_all_safe_all_changes_are_separated_in_cache` — subtest `Safe after committed update`.
- `TestLatestChaptersContentRatingRed.test_persisted_safe_all_safe_changes_are_separated_in_cache` — subtests `Safe before permissive update` and `Safe after restrictive update`.
- `TestLatestChaptersContentRatingRed.test_preference_update_does_not_reuse_legacy_v4_cache_entry`.
- `TestLatestChaptersContentRatingRed.test_http_response_exposes_additive_content_rating`.
- `TestLatestChaptersContentRatingRed.test_openapi_exposes_additive_content_rating`.
- `TestLatestChaptersContentRatingRed.test_missing_null_malformed_invalid_and_unknown_ratings_fail_closed` — subtests `missing` and `null` are RED; `malformed-unhashable` is HTTP 500/no payload; `invalid-number` and `unknown-token` PASS.
- `TestLatestChaptersContentRatingRed.test_latest_does_not_bootstrap_missing_user_or_preferences`.

Passing positive-control test nodes (same file): `TestLatestChaptersContentRatingRed.test_guest_latest_chapters_remains_safe_only`, `test_unknown_age_and_under_16_are_safe_only`, `test_language_and_limit_remain_cache_dimensions`, `test_eligibility_change_uses_distinct_cache_scope`, `test_default_simplecache_ttl_and_lru_bounds_are_preserved`, `test_existing_readability_order_limit_demographic_and_bulk_behavior`, and `test_invalid_or_expired_optional_token_keeps_guest_behavior`. When combined with the file path and class above, these are the exact pytest node IDs.

### L13 — WU3 user authorization (verbatim)
# INK-310 — WU3: Hermetic RED reproduction

Explicit authorization: proceed with WU3 only.

Use Outcome-Driven Development (ODD). Do not use SDD or OpenSpec.

## 1. Frozen baseline

Repository:
`/home/merce/01_Projects/Inkscroller_backend`

Branch:
`fix/310-latest-chapters-content-rating`

Expected HEAD:
`50713bf65ef9a20b49476a4e478e48a2e3277c2b`

Expected baseline tree:
`d5179486e08e3865f528044999f93c26377cf567`

Frozen ODD artifact:
`odd/tasks/ink-310-latest-chapters-content-rating.md`

Expected pre-edit SHA-256:
`19712c249c8790f7e0a84e6e0894a4744461c89d87962549b7ebc231d9ec0255`

WU2.4: PASS.

Unresolved backend contract decisions: 0.

Downstream Flutter acceptance: PENDING.

Read AGENTS.md, the frozen ODD contract, relevant existing tests and available Engram context.

The frozen ODD contract is authoritative for this work unit.

Verify branch, HEAD, baseline tree, artifact hash and existing write scope before proceeding. Stop if any mismatch is found.

## 2. Outcome

Produce deterministic, hermetic regression tests demonstrating the existing Latest Chapters Content Rating and cache-isolation defects before modifying production code.

Establish an executable acceptance suite for WU4 GREEN.

## 3. Mandatory RED reproduction

Reproduce the following findings against the unchanged production baseline:

### B01 — Content Rating preference ignored

Demonstrate that Latest Chapters does not enforce the effective persisted Content Rating preference.

Use authenticated test users and deterministic upstream fixtures.

### B02 — Cache policy isolation

Demonstrate that the current cache namespace and identity cannot distinguish incompatible effective Content Rating policies.

Include same-age users with different persisted preferences and sequential requests using the same service/cache instance.

Test cold and warm cache behavior.

Distinguish actual observed unauthorized or incompatible results from structural cache-key findings. Do not claim a runtime cache leak unless the tests demonstrate it.

### B03 — Missing response classification

Demonstrate that the current HomeChapter response does not expose the required additive contentRating field.

Use the actual HTTP response contract.

### B04 — Missing or invalid classification

Demonstrate the current behavior for missing, null, malformed and unknown upstream ratings.

Record which cases actually fail the frozen contract and which are already handled correctly.

## 4. Acceptance coverage

Implement hermetic tests according to the frozen ODD acceptance matrix.

Cover:

- Guest access.
- Unverified authenticated users.
- Incomplete and unresolved profiles.
- Unknown age.
- Users under 16.
- Eligible users aged 16–17.
- Eligible adults.
- Age boundaries 15, 16, 17 and 18.
- NULL and confirmed missing preference rows.
- Safe, Suggestive and All preferences.
- Invalid, malformed and failed preference resolution.
- Disallowed persisted All for ages 16–17 resolving Safe.
- Missing, invalid and unknown upstream ratings excluded even under All.
- Existing optional authentication and invalid-token behavior.
- Applicable operational error contracts.
- No user or preference bootstrap writes.

Cache scenarios:

- Cold and warm cache.
- All → Safe → All.
- Safe → All → Safe.
- Same-age users with incompatible preferences.
- Account switching.
- Preference changes after successful persistence.
- Eligibility changes.
- Language and limit isolation.
- Existing demographic authorization dimensions.
- Legacy v4 cache isolation.
- Existing TTL/LRU behavior.

Contract and regression scenarios:

- Additive contentRating response field.
- Existing HomeChapter fields and types preserved.
- Existing endpoint path and request parameters preserved.
- Existing demographic authorization.
- Maximum chapters per manga.
- Future chapter filtering.
- Existing readability and ordering behavior.
- Bulk metadata hydration.
- Bounded upstream calls and no N+1 regression.
- Relevant INK-272, INK-296, INK-297 and INK-298 behavior.

Use the frozen ODD contract to resolve exact expected outcomes. Do not introduce new policy decisions.

## 5. Test methodology

Follow the repository's existing hermetic test conventions.

Prefer existing create_hermetic_test_app, dependency overrides, test fixtures and isolated databases.

Do not access live Firebase, MangaDex, Jikan, production databases or deployed environments.

Exercise real authorization and cache behavior where relevant.

Do not mock the behavior under test.

Do not introduce a fake production implementation in fixtures.

Do not modify existing expected results merely to manufacture RED.

Do not use xfail, skip or weakened assertions to hide genuine failures.

Tests must collect successfully against the existing production baseline.

If an acceptance test depends on a production interface that does not yet exist, document it as deferred to WU4 rather than treating an import or collection failure as valid RED.

Separate:

- Confirmed functional RED.
- Existing behavior PASS.
- Deferred acceptance coverage.
- Unexpected test infrastructure errors.

## 6. Execution

First run relevant existing tests to establish a pre-change regression reference.

Then create the new or extended regression tests.

Run targeted pytest commands against the unchanged production code.

Capture exact test node IDs, expected behavior, observed behavior and failure reasons.

Verify that the intended failures are deterministic.

Run Ruff lint and format checks for the changed test files, and git diff --check.

Use existing installed tools. Do not install, upgrade or synchronize dependencies.

Record any difference between installed tool versions and repository pins.

The full pytest suite is not required to be green during RED. Do not misrepresent intentional RED failures as a passing full quality gate.

## 7. ODD documentation

Update only the relevant task status and append-only Log in the existing INK-310 ODD artifact.

Preserve the frozen specifications and decisions.

Record:

- Exact user authorization.
- Verified baseline.
- Test files and test node IDs.
- Commands executed.
- Expected and observed results.
- RED evidence for B01–B04.
- Existing behavior that remains PASS.
- Acceptance criteria covered or deferred.
- Test environment limitations.
- Quality check results.
- Remaining implementation tasks.

Do not mark implementation complete.

If any frozen specification requires a change, stop and report the contradiction.

## 8. RDD restrictions

Historical Gentle AI review authority remains unresolved.

Do not start, resume, repair, delete, invalidate, approve or bypass any RDD review.

Do not reuse historical consent.

## 9. Strict write boundary

Allowed changes:

- Relevant files under tests/.
- The existing INK-310 ODD artifact.

Forbidden:

- Production source changes under app/.
- main.py changes.
- Database migrations.
- Dependency or configuration changes.
- Flutter or Android changes.
- Changes to Jira, Notion, GitLab or GitHub.
- CI/CD changes.
- Infrastructure changes.
- Commit, push, merge or deployment.
- WU4 implementation.

Verify production source integrity against the frozen baseline after executing tests.

## 10. Required final report

Provide:

1. Baseline verification.
2. Existing regression reference.
3. Changed file inventory.
4. B01–B04 reproduction matrix.
5. Acceptance criteria coverage matrix.
6. Exact pytest commands and results.
7. Functional failure explanations.
8. Ruff and whitespace results.
9. Production source integrity verification.
10. Updated ODD SHA-256.
11. Remaining blockers and deferred tests.

Final checkpoint:

ISSUE=INK-310
METHODOLOGY=ODD
WU3_STATUS=PASS or BLOCKED
BASELINE_VERIFIED=YES or NO
ODD_FROZEN_SPECS_PRESERVED=YES or NO
B01_RED_CONFIRMED=YES or NO
B02_RED_CONFIRMED=YES or NO
B03_RED_CONFIRMED=YES or NO
B04_RED_CONFIRMED=YES or NO
TEST_COLLECTION=PASS or FAIL
EXPECTED_RED_FAILURES=count
UNEXPECTED_FAILURES=count
REGRESSION_REFERENCE=PASS or FAIL
TEST_LINT=PASS or FAIL
TEST_FORMAT=PASS or FAIL
DIFF_CHECK=PASS or FAIL
PRODUCTION_SOURCE_MODIFIED=NO
FLUTTER_MODIFIED=NO
RDD_MODIFIED=NO
IMPLEMENTATION_STARTED=NO
COMMIT_CREATED=NO
PUSH_PERFORMED=NO
INFRASTRUCTURE_MODIFIED=NO
READY_FOR_WU4=YES or NO

Stop after WU3. Wait for explicit approval before starting WU4 GREEN.

### L14 — WU4 authorization and verified entry checkpoint
The user explicitly authorized WU4 only. Before implementation, backend branch `fix/310-latest-chapters-content-rating`, HEAD `50713bf65ef9a20b49476a4e478e48a2e3277c2b`, baseline tree `d5179486e08e3865f528044999f93c26377cf567`, and pre-edit ODD SHA-256 `357645df5812c77f5f06108a31f3144e72784e6ca786b070136a3555c8ca5eba` all matched. Existing worktree scope was the WU3 test file plus this ODD artifact. No mismatch was found; T3 is now in progress. Frozen S1–S4 remain unchanged.

### L15 — WU4 user authorization (verbatim)
# INK-310 — WU4: Production implementation and GREEN

Explicit authorization: proceed with WU4 only.

Use Outcome-Driven Development (ODD). Do not use SDD or OpenSpec.

## 1. Verified baseline

Repository:
`/home/merce/01_Projects/Inkscroller_backend`

Branch:
`fix/310-latest-chapters-content-rating`

Expected HEAD:
`50713bf65ef9a20b49476a4e478e48a2e3277c2b`

Expected baseline tree:
`d5179486e08e3865f528044999f93c26377cf567`

ODD artifact:
`odd/tasks/ink-310-latest-chapters-content-rating.md`

Expected pre-edit ODD SHA-256:
`357645df5812c77f5f06108a31f3144e72784e6ca786b070136a3555c8ca5eba`

WU2.4 contract freeze: PASS.

WU3: PASS.

Recorded RED evidence:
- 21 expected functional failures.
- 12 passing cases.
- 16 passing subtests.
- Zero unexpected failures.
- 49 passing existing reference tests.
- B01, B02, B03 and B04 reproduced.
- Production source unchanged.

Read AGENTS.md, the frozen ODD specifications, WU3 evidence, relevant implementation and available Engram context.

Verify the expected branch, HEAD, baseline tree, ODD hash and existing write scope before implementation.

Stop on unexpected discrepancies.

## 2. Outcome

Implement the frozen INK-310 contract so that Latest Chapters enforces server-side Content Rating authorization and never reuses cached results across incompatible effective policies.

Convert all confirmed functional RED failures to GREEN without weakening the regression tests.

## 3. Preserve the frozen policy

The ODD contract is authoritative.

- Guest, unverified, incomplete or unresolved profile, unknown age and under 16: Safe.
- Eligible ages 16–17: NULL defaults to Suggestive; Safe remains Safe; Suggestive remains Suggestive; disallowed persisted All resolves Safe.
- Eligible adults: NULL defaults to Suggestive; Safe remains Safe; Suggestive remains Suggestive; persisted All permits all four recognized ratings.
- Confirmed missing preference row is equivalent to authoritative NULL.
- Failed, malformed, omitted or invalid preference resolution must not be interpreted as authoritative NULL.
- Restrictive fallback is Safe where a successful response is appropriate.
- Preserve applicable authentication and operational error contracts.
- Safe maps to safe.
- Suggestive maps to safe and suggestive.
- All maps to safe, suggestive, erotica and pornographic.
- Preserve existing demographic authorization.

Do not change the frozen policy or silently resolve new product decisions.

## 4. Implementation requirements

### B01 — Effective policy resolution

Implement endpoint-scoped, authoritative server-side policy resolution.

Use verified identity, profile eligibility, age and committed preferences.

Use read-only profile and preference resolution.

Do not bootstrap user or preference rows as a side effect of Latest Chapters.

Distinguish:
- Missing user/profile.
- Incomplete profile.
- Confirmed missing preference row.
- Authoritative NULL preference.
- Invalid preference.
- Preference lookup failure.
- Operational database failure.

Preserve the existing optional-authentication and invalid-token behavior.

Do not change global authentication, age-gating or preference helper semantics.

Do not change other catalogue endpoints.

### B02 — Cache isolation

Implement the frozen v5 derived-result cache namespace.

Resolve the effective authorization policy before accessing the cache.

Include every response-affecting dimension in cache identity, including:
- Language.
- Limit.
- Effective rating policy.
- Non-identifying age/profile eligibility dimensions.
- Existing demographic-gate inputs.

Use the frozen ODD cache design.

Do not include raw UID, email, birth date, exact age or other PII in cache keys.

Do not read legacy v4 entries.

Preserve TTL/LRU bounds.

Ensure that:
- Same-age users with incompatible policies cannot share incompatible results.
- All → Safe → All is isolated correctly.
- Safe → All → Safe is isolated correctly.
- Requests after a confirmed preference update resolve the newly committed policy.
- Equivalent effective policies can safely reuse compatible cached results.
- Operational resolution failures cannot expose a previously cached permissive response.

Do not introduce distributed coordination, new request parameters or database migrations.

### B03 — HomeChapter contract

Add the required additive contentRating field.

Return the actual recognized upstream rating for every included chapter.

Preserve existing field names, types, aliases and response behavior outside the authorized addition.

Ensure the HTTP response and OpenAPI schema both expose the new field correctly.

Do not modify Flutter or Android clients.

### B04 — Strict upstream classification

Validate the upstream rating type and recognized value before applying authorization helpers or hash-based lookups.

Exclude:
- Missing classifications.
- NULL classifications.
- Unknown strings.
- Invalid numeric values.
- Malformed lists, dictionaries and other invalid types.

Malformed classification data must not cause HTTP 500 merely because it is unhashable.

Do not globally change existing age helper semantics.

Preserve existing upstream operational error contracts.

## 5. Architecture and regression constraints

Follow existing Clean Architecture boundaries and repository conventions.

Use the smallest maintainable implementation consistent with the frozen outcome.

Preserve:
- Bulk manga metadata hydration.
- Bounded upstream requests.
- Existing per-manga chapter limits.
- Future chapter filtering.
- Readability and ordering behavior.
- Language handling.
- Demographic restrictions.
- Existing INK-272, INK-296, INK-297 and INK-298 behavior.

No N+1 upstream or database lookup regression.

No database migration.

No unrelated refactoring.

No dependency changes.

## 6. RED-to-GREEN discipline

Preserve the existing RED regression assertions.

Do not delete, skip, xfail or weaken tests to obtain GREEN.

If a fixture requires adaptation to the implemented interface, document the exact reason and demonstrate that its original behavioral assertion remains intact.

Implement the deferred preference-lookup failure coverage using the new real read-only resolution boundary.

Add missing acceptance tests identified by the frozen ODD and WU3 coverage matrix.

Exercise the real authorization and cache behavior.

Do not mock the implementation under test.

Use hermetic fixtures and isolated databases.

Do not access live Firebase, MangaDex, Jikan, deployed databases or external services.

Run the original RED suite and confirm that all previously failing cases now pass.

Run the existing 49-test reference suite again.

## 7. Mandatory quality gates

Use the existing installed virtual environment.

Do not install, upgrade or synchronize dependencies.

Record the known installed-versus-pinned tool differences.

Execute:

`venv/bin/ruff check app/ main.py tests/`

`venv/bin/ruff format --check app/ main.py tests/`

`venv/bin/mypy app/ main.py`

`venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/`

`git diff --check`

Required:
- All tests pass.
- No unexpected failures.
- Coverage at least 75%.
- Ruff lint and format pass.
- Mypy passes.
- Whitespace checks pass.

Record warnings and distinguish pre-existing warnings from newly introduced warnings.

If a mandatory gate fails, report it accurately. Do not mark WU4 PASS while unresolved failures remain.

## 8. ODD documentation

Preserve frozen Specs and append-only Log history.

Update only the relevant implementation task status and append WU4 evidence.

Record:
- Exact user authorization.
- Baseline verification.
- Implementation decisions and file inventory.
- B01–B04 fixes.
- RED-to-GREEN results.
- Deferred tests completed.
- Acceptance criteria coverage.
- Cache identity and policy-resolution behavior.
- Full quality gate results.
- Coverage and warnings.
- Remaining risks and limitations.
- Updated artifact SHA-256.

Do not mark WU5, integration, deployment or downstream Flutter acceptance complete.

## 9. RDD restrictions

Historical Gentle AI review authority remains unresolved.

Do not start, resume, repair, delete, invalidate, approve or bypass any RDD review.

Do not reuse historical consent.

RDD assessment belongs to WU5 and requires separate authorization.

## 10. Strict write boundary

Allowed:
- Minimal relevant backend production source changes.
- Relevant hermetic tests.
- Existing INK-310 ODD artifact.

Forbidden:
- Flutter or Android changes.
- Database migrations.
- Dependency or configuration changes.
- CI/CD changes.
- Infrastructure changes.
- Jira, Notion, GitLab or GitHub mutations.
- Commit, push, merge or deployment.
- WU5 execution.

Preserve all unrelated repository content.

## 11. Required final report

Provide:
1. Baseline verification.
2. Changed file inventory.
3. Implementation summary by B01–B04.
4. Effective policy and cache identity.
5. RED-to-GREEN comparison.
6. Deferred preference-failure test results.
7. Acceptance criteria coverage matrix.
8. Existing regression results.
9. Full quality gate results.
10. Coverage and warnings.
11. Updated ODD SHA-256.
12. Remaining risks, limitations and blockers.

Final checkpoint:

ISSUE=INK-310
METHODOLOGY=ODD
WU4_STATUS=PASS or BLOCKED
BASELINE_VERIFIED=YES or NO
ODD_FROZEN_SPECS_PRESERVED=YES or NO
B01_GREEN=YES or NO
B02_GREEN=YES or NO
B03_GREEN=YES or NO
B04_GREEN=YES or NO
ORIGINAL_RED_FAILURES_RESOLVED=count/21
DEFERRED_PREFERENCE_FAILURE_TESTS=PASS or FAIL
ACCEPTANCE_CRITERIA_COMPLETE=YES or NO
REGRESSION_REFERENCE=PASS or FAIL
FULL_PYTEST=PASS or FAIL
TESTS_PASSED=count
TESTS_FAILED=count
COVERAGE=percentage
RUFF_LINT=PASS or FAIL
RUFF_FORMAT=PASS or FAIL
MYPY=PASS or FAIL
DIFF_CHECK=PASS or FAIL
DATABASE_MIGRATION=NO
FLUTTER_MODIFIED=NO
RDD_MODIFIED=NO
COMMIT_CREATED=NO
PUSH_PERFORMED=NO
INFRASTRUCTURE_MODIFIED=NO
DOWNSTREAM_FLUTTER_ACCEPTANCE=PENDING
READY_FOR_WU5=YES or NO

Stop after WU4. Wait for explicit approval before starting WU5.

### L16 — WU4 implementation and GREEN evidence
Implementation scope stayed endpoint-local. Added `LatestChaptersPolicyResolver` and immutable policy identity in `app/services/latest_chapters_policy.py`; the resolver uses read-only `DatabaseAdapter.fetchone` for profile/preferences and never calls `get_or_create_user`, `UserService.get_preferences`, INSERT or commit. Public/invalid-token optional auth remains the existing `get_current_user_optional` contract. Verified complete profiles use committed preferences; guest, unverified, incomplete, unknown-age, under-16, disallowed teen All, malformed/missing preference field and invalid stored tokens resolve Safe. Successful no-row/SQL NULL is Suggestive only for eligible 16+ profiles. Database errors propagate to the existing HTTP error handler rather than being treated as NULL.

B01: `/chapters/latest` now receives endpoint policy and passes age, canonical allowed ratings and non-identifying policy scope to `ChapterService`; global age/auth/preferences helpers and other routes are unchanged. B02: filtered cache namespace is v5, SHA-256 over deterministic JSON dimensions (exact language, limit, non-identifying age tier, eligibility/policy scope and canonical allowed rating set); no UID/email/birth date/exact age is stored. The service resolves policy before cache access through the route dependency, never reads v4, and equivalent effective scopes reuse compatible results. TTL/LRU remain the shared `SimpleCache` 300 seconds / 1,000 entries. B03: HomeChapter gained additive nullable `contentRating`; every emitted item carries its recognized upstream value and OpenAPI includes it. B04: the service checks `attributes` type and requires an exact recognized rating in the effective allowed set before invoking existing content/demographic gates; missing/null/malformed/unknown values are skipped without changing global helpers. Bulk hydration, ordering, readability/future filters, per-manga cap and request parameters are preserved.

Changed files:
- `app/services/latest_chapters_policy.py` (new endpoint-scoped read-only resolver/policy value).
- `app/core/dependencies.py` (new additive Latest Chapters policy dependency; existing helpers unchanged).
- `app/api/chapters.py` (Latest Chapters uses policy, not the bootstrap-capable age dependency).
- `app/services/chapter_service.py` (v5 policy partition, strict rating normalization/filter, contentRating output).
- `app/models/home_chapter.py` (additive `contentRating`).
- `tests/api/chapters/test_latest_chapters_content_rating.py` (WU3 RED assertions preserved; deferred missing/omitted/error resolution cases now executable).
- `tests/api/chapters/test_chapters_age.py` (fake accepts resolved policy and still asserts the age is forwarded; no expected behavior was weakened).
- `odd/tasks/ink-310-latest-chapters-content-rating.md` (T3 completed and this append-only evidence).

RED/GREEN: the WU3 targeted suite now passes `21 passed, 1 warning, 31 subtests passed`; all original 21 RED assertions are resolved. It covers the full eligibility/preference matrix, guest/unverified/incomplete users, NULL/no-row, invalid and omitted preference data, preference DB failure before cache access, all/safe order transitions, same-age account isolation, committed preference updates, age changes, v4 non-read, language/limit, additive HTTP/OpenAPI field, malformed rating exclusion, invalid/expired optional token, existing upstream 502 behavior, TTL/LRU, bulk call count and chapter filtering. The preference read-failure test observes HTTP 500 with no chapter payload and confirms no provider/cache access after resolver failure. The omitted preference-column test resolves Safe rather than treating it as NULL.

Existing regression reference rerun: `venv/bin/python -m pytest -q tests/services/test_chapter_service.py tests/api/chapters/test_chapters_age.py tests/api/test_routes_smoke.py` — 49 passed, one existing warning.

Required gates after source normalization:
- `venv/bin/ruff check app/ main.py tests/` — PASS.
- `venv/bin/ruff format --check app/ main.py tests/` — PASS, 76 files already formatted.
- `venv/bin/mypy app/ main.py` — PASS, 39 source files.
- `venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/` — PASS, 551 passed, 0 failed, 86.98% coverage (75% required).
- `git diff --check` — PASS after final ODD update (see final checkpoint).

The four full-suite warnings are pre-existing: one pytest `asyncio_mode` config warning and three Pydantic v2 `__fields_set__` deprecation warnings from untouched `app/services/user_service.py`. Installed tools remain Ruff 0.15.20 and pytest 9.1.1 versus repository pins 0.15.9/9.0.3; mypy 2.3.0 matches. Python is 3.14.10 while project target is 3.12. No dependency resolution/install/upgrade, network call, database migration, Flutter change, RDD action, commit, push or deployment occurred. WU5 remains pending separate authorization; downstream Flutter acceptance remains PENDING until implemented/integrated/DEV-validated contract evidence.

### L17 — WU4 final write-scope and whitespace checkpoint
Final Git status contains only the authorized backend production files `app/api/chapters.py`, `app/core/dependencies.py`, `app/models/home_chapter.py`, `app/services/chapter_service.py`, new `app/services/latest_chapters_policy.py`; the authorized test files `tests/api/chapters/test_chapters_age.py` and new `tests/api/chapters/test_latest_chapters_content_rating.py`; and this ODD artifact. `main.py`, migrations, configuration/dependencies, Flutter and all external systems remain unchanged. Baseline HEAD/tree are still the expected values. `git diff --check` passed, and the same no-index whitespace check passed for both untracked files. No RDD, commit, push, merge, integration, publication or deployment action occurred.

### L18 — WU5.2C focused test-adequacy correction
User authorization (verbatim): “Explicit authorization: correct the blocking test-adequacy finding from WU5.2 only.” Frozen Specs and all previous Log entries are unchanged. WU5.2 was BLOCKED by F01 (MEDIUM, blocking): its malformed-rating test allowed HTTP 500 for an unhashable upstream rating. F02 (LOW, non-blocking) remains an evidence limitation: the original WU3 RED test snapshot is unavailable, so exact byte-level or assertion-level equivalence cannot be independently established; no such equivalence is claimed. No confirmed production authorization, cache-isolation or response-contract defect was identified in WU5.2.

Before correction, the malformed-rating test used case `("malformed-unhashable", [])`, a `TestClient(..., raise_server_exceptions=False)`, accepted status in `{200, 500}`, asserted an empty response only for 200, and otherwise only asserted no `mangaId` text. This did not enforce the frozen WU4 requirement that malformed classifications not cause HTTP 500 merely because they are unhashable.

Correction is test-only in `tests/api/chapters/test_latest_chapters_content_rating.py`: replaced the permissive status branch with required HTTP 200 and empty JSON response assertions; replaced the one unhashable case with explicit malformed list and dictionary cases; kept missing, SQL NULL/upstream null, invalid numeric and unknown string cases; and retained an eligible adult with persisted All for every case. The service and cache are recreated for each case, and each case asserts both upstream calls occurred, preventing a prior cached result from concealing the tested input. No production source or other test changed. The strengthened test passed with 1 test and 6 subtests; the full Latest Chapters regression file passed with 21 tests and 32 subtests; the requested targeted group passed with 70 tests and 32 subtests. Each targeted pytest invocation emitted the pre-existing unknown `asyncio_mode` config warning.

Full gates passed using existing installed tools: `venv/bin/ruff check app/ main.py tests/` (PASS); `venv/bin/ruff format --check app/ main.py tests/` (76 files already formatted); `venv/bin/mypy app/ main.py` (39 source files, no issues); `venv/bin/python -m pytest --cov=app --cov-report=term-missing --cov-fail-under=75 tests/` (551 passed, 0 failed, 86.98% coverage, above 75%); and `git diff --check HEAD` (PASS). Full pytest emitted four pre-existing warnings: one unknown `asyncio_mode` option and three Pydantic `__fields_set__` deprecations in untouched `app/services/user_service.py`. Existing environment remains Python 3.14.10, pytest 9.1.1 and Ruff 0.15.20; no dependencies were installed or upgraded.

Production hashes remained unchanged: `app/api/chapters.py` `14e3bab512ee67899b0bf7e088157893910c98cd645f8bb0e1c062b49afa2e41`; `app/core/dependencies.py` `2bf05c3ce9bbe53942fa24c2a01607e5f8989e04c7a14199dbbb190d2fda1a00`; `app/models/home_chapter.py` `8f5c003ca67cdca2ec2a6ed8bfbc3662abd4bbfba9afcf7464e1be46747fc0ca`; `app/services/chapter_service.py` `20640d5e5812f0c9706dbbe7b0a426bdc825a123ac702d17ef3ec6d1fbe5604a`; and `app/services/latest_chapters_policy.py` `368589ed94886766699456e481422bec9acd7674aa66cac8e86f5f0ed91fa887`. The adapted `tests/api/chapters/test_chapters_age.py` remains `00f3ba88dc28fce04c61dabaadb3ef44a1b7d06e289966e4d9dead9c794e1344`. WU5.2 re-verification remains pending; WU5.2C does not mark WU5.2 accepted or start WU5.3. No RDD lifecycle, commit, push, merge or deployment action occurred.

### L19 — WU5.3C admission reconciliation (2027-01-01)
User authorization (verbatim): “Explicit authorization: execute WU5.3C only, reconcile native RDD evidence, and determine whether the candidate can be admitted for subsequent publication.” Scope remained limited to this ODD artifact; no new native review, source/test change, staging, commit, remote action or deployment was authorized or performed.

R2 identity re-verified before this documentation change: branch `fix/310-latest-chapters-content-rating`; HEAD `50713bf65ef9a20b49476a4e478e48a2e3277c2b`; baseline tree `d5179486e08e3865f528044999f93c26377cf567`; index clean. All eight reviewed file hashes and reviewed manifest SHA-256 matched the WU5.3B identity `3372ba7cb3b5d05a27d057b47396cccfacd79f0301eaabd8253dbdee4febb064`. The frozen review projection was workspace and included all eight paths, including the three intended untracked files. Native evidence: Gentle AI 5.5.1; new lineage `review-5bd033b73321bfa4`; target `sha256:166348e94dd46ae451d891df1a6cbf7d00d7499b2f3e83388bf28f40e85db9e2`; risk `medium`; risk, resilience, readability and reliability all completed; zero findings; exact R2 approval acknowledged and native response returned `authority: burned`.

The native approval is historical evidence for that exact frozen R2 target, not currently consumable authority and not approval for any later bytes. No native command to admit a candidate was provided. Read-only `gentle-ai review validate --gate pre-pr` returned `result: invalidated`, `allowed: false`, reason “review enforcement is enabled but no review authority governs this candidate, so delivery follows ordinary repository policy”, and `delivery: unmanaged`. Under the native contract, this gate is informational and unmanaged; it does not grant, deny, or replace ordinary repository delivery decisions. Therefore native RDD does not admit this candidate for publication. Candidate admission is **NO**; any subsequent publication decision belongs to ordinary repository policy and requires its own authorization. No historical approval or INK-298 exception was reused.

Post-acknowledgement read-only `inspect-authority` was incomplete and invalid: 13 compact entries, two loaded entries, 11 diagnostics (10 `outdated_compact_state`, one `malformed_compact_state`). No historical lineage operation was issued. Record exactly: `HISTORICAL_AUTHORITY_MUTATION_PERFORMED=NO`; `HISTORICAL_AUTHORITY_FULL_INTEGRITY=NOT_VERIFIABLE`; `HISTORICAL_AUTHORITY_INVENTORY=INCOMPLETE`; `HISTORICAL_AUTHORITY_DIAGNOSTICS=11`.

Independent evidence reconciled: WU5.1 PASS; WU5.2 initial review BLOCKED by F01; WU5.2C PASS; WU5.2R PASS; WU5.2 consolidated `PASS_WITH_DOCUMENTED_LIMITATION`; F01 CLOSED; F02 remains a documented limitation because the original WU3 RED snapshot is unavailable, so exact historical assertion equivalence is not claimed. WU5.3A PASS and WU5.3B native approval apply to the exact R2 target above. Quality evidence remains 551 tests passed/zero failed, 86.98% coverage, 70 targeted tests and 32 targeted subtests passed, six malformed-rating subtests passed, Ruff lint/format PASS, Mypy PASS, whitespace checks PASS, and zero unresolved blocking review findings. Existing environment differences remain Ruff 0.15.20 vs repository pin 0.15.9, pytest 9.1.1 vs 9.0.3, Python 3.14.10 vs project target 3.12; Mypy 2.3.0 matches. Four full-suite warnings remain pre-existing: one unknown `asyncio_mode` option and three Pydantic `__fields_set__` deprecations in untouched `app/services/user_service.py`.

This append is a passive ODD documentation reconciliation, not part of reviewed R2 and not covered by its native approval. It changes the eight-file workspace candidate identity; the new complete manifest fingerprint is reported in the WU5.3C final report. Production and test file hashes remain the R2 hashes above. Downstream Flutter acceptance remains PENDING until the implemented contract is integrated and DEV-validated. WU6, candidate publication/admission, commit, push, merge and deployment were not started.

### L20 — WU8.1 documentation and delivery evidence reconciliation (2027-01-01)
User authorization (verbatim): “Realiza exclusivamente la reconciliación documental de INK-310 en: `odd/tasks/ink-310-latest-chapters-content-rating.md`”. Verified before this edit: backend branch `fix/310-latest-chapters-content-rating`, HEAD `a19cf5c6c568b8114bd9d30fab5ef4c411272abf`, tree R4 `5e3354e7bd9e06d22dd89ac90395fe3b0cbb4071`; working tree/index clean. Only this ODD artifact was modified in WU8.1. The four named QA SHA256SUMS manifests and all five nested manifests under the GitHub Actions retirement evidence directory passed `sha256sum -c`; evidence files were not modified.

WU5 reconciliation: WU5 is `PASS_WITH_DOCUMENTED_LIMITATION`. WU5.1 PASS; WU5.2 initial review BLOCKED by F01, F01 CLOSED after WU5.2C and WU5.2R PASS; consolidated WU5.2 `PASS_WITH_DOCUMENTED_LIMITATION` retains F02 because the original WU3 RED snapshot is unavailable and exact assertion equivalence is not claimed. WU5.3A PASS. Native RDD approved only exact R2 under lineage `review-5bd033b73321bfa4`, with four lenses and zero findings; authority was burned. R3 and R4 were admitted under ordinary repository policy, not transferred/native RDD approval. Historical RDD inventory remains incomplete (11 diagnostics) and full historical integrity remains not verifiable; no historical authority was repaired or mutated.

WU6 reconciliation: archived final GitLab MR evidence reports !72 merged into `develop` at commit `8543a6031c251ba76bde9697990e52d2f3ca5764`. The archived GitHub PR #148 snapshot reports merged to the same commit through the automatic mirror. Pre-merge pipeline `3270221375` and final post-merge pipeline `3270232402` are SUCCESS. GitLab CI remains active. GitHub Actions are disabled and the effective `develop`/`main` ruleset snapshots no longer contain the redundant required-check rules. Centralized Jenkins has not yet been verified, so GitLab CI remains mandatory. The exact archived quality evidence is 551 tests passed, zero failed, 87.16% coverage, Ruff lint/format PASS, Mypy PASS, with four pre-existing warnings (one unknown `asyncio_mode` option and three Pydantic `__fields_set__` deprecations in untouched `app/services/user_service.py`).

WU7 reconciliation: WU7.4 internal/external OpenAPI and WU7.5B public Safe endpoint checks were reported PASS. WU7.5C.4 initially ended INCONCLUSIVE (runner exit 3, local integrity PASS); WU7.5D.2 transition evidence and WU7.5D.3B demographic evidence completed successfully. WU7.5D.4 reports `PASS_WITH_DOCUMENTED_LIMITATION`: integrated baseline exact; protected-endpoint authentication PASS; Content Rating transitions and policy isolation PASS; 18 transition responses compatible; QA-07 original preference restored; controls unchanged; 40 demographic observations, 12 unique manga metadata records, zero observed violations, and eight Safe entries without demographic metadata. It also explicitly records direct cache-hit verification NOT_PERFORMED, authenticated inventory INCONCLUSIVE, no QA accounts aged 16–17, no Pornographic positive live coverage, and incomplete authenticated/demographic matrices. The DEV deployment #24 / UUID `ln3oaeuc9agoryceuihjzw7d`, exact integrated baseline, and health/OpenAPI PASS are recorded from the prior WU7 result supplied for this reconciliation; no live deployment query was performed in WU8.1.

Retained limitations and pending work: WU7 rollback was not rehearsed; auto-deploy was not validated; HTTPS from node 2 returned 403 of undetermined origin while Victus access was verified; stability/load were not evaluated; PROD was not deployed or validated. INK-300 WU2.3F remains PENDING. WU8 remains pending documentation publication and external/downstream reconciliation; INK-310 is not closed. No commit, push, merge, deployment, external mutation, RDD action, or service access was performed in WU8.1.
