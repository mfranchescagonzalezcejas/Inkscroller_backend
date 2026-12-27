# INK-298 — MangaDex chapter catalog
Branch: `feat/298-mangadex-chapter-catalog` · Baseline: `0e3b3fcaa8574e640b208369bb94c353c36b33b5` · Delivery: local candidate, no commit · Runner: `pytest`
Scope: WU3.1 metadata plus WU3.2 language-independent MangaDex chapter catalog; WU3.3 release availability and persistent progress remain deferred as specified in S5.

## Specs

### S1 — Additive chapter metadata (WU3.1)
Authorized scope: Manga model/mapper, Chapter model/mapper, hermetic model/API/OpenAPI/mapper tests, and this ODD document. Add nullable `lastChapter` and `lastVolume` strings and nullable `chapterNumbersResetOnNewVolume` boolean to `Manga`, plus nullable `volume` string to `Chapter`. Preserve zero, decimals and valid labels. Normalize absent/empty values conservatively; malformed values become unknown. Accept the reset flag only when it is a boolean. Preserve `chapters`, `latestUploadedChapter`, existing endpoints, library and WU1/WU2 behavior. Do not infer editorial totals or make additional upstream calls.
Checks: null/absent/empty/zero/decimal/malformed mapper inputs; backwards-compatible model defaults; API response and OpenAPI serialization; current focused tests and all repository gates.

### S2 — WU3.1 design proposal (historical)
The original design proposal was recorded in L3. Its WU3.3/persistence allocation is corrected by S5 and L8 below; retain L3 as historical evidence. No WU3.2/WU3.3 implementation was part of WU3.1.

### S3 — Scope and repository boundaries
No database migrations, persistent tracking/progress endpoint, `chapters_read` behavior changes, WU3.3/WU3.4 implementation, Kitsu/MangaUpdates/Jikan changes, frontend, CI/CD, unrelated refactors, commits, push, merge, deployment, Coolify or PROD changes. Preserve existing routes and WU1/WU2/WU3.1 contracts. Use supplied evidence read-only; no live MangaDex requests during development.
Checks: audit checksums, local test/quality gates, `git diff --check`, and final local status review.

### S4 — WU3.2 language-independent MangaDex chapter catalog
The catalog is global across MangaDex translations and includes unavailable chapters. Add one bounded client request to `GET /manga/{manga_id}/aggregate` with `includeUnavailable=1`; omit `translatedLanguage[]`. Reuse existing transport, rate limiting, retry, timeout and error handling. Normalize observed dict/list volume and chapter containers defensively; preserve opaque chapter/volume labels, zero, decimals, special labels, missing volumes and unavailable entries; never derive labels from array indices. A failed upstream request is an error, not a successful empty catalog. Represent empty, partial, malformed/unknown and complete received payloads distinctly; “complete” means the received aggregate payload normalized without structural loss, not an editorial total.

Each aggregate `(volume, chapter)` bucket is an observation, not automatically a permanent logical identity. When `chapterNumbersResetOnNewVolume` is true, different explicit volumes remain distinct. When false or unknown, repeated chapter labels across explicit volumes stay distinct and ambiguous; no explicit-volume pair is merged across volumes. A missing-volume bucket may reconcile with exactly one explicit-volume bucket only when the chapter label matches, `id` + `others` form the same non-empty release UUID set, and reset metadata is not true. Otherwise preserve both with ambiguity. Use those UUIDs only as reconciliation evidence; resolved numbered keys must be SHA-256-derived from version, MangaDex manga ID, normalized volume and chapter label, never language, availability or representative release UUID. For unnumbered entries, use deterministic unresolved fingerprints from normalized explicit data and sorted release-membership IDs; duplicate indistinguishable observations get deterministic suffixes after canonical sorting. Provisional keys are not durable persistence IDs. Do not invent chapters from editorial lastChapter/lastVolume.

Add `GET /chapters/manga/{manga_id}/catalog?limit=200&offset=0` with `1 <= limit <= 500`, deterministic lexical volume/chapter/key ordering, and a bounded response page. Return `data`, `limit`, `offset`, `hasMore`, `nextOffset`, `provisionalCatalogEntryCount`, `editorialMetadata`, `sourceProvenance`, `coverage` and `identity`. Coverage reports observed aggregate buckets separately from confident/resolved and ambiguous/unresolved logical entries; it never reports an authoritative editorial total. Provenance identifies MangaDex aggregate, global language scope and unavailable inclusion. Preserve existing routes. Keep age/auth/content-rating/demographic gates and 403/404 semantics by reusing `_require_manga_access`; execute that check on every request before reading the language-independent shared cache. Use existing bounded cache freshness; no progress is cached. Avoid N+1 or per-chapter upstream calls. Document cold/warm budget.

