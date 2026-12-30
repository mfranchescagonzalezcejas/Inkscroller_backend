# INK-298 — MangaDex chapter catalog
Branch: `feat/298-mangadex-chapter-catalog` · Baseline: `0e3b3fcaa8574e640b208369bb94c353c36b33b5` · Delivery: local candidate, no commit · Runner: `pytest`
Scope: WU3.1 metadata, WU3.2 language-independent MangaDex chapter catalog, WU3.3 language-specific release availability, and WU3.4 directed related-work metadata; persistent progress remains deferred as specified in S5 and S6.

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

### S7 — WU3.4 MangaDex related-work metadata
Authorized scope: additive dedicated `GET /chapters/manga/{manga_id}/related-works`, its response model, one MangaDex relationship-resource client method, bounded normalization and destination hydration, source/destination authorization, cache behavior, hermetic tests, and this ODD log. Preserve existing routes and their contracts. Return directed records with nullable `relationResourceId` (null when the observed direct manga-relationship shape has no relation resource UUID), exact target `mangaId`, `relationType`, `direction: "source_to_related"`, title, cover URL and existing native demographic/content-rating/status/original-language metadata. Never infer reverse relations or coalesce distinct target UUIDs. Response envelope is `{mangaId, data, coverage}`; it intentionally contains no totals or counts that can disclose filtered destinations.

Relationship records must have canonical UUIDs, `type: "manga_relation"`, one `manga` target relationship, and an allowlisted relation type. Reject malformed records, wrong resource type, self-links, and unknown types; deduplicate by target UUID plus relation type. Relationship-resource UUID is not target-manga UUID. Require valid destination content-rating and demographic fields and reapply the existing age/demographic policy on every response. Check source access before the relationship cache and reject missing/malformed source authorization metadata. Do not retain user-specific decisions or destination metadata in shared cache.

Bounds: at most 100 relation records/candidate UUIDs and one existing `get_manga_list_by_ids` request (its maximum is 100). A candidate cap or incomplete relation collection returns `partial`; malformed/failed source, relationship, or hydration evidence returns `unknown` where no safe positive result can be produced. Cache only a complete raw relationship collection of at most 2 MiB under the source UUID and shared 300-second/1,000-entry SimpleCache policy. Hydrate and authorize destination metadata on every request, including warm relationship-cache hits. Logical cold budget: the route's existing access check (up to two manga lookups), one strict raw source metadata lookup, one relation lookup, and one destination bulk lookup; warm relation-cache budget omits only the relation lookup. No per-destination fetches, statistics, chapters, Jikan, recursive expansion, or language calls.

Checks: directed/duplicate/malformed/self/unknown/wrong-resource relations; UUID separation; missing/restricted/malformed destinations; cross-age warm-cache isolation in both population orders; distinct target identities; partial/error upstream behavior; max candidate/bulk calls; cache admission; HTTP/OpenAPI and legacy routes; no enrichment or recursion. RED before source implementation, then GREEN; full repository gates and native RDD assessment.

### S8 — WU3.5 MangaDex release association correction
Authorized scope: correction of MangaDex release association and its hermetic regressions, plus this ODD record. Keep `catalogKey` and `identityConfidence` unchanged; do not merge ambiguous chapters; do not alter global catalog, ordering, pagination, language-stable keys, internal/external options, authorization, age-gating, privacy, limits, deadlines, cache, legacy endpoints, or work relationships. The user identified the root cause as `_associate_releases()` excluding editorially ambiguous entries before constructing release-membership indexes. Build membership evidence across relevant original aggregate records and prove an unambiguous correspondence to final catalog entries; preserve legitimate bucket reconciliation. UUID conflicts must consider all relevant final entries, including ambiguous entries. Positive availability is allowed only when membership and release eligibility are demonstrated. Keep label fallback strictly conservative, never match only on chapter number, reject contradictory associations and incompatible duplicates, and keep `unknown` when evidence is insufficient. Distinguish a release associated to an entry from an actually readable internal/external option.

Hermetic sanitized fixtures derived from the verified evidence must assert conditional target counts: Death Note ES 10/10, Death Note EN 5/5, Solo Leveling EN 24/24. Also cover UUID reuse across incompatible entries, conflict between resolved and ambiguous entries, contradictory labels, null volume, compatible/incompatible duplicates, legitimate bucket reconciliation, positive availability on ambiguous identity, partial/incomplete feed, missing translations, both release modes, associated-but-not-readable release, key/pagination/coverage stability, authorization and security regressions. Targets are conditional on membership and eligibility; never force associations to satisfy counts. Tests must perform no external calls. Required gates: Ruff check/format, mypy, full pytest coverage >=75%, and `git diff --check`.

Independent follow-up C1–C4: use the recovered aggregate/feed structure rather than the same generic shape for every fixture. Solo Leveling retains volume 1 chapters 0–15, count/others multiplicity, isUnavailable values, UUID membership, chapters 1–15 ambiguous against the missing-volume buckets, 24 feed releases distributed 3 each to chapters 0–3 and one each to 4–15. Audit `membership_complete`, `malformed_count`, and `contradictory` independently; invalid release membership or contradictory labels remain blocked. Index missing-volume reconciliation by chapter to avoid a whole-catalog scan per record. Confirm `unavailable` on ambiguous identity only when exact association and complete evidence prove no readable option; partial evidence remains `unknown`.

## Tasks
- T1 (S1) — inline — completed — WU3.1 committed at `5882f9ecf82e56b05e33fd53da10c6fef56a352c`, tree `70f3044a2d548f6fb9b38ef6f3021bff2a91335b`; final validation and RDD assessment recorded in L7; Risk: none; commit: `5882f9ecf82e56b05e33fd53da10c6fef56a352c`.
- T2 (S2) — inline — completed — initial WU3.1 design proposal retained as historical context; WU3.3 allocation corrected by S5/L8; commit: none.
- T3 (S5) — inline — completed — roadmap clarification recorded; persistent progress deferred; commit: none.
- T4 (S4) — inline — completed — one global aggregate request, defensive normalization/reconciliation, shared-cache service and gated paginated endpoint; 56 focused tests pass; Risk: item 2 (new route preserves existing age/content access controls); commit: none.
- T5 (S3-S4) — inline — completed — WU3.2 verified checkpoint `648ff42eea757e3e6733261760654c0466e60444` / tree `a6807f3aaf27f1f5c947f0e9104ad19d3cf9a430`; 441 tests, 87.07% coverage, residual gates PASS, RDD medium/under_budget/review_due=false; commit: `648ff42eea757e3e6733261760654c0466e60444`.
- T6 (S6) — inline — completed — language-specific release availability shipped as additive enrichment; focused RED/GREEN and all required repository gates passed; Risk: none (optional query/response fields preserve existing consumers; pagination is sequential and covered by deterministic tests); commit: none.
- T7 (S7) — inline — partial; C1–C7 corrections and functional gates pass, final independent terminal verification and RDD are deferred as instructed — dedicated related-work endpoint with canonical directed relation normalization, raw relation cache and per-response bulk destination authorization; Risk: item 2 (both source and destination access decisions must fail closed); commit: none.
- T8 (S8) — inline — in progress — reopened for approved C1–C4 independent-review follow-up; faithful fixtures and RED/GREEN regressions are complete, full quality gates pass, final ODD evidence and native candidate review remain; Risk: none (no authorization, persistence, or response-schema changes); commit: none.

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

### L16 — WU3.4 implementation and verification
#### User request (verbatim)
Implement INK-298 WU3.4 — MangaDex related-work metadata.

BASELINE
Repository: /home/merce/01_Projects/Inkscroller_backend
Branch: feat/298-mangadex-chapter-catalog
HEAD: c5d5dce91b99df8b4a48a7e8d083e3714bf6c734
Tree: 6afeb96d2f8f4b246bfcd9f90dd349033ad291f7
Worktree must be clean.

OBJECTIVE
Implement normalized directed MangaDex related works, with exact UUID identity, bounded bulk hydration and fail-closed authorization for both source and destination.

CONTRACT
Inspect existing architecture and choose the smallest compatible additive API contract.
Prefer a dedicated related-works endpoint rather than introducing mandatory enrichment into existing detail/search/list/library requests.
Document the selected route and schema. Preserve existing contracts.
Return only authorized related works, their explicit relation type and direction, and useful existing native manga metadata.
Never expose restricted destination UUIDs, relation types, titles, covers, counts or placeholders.
Do not invent inverse relationships.

