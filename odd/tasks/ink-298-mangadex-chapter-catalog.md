# INK-298 — MangaDex chapter catalog
Branch: `feat/298-mangadex-chapter-catalog` · Baseline: `0e3b3fcaa8574e640b208369bb94c353c36b33b5` · Delivery: local candidate, no commit · Runner: `pytest`
Scope: WU3.1 metadata, WU3.2 language-independent MangaDex chapter catalog, and WU3.3 language-specific release availability; persistent progress remains deferred as specified in S5 and S6.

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

### S6 — WU3.3 language-specific release availability
Authorized scope: additive optional `language` on `GET /chapters/manga/{manga_id}/catalog`; release feed transport, bounded pagination, conservative release-to-catalog association, response models, service/cache behavior, focused hermetic tests, documentation and this ODD log. Without `language`, preserve WU3.2 response semantics and make no release-feed request. With a validated explicit language, retain the exact global catalog keys/entries and add release-availability data only for that language. Do not silently substitute another language.

Design recorded before implementation: each catalog entry gets optional `releaseAvailability` with `status` (`available`, `unavailable`, `unknown`), `internalReleases` and `externalReleases` lists, allowing both modalities. The optional query validates a 2–3 ASCII-letter base subtag plus up to two 2–8 character ASCII-alphanumeric subtags; trim, lowercase and underscore-to-hyphen normalization follows the existing language-matching convention; malformed codes return 422 and no language fallback occurs. Release records expose only validated release UUID, requested translated language, reading mode, and existing relevant scanlation-group UUID/name; external records additionally expose a URL only after HTTP(S), syntactically valid hostname/port and no-credentials validation. Internal availability requires a valid release UUID, exact association, positive integer pages, and no upstream `isUnavailable=true`; this describes release metadata, not current MangaDex@Home health. External availability requires a valid matching release UUID and safe external URL. Availability is `unavailable` only for an unambiguous catalog identity after complete, consistent language-feed pagination and no usable or plausibly related unmatched release; otherwise it is `unknown`. Positive validated releases remain visible even if other pages or records are uncertain. Global aggregate structural coverage and language-feed coverage are reported separately.

Association algorithm: validate/canonicalize UUIDs and first match each release UUID against aggregate `id`/`others` membership. A UUID that appears in more than one contradictory aggregate identity is not attached. When exact membership is absent, allow only a unique exact `(volume, chapter)` match to an already resolved catalog identity; never chapter-only matching, never attach to ambiguous/unresolved identities, and never fan one release out across identities. Deduplicate identical release UUIDs; conflicting duplicate payloads/metadata make impacted association uncertain. Unmatched releases are counted in availability coverage and never create catalog entries or rewrite `catalogKey`. Differences between the aggregate and release snapshots therefore remain visible as unmatched/unknown rather than guessed identities.

Request and cache plan: re-use `MangaDexClient.get_chapters` and its existing rate limiter/retry transport with `translatedLanguage[]=<requested language>`, limit 100 and offset pagination. Cap at 20 pages (2,000 release records); require valid page `data`/`total`, stable total, expected progress, no repeated page, and terminal offset coverage before confirming absence. A cap, inconsistent total, malformed page, repeated page or provider failure marks language coverage partial/unknown, preserves positives, and is never admitted as a complete cache result. Cold without language: existing access lookups plus at most one global aggregate call, zero release calls. Cold with language: existing access lookups, at most one global aggregate call, and 1–20 release-feed calls; existing MangaDex retry policy may attempt each logical operation up to four times. Warm with language: existing access checks still run first; global catalog and complete language snapshot are cache hits, zero catalog/release upstream calls. Cache the global raw aggregate under its existing manga-only key; cache complete release snapshots by manga UUID and normalized requested language only, under existing 300-second TTL/LRU policy, with a 2 MiB per-entry compact-JSON admission bound. No user identity/progress enters these keys. Access checks remain before catalog cache reads and release exposure.