Synthetic hermetic tests cover observed aggregate dict/list forms, Death Note missing-volume collisions, Solo Leveling multi-release groups, cross-volume labels, reset true/false/unknown, zero/decimal/unnumbered, malformed IDs/data, availability, ambiguity, ordering/key stability, language independence, empty/partial/malformed/failure, limits, cache/access isolation, old routes/contracts, HTTP/OpenAPI and bounded request count. Required gates: Ruff check/format, mypy, full pytest coverage >=75%, and `git diff --check`.

### S5 — WU3.3 roadmap correction (not implementation)
“WU3.3 is release availability, not persistence. Persistent individual reading progress belongs to a separate future work unit.” WU3.2 must not add persistence, progress endpoints or alter `chapters_read`. A future user must eventually be able to mark any known logical chapter read, including chapters unavailable through InkScroller; its persistent implementation is separate from WU3.3.

## Tasks
- T1 (S1) — inline — completed — WU3.1 committed at `5882f9ecf82e56b05e33fd53da10c6fef56a352c`, tree `70f3044a2d548f6fb9b38ef6f3021bff2a91335b`; final validation and RDD assessment recorded in L7; Risk: none; commit: `5882f9ecf82e56b05e33fd53da10c6fef56a352c`.
- T2 (S2) — inline — completed — initial WU3.1 design proposal retained as historical context; WU3.3 allocation corrected by S5/L8; commit: none.
- T3 (S5) — inline — completed — roadmap clarification recorded; persistent progress deferred; commit: none.
- T4 (S4) — inline — completed — one global aggregate request, defensive normalization/reconciliation, shared-cache service and gated paginated endpoint; 56 focused tests pass; Risk: item 2 (new route preserves existing age/content access controls); commit: none.
- T5 (S3-S4) — inline — in progress — full gates and independent security verification pass; final native RDD assessment remains; if RDD requests explicit candidate selection, stop and report exact changed paths for staging; commit: none.

## Log
### L1 — User request (verbatim)
Implement INK-298 WU3.1 using the repository's native ODD workflow with Gentle AI. Baseline develop: 0e3b3fcaa8574e640b208369bb94c353c36b33b5. Branch: feat/298-mangadex-chapter-catalog. Jira INK-298, GitLab #60.

Read AGENTS.md, previous WU1/WU2 ODD documents and existing tests. Read and verify evidence in /tmp/ink-298-wu3-audit.BciZXg3Q and final-audit.DOCKo4Gu. Do not modify original evidence.

Product requirement: separate logical chapter catalog, language-specific releases and per-user reading progress. Changing language must not change catalog identity or reading ticks. Unavailable chapters must eventually support tracking. Current persistence stores only chapters_read integer, so individual tracking requires a separate future work unit.

Implement only WU3.1: additive nullable lastChapter and lastVolume string fields in Manga, chapterNumbersResetOnNewVolume nullable boolean if supported by verified upstream contract, and nullable volume string in Chapter. Preserve zero, decimals and valid labels. Normalize absent/empty values conservatively. Do not infer editorial totals. Preserve chapters, latestUploadedChapter, existing endpoints, library and WU1/WU2 behavior. No additional upstream calls.

Prepare a documented WU3.2/WU3.3 design proposal, not implementation. Address aggregate dict/list shapes, isUnavailable, duplicate releases, missing volumes, numbering resets, unnumbered chapters, stable identity, partial upstream coverage, cache behavior and existing age gates. Death Note has 120 global aggregate entries but 109 distinct labels; Solo Leveling has 24 EN releases but 16 distinct volume/chapter pairs. Neither release UUID nor volume/chapter pair is automatically a permanent logical identity.

Use test-first implementation and hermetic fixtures. Cover malformed/null/empty/zero/decimal values, old contract compatibility and HTTP/OpenAPI serialization. Run Ruff check, Ruff format check, mypy and full pytest coverage >=75%, git diff --check. Document ODD in odd/tasks/ink-298-mangadex-chapter-catalog.md. Respect native RDD consent and review boundaries. Do not use SDD.