IMPLEMENTATION
Reuse native MangaDex relationship evidence where appropriate. Distinguish relationship-resource UUID from target manga UUID. Support observed MangaDex relationship shapes without conflating them. Validate canonical UUIDs, target resource type, relation type and direction. Reject self-links, malformed records and unknown relation types conservatively. Deduplicate by target UUID and relation type.
Preserve distinct adaptations, including King's Avatar 2015 and King's Avatar 2020. Preserve independently observed directed relations: One Piece Kids adapted_from One Piece; One Piece spin_off One Piece Kids.
Use existing bounded MangaDex bulk methods. No per-destination requests, N+1, statistics calls, chapter calls, Jikan calls or recursive expansion. Bound candidate count, pagination, request count, cache admission and optional enrichment latency. Document selected limits and partial/unknown semantics. Do not silently report truncated or failed upstream results as complete.
Reuse existing access policy for source and destination, including age and demographic restrictions. Verify source authorization before reading the related-work cache. Reapply destination authorization on every response, including warm cache hits. Missing or malformed authorization metadata must fail closed. Do not cache user-specific authorization decisions globally. No user identifiers in shared cache keys or logs. Preserve existing source 403/404 semantics.
Reuse existing MangaDex client, rate limiter, retry policy, dependency injection, cache and mapper conventions. Keep Jikan disabled in DEV and do not change provider configuration. Do not alter chapter identity, catalog or availability behavior. Avoid broad refactors.

TESTS — RED FIRST, THEN GREEN
Cover valid directed relations; same destination with multiple types; duplicates; malformed UUIDs/self-links; unknown types/wrong resource type; relation-resource versus destination UUID; missing destination; distinct adaptations; partial bulk; malformed destination authorization; upstream timeout, 429 and 5xx; bounded requests; cache admission and cold/warm reuse. Security tests: source denial before cache access; destination isolation across allowed/denied users in both cache population orders; no restricted destination data or counts in serialized responses. Contract tests: HTTP/OpenAPI; unchanged legacy contracts; no per-destination fetches; no optional enrichment calls; no recursive expansion; cancellation where optional deadlines are introduced.

QUALITY AND EVIDENCE
Activate venv and run Ruff check, Ruff format check, mypy, full pytest coverage (>=75%), focused regression suite, `git diff --check` and `git diff --cached --check`. Append ODD evidence with RED/GREEN, chosen contract, request budgets, security policy, limitations and residual risks. Run fresh native RDD assessment using supported Gentle AI commands. If review is due, stop for consent before START; otherwise do not invoke START. Do not change RDD settings or fabricate receipts. Stop with the candidate unstaged for independent terminal validation.

#### Implementation findings
Selected the additive `GET /chapters/manga/{manga_id}/related-works` route; it returns `{mangaId,data,coverage}` and no public totals/counts. Entries expose the MangaDex relationship-resource UUID separately from exact target manga UUID, explicit relation type and only the source-to-related direction. Existing mapped title/cover and native demographic, content rating, status and original-language fields provide destination metadata. Legacy catalog/detail/list/library routes are unchanged.

TDD RED: before implementation, `venv/bin/python -m pytest -q tests/services/test_manga_related_works.py` failed with six `AttributeError` failures because `ChapterCatalogService.get_related_works` did not exist. GREEN: after implementation, focused related-work, catalog API and MangaDex client tests passed (36 passed, one existing `asyncio_mode` warning). The source client uses one `/manga/{uuid}/relation` request with existing shared transport/rate limiter/retry. Normalization requires canonical lowercase UUIDs, a `manga_relation` resource, one `manga` target, and a known relation type; self-links and malformed/unknown records are rejected. Dedupe key is `(target UUID, relation type)`. The relation cache is source UUID-only, TTL 300 seconds/LRU 1,000, and admits only complete raw payloads <=2 MiB. Up to 100 records/target IDs are processed; over-cap and inconsistent collections are `partial`. A single bulk `get_manga_list_by_ids` hydrates destinations; raw destination authorization fields are validated and gated on every request, never cached. Strict raw source metadata is rechecked before relationship-cache access. Restricted or missing destinations are omitted with no UUID, type, title, cover, count, or placeholder. Failed source/relationship/hydration calls return empty `unknown` evidence. No statistics, chapter, Jikan, recursive or per-destination calls.

Evidence source: supplied checkpoint/audit/access SHA256SUMS inventories verified; no network probe was repeated. Baseline branch, HEAD, tree and initial clean worktree matched the request. Baseline full suite: 475 passed, 87.54% coverage. Both evidence-derived forms are normalized independently: `manga_relation` resource with relation attribute and target relationship, and manga entity relationships carrying `related`; the latter returns null relation-resource UUID rather than conflating it with the target UUID. Tests use the recorded One Piece Kids and One Piece UUIDs and the exact `adapted_from` resource UUID, plus the distinct recorded King's Avatar 2015/2020 UUIDs. Full gates, final diff sizes, and native RDD assessment are recorded below after they run. Residual risk: MangaDex relationship type compatibility is intentionally allowlisted; newly introduced upstream relation types are omitted and mark collection partial until explicitly reviewed. Access lookup and MangaDex request retry budgets remain governed by their existing services. No user-specific authorization decision is stored in shared cache.

#### Verification and budget
Focused regression command `venv/bin/python -m pytest -q tests/services/test_manga_related_works.py tests/api/chapters/test_chapters_catalog.py tests/sources/test_mangadex_client.py`: PASS, 41 passed, one existing `asyncio_mode` warning and 3 subtests. RED was the six missing-method failures recorded above. Final GREEN/full functional suite: 497 passed, 4 existing warnings, 87.57% coverage (75% required). `ruff check app/ main.py tests/`: PASS; `ruff format --check app/ main.py tests/`: PASS (74 files); `mypy app/ main.py`: PASS (38 source files). Warnings remain the existing unknown pytest `asyncio_mode` option and Pydantic `__fields_set__` deprecation. The full suite includes legacy chapter/catalog/API behavior.

Related-work request budget is unpaginated because the MangaDex relation resource is a single collection: at most 100 relation records and one destination bulk request of at most 100 IDs. Incomplete totals or the 100-record cap yield `partial`; invalid response shape/upstream failure yields `unknown` and no unsafe destination metadata. Relation raw payload cache admission is limited to 2 MiB; shared cache remains 300-second TTL/1,000-entry LRU. Each request reruns route source access, a strict raw-source check before relation-cache access, and one destination bulk hydration/authorization; warm relation cache removes just the relation request. Cold maximum is 5 MangaDex logical operations (route manga metadata/statistics when uncached, strict source metadata, relation collection, destination bulk); warm relation-cache maximum is 4. Existing MangaDex retry policy may attempt a logical request up to four times (theoretical maxima 20 cold and 16 warm HTTP attempts). There is no new optional deadline; caller cancellation propagates.

Diff at this checkpoint: production `app/` 4 files, 328 insertions/2 deletions; tests 3 files including the new service suite, 505 insertions; ODD evidence is recorded in this document. `git diff --check` and `git diff --cached --check` passed. Fresh native assessment (Gentle AI 5.4.0, mode on/global) returned `risk: high`, `review_due: true`, reason `high_risk`, with `executable_change` and escalation item 2. The user authorized START, then granted the exact candidate-scoped consent. Native review selected one reliability lens; its final capture approved and exact acknowledgement burned authority for target `sha256:9fd50c3795faebb73b31098c600975c6eec33b5df780d6f591b9e130e4c34b1b`. Independent verification was attempted but did not reach probes: the first scratch setup hit temp quota and the one corrected setup failed cross-filesystem hard-linking. No independent behavior verdict is claimed; the candidate needs independent terminal validation. This ODD correction changes the candidate after acknowledgement, so a fresh native assessment is required and any new START awaits separate consent. No source was changed after the acknowledged candidate; current candidate remains unstaged. Residual limitation: relation type allowlist is intentionally conservative; unknown future types are rejected/partial. Upstream no-return semantics and denied/missing destinations are omitted without a public count or placeholder.

### L17 — WU3.4 consolidated residual defect correction
#### User request (verbatim)
# INK-298 WU3.4 — Consolidated residual defect correction

Implement the final corrective block for WU3.4 using the independently verified terminal evidence. Do not restart the implementation or broaden the scope.

## BASELINE