Checks: all 22 user-requested WU3.3 cases, including no-language WU3.2 parity/no extra feed request, exact and conservative associations, dual modes, URL validation, confirmed absence versus partial/failed evidence, pagination/request bounds, cache isolation, age/demographic warm-cache access, OpenAPI and legacy routes. Add a RED assertion before source implementation; use only synthetic fixtures and the already-recorded audit evidence. No external requests, dependency installs, migration, persistent progress, or WU3.4.

## Tasks
- T1 (S1) — inline — completed — WU3.1 committed at `5882f9ecf82e56b05e33fd53da10c6fef56a352c`, tree `70f3044a2d548f6fb9b38ef6f3021bff2a91335b`; final validation and RDD assessment recorded in L7; Risk: none; commit: `5882f9ecf82e56b05e33fd53da10c6fef56a352c`.
- T2 (S2) — inline — completed — initial WU3.1 design proposal retained as historical context; WU3.3 allocation corrected by S5/L8; commit: none.
- T3 (S5) — inline — completed — roadmap clarification recorded; persistent progress deferred; commit: none.
- T4 (S4) — inline — completed — one global aggregate request, defensive normalization/reconciliation, shared-cache service and gated paginated endpoint; 56 focused tests pass; Risk: item 2 (new route preserves existing age/content access controls); commit: none.
- T5 (S3-S4) — inline — completed — WU3.2 verified checkpoint `648ff42eea757e3e6733261760654c0466e60444` / tree `a6807f3aaf27f1f5c947f0e9104ad19d3cf9a430`; 441 tests, 87.07% coverage, residual gates PASS, RDD medium/under_budget/review_due=false; commit: `648ff42eea757e3e6733261760654c0466e60444`.
- T6 (S6) — inline — completed — language-specific release availability shipped as additive enrichment; focused RED/GREEN and all required repository gates passed; Risk: none (optional query/response fields preserve existing consumers; pagination is sequential and covered by deterministic tests); commit: none.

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

### L13 — WU3.2 checkpoint and WU3.3 design (pre-implementation)
The requested starting HEAD and clean worktree were verified. `HEAD^{tree}` equals `a6807f3aaf27f1f5c947f0e9104ad19d3cf9a430`; checkpoint evidence records 441 passing tests, 87.07% coverage, residual gates PASS, and RDD medium/under_budget/review_due=false. The supplied checkpoint and previous upstream-audit `SHA256SUMS` inventories verified. No external request was made. Existing saved evidence shows MangaDex `GET /chapter` records include UUID, volume/chapter labels, `pages`, `externalUrl`, `translatedLanguage`, and scanlation-group relationships; observed examples include internal releases with positive pages and external-only releases with zero pages. Existing client requests page with limit 100, while client transport applies the shared rate limiter and retry policy.

WU3.3 design is specified in S6 above before source implementation. The API remains global and paginated; language only enriches each observed catalog identity. Release UUID membership is primary; unique exact volume+chapter is the only fallback. Ambiguous identities, conflicts, incomplete feed coverage and unmatched records cannot be promoted or silently attached. Internal and external option arrays coexist, and `unavailable` requires a complete feed plus an unambiguous identity with no usable or plausibly related unmatched release. A release-feed cap of 20 pages × 100 is explicit; incomplete/error evidence preserves positives and otherwise yields unknown. Without language, no release-feed request/cache access occurs. Existing authorization precedes both caches; complete language snapshots use manga+language keys, 300-second shared TTL/LRU and a 2 MiB admission bound.

### L14 — WU3.3 implementation and verification
#### User request (verbatim)
Implement INK-298 WU3.3:
Language-specific chapter release availability.

Use native ODD with Gentle AI 5.4.0, not SDD.
Follow AGENTS.md and the existing ODD task.

BASELINE

Repository:
Inkscroller_backend

Branch:
feat/298-mangadex-chapter-catalog

HEAD:
648ff42eea757e3e6733261760654c0466e60444

Expected tree:
a6807f3aaf27f1f5c947f0e9104ad19d3cf9a430

Previous checkpoint:
5882f9ecf82e56b05e33fd53da10c6fef56a352c

Worktree must be clean.