Do not implement persistence, database migrations, new tracking endpoints, WU3.2-WU3.4, external providers, frontend changes, CI/CD changes or unrelated refactors. Do not commit, push, merge, deploy, modify Coolify or PROD. Return implementation summary, exact changed files, test results, coverage, ODD/RDD status, remaining design decisions and blockers.

### L2 — Baseline and evidence verification
The checkout is on `feat/298-mangadex-chapter-catalog` at the requested baseline `0e3b3fcaa8574e640b208369bb94c353c36b33b5`; initial worktree was clean. SHA256SUMS verification passed for all listed files in both supplied evidence directories. The original evidence is read-only. The checked-in task documents for INK-296 WU1 and INK-297 WU2 were read. The supplied MangaDex OpenAPI contract declares `lastChapter` and `lastVolume` as nullable strings and `chapterNumbersResetOnNewVolume` as a boolean; recorded raw samples show null/empty values. Chapter samples show nullable volume and chapter labels including decimals. No HTTP request was made.

### L3 — WU3.2/WU3.3 design proposal
Proposal only: keep logical catalog entries distinct from release records and user progress. A future catalog candidate should consume aggregate response values defensively from either dict or list containers, preserve volume and chapter labels as opaque strings (including `0`, decimals, special labels and missing volume), retain `isUnavailable` as availability metadata rather than dropping the catalog entry, and treat aggregate counts/`others` as coverage hints rather than editorial totals. Releases remain language-scoped; duplicate releases may point to a shared catalog entry only after a stable identity rule is established. A release UUID is release identity, while a volume/chapter pair is only a candidate matching key; neither is durable logical identity by itself. Unnumbered chapters need an explicit unresolved identity strategy, not generated sequence numbers.

Partial or language-specific upstream coverage must remain explicit and must not imply catalog completeness. Cache aggregates/releases by manga, language/query and unavailable-inclusion scope with bounded freshness; invalidate or refresh without letting a language switch rewrite logical identity or reading ticks. Per-user progress needs a separately designed persistence/API work unit that can track logical catalog IDs, including unavailable entries, while preserving old `chapters_read` behavior during migration. Keep existing authentication, age-gating and content-rating checks on catalog and release reads, and do not expose restricted release metadata by bypassing those gates. WU3.2 should settle catalog identity, matching confidence, duplicate resolution, coverage and cache contracts; WU3.3 should separately settle storage migration, progress API compatibility, and unavailable-chapter semantics. No such code is part of this candidate.

### L4 — TDD and functional verification
RED: `venv/bin/python -m pytest -q tests/services/test_chapter_catalog_metadata.py` failed on the baseline with 18 failures and 2 passes. Failures established that the Manga and Chapter models/mappers did not expose or normalize the requested metadata and HTTP serialization lacked the additive fields. GREEN: after adding only optional fields and conservative string/boolean mapping, the focused command `venv/bin/python -m pytest -q tests/services/test_chapter_catalog_metadata.py tests/services/test_chapter_mapper.py tests/services/test_manga_mapper.py tests/services/test_manga_mapper_content_rating.py tests/models/test_manga_content_rating.py tests/services/test_manga_statistics.py` passed (66 passed, 1 existing pytest config warning, 35 subtests). The full final functional gates are recorded below.

Implementation scope: `app/models/manga.py`, `app/models/chapter.py`, `app/services/manga_mapper.py`, `app/services/chapter_mapper.py`, and `tests/services/test_chapter_catalog_metadata.py`. String labels are trimmed only at the edges, preserve opaque zero/decimal labels, and reject non-string values; reset metadata accepts only an actual bool. No requests, persistence, route, cache, age-gate, or library changes.

Final functional gates after `ruff format` normalization: `venv/bin/ruff check app/ main.py tests/` PASS; `venv/bin/ruff format --check app/ main.py tests/` PASS (69 files); `venv/bin/mypy app/ main.py` PASS (36 source files); focused tests PASS (66 passed, 1 existing config warning, 35 subtests); full coverage suite PASS (414 passed, 4 warnings, 85.78% coverage; 75% required); `git diff --check` PASS. Warnings are the existing unknown pytest `asyncio_mode` option and Pydantic `__fields_set__` deprecation (3 emitted test warnings). The native RDD block is recorded in L5.