Repository: `/home/merce/01_Projects/Inkscroller_backend`

Branch: `feat/298-mangadex-chapter-catalog`

HEAD: `c5d5dce91b99df8b4a48a7e8d083e3714bf6c734`

HEAD tree: `6afeb96d2f8f4b246bfcd9f90dd349033ad291f7`

The existing WU3.4 candidate is unstaged and consists of seven modified tracked files and one intended untracked test file.

Preserve all existing candidate changes.

Evidence directories:

- Inspection: `/home/merce/.local/state/devdigi-validation/ink-298-wu34.oDoYrR3g`
- Independent probes: `/home/merce/.local/state/devdigi-validation/ink-298-wu34.oDoYrR3g/security.iGQrXMFk`

Verify both SHA256SUMS inventories before editing.

Previous quality results:

- Full suite: 497 passed, 87.57% coverage.
- Independent focused rerun: 41 passed, 3 subtests.
- Independent security gate: FAIL.
- Failed probes: 13.
- Observations: 1.

Read the existing implementation, authorization policy, ODD records and independent security-probes.txt.

Do not repeat live upstream probes.

## C1 — Contradictory destination authorization

Confirmed failures:

- CONFLICTING_DESTINATION_REVERSE_False
- CONFLICTING_DESTINATION_REVERSE_True

The current implementation accepts an authorized record even when another record for the same UUID contains contradictory authorization metadata.

Correct this using a bounded, order-independent validation pass before mapping or serialization.

Requirements:

- Group requested destination records by canonical UUID.
- Validate authorization metadata for all records associated with each destination.
- Conflicting ratings, conflicting normalized demographics, or malformed authorization metadata must prevent that destination from being exposed.
- A valid record must never override a contradictory or malformed authorization record.
- Identical valid duplicates may be deduplicated.
- Explicit null and the supported `none` demographic representation must be normalized consistently.
- Preserve other independently valid destinations when safe.
- Do not expose rejected destination UUIDs, relation IDs, relation types, titles, covers, counts or placeholders.
- Do not cache authorization decisions.
- Reject structurally oversized bulk responses rather than silently accepting a prefix that could conceal contradictory records.

Test both duplicate orders, guest/minor/adult requests, malformed-plus-valid duplicates, conflicting demographics and warm relation-cache behavior.

## C2 — Explicit null demographic compatibility

Confirmed failures:

- NULL_DEMOGRAPHIC_None_safe
- NULL_DEMOGRAPHIC_12_safe
- NULL_DEMOGRAPHIC_16_safe
- NULL_DEMOGRAPHIC_18_safe
- NULL_DEMOGRAPHIC_18_suggestive
- NULL_DEMOGRAPHIC_18_erotica

Distinguish:

- Explicit `publicationDemographic: null`: legitimate unspecified demographic.
- Supported string `none`: normalize to None.
- Missing demographic field: invalid authorization evidence.
- Unknown strings or malformed values: invalid authorization evidence.

Apply the existing `can_access_content` and `can_access_demographic` policy after strict validation.

Content rating must remain present, recognized and valid. Do not allow missing/null ratings through the new strict gate.

Apply the correction to both source and destination authorization.

Test the complete guest/12/16/18 age matrix with safe, suggestive, erotica and pornographic ratings, including explicit null, none, named, missing and malformed demographics.

Do not modify app/core/age.py or relax authorization elsewhere.

## C3 — Failed upstream envelopes

Confirmed failures:

- ERROR_SOURCE_ENVELOPE
- ERROR_RELATION_ENVELOPE
- ERROR_DESTINATION_ENVELOPE

Explicit failed upstream envelopes must never authorize data.

Validate supplied result/response metadata consistently for source, relation and destination responses.

Requirements:

- Source error: fail closed before relation-cache access.
- Relation error: empty unknown response, no hydration and no cache admission.
- Destination error: empty unknown response, no destination serialization.
- Do not accept apparent valid records inside explicitly failed envelopes.
- Preserve supported existing response shapes and compatibility with fixtures that legitimately omit optional envelope fields.
- Preserve established source 403/404 behavior for denied and missing manga.
- Distinguish upstream operational failure from a confirmed missing source.

Test malformed and contradictory envelope metadata, including warm-cache source failures.

## C4 — Bulk completeness and bounds

Confirmed failure:

- INCONSISTENT_BULK_COVERAGE

Validate supplied total, offset, limit, collection shape and bounded record counts.

Do not report explicitly inconsistent or truncated hydration responses as complete.

Retain independently verified authorized positives only when the response is sufficiently trustworthy and contradictory authorization evidence cannot be concealed by truncation.

Preserve the single bounded bulk request of at most 100 target UUIDs.

No pagination expansion, per-destination fetches, recursive expansion or additional enrichment calls.

Document partial versus unknown semantics.

## C5 — Malformed destination metadata

Confirmed failure:

- MALFORMED_METADATA_status — ValidationError

Prevent malformed non-authorization metadata from crashing the entire related-works endpoint.

Validate and normalize optional metadata conservatively using existing mapper/model conventions.

If a destination cannot be mapped safely, omit it without exposing its identifiers or generating a misleading placeholder.

Do not weaken authorization checks.

Test malformed status, title, altTitles, tags, description, original language, cover relationships and other fields consumed by the mapper.

A malformed destination must not prevent unrelated valid authorized destinations from being returned.

Avoid blanket exception handling that hides programming errors. Caller cancellation must propagate.

## C6 — Bounded optional phase latency

Preventive correction, not an independently confirmed runtime failure.

Introduce a single monotonic deadline for the optional relation-fetch and destination-hydration phase, after successful strict source authorization.

Use an 8-second maximum, capped by the configured application request timeout, consistent with WU3.3.

Requirements:

- Deadline includes rate-limiter waits, retries, backoff and both optional upstream operations.
- Do not allocate a separate full deadline to each operation.
- Preserve the existing shared transport and retry policy.
- Timeout must return safe unknown/partial evidence according to completed trustworthy work.
- Never expose unverified destinations.
- Never cache incomplete relation payloads.
- A complete independently valid raw relation payload may retain its existing cache semantics.
- Caller cancellation must propagate.
- Document that this bounds the optional phase, not total endpoint latency or source authorization latency.

Use controlled synthetic timeout tests without real eight-second sleeps.

## C7 — Coverage privacy semantics

Independent observation:

MISSING_DESTINATION_COVERAGE: complete

This observation is not automatically a defect.

Define coverage as upstream collection/processing evidence, not the number of related works accessible to a particular user.

Requirements:

- A denied destination must not independently alter coverage.
- Do not introduce denied/missing/filtered counts.
- Do not reveal whether a specific omitted destination exists or is restricted.
- A valid complete upstream response containing no accessible destinations may return an empty complete result.
- Explicit transport, structural, truncation or integrity failures must not be represented as complete.
- Coverage decisions must not depend on the caller's authorization outcome.
- Test equivalent public response shapes for missing and restricted destinations under otherwise identical complete upstream evidence.
- Test that an adult warming the cache does not change guest-visible coverage or expose restricted metadata.

Preserve the existing response schema.

## TDD AND VALIDATION

Write focused regression tests first.

Reproduce the 13 independently confirmed failures before correcting production code. Do not claim RED for preventive changes unless actually reproduced.

After implementation:

- Run the new focused tests.
- Run the existing related-work, catalog API and MangaDex client regression suites.
- Run Ruff check.
- Run Ruff format check.
- Run mypy.
- Run full pytest with coverage >=75%.
- Run git diff --check and git diff --cached --check.

Use the existing venv and `python -m pytest`.

Do not create a duplicate repository or virtual environment. Do not use cross-filesystem hard links. If scratch space is necessary, use a private directory under `$HOME/.local/state/devdigi-validation`.

## ODD AND RDD

Append a new L17 correction record to the existing ODD task.

Preserve L1–L16 and historical evidence, including the failed independent security gate.

Record:

- All 13 confirmed failures.
- C1–C7 implementation decisions.
- Actual RED/GREEN evidence.
- Final request and latency budgets.
- Coverage/privacy semantics.
- Quality results and remaining limitations.

The earlier RDD acknowledgement belongs to a different candidate. Do not reuse it as approval of the corrected candidate.

Do not invoke START, launch another review or request review consent during this correction block.

Stop after functional validation with the candidate unstaged. The final complete-candidate RDD assessment and review will be coordinated separately after independent terminal verification.