Baseline quality:
441 tests passed.
87.07% global coverage.
95% ChapterCatalogService coverage.
All four residual gates passed.
RDD medium, under_budget, review_due=false.

Verify checkpoint evidence:
/tmp/ink-298-wu32-candidate.fon6zZ2N/corrected.rSbf2NhA/final.4jyJ7owt/checkpoint.ne2wTyhl

Read existing ODD:
odd/tasks/ink-298-mangadex-chapter-catalog.md

Read previous upstream audit evidence:
/tmp/ink-298-wu3-audit.BciZXg3Q/final-audit.DOCKo4Gu

Verify available SHA256SUMS.
Do not repeat external upstream requests.

PRODUCT REQUIREMENT

The global catalog must contain all observed
chapter identities independently of the user's
selected translation language.

Example:
100 known chapters, 20 readable in Spanish.
All 100 remain visible.
Only the 20 confirmed readable chapters expose
Spanish reading options.

Future read tracking must remain independent
of translation and release availability.

WU3.3 must not implement persistent tracking.

STEP 1 — READ-ONLY DESIGN

Inspect:
- app/models/chapter_catalog.py
- app/services/chapter_catalog_service.py
- app/models/chapter.py
- app/services/chapter_mapper.py
- app/services/chapter_service.py
- app/sources/mangadex_client.py
- app/api/chapters.py
- app/core/dependencies.py
- relevant tests and ODD records.

Inspect the existing MangaDex chapter feed,
pagination, filters, language validation,
externalUrl handling and caching.

Reuse existing transport and validation logic
where appropriate.

Document the proposed additive contract,
association algorithm and request budget
before implementation.

STEP 2 — ADDITIVE API CONTRACT

Preferred design:
GET /chapters/manga/{manga_id}/catalog?language=es

Without language:
Preserve the exact WU3.2 semantics.
Do not fetch additional release data.

With explicit language:
Return the same global catalog identities
enriched with availability for that language.

Validate language using existing conventions.
Do not silently substitute another language.

Use additive response fields.

Represent:
- internal reading availability;
- external reading availability;
- unavailable;
- unknown.

Internal and external availability can coexist.
Do not collapse them into a mutually exclusive
enum that loses reading options.

Distinguish confirmed absence from uncertainty.

Expose only necessary release information:
- validated release UUID;
- translated language;
- internal/external reading mode;
- relevant existing scanlation metadata;
- validated external URL where applicable.

Do not expose raw upstream payloads.

Document that internal availability is based
on release metadata, not a guarantee that the
image server is currently reachable.

STEP 3 — RELEASE ASSOCIATION

Preserve WU3.2 catalogKey values.

Prefer exact validated UUID membership
when associating releases to catalog entries.

Use volume/chapter evidence conservatively.
Do not match solely by chapter number.

Handle:
- repeated chapter labels across volumes;
- numbering resets;
- missing volumes;
- decimal and special labels;
- unnumbered chapters;
- duplicate releases;
- conflicting release UUIDs;
- ambiguous catalog entries;
- release/catalog snapshot differences.

Do not associate a release to multiple
contradictory catalog identities.

Unmatched releases must be accounted for
without silently attaching them to another
chapter or rewriting existing catalog keys.

Do not invent chapter labels or entries.

STEP 4 — AVAILABILITY SEMANTICS

Internal:
Valid matching release with positive page count
and appropriate internal-reading metadata.

External:
Valid matching release with a usable HTTP(S)
external URL, consistent with existing policy.

Unavailable:
Only when sufficient complete language-specific
release evidence supports absence of a usable
release for an unambiguous catalog entry.

Unknown:
Incomplete feed, provider failure, malformed
evidence, ambiguous identity or unresolved
association.

Never infer unavailable from an upstream
timeout, rate limit or partial pagination.

Preserve confirmed positive availability
when other parts of the feed are incomplete.

Aggregate isUnavailable and releaseCount
alone are not proof of actual readability.

STEP 5 — PAGINATION AND REQUEST BUDGET

Do not perform one upstream request per chapter.