### L5 — Native RDD assessment block
`gentle-ai review mode status` reports mode on (global). The required read-only `gentle-ai review assess --cwd <repo> --agent opencode --json` returned `gentle-ai.review-assessment/v1`, `risk: high`, reason `unassessable` because untracked files need an explicit declaration; `changed_paths: 0`, `changed_lines: 0`, candidate `current-changes`/unconsumed, `review_due: true`, reason `high_risk`. The invocation's error instructed obtaining a canonical inventory through native v2 STATUS before re-assessment. Following the required provider-defect handoff, the user chose “Continue without reporting”. No GitHub operation was performed. The failed assessment did not return a `gentle-ai.review-integration.consent/v3` envelope or provider-owned decline invocation; the installed handoff contract forbids synthesizing a decline or substitute continuation. Therefore no review STATUS, START, consent prompt, lineage, reviewer, acknowledgement or authority operation was performed. RDD remains blocked/unassessable; user input did not grant review consent.

### L6 — User request (verbatim)
Implement INK-298 WU3.2 — language-independent MangaDex chapter catalog.

Use the repository's native ODD workflow with Gentle AI 5.4.0.
Do not use SDD.

BASELINE
- Branch: feat/298-mangadex-chapter-catalog
- HEAD: 5882f9ecf82e56b05e33fd53da10c6fef56a352c
- Expected clean worktree.
- WU3.1 tree: 70f3044a2d548f6fb9b38ef6f3021bff2a91335b
- WU3.1: 414 tests passed, 85.78% coverage.
- Jira INK-298, GitLab #60.

EVIDENCE

Read AGENTS.md and:
odd/tasks/ink-298-mangadex-chapter-catalog.md

Verify SHA256SUMS in:
- /tmp/ink-298-wu3-audit.BciZXg3Q
- /tmp/ink-298-wu3-audit.BciZXg3Q/final-audit.DOCKo4Gu
- /tmp/ink-298-wu31-validation.WyBAvoW5
- /tmp/ink-298-wu31-validation.WyBAvoW5/rdd-assessment.HimZKDWD
- /tmp/ink-298-wu31-validation.WyBAvoW5/checkpoint.aZbzgkBs

Preserve original evidence.

Record the successful WU3.1 checkpoint and native RDD
assessment as an append-only ODD log entry.
Preserve the historical blocked assessment.

Correct the roadmap clarification:
WU3.3 is release availability, not persistence.
Persistent individual reading progress belongs to
a separate future work unit.

PRODUCT REQUIREMENT

The catalog must remain independent of selected
language and available translations.

A future user must be able to mark any known logical
chapter as read, even if it cannot be read through
InkScroller.

Do not implement persistent tracking in this WU.

IMPLEMENTATION SCOPE

1. MangaDex source

Add a bounded aggregate client operation using:

GET /manga/{manga_id}/aggregate
includeUnavailable=1

Do not send translatedLanguage[] for the global catalog.

Reuse existing transport, rate limiting, retry,
timeout and error-handling conventions.

Do not make live upstream requests during development.

2. Defensive normalization

Inspect actual saved aggregate and release evidence.

Support observed dict/list chapter containers.
Handle malformed or unexpected containers safely.

Preserve opaque labels, zero, decimals, special
labels and missing volumes.

Do not derive labels from array indices.

Preserve unavailable entries.

Distinguish unknown, empty and incomplete upstream
coverage. Do not silently return a successful empty
catalog on upstream failure.

3. Logical identity and reconciliation

Separate logical catalog entries from release UUIDs.

Inspect aggregate id/others and release evidence
before defining matching rules.

Respect chapterNumbersResetOnNewVolume.

Do not blindly merge identical chapter numbers across
different volumes.

Resolve missing-volume duplicates only when evidence
supports an unambiguous correspondence.

Preserve ambiguous and unnumbered entries explicitly.

Use deterministic provisional catalog keys with
documented identity confidence and limitations.

Do not claim these keys are durable persistence IDs.

Changing response ordering must not change keys.

Do not use language, availability or the current
representative release UUID as the identity of a
resolved numbered chapter.

Never invent chapters from lastChapter or lastVolume.

4. Service and API

Implement an additive global catalog service and
endpoint, proposed route:

GET /chapters/manga/{manga_id}/catalog

Follow existing API and dependency conventions.

Return normalized known chapters, source provenance,
coverage information and editorial metadata.