Do not modify RDD configuration, authority records or historical receipts.

## SCOPE RESTRICTIONS

Keep changes limited to WU3.4 production code, relevant tests and its ODD task.

No changes to WU3.1–WU3.3 behavior, global age policy, persistent tracking, database schemas, Flutter, Kotlin, external providers, Jikan, dependencies, CI/CD or infrastructure.

No external HTTP requests.

No staging, commit, push, merge, deployment, reset, restore, checkout or stash.

## RETURN

Provide a consolidated report containing:

1. C1–C7 results.
2. Actual RED/GREEN results.
3. Full quality gates and coverage.
4. Authorization and privacy behavior.
5. Final request and deadline budgets.
6. Changed paths and diff statistics.
7. ODD status.
8. Remaining limitations.
9. Final Git status.

Stop with the corrected candidate unstaged.

#### Correction evidence
Both supplied SHA256SUMS inventories verified before editing. The independently supplied gate contained 13 failures and one observation; no upstream probe was repeated. Before production changes, `python -m pytest -q --tb=no tests/services/test_manga_related_works.py tests/api/chapters/test_chapters_catalog.py` returned 44 failed, 42 passed and 26 passing subtests, reproducing the confirmed C1–C5 failures and C6's absent deadline. C7's missing-versus-restricted coverage observation was already a pass and was treated as a privacy invariant, not a bug.

C1: all raw bulk records are grouped by canonical target UUID before mapping. Every duplicate must have present, recognized authorization metadata; explicit null and string `none` normalize to the same unspecified demographic. Conflicting gate tuples, malformed gates, or inconsistent mapped public metadata poison that destination irrespective of record order. Identical valid duplicates deduplicate. A structurally oversized or contradictory bulk response is rejected as partial without hydrating a prefix.

C2: source and destination both require a Manga resource with a present recognized `contentRating` and present `publicationDemographic`; the latter may be explicit null, `none`, or a recognized named value. Existing age functions apply only after strict field validation. `app/core/age.py` is unchanged.

C3: supplied `result`/`response` metadata is checked for source, relation and bulk payloads. Failed envelopes return empty unknown evidence before cache/hydration/serialization. HTTP 403/404 source failures preserve those statuses; other source fetch failures return unknown and are not treated as missing. Valid success with a null source entity remains 404. Optional omitted envelope fields remain supported.

C4: optional bulk `total`, `offset`, and `limit` are type/bounds/consistency checked against the one request (at most 100 IDs). Explicit mismatch or truncation discards untrusted bulk positives and reports partial; malformed or failed response shape reports unknown. There is no pagination expansion or per-destination call.

C5: mapper inputs are normalized without changing the shared mapper. Invalid title/status or unrepresentable destination metadata is omitted; malformed collection/link/relationship shapes are normalized conservatively and mark coverage partial, while existing mapper-safe invalid scalar labels/year/reset values normalize to None. Other valid destinations survive. No blanket exception handler was added.

C6: one monotonic 8-second optional-phase deadline, capped by `settings.request_timeout_seconds`, wraps the relation call and single bulk hydration; existing client retry/rate-limit work runs inside the same wait. Relation timeout is unknown; hydration timeout after a trustworthy relation snapshot is partial and may retain only the complete raw relation cache entry. `CancelledError` is not caught. The deadline excludes strict source authorization and does not guarantee total route latency.

C7: coverage reflects upstream collection/processing integrity, never authorization outcomes. Missing and restricted targets under complete successful upstream evidence serialize identically as `{mangaId, data: [], coverage: "complete"}`. No hidden target fields or filtered counts are included. Adult-warm/guest-denied HTTP test uses the real service and shared cache.

Focused GREEN: `python -m pytest -q tests/services/test_manga_related_works.py tests/api/chapters/test_chapters_catalog.py tests/sources/test_mangadex_client.py` passed (65 passed, 206 subtests, one existing warning). Full suite passed (521 tests, 86.97% coverage; >=75%). Ruff check passed; Ruff format check passed (74 files); mypy passed (38 source files). Existing warnings remain the unknown pytest `asyncio_mode` option and Pydantic `__fields_set__` deprecation. `git diff --check` and `git diff --cached --check` passed.

Final WU3.4 request budget: cold source authorization is one existing MangaDex `get_manga` logical request; the optional phase has at most one relation request and one bulk hydration request, with no pagination. Warm relation-cache requests skip the relation request but always reauthorize source and destinations. Existing retry policy permits up to four HTTP attempts per logical call: theoretical maximum 12 cold and 8 warm attempts, with the two optional calls sharing an 8-second max phase deadline. Raw relation cache admission remains <=2 MiB and uses the existing 300-second/1,000-entry shared cache; authorization decisions and destination metadata are never cached.

Unstaged changed paths remain the seven candidate tracked files plus the intended untracked related-work test. No network, staging, commit, push, merge, deployment or RDD START was performed during L17. The previous RDD acknowledgement is not cited as approval of this corrected candidate. Final-candidate RDD and independent review remain explicitly deferred for the separately coordinated post-terminal-verification step. Residual limitations: the conservative relation-type allowlist rejects future unrecognized types; the optional deadline does not bound source authorization or total endpoint latency; upstream payload byte parsing itself remains governed by the existing HTTP client rather than a new response-byte cap.

### L18 — WU3.4 source identity binding correction
#### User request (verbatim)
INK-298 WU3.4 — Final targeted correction C8: bind source authorization to requested manga identity.

Preserve the existing staged C1–C7 candidate. Do not reset, restore, discard, unstage or overwrite unrelated changes.

Baseline:
- Branch: feat/298-mangadex-chapter-catalog
- HEAD: c5d5dce91b99df8b4a48a7e8d083e3714bf6c734
- Current staged tree: f376016150a2bfacea0988b28f65e03efc0ef45d
- Staged patch SHA256: 745f48ad510f740557393f2a3ba76d9817dd5f56a71c8d6f18062d17cdf59250

Evidence:
- /home/merce/.local/state/devdigi-validation/ink-298-wu34.oDoYrR3g/corrected.T6xeRsjB
- /home/merce/.local/state/devdigi-validation/ink-298-wu34.oDoYrR3g/corrected.T6xeRsjB/rdd-preflight.H4c4z8YF

Verify both SHA256SUMS inventories and exact staged identity before edits.

Confirmed static finding:
ChapterCatalogService.get_related_works validates source content rating and demographic through _manga_authorization_metadata(source_item), but does not bind source_item.id to the requested canonical source_id before authorization and relation-cache access.

Implement C8 only:
1. Require the upstream source entity to contain a valid canonical UUID matching the requested source_id.
2. Reject missing, malformed, noncanonical or mismatched source identities before relation-cache access, relation retrieval or bulk hydration.
3. Treat inconsistent upstream identity as an operational integrity failure: empty data with coverage unknown. Do not claim a confirmed missing source.
4. Preserve confirmed 403/404 semantics, existing age/demographic rules, valid source behavior, destination authorization and C1–C7 protections.
5. Do not expose the unexpected upstream UUID or metadata in the public response.
6. Reuse existing canonical UUID validation. Avoid unrelated refactoring.

TDD:
- Establish RED with synthetic mismatched source UUID and otherwise valid safe authorization metadata.
- Cover missing, malformed and noncanonical source UUIDs.
- Cover cold and warm relation caches.
- Assert no relation fetch, bulk hydration or relation-cache access on identity failure.
- Include positive matching-source control.
- Preserve existing source 403/404 behavior.
- Run focused related-works tests and full regression suite.

Quality gates:
- Ruff check
- Ruff format check
- mypy
- python -m pytest --cov=app --cov-report=term-missing tests/
- Coverage >=75%
- git diff --check
- git diff --cached --check

Append ODD L18 to odd/tasks/ink-298-mangadex-chapter-catalog.md. Preserve historical evidence, record C8 RED/GREEN and distinguish static finding from observed production exploitation.

Keep the existing staged snapshot intact. Leave C8 modifications unstaged for independent inspection.

No new dependencies, migrations, live upstream probes, broad refactoring or changes outside the existing candidate paths.

Do not execute RDD assess, START, consent, acknowledgement, repair or authority mutations. The previously generated START belongs to the superseded candidate.

No commit, push, merge, deployment, Jira, GitLab, Notion or PROD changes.