Reuse paginated MangaDex chapter feed requests
for the selected language.

Implement explicit bounded feed pagination.

Inspect existing upstream limits and shared
rate limiter before choosing bounds.

Detect incomplete pagination, inconsistent
totals, repeated pages, duplicates and
upstream failures.

If a bound is reached:
- preserve confirmed positive evidence;
- report incomplete availability coverage;
- do not convert missing evidence into
  confirmed unavailable.

Do not truncate the global catalog silently.

Separate global catalog coverage from
language-specific availability coverage.

Preserve WU3.2 offset pagination semantics.

Document cold and warm request budgets,
including access checks and retry behavior.

STEP 6 — CACHE AND SECURITY

Preserve existing global catalog cache.

Language-specific release cache keys must
include manga UUID and requested language.

Do not include user identity or private
reading progress in public metadata caches.

Do not cache incomplete or failed feed results
as authoritative complete availability.

Use conservative cache admission limits.
Preserve existing TTL/LRU behavior.

Enforce manga access policy before cache
access and before exposing any release data.

Preserve age and demographic restrictions,
including cross-age warm-cache isolation.

Do not weaken existing chapter/pages routes,
Firebase authorization or access semantics.

No Jikan reactivation.

STEP 7 — TEST FIRST

Add hermetic RED/GREEN tests covering:

1. Same catalog keys for different languages.
2. Global catalog unchanged without language.
3. No extra feed request without language.
4. Internal-only availability.
5. External-only availability.
6. Both reading modes simultaneously.
7. Confirmed unavailable.
8. Unknown on incomplete feed.
9. Unknown on provider timeout/429/5xx.
10. Duplicate release deduplication.
11. UUID association and contradictions.
12. Repeated chapter numbers across volumes.
13. Missing-volume and ambiguous entries.
14. Decimal, special and unnumbered labels.
15. Invalid external URLs.
16. Feed pagination and request bounds.
17. Unmatched releases.
18. Positive evidence on partial feeds.
19. Language-specific cache isolation.
20. Warm/cold request budgets.
21. Age/demographic access on warm cache.
22. OpenAPI additive contract.
23. Legacy route compatibility.

Use synthetic fixtures and existing recorded
upstream evidence only.

Preserve all WU3.2 regression tests,
including non-finite numeric labels,
contradictory reconciliation, pagination
coverage and reset-volume UUID reuse.

STEP 8 — QUALITY AND ODD

Run:
venv/bin/ruff check app/ main.py tests/
venv/bin/ruff format --check app/ main.py tests/
venv/bin/mypy app/ main.py
venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/
git diff --check

Coverage >=75%.

Append ODD entries L13 and later.
Preserve historical L1-L12 evidence.

Document:
- WU3.2 verified checkpoint;
- WU3.3 design and implementation;
- contract decisions;
- RED/GREEN evidence;
- request and cache budgets;
- remaining limitations;
- final quality results.

Run native RDD assessment.
Respect effective consent boundaries.
Do not invoke review START without consent.

RESTRICTIONS

Keep implementation focused.
Prefer reusing existing services and transport.
Avoid unrelated refactors.

No WU3.4.
No database migrations.
No persistent chapter tracking.
No Flutter or Kotlin changes.
No new metadata providers.
No external HTTP requests.
No dependency installation.
No CI/CD or infrastructure changes.
No staging, commit, push, merge or deployment.
No reset, restore, checkout or stash.

RETURN

- Final additive API contract with example.
- Release association rules.
- Availability and coverage semantics.
- Cold/warm upstream request budgets.
- Cache policy.
- RED/GREEN evidence.
- Full quality results.
- Diff statistics and changed paths.
- ODD/RDD status.
- Remaining limitations.
- Final Git status.