Distinguish observed entries from resolved logical
chapter counts where ambiguity remains.

Do not claim an authoritative editorial total.

Define deterministic ordering, bounded response size
and explicit truncation or pagination semantics.

Keep existing chapter, language and pages routes
backward compatible.

Do not implement WU3.3 release availability yet.

5. Security and cache

Reuse existing manga access checks.

Preserve authentication, content rating, demographic
and age-gating semantics, including 403 versus 404.

Check access on every request, including cache hits.

Cache global catalog data independently of language
and private user progress.

Use bounded cache freshness and existing cache
conventions.

Avoid N+1 requests, unbounded fan-out and per-chapter
upstream calls.

Document cold and warm request budgets.

6. Hermetic test-first development

Cover:
- Observed aggregate dict and list containers.
- Death Note missing-volume duplicate evidence.
- Solo Leveling duplicate releases.
- Same chapter label across different volumes.
- Numbering resets true, false and unknown.
- Zero, decimals and unnumbered chapters.
- Invalid IDs and malformed values.
- Unavailable entries and unknown availability.
- Ambiguous identity without silent data loss.
- Deterministic ordering and provisional keys.
- Language-independent catalog.
- Empty, partial, malformed and failed upstream data.
- Bounded requests and response sizes.
- Cold and warm cache behavior.
- Cross-age cache access isolation.
- Existing routes and WU1/WU2/WU3.1 contracts.
- HTTP and OpenAPI serialization.

Use synthetic hermetic fixtures derived from observed
shapes, not live upstream calls.

7. Quality and ODD

Run:
venv/bin/ruff check app/ main.py tests/
venv/bin/ruff format --check app/ main.py tests/
venv/bin/mypy app/ main.py
venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/
git diff --check

Coverage must remain >=75%.

Extend the existing ODD document with WU3.2 specs,
tasks, test-first evidence, contract decisions,
request budgets, identity limitations and results.

Respect native RDD assessment and consent boundaries.
Do not invent provider continuation commands.

If RDD needs explicit candidate selection, report
the exact changed paths and stop for staging.

RESTRICTIONS

No database migrations.
No persistent tracking or progress endpoints.
No changes to existing chapters_read behavior.
No WU3.3 or WU3.4 implementation.
No Kitsu, MangaUpdates or Jikan changes.
No Flutter or Android changes.
No CI/CD or unrelated refactoring.
No commit, push, merge or deployment.
No Coolify or PROD changes.

Prefer a focused implementation under 800 changed
lines where practical. Do not sacrifice correctness
or test coverage to satisfy this target.

If permanent identity cannot be guaranteed, expose
the limitation rather than inventing certainty.

RETURN

- Implementation summary.
- Exact changed files and diff statistics.
- Final API contract and example.
- Identity and reconciliation rules.
- Death Note and Solo Leveling fixture outcomes.
- Cold/warm upstream request budgets.
- RED/GREEN and full quality results.
- ODD/RDD status.
- Remaining limitations and blockers.
- Final git status.

### L7 — Verified WU3.1 checkpoint and RDD assessment
The five requested evidence SHA256SUMS inventories all verified successfully. The expected worktree was clean on `feat/298-mangadex-chapter-catalog`, HEAD `5882f9ecf82e56b05e33fd53da10c6fef56a352c`; `HEAD^{tree}` equals `70f3044a2d548f6fb9b38ef6f3021bff2a91335b`. `checkpoint.aZbzgkBs/commit.txt` records the WU3.1 commit and `checkpoint.aZbzgkBs` diff: six files, 255 insertions. Its saved validation reports 414 tests passed, 85.78% coverage, Ruff and mypy passed. The WU3.1 native `gentle-ai.review-assessment/v1` is medium, `review_due=false`, `review_due_reason=under_budget`; no review was due or started. This later verified checkpoint is appended without removing or rewriting the earlier blocked-assessment history in L5.

### L8 — Roadmap clarification
The earlier L3 proposal incorrectly assigned persistent reading-progress storage to WU3.3. Per the L6 user correction, WU3.3 is release availability, not persistence; persistent individual reading progress belongs to a separate future work unit. The WU3.2 implementation in L6 does not persist progress or change `chapters_read`.