Return a concise report with RED/GREEN evidence, quality results, changed paths, diff size, remaining limitations and Git status. Stop after implementation and validation.

#### Correction evidence
Before any C8 edit, both requested SHA256SUMS inventories passed. `git rev-parse HEAD`, `git write-tree`, and `sha256sum` of `git diff --cached` matched HEAD `c5d5dce91b99df8b4a48a7e8d083e3714bf6c734`, staged tree `f376016150a2bfacea0988b28f65e03efc0ef45d`, and staged patch SHA256 `745f48ad510f740557393f2a3ba76d9817dd5f56a71c8d6f18062d17cdf59250`.

RED: `python -m pytest -q --tb=no tests/services/test_manga_related_works.py -k 'source_identity_mismatch or matching_canonical_source_identity'` produced 8 failing subtests (mismatched, missing, malformed and noncanonical source identity, each cold/warm) and 2 passes (one positive matching-source control). This reproduces the static data-path defect; it is not evidence of production exploitation. The previous confirmed source 403/404 tests remain part of the focused suite.

GREEN: added the minimal source-ID binding using existing `_canonical_uuid` before source authorization metadata and before relation-cache access. Inconsistent identity returns empty `unknown` with only the requested `mangaId`; relation cache, relation retrieval and bulk hydration are untouched. A successful response with `data: null` remains a confirmed 404; explicit HTTP 403/404 remain mapped to their established statuses. Matching canonical source IDs retain existing behavior.

### L19 — WU3.5 user request and approval summary
User request (verbatim):

Implementa la corrección funcional completa de WU3.5.

Baseline verificada: rama `fix/298-wu35-release-association`, base `c8af410f88608cb469a19dec967c7c090473527c`, MR anterior !70 integrado, baseline de 523 tests, RDD globalmente habilitado. Evidencias: `~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/upstream-reconciliation.6H33bgFB` y `~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/functional.81vEjvCa`. Verificar SHA256SUMS antes de usar evidencias.

Causa raíz: `_associate_releases()` excluye entradas con identidad editorial ambigua antes de construir el índice de pertenencia de releases, produciendo falsos negativos pese a que el UUID pertenezca inequívocamente a una entrada aggregate. Observados: Death Note ES 0/10; Death Note EN 0/5; Solo Leveling EN 3/24.

Auditar `_associate_releases`, `_collect_records` y la construcción del catálogo. Separar identidad editorial de pertenencia de releases; construir índice sin excluir anticipadamente entradas ambiguas; conservar reconciliación legítima de buckets; detectar conflictos UUID en todas las entradas relevantes, resueltas o ambiguas; permitir disponibilidad positiva cuando pertenencia y elegibilidad estén demostradas; conservar fallback por etiquetas estrictamente conservador; prohibido fallback solo por número de capítulo; rechazar asociaciones contradictorias, duplicados incompatibles y pertenencias no inequívocas; mantener `unknown` con evidencia insuficiente; distinguir release asociada de release legible. No basta con eliminar el filtro `identityConfidence`: garantizar correspondencia inequívoca entre registros originales y entradas finales.

Invariantes: no modificar `catalogKey` ni `identityConfidence`; no fusionar capítulos ambiguos; no modificar catálogo global, orden, paginación ni claves estables entre idiomas; mantener opciones internas/externas, autorización, age gate, privacidad, límites, deadlines, caché y endpoints legacy; no modificar relaciones entre obras.

Usar fixtures herméticas sanitizadas derivadas de evidencias. Verificar Death Note ES 10/10; Death Note EN 5/5; Solo Leveling EN 24/24; UUID en entradas incompatibles; conflicto entre resuelta y ambigua; etiquetas contradictorias; volumen null; duplicados compatibles/incompatibles; reconciliación legítima; identidad ambigua con disponibilidad positiva; feed parcial/incompleto; ausencia de traducciones; releases internas/externas; asociada sin opción legible; estabilidad de claves, paginación y cobertura; autorización y regresiones de seguridad. Las metas numéricas dependen de pertenencia y elegibilidad; no forzar asociaciones. Sin llamadas externas.

Quality gate con venv: `ruff check app/ main.py tests/`, `ruff format --check app/ main.py tests/`, `mypy app/ main.py`, `python -m pytest --cov=app --cov-report=term-missing tests/`, `git diff --check`. Mantener los 523 tests existentes y añadir regresiones. Actualizar este documento con causa, corrección, invariantes, pruebas y límites. Ejecutar RDD nativo para el candidato nuevo, no reutilizar acknowledgement anterior, conservar evidencias/hashes/estado y no consumir aprobación definitiva antes de revisión independiente. Fuera de alcance: rate limiting, persistencia, Flutter/Android, CI/CD/autodeploy, infraestructura, proveedores nuevos, PROD y refactorizaciones no necesarias. Entregar causa, paths, diff, regresiones, quality gate, evidencias/hashes, RDD y riesgos. Sin commit, push, MR, merge ni deploy; detenerse ante cambio de base, conflicto o ampliación de alcance.

### L20 — User approval and local reproduction protocol summary
Confirmo y apruebo explícitamente el alcance correctivo de INK-298 WU3.5 como responsable del proyecto.

La aprobación se limita a la asociación de releases MangaDex y sus regresiones, conservando todos los invariantes y restricciones del prompt anterior.

La regresión está confirmada en DEV sobre el SHA exacto `c8af410f88608cb469a19dec967c7c090473527c`. Evidencias: `~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/functional.81vEjvCa` y `~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/upstream-reconciliation.6H33bgFB`. Resultados observados: Death Note ES 0/10; Death Note EN 0/5; Solo Leveling EN 3/24; las 39 releases presentan pertenencia única por UUID a un par volumen/capítulo del aggregate recuperado.

Todavía no existe evidencia de reproducción hermética local sobre la baseline limpia. La secuencia autorizada es: (1) verificar HEAD, rama, worktree y hashes; (2) seguir RDD nativo aplicable para registrar aprobación; (3) construir fixtures herméticas sanitizadas; (4) añadir tests antes de tocar código productivo; (5) ejecutar contra implementación original y demostrar RED; (6) conservar comando, salida, código de retorno, SHA baseline y hashes de tests/fixtures; (7) continuar con corrección y GREEN solo si se reproduce y se cumplen precondiciones RDD; (8) ejecutar quality gates, documentación ODD y revisión RDD del candidato definitivo.

Si no se reproduce localmente, detenerse y presentar diagnóstico: no forzar un test fallido ni declarar una precondición satisfecha sin evidencia. No realizar commit, push, MR, merge, despliegue ni acknowledgement definitivo. Mantener restricciones anteriores y no desactivar RDD.

Approval was given explicitly in chat by the project owner. Baseline branch/HEAD/worktree and both evidence inventories were re-verified before this entry. RDD mode is on globally. The local hermetic reproduction is still pending; no product-code change is authorized before the RED proof.

### L21 — WU3.5 request (verbatim)
# INK-298 — WU3.5: MangaDex release association correction

Implementa la corrección funcional completa de WU3.5.

## Baseline verificada

- Rama: `fix/298-wu35-release-association`
- Base: `c8af410f88608cb469a19dec967c7c090473527c`
- MR anterior: !70, integrado.
- Baseline: 523 tests.
- RDD: habilitado globalmente.

Evidencias:
- `~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/upstream-reconciliation.6H33bgFB`
- `~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/functional.81vEjvCa`

Verifica los SHA256SUMS antes de utilizar las evidencias.

## Causa raíz

`_associate_releases()` excluye entradas con identidad editorial ambigua antes de construir el índice de pertenencia de releases.

Esto provoca falsos negativos incluso cuando el UUID de una release pertenece inequívocamente a una entrada del aggregate.

Resultados observados:

| Fixture | Asociadas actualmente | Objetivo |
|---|---:|---:|
| Death Note ES | 0 | 10 |
| Death Note EN | 0 | 5 |
| Solo Leveling EN | 3 | 24 |

## Implementación

1. Audita `_associate_releases`, `_collect_records` y la construcción del catálogo.
2. Separa la identidad editorial de la pertenencia de releases.
3. Construye el índice de pertenencia sin excluir anticipadamente entradas ambiguas.
4. Conserva la reconciliación legítima de buckets existente.
5. Detecta conflictos de UUID considerando todas las entradas relevantes, no únicamente las resueltas.
6. Permite disponibilidad positiva cuando la pertenencia y la elegibilidad de una release estén demostradas.
7. Conserva la asociación por etiquetas estrictamente conservadora.
8. No introduzcas fallback basado únicamente en número de capítulo.
9. Rechaza asociaciones contradictorias, duplicados incompatibles y pertenencias no inequívocas.
10. Mantén `unknown` cuando la evidencia sea insuficiente.
11. Distingue release asociada de release efectivamente legible.