#### Implementation and findings
`GET /chapters/manga/{manga_id}/catalog?language=es&limit=200&offset=0` returns the WU3.2 global page plus per-entry `releaseAvailability`. Example entry:
`{"catalogKey":"mdx-cat-v1:…","volume":"1","chapter":"2","identityConfidence":"aggregate_bucket","releaseAvailability":{"status":"available","internalReleases":[{"releaseId":"<uuid>","language":"es","mode":"internal","scanlationGroupId":"<uuid>","scanlationGroupName":"Example scans","externalUrl":null}],"externalReleases":[{"releaseId":"<uuid>","language":"es","mode":"external","scanlationGroupId":null,"scanlationGroupName":null,"externalUrl":"https://publisher.example/chapter/2"}]}}`. The response also has `availabilityCoverage` with language, `complete|partial|unknown`, observed/matched/unmatched/malformed counts. Without language, the feed is not called, and `catalogKey`/global catalog data are unchanged; optional availability fields serialize as null. Explicit language is trimmed, lowercased, `_` normalized to `-`, and syntax-validated; malformed input returns HTTP 422, with no fallback.

Association uses validated UUID membership first. UUID reuse across contradictory buckets is blocked. If release membership is absent from aggregate evidence, fallback requires a unique exact volume+chapter pair on a resolved catalog entry; chapter-only and ambiguous/unresolved matching are forbidden. Exact UUID plus contradictory labels is unknown. Identical duplicate release IDs deduplicate; conflicting duplicate payloads mark coverage partial and the affected chapter unknown. Unmatched releases are counted; a missing-volume release with a same-number catalog chapter marks plausible candidates unknown rather than unavailable. No release creates a catalog entry or changes keys. Internal and external arrays coexist; internal requires a valid matching release, `pages > 0`, and not `isUnavailable=true`; external requires a valid matching release and safe HTTP(S) URL. Unsafe URLs are never returned or fetched. `unavailable` requires complete, consistent feed evidence, resolved identity and no plausible match. Incomplete/failed feeds retain positives and make other entries unknown. Aggregate coverage and language-feed coverage remain separate. Internal metadata does not guarantee image-host health.

The local feed pagination uses the existing client, shared rate limiter/retry and 100-record limit; the sequential cap is 20 pages (2,000 records). It checks stable totals, page shape/progress, repeated page IDs and duplicates; bounds or inconsistent evidence mark coverage partial. Cold without language: existing access lookups plus at most one global aggregate request, zero release requests. Cold with language: up to two access lookups, one aggregate request and 1–20 release requests (23 logical upstream operations maximum). Each MangaDex logical request may retry up to four attempts, so theoretical maximum is 92 HTTP attempts. Warm language cache: access checks still run first; zero aggregate/release requests when both metadata caches hit. Shared TTL is 300 seconds, existing LRU cap is 1,000 entries; global aggregate cache remains manga-only. Complete language cache key is `chapter-catalog:v1:language:{manga_uuid}:{language}`, with a 2 MiB compact-JSON per-entry bound. Incomplete/error data is not cached; no user/progress data is included.

TDD RED: before implementation, `venv/bin/python -m pytest -q tests/api/chapters/test_chapters_catalog.py` failed on the explicit-language route contract (`language` was not forwarded: observed `None` instead of `"es"`; the pre-change route also did not declare the query parameter in OpenAPI). The initial run also caught the fixture's old call-tuple shape, which was updated with the fake's additive signature. GREEN: final focused catalog/API command passed (45 passed, one existing warning). Full gates: Ruff check PASS; format check PASS (73 files); mypy PASS (38 source files); full coverage suite PASS (460 passed, 4 existing warnings, 87.34% coverage); `git diff --check` PASS. Warnings are the existing unknown pytest `asyncio_mode` option and Pydantic `__fields_set__` deprecation. ChapterCatalogService coverage is 93%.

Changed paths: `app/api/chapters.py`, `app/models/chapter_catalog.py`, `app/services/chapter_catalog_service.py`, `tests/api/chapters/test_chapters_catalog.py`, `tests/services/test_chapter_catalog_service.py`, and this ODD document. Diff: 6 paths, 1,350 insertions, 11 deletions. No source changes reached legacy chapter/pages routes, persistent tracking, Jikan, database, mobile projects, dependencies, or infrastructure. No external requests or installs. No staging, commit, push, merge, or deployment. Native RDD assessment returned medium / `under_budget` / `review_due=false`; no consent or review START was due or invoked. Mode remains globally on. Remaining limitations: availability is an evidence snapshot bounded at 2,000 language releases; language validation enforces syntax rather than an authoritative MangaDex-supported-code registry; unsupported provider pagination shapes return unknown/partial; it is not image-server health; WU3.2 keys remain provisional rather than durable progress identifiers.

