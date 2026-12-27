# INK-298 — MangaDex chapter catalog
Branch: `feat/298-mangadex-chapter-catalog` · Baseline: `0e3b3fcaa8574e640b208369bb94c353c36b33b5` · Delivery: local candidate, no commit · Runner: `pytest`
Scope: WU3.1 nullable MangaDex chapter/volume metadata only; WU3.2/WU3.3 are design proposals, not implementation.

## Specs

### S1 — Additive chapter metadata (WU3.1)
Authorized scope: Manga model/mapper, Chapter model/mapper, hermetic model/API/OpenAPI/mapper tests, and this ODD document. Add nullable `lastChapter` and `lastVolume` strings and nullable `chapterNumbersResetOnNewVolume` boolean to `Manga`, plus nullable `volume` string to `Chapter`. Preserve zero, decimals and valid labels. Normalize absent/empty values conservatively; malformed values become unknown. Accept the reset flag only when it is a boolean. Preserve `chapters`, `latestUploadedChapter`, existing endpoints, library and WU1/WU2 behavior. Do not infer editorial totals or make additional upstream calls.
Checks: null/absent/empty/zero/decimal/malformed mapper inputs; backwards-compatible model defaults; API response and OpenAPI serialization; current focused tests and all repository gates.

### S2 — WU3.2/WU3.3 design proposal only
Document a future design for the logical chapter catalog, language-specific releases and per-user reading progress. Changing language must not change catalog identity or reading ticks. Unavailable chapters must eventually support tracking. Current persistence stores only the `chapters_read` integer, so per-chapter tracking requires a separate future work unit. The proposal must address aggregate dict/list shapes, `isUnavailable`, duplicate releases, missing volumes, numbering resets, unnumbered chapters, stable identity, partial upstream coverage, cache behavior, and existing age gates.
Evidence constraints: Death Note has 120 global aggregate entries but 109 distinct labels; Solo Leveling has 24 EN releases but 16 distinct volume/chapter pairs. Neither release UUID nor volume/chapter pair is automatically a permanent logical identity. No aggregate/catalog/progress behavior is implemented in WU3.1.

### S3 — Scope and repository boundaries
No persistence, migrations, new tracking endpoints, WU3.2–WU3.4 implementation, external providers, frontend, CI/CD, unrelated refactors, remote operations, commits, push, merge, deploy, Coolify or PROD changes. Preserve existing age gates and WU1/WU2 contracts. Use provided audit artifacts read-only and do not repeat external requests.
Checks: audit checksums, local test/quality gates, `git diff --check`, and final local status review.

## Tasks
- T1 (S1) — inline — completed — RED/GREEN observed; focused regressions and full functional gates pass; Risk: none (additive optional response metadata; no persisted data or access behavior changes); commit: none.
- T2 (S2) — inline — completed — WU3.2/WU3.3 design proposal recorded below; implementation explicitly deferred; commit: none.
- T3 (S3) — inline — partial — audit integrity and local functional gates passed; native RDD assessment is blocked by untracked-candidate selection and missing provider-owned continuation; commit: none.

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