No soluciones el defecto simplemente eliminando el filtro de identityConfidence. Debes garantizar una correspondencia inequívoca entre los registros originales y las entradas finales del catálogo.

## Invariantes

- No modificar catalogKey ni identityConfidence.
- No fusionar capítulos ambiguos.
- No modificar catálogo global, orden ni paginación.
- Mantener claves estables entre idiomas.
- Mantener opciones internas y externas.
- Mantener autorización, age gate y privacidad.
- Mantener límites, deadlines y caché.
- Mantener compatibilidad con endpoints legacy.
- No modificar relaciones entre obras.

## Tests

Utiliza fixtures herméticas sanitizadas derivadas de las evidencias recuperadas.

Verifica:

- Death Note ES: objetivo 10/10 releases.
- Death Note EN: objetivo 5/5 releases.
- Solo Leveling EN: objetivo 24/24 releases.
- UUID presente en múltiples entradas incompatibles.
- UUID conflictivo entre entradas resueltas y ambiguas.
- Etiquetas contradictorias.
- Volumen null.
- Duplicados compatibles e incompatibles.
- Reconciliación legítima de buckets.
- Identidad editorial ambigua con disponibilidad positiva.
- Feed parcial o incompleto.
- Ausencia de traducciones.
- Releases internas y externas.
- Release asociada sin opción legible.
- Estabilidad de claves, paginación y cobertura.
- Autorización y regresiones de seguridad.

Los objetivos numéricos están condicionados a que las validaciones de pertenencia y elegibilidad se cumplan. No fuerces asociaciones para satisfacer contadores.

No realices llamadas externas durante los tests.

## Quality gate

Ejecuta con el entorno virtual del proyecto:

- `ruff check app/ main.py tests/`
- `ruff format --check app/ main.py tests/`
- `mypy app/ main.py`
- `python -m pytest --cov=app --cov-report=term-missing tests/`
- `git diff --check`

Mantén los 523 tests existentes y añade las regresiones necesarias.

## Documentación y RDD

Actualiza `odd/tasks/ink-298-mangadex-chapter-catalog.md` con causa raíz, corrección, invariantes, pruebas y limitaciones.

Ejecuta RDD nativo mediante Gentle AI siguiendo la autoridad vigente del nuevo candidato. No reutilices ni repitas el acknowledgement del candidato anterior.

Conserva evidencias, hashes y estado de revisión. No consumas la aprobación definitiva antes de la revisión independiente.

## Fuera de alcance

- Rate limiting.
- Persistencia del progreso.
- Flutter y Android nativo.
- CI/CD y autodeploy.
- Infraestructura.
- Nuevos proveedores.
- PROD.
- Refactorizaciones no necesarias.

## Entrega

Realiza implementación, tests, documentación y RDD en un único bloque de trabajo.

Entrega:

- Causa raíz definitiva.
- Archivos modificados.
- Diff y alcance.
- Resultados de regresión.
- Quality gate completo.
- Evidencias y SHA256.
- Estado RDD.
- Riesgos y limitaciones pendientes.

No hagas commit, push, MR, merge ni despliegue. Detente ante cambios de base, conflictos o necesidad de ampliar el alcance.

### L22 — User approval and reproduction protocol (verbatim)
Confirmo y apruebo explícitamente el alcance correctivo de INK-298 WU3.5 como responsable del proyecto.

La aprobación se limita a la asociación de releases MangaDex y sus regresiones, conservando todos los invariantes y restricciones del prompt anterior.

Respecto a la reproducción:

La regresión está confirmada en DEV sobre el SHA exacto:

`c8af410f88608cb469a19dec967c7c090473527c`

Evidencias de aceptación funcional:

`~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/functional.81vEjvCa`

Evidencias de reconciliación directa con MangaDex:

`~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/upstream-reconciliation.6H33bgFB`

Resultados observados:

- Death Note ES: 0/10 releases asociadas.
- Death Note EN: 0/5 releases asociadas.
- Solo Leveling EN: 3/24 releases asociadas.
- Las 39 releases presentan pertenencia única por UUID a un par volumen/capítulo del aggregate recuperado.

Sin embargo, todavía no existe evidencia de reproducción hermética local sobre la baseline limpia.

Por tanto, autorizo la siguiente secuencia:

1. Verifica nuevamente HEAD, rama, worktree y hashes.
2. Sigue el procedimiento RDD nativo aplicable para registrar la aprobación del alcance.
3. Construye fixtures herméticas sanitizadas a partir de las evidencias.
4. Añade primero los tests de regresión, sin modificar código productivo.
5. Ejecuta los tests contra la implementación original y demuestra el estado RED.
6. Conserva el comando, salida, código de retorno, SHA de baseline y hashes de los tests y fixtures.
7. Si la reproducción confirma el defecto y las precondiciones RDD están satisfechas, continúa con la implementación correctiva y el estado GREEN.
8. Ejecuta los quality gates completos, documentación ODD y revisión RDD del candidato definitivo.

Si no consigues reproducir el defecto localmente, detente y presenta el diagnóstico. No fuerces artificialmente un test fallido ni declares una precondición satisfecha sin evidencia.

No realices commit, push, MR, merge, despliegue ni acknowledgement definitivo.

Mantén todas las restricciones anteriores y no desactives RDD.

### L23 — WU3.5 implementation and functional evidence
Baseline was rechecked immediately before work: branch `fix/298-wu35-release-association`, HEAD `c8af410f88608cb469a19dec967c7c090473527c`, clean worktree before ODD/test edits. Both supplied SHA256SUMS inventories verified; all listed evidence files matched. RDD status was on (global). No upstream HTTP request was made.

Sanitized hermetic fixtures are generated with deterministic synthetic UUIDs and evidence-derived null-volume/exact-UUID-membership shapes; no titles, artwork, users or upstream payloads are copied. The fixture assertions model 10 Death Note ES, 5 Death Note EN and 24 Solo Leveling EN unique eligible release memberships. Test source SHA at the corrected baseline RED run: `7a1ac229d0b2c94a653bd153fade99396222fa5cd08cddcc97caf828bcf4d6a0`.

RED was run with the original service source loaded from exact baseline `c8af410f88608cb469a19dec967c7c090473527c` in-process, while executing the new hermetic test file. Command: `venv/bin/python -c 'import subprocess, pytest; import app.services.chapter_catalog_service as module; baseline = subprocess.run(["git", "show", "c8af410f88608cb469a19dec967c7c090473527c:app/services/chapter_catalog_service.py"], check=True, capture_output=True, text=True).stdout; exec(compile(baseline, str(module.__file__), "exec"), module.__dict__); raise SystemExit(pytest.main(["-q", "tests/services/test_chapter_catalog_service.py", "-k", "sanitized_evidence_targets or uuid_conflict_includes_ambiguous or associated_release_without_readable"]))'`. Exit 1: 4 failed, 2 passed, 53 deselected, 3 subtests passed. The baseline returned 0/10, 0/5 and 0/24 membership matches for the sanitized ambiguous-entry fixtures; UUID reuse across resolved and ambiguous final entries was incorrectly allowed to associate; this is a deterministic local reproduction, not a forced failure.

Correction: build aggregate UUID membership across all numbered final entries, independently of editorial confidence. Each original record must have complete, non-malformed, non-contradictory membership and exactly one final-entry correspondence. Exact `(volume, chapter)` mapping is primary. A missing-volume record maps to a reconciled explicit-volume `release_membership` entry only when the exact complete UUID sets match. Invalid/ambiguous membership blocks all involved IDs. UUID reuse across multiple final keys is conflict/partial and cannot associate. Pair fallback remains exact and only for resolved entries; chapter-only fallback remains prohibited. Label-only plausible matches can make availability unknown but never attach a release. Positive readable internal/external options are emitted for uniquely proven UUID membership even when the editorial identity is ambiguous. `matchedReleaseCount` counts proven association, while `status: available` still requires an eligible positive reading option; a complete, uniquely associated but unreadable release has no options and reports unavailable.