### L15 — Residual WU3.3 defect correction
The supplied baseline was verified before edits: branch `feat/298-mangadex-chapter-catalog`, HEAD `648ff42eea757e3e6733261760654c0466e60444`, staged tree `08d277d8973c2545a8e5b2a6f1c5016ca019f0a4`, and staged patch SHA256 `f4c9b5f00f14648e6cc1e892520f35560eb9d84b34c0c7090c4e6fbc3cc52355`; all 22 entries in the supplied evidence `SHA256SUMS` verified. The baseline staged tree remains untouched; all correction files are unstaged.

RED: the focused pre-fix run reported 14 failures (5 passed; 6 URL/ownership subtests passed): duplicate UUIDs and overlapping pages were treated as complete, an oversized page was accepted, contradictory page metadata was trusted, a conflicting duplicate feed remained cached across a corrected request, malformed labels enabled volume/chapter fallback, and malformed URL/type/owner evidence was accepted. Two controlled-timeout tests separately failed because the feed phase had no internal deadline; neither used an 8-second sleep. No RED is claimed for the cache-wrapper sizing edge. GREEN: the corrected service/API focus passed 60 tests (16 subtests); the full suite passed 475 tests at 87.54% coverage.

Pagination now checks optional `result`/`offset`/`limit` metadata, stable totals, forward progress, page size and UUID overlap. It caps accepted records per page at the requested 100 while counting raw observed records separately from distinct valid UUIDs (`observedReleaseCount` versus `uniqueReleaseCount`). Duplicate or conflicting IDs and incomplete metadata keep coverage partial, preserve valid positives, and prevent cache admission. Corrected feeds are fetched on the next request; valid language snapshots still reuse their manga+language cache. Admission measures the exact stored status/releases wrapper against 2 MiB. Cached releases are re-associated with the current aggregate on every request without invalidating the feed when aggregate evidence changes.

The catalog-only monotonic feed deadline is 8 seconds, capped by configured application request timeout (currently 30 seconds); MangaDex HTTP client timeout is 10 seconds. The outer deadline includes rate-limiter waits, requests, existing retries/backoff and sequential pages; client retry policy and shared limiter are unchanged. A timeout preserves validated positives, marks coverage partial after observations or unknown before the first page, and is not cached; caller cancellation propagates. The 20-page cap remains. Cold with language: at most 2 access lookups + 1 aggregate + 20 feed page operations, with the feed phase capped at 8 seconds; without language: no feed. Warm with language: access checks remain, with zero aggregate/feed requests when both caches hit. This phase bound does not guarantee total endpoint latency.

External URL validation now rejects explicit empty ports, whitespace, backslashes, ASCII controls/DEL, malformed hosts/ports, credentials and unsupported schemes while preserving valid HTTP(S), IDN, IPv4/IPv6 and percent-encoded paths; it performs no network operation. Release normalization rejects contradictory resource type/manga ownership metadata when supplied. Malformed chapter/volume evidence cannot authorize pair fallback. Association now indexes resolved entries by catalog key, chapter, volume/chapter pair and UUID membership; existing fixtures plus a 300-entry synthetic catalog preserve expected association output, with no flaky timing threshold. No identity algorithm or legacy route changed.

Quality: Ruff check/format and mypy passed; full pytest passed (475, 4 existing warnings, 87.54% coverage; 75% required); the final focused service/API rerun passed (60, 1 existing warning, 16 subtests). Final diff checks and fresh native RDD assessment are run after this log append. Remaining limitation: the feed deadline bounds only optional release collection, not access checks, aggregate lookup or total endpoint latency.