### L9 — WU3.2 implementation and functional verification
TDD RED was observed before implementation: the aggregate-client test failed because `get_manga_aggregate` did not exist, and catalog/API tests failed collection because the catalog service and dependency did not exist. A later warm-cache regression also failed when cached normalized identity kept the old `chapterNumbersResetOnNewVolume`; the cache now stores the global raw aggregate and applies current editorial reset metadata on each request. GREEN: focused catalog, client, API, age and language tests passed (56 passed, one existing pytest config warning). Full gates after final Ruff normalization: `venv/bin/ruff check app/ main.py tests/` PASS; `venv/bin/ruff format --check app/ main.py tests/` PASS (73 files); `venv/bin/mypy app/ main.py` PASS (38 source files); `venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/` PASS (431 passed, 4 existing warnings, 86.66% coverage; 75% required). Warnings remain the unknown `asyncio_mode` option and Pydantic `__fields_set__` deprecation. `git diff --check` PASS after the log update.

Contract decisions: `GET /chapters/manga/{uuid}/catalog?limit=200&offset=0` returns at most 500 entries, in lexical `(volume, chapter, catalogKey)` order, with `hasMore`/`nextOffset`; it never presents an editorial `total`. A cold aggregate load makes one MangaDex aggregate request; warm global aggregate cache makes zero. The route first checks Manga access every time. When the access-base cache is cold, it may additionally make one manga metadata request and one individual statistics request, for up to three successful upstream calls overall. Existing retry policy permits up to four attempts per transiently failing MangaDex operation. Cache key is global per Manga ID, TTL is the shared cache's existing 300-second default, and reset metadata is reapplied to cached raw aggregates. No language or per-user progress is cached, and there are no per-chapter calls.

Synthetic evidence-derived outcomes: the Death Note fixture preserves 120 observed buckets across 109 labels; its 11 repeated-label pairs have disjoint release-membership sets, so all 22 entries remain ambiguous (98 singleton-label entries are resolved; no chapter labels are invented or merged). The Solo Leveling fixture has 24 release IDs in 16 aggregate buckets, including four groups of three; the catalog returns 16 provisional entries with a summed upstream releaseCount of 24. These are hermetic fixtures, not additional upstream requests. Stable numbered keys hash only catalog version, manga ID, volume and chapter; unnumbered keys are explicitly unresolved. Explicit-volume duplicate labels are not merged. The sole cross-volume reconciliation is an exact, unique release-set match from a missing-volume bucket to one explicit-volume bucket when reset metadata is not true.

### L10 — Independent security verification
The independent `gentle-ai-verify` agent reported no confirmed blockers and returned S1–S5 verdicts. Its only S4 evidence gap was that the initial cross-age test used a fake catalog service rather than a warmed shared cache. Added `TestWarmCatalogCacheAccessIsolation` with the real `ChapterCatalogService` and `SimpleCache`: one allowed cold request, a second allowed warm request with exactly one aggregate fetch total, then a guest request returning 403 without reaching the cache-backed service. Parent spot-check `venv/bin/python -m pytest -q tests/api/chapters/test_chapters_catalog.py` passed (5 passed, one existing warning). The verifier's focused scratch run also passed (5 passed, one existing warning); no further probe was requested. Its exact scratch directories were `/tmp/ink298-verifier.2EnL74` and `/tmp/ink298-s4-recheck.hSSpTZ`.

Final post-probe focused command passed (57 passed, one existing warning). Full suite after final source/test normalization passed (432 passed, 4 existing warnings, 86.66% coverage); Ruff check, format check (73 files), mypy (38 source files), and `git diff --check` pass. Native RDD assessment remains pending; mode is on globally. The expected RDD selection boundary is recorded in T5.

### L11 — WU3.2 corrective implementation
Applied as new unstaged working-tree corrections on top of the preserved staged WU3.2 candidate; the staged tree and prior L1–L10 evidence are unchanged. C1 sorts numeric labels with exact `Decimal` comparison and stable original-label tie breaks, then special/null labels deterministically; it does not rewrite keys or display labels. C2 parses release `id` and `others` as UUIDs, canonicalizes them, and marks malformed, duplicate, or count-inconsistent memberships ambiguous rather than reconciliation evidence. C3 detects dictionary key/inner label and volume key/label contradictions, and release UUID reuse across distinct chapter labels; records remain present and contradictory identities are ambiguous. It never uses list position as a label. C4 adds `coverage.editorialCompleteness: "unknown"`; OpenAPI derives this field from the response model. Structural coverage describes only received aggregate shape/normalization, not editorial chapter totals. Truncated offset pages report `partial`; availability `releaseCount` remains release membership, not a catalog/editorial total. C5 removes duplicate cold normalization while warm requests still normalize cached raw data against current editorial metadata. Shared `SimpleCache` was inspected: default TTL 300 seconds and maximum 1000 entries with LRU eviction and expired-entry cleanup; no cache-wide bounds were changed. Offset pagination is deterministic for one snapshot but separate offset requests can observe different upstream snapshots if the global catalog changes between requests.