The focused service/API command passed: 66 passed, 19 subtests, one pre-existing pytest `asyncio_mode` warning. Final required gates: `venv/bin/ruff check app/ main.py tests/` PASS; `venv/bin/ruff format --check app/ main.py tests/` PASS (74 files); `venv/bin/mypy app/ main.py` PASS (38 files); `venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/` PASS (526 passed, 86.42% coverage, four existing warnings; threshold 75%); `git diff --check` PASS. Existing warnings: unknown pytest `asyncio_mode` and Pydantic `__fields_set__` deprecation. One intermediate mypy run caught two `dict.get` tuple type errors; explicit label type guards fixed them, and all final gates passed.

At this checkpoint the three modified paths are `app/services/chapter_catalog_service.py`, `tests/services/test_chapter_catalog_service.py`, and this ODD document. The test/fixture source SHA is `ec0d3bb30a76564f38290d48913b18f941e81dca9b5e3fd0bd29e0b99d8573db`; service source SHA is `2a56a0b81cab8dbd9542f7effc6dd9195de34ed330fca7e5b9dd946f5ad9f115`; ODD file SHA before this append is `d6c64fec74d226e7d7985adce21720368ccb932f71ac4cdcf238336278cd88ea`. No changes were made to catalog keys, identity confidence, aggregate catalog normalization, authorization, age-gating, privacy, pagination, cache, deadlines, legacy routes or related-work behavior. Final candidate RDD assessment and review are still pending; no review acknowledgement was made.

### L24 — Native RDD consent handoff blocker
Final functional candidate assessment: `gentle-ai.review-assessment/v1`, risk `medium`, `changed_paths: 3`, `changed_lines: 496`, `review_due: false`, `review_due_reason: under_budget`; RDD mode remained on globally. Because the user explicitly requested review, selectorless native v2 STATUS offered a fresh review for target `sha256:3f54dabc7999f95917f5d3fdee2c9cf8a446e02342eedb88a493928b85cc7886` with resilience, readability and reliability lenses. The exact provider-issued START returned `gentle-ai.review-integration.consent/v3` with `action: consent_required`; no choice was invoked and no consent was presented.

The mandatory installed-skill file `/home/merce/.claude/skills/_shared/provider-defect-report.md` was not present. Per the provider-defect handoff rule, no defect report, user consent prompt, or GitHub operation was performed. The START consent envelope remains in the session tool evidence; the target identity above belongs to the pre-L24 candidate and is stale after this ODD update. Do not reuse it, infer consent, acknowledge, or resume review from prose. A fresh native assessment/STATUS and separate user-scoped consent are required only after the provider skill becomes available. The WU3.5 functional implementation and quality gates are complete; the full task remains partial solely because independent RDD review could not safely proceed.

### L25 — Final local evidence inventory
After L24, `git diff --check` passed and the worktree remains on the original baseline HEAD with only the three intended unstaged paths. Final source SHA256: `2a56a0b81cab8dbd9542f7effc6dd9195de34ed330fca7e5b9dd946f5ad9f115`; final test/fixture-source SHA256: `ec0d3bb30a76564f38290d48913b18f941e81dca9b5e3fd0bd29e0b99d8573db`; final ODD document SHA256 before this L25 append: `d08162b9c67896523b65f35e409b603140932110ea9639fc3e68095aa2d24ad9`. No staging, commit, push, MR, merge, deployment, external HTTP, or acknowledgement occurred.

Focused regression command passed (67 tests, 214 subtests, one existing warning). Full suite passed (523 tests, 86.99% coverage, four existing warnings; threshold >=75%). Ruff check passed; mypy passed (38 source files). Ruff format check initially identified the new test file as needing formatting; `ruff format` normalized only that unstaged test file and the subsequent format check passed (74 files). Final `git diff --check` and `git diff --cached --check` passed. C8-only unstaged diff is 167 insertions/0 deletions across `app/services/chapter_catalog_service.py`, `tests/services/test_manga_related_works.py`, and this ODD document. No external probes, dependency changes or RDD commands were performed. Staged C1–C7 identity remained unchanged through validation.

### L26 — WU3.5 independent review follow-up C1–C4 (verbatim)
# INK-298 WU3.5 — Independent review follow-up C1–C4

La validación independiente ha confirmado la integridad del candidato y 66 tests + 19 subtests PASS.

Baseline: `c8af410f88608cb469a19dec967c7c090473527c`.

Rama: `fix/298-wu35-release-association`.

Evidencias independientes:
`~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/wu35-independent.khyHN02Z`

Verifica SHA256SUMS y confirma que el candidato actual coincide con candidate.patch antes de modificarlo.

## C1 — Fidelidad de las regresiones

El helper actual genera una estructura sintética idéntica para Death Note y Solo Leveling. No reproduce la estructura real de Solo Leveling.

Utiliza las respuestas locales recuperadas en:

`~/.local/state/devdigi-validation/ink-298-dev-final.4an9uSX9/upstream-reconciliation.6H33bgFB`

Construye fixtures sanitizadas que preserven la estructura relevante, incluyendo volumen, capítulo 0, multiplicidad de releases, count, others, isUnavailable, UUID membership y buckets ambiguos.

Solo Leveling debe preservar sus 24 releases distribuidas entre los capítulos 0–15 del volumen 1.

Distingue claramente los resultados de la baseline hermética de los resultados históricos DEV. No fuerces los contadores.

Comprueba también que las tres asociaciones positivas originales de Solo Leveling no se pierden.

## C2 — Pertenencia incompleta

Audita el bloqueo global de UUID cuando membership_complete es false, malformed_count es positivo o contradictory es true.

Determina mediante tests si se están descartando pertenencias inequívocas legítimas.

Mantén el rechazo de conflictos reales y evita falsos positivos. No relajes las protecciones sin evidencia.

## C3 — Complejidad

Audita el bucle anidado de reconciliación de registros con volumen ausente.

Conserva una asociación indexada y evita recorridos completos del catálogo por cada registro cuando sea posible.

Añade una regresión determinista de catálogo grande si resulta necesaria. No introduzcas benchmarks frágiles basados únicamente en tiempo de ejecución.

## C4 — Semántica de disponibilidad

Audita associated_catalog_keys en la decisión de unavailable.

Añade casos que distingan:

- Identidad resuelta con release asociada no legible.
- Identidad ambigua con release asociada no legible.
- Identidad ambigua con opción positiva demostrada.
- Feed parcial o evidencia insuficiente.
- UUID contradictorio y pertenencia conflictiva.

Conserva unknown cuando no se pueda demostrar disponibilidad negativa.

## Procedimiento

Reproduce primero cualquier defecto adicional mediante RED antes de corregirlo. Si un hallazgo no constituye un defecto, aporta evidencia y no modifiques código innecesariamente.

Ejecuta los quality gates completos y actualiza ODD antes de generar la identidad definitiva del candidato RDD.

## Resolución del bloqueo RDD

El archivo obligatorio provider-defect-report.md sí existe en:

- `/home/merce/.config/opencode/skills/_shared/provider-defect-report.md`
- `/home/merce/.agents/skills/_shared/provider-defect-report.md`

Utiliza la skill correspondiente a OpenCode y verifica sus instrucciones y procedencia.

No busques exclusivamente en `.claude/skills`. No copies archivos ni modifiques la instalación global. No reinstales GGA ni desactives RDD.

El START anterior está obsoleto. Genera una nueva preflight nativa sobre el candidato definitivo después de terminar código, tests y ODD.

Si aparece un gate de consentimiento, presenta el consentimiento exacto emitido por el proveedor y espera autorización explícita. No lo infieras ni lo ejecutes automáticamente.

No hagas acknowledgement, commit, push, MR, merge ni despliegue.

Entrega los resultados C1–C4, contadores RED/GREEN exactos, quality gates, hashes, estado RDD y limitaciones pendientes.

### L27 — Presupuesto puntual autorizado (verbatim)
Autorizo explícitamente una excepción puntual al presupuesto RDD de 400 líneas modificadas para INK-298 WU3.5, incluyendo las correcciones C1–C4.

Autorizo completar el candidato acumulado actual de 789 líneas modificadas y las actualizaciones estrictamente necesarias de tests y documentación ODD, sin dividir artificialmente el trabajo.

La excepción se limita exclusivamente a este candidato, rama y alcance funcional. No autoriza cambios globales en RDD, ampliaciones funcionales, refactorizaciones adicionales ni excepciones para futuros candidatos.

Continúa con la siguiente secuencia:

1. Verifica la integridad de la baseline y las evidencias anteriores.
2. Presenta los resultados RED/GREEN exactos de C1–C4.
3. Confirma los contadores finales de Death Note ES, Death Note EN y Solo Leveling EN.
4. Confirma que las tres asociaciones positivas originales de Solo Leveling se conservan.
5. Ejecuta todos los quality gates:
   - Ruff check.
   - Ruff format --check.
   - Mypy.
   - Suite completa pytest con cobertura.
   - Git diff --check.
6. Actualiza la documentación ODD, incluyendo la autorización puntual de presupuesto, los resultados y las limitaciones.
7. Presenta el desglose final de líneas modificadas por archivo, diferenciando código productivo, tests y documentación.
8. Congela el candidato definitivo y calcula sus hashes.
9. Genera una nueva assessment y preflight RDD nativa sobre ese candidato exacto.
10. Utiliza la skill provider-defect-report.md instalada para OpenCode.
11. Si el proveedor devuelve un gate de consentimiento, presenta el consentimiento exacto y espera autorización explícita.

La excepción de presupuesto no constituye consentimiento para START, aprobación de la revisión ni acknowledgement.

No reutilices el START obsoleto.

No modifiques el candidato después de generar su identidad RDD definitiva. Guarda las evidencias posteriores fuera del worktree.

No hagas commit, push, MR, merge, despliegue ni acknowledgement.

Entrega el informe completo y detente ante cualquier nuevo bloqueo o ampliación de alcance.

### L28 — C1–C4 regression and quality evidence
Baseline/evidence revalidation: branch `fix/298-wu35-release-association`, HEAD `c8af410f88608cb469a19dec967c7c090473527c`; the repository remains at this base commit. The previous upstream-reconciliation, functional, and independent-review SHA256SUMS inventories all verified. Before follow-up edits, the independent `candidate.patch` and exact worktree diff hash matched `e56672ea0417034791af9b4bb3b60232b69b277e34cbbbbf39e2fc2fd24a17d2`. No evidence source was changed and no network request was made.

C1 fixture fidelity: the sanitized Solo Leveling fixture preserves volume 1 chapters 0–15; aggregate release counts `(41,42,35,30,25,25,22,23,21,20,17,15,14,14,14,14)`; matching UUID subsets; release multiplicity `(3,3,3,3,1×12)`; `others`; and the observed unavailable flags. Missing-volume chapters 1–15 create the ambiguity, while chapter 0 remains the resolved bucket with three independent positive feed releases. Death Note fixtures keep null-volume memberships and explicit volume 1/12 competing buckets. No titles, artwork, users, real UUIDs, or raw provider payload are copied. The exact-base RED test dynamically loads `c8af410f88608cb469a19dec967c7c090473527c` service code with `git show`: exit 1, Death Note ES 0/10, Death Note EN 0/5, Solo Leveling EN 3/24. These local hermetic baseline results are recorded separately from the historical DEV observations (also 0/10, 0/5, 3/24). Candidate GREEN verifies 10/10, 5/5, 24/24; Solo Leveling chapter 0 keeps all three external options.

C2 RED: `test_malformed_aggregate_availability_does_not_invalidate_exact_membership` failed with `matchedReleaseCount=0` instead of 1 when the aggregate had a valid exact `id`/`others`/`count` set but malformed `isUnavailable`. Existing malformed UUID/count-mismatch and contradictory membership tests remained the negative controls. GREEN: membership completeness now excludes unrelated `isUnavailable` parsing errors, while the entry remains ambiguous and aggregate coverage partial; exact membership plus eligible release evidence can still be positive. Incomplete UUID/count sets and contradictory records remain blocked.

C3 RED: the deterministic 250-entry reconciliation test counted four full entry-collection iterations instead of the expected three (catalog index construction, chapter index construction, final availability projection). GREEN: missing-volume reconciliation now iterates only `by_chapter[chapter]`; the count is exactly three. No timing benchmark was introduced.

C4: no additional production change was needed. Focused controls pass for a resolved associated-but-unreadable release, an ambiguous associated-but-unreadable release (`unavailable` only with a complete feed), partial feed (`unknown`), an ambiguous exact positive, and conflicting UUID membership (`partial`/not attached). An unavailable result is not emitted when completeness, unique association, or lack of a readable option is not proven.

Follow-up focus: `venv/bin/python -m pytest -q tests/services/test_chapter_catalog_service.py tests/api/chapters/test_chapters_catalog.py` PASS (69 passed, 19 subtests, one existing `asyncio_mode` warning). Full suite after final source normalization: `venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/` PASS (529 passed, 86.85% coverage, four existing warnings; threshold 75%). Ruff check and format check passed (74 files); mypy passed (38 files). Existing warnings remain the unknown pytest `asyncio_mode` option and Pydantic `__fields_set__` deprecation. The one-off 400-line exception is limited to this candidate by L27. The OpenCode provider-defect skill at `/home/merce/.config/opencode/skills/_shared/provider-defect-report.md` declares author `gentleman-programming`, Apache-2.0, version 1.0; its `.agents` copy has identical SHA256 `8b0d62d7e54fd406f1ecddeb2e6f80fd4e275b5e49a965fb5d025ba3a9f94985`. The evidence fixtures are deterministic synthetic UUID datasets preserving the recovered structure, not full raw payload copies; no live MangaDex request was made. Final post-document `git diff --check` and candidate hash inventory are recorded after the ODD update. Risk remains `none`; no catalog keys, identity confidence, authorization, privacy, cache/deadlines, pagination, legacy routes or work relationships changed.

### L29 — C5 advisory reliability closure

Pre-C5 identity was verified and privately checkpointed before test changes: branch `fix/298-wu35-release-association`, HEAD `c8af410f88608cb469a19dec967c7c090473527c`, exactly three unstaged paths, no staged paths, prior patch SHA256 `1940d33e365586cb292e48042f1e8ec7e29f8487ce2d482cb88325bb151cc1cf`. The exact prior binary patch and advisory report are preserved under `~/.local/state/devdigi-validation/ink-298-wu35-c5-pre-20261230/`; the report hash matches the supplied `b24db44cc3dc3ead86eeb09aa451fd8cc5128f4addcfdfd73e6146e80ebfe872`. Original C1–C4 evidence remains the L28 record above.

The advisory reliability gap was closed in the test file only. `_death_note_membership_fixture` now records expected release UUID → missing-volume `(None, chapter)` relationships directly as it creates those aggregate memberships, independent of production association code. The Death Note ES/EN regression compares the exact actual UUID-to-catalogKey map with those expected targets, proves every expected UUID appears exactly once, rejects extras, and checks each target catalogKey resolves to the expected volume/chapter pair. The existing 10/10 and 5/5 matched-release assertions remain. Shared ES/EN catalog pairs are asserted to retain identical catalogKeys, including missing-volume and explicit-volume pairs.

Assertion sensitivity is exercised with synthetic maps for swapped releases, duplicate UUID, wrong volume/chapter, omitted release, and unexpected extra release; each mutation must raise an assertion failure. No temporary production mutation or live MangaDex request was used. No production defect was found and `app/services/chapter_catalog_service.py` was not changed. The two advisory readability observations remain explicitly non-blocking and out of scope.

Focused validation after test normalization: `venv/bin/python -m pytest -q tests/services/test_chapter_catalog_service.py tests/api/chapters/test_chapters_catalog.py` PASS (70 passed, 24 subtests, one existing `asyncio_mode` warning). Required quality gates after normalization: `venv/bin/ruff check app/ main.py tests/` PASS; `venv/bin/ruff format --check app/ main.py tests/` PASS (74 files); `venv/bin/mypy app/ main.py` PASS (38 source files); `venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/` PASS (530 passed, 86.85% coverage, four existing warnings; 75% threshold). Final `git diff --check` and revised-candidate identity/hash inventory are recorded in the external C5 final checkpoint, not embedded here. The prior candidate’s advisory PASS is not transferred automatically: a separate read-only C5 delta review returned PASS with no findings. It confirmed the fixture's actual UUID-to-target comparison and accepted the hand-authored synthetic mutation cases as the C5.3 sensitivity method; this reviewer used the same runtime model, so the review is session-independent but not model-diverse. Native RDD remains not approved; no RDD command, consent, authority operation, commit, push, merge, or deploy was performed.