TDD RED: four focused regression assertions failed on the staged candidate: lexical instead of numeric order, missing editorial completeness, no invalid/duplicate/count-mismatch UUID rejection, and no contradictory identity coverage. GREEN: `venv/bin/python -m pytest -q tests/services/test_chapter_catalog_service.py` passed (16 passed); the API/OpenAPI-focused plus service run passed after updating its synthetic release ID to a valid UUID. Required gates: Ruff check PASS; Ruff format check PASS (73 files); mypy PASS (38 source files); full coverage suite PASS (436 passed, 4 existing warnings, 86.97% coverage); `git diff --check` and `git diff --cached --check` PASS. Warnings are the existing unknown pytest `asyncio_mode` option and Pydantic `__fields_set__` deprecation. RDD mode is on; final `gentle-ai review assess` returned medium / `under_budget` / `review_due=false`, so no review consent or lifecycle was due. No dependencies, network, staging, commit, or RDD consent/start operation was used.

### L12 — Targeted residual-defect correction
The user supplied the HEAD, staged-tree, and evidence baselines and requested four independently reproduced residual defects plus catalog-specific cache admission bounds. `HEAD` remained `5882f9ecf82e56b05e33fd53da10c6fef56a352c`; `git write-tree` matched staged tree `4f908e7301b5448d7dff88a97c3ed93f2d70a0ae`; the supplied `corrected.rSbf2NhA/SHA256SUMS` inventory verified all 18 listed artifacts. No source was staged or committed. RED on the current candidate: `venv/bin/python -m pytest -q tests/services/test_chapter_catalog_service.py` returned 5 failed, 16 passed, reproducing `decimal.InvalidOperation` for non-finite labels, contradictory-membership reconciliation, page-driven partial coverage, UUID reuse across reset volumes, and unbounded cache admission. GREEN after correction: same command passed (21 passed). The oversized-cache test uses a valid 2 MiB chapter label; one aggregate response remains returned intact but is not admitted to cache.

Corrections: `_numeric_sort_key` now compares only finite Decimals and orders NaN/sNaN/infinities as opaque special labels, retaining original labels and generated keys. Reconciliation refuses any bucket already marked ambiguous; cross-bucket UUID reuse is detected by `(volume, chapter)`, including same chapter labels in different volumes, while the exact unique/complete/non-contradictory missing-volume match remains permitted when reset is not true. Pagination no longer mutates aggregate structural coverage; offset pages retain aggregate coverage, editorial completeness stays `unknown`, and total provisional entry count remains global even beyond the last offset. Catalog raw-payload cache admission is limited to 2 MiB of compact UTF-8 JSON, only for structurally complete/empty aggregates; oversize payloads are served without truncation and are not cached. This is an admission bound, not an upstream processing bound: the MangaDex client calls `response.json()` without a response-byte cap, so received payload parsing/normalization and the temporary encoded-size measurement remain unbounded by this change. The shared `SimpleCache` framework is unchanged. Existing warm/cold request-budget tests continue to apply.

Final required gates after Ruff formatting: `venv/bin/ruff check app/ main.py tests/` PASS; `venv/bin/ruff format --check app/ main.py tests/` PASS (73 files); `venv/bin/mypy app/ main.py` PASS (38 source files); `venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/` PASS (441 passed, 4 existing warnings, 87.07% coverage; threshold 75%); `git diff --check` and `git diff --cached --check` PASS. Warnings are the existing unknown pytest `asyncio_mode` option and Pydantic `__fields_set__` deprecation. RDD mode status was on (global); fresh assessment of the corrected candidate returned medium / `under_budget` / `review_due=false` (9 candidate paths, 1900 changed lines), so no review consent or lifecycle was due. The initial corrected evidence `SHA256SUMS` inventory passed; no network, dependency, infrastructure, route, or persisted-data change was made. ODD was followed; no review lifecycle or consent was invoked.
