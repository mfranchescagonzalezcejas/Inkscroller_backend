# INK-296 — MangaDex native metadata expansion
Branch: `feat/296-mangadex-native-metadata` · Delivery: one coherent local change · Runner: `pytest`
Scope: WU1 corrective implementation; additive metadata, existing MangaDex request/cache/API paths, docs and hermetic tests; no clients or persistence migration.

## Specs

### S1 — Expand and validate MangaDex-native metadata (WU1)
Authorized scope: existing MangaDex request/mapping/service/cache/response paths, `Manga` API model and OpenAPI, versioned docs and hermetic tests. Preserve the existing additive names, separate identifier validation from URL validation, expose validated `officialLinks`, expose `latestUploadedChapter` as a safe chapter identifier (never a count), harden localization and deterministic deduplication, and verify detail/search/list/bulk/library serialization without changing library persistence. Preserve field roles, API compatibility, access controls and request count; document payload-size trade-off.
Exact corrective requirements: “Preserve existing additive field names: originalLanguage, altTitles, artists, themes, formats, content, availableTranslatedLanguages and externalIds.” “Separate external identifiers from URLs. Validate supported MangaDex provider identifiers according to their actual formats. Preserve legitimate numeric-string IDs and provider slugs. Do not classify arbitrary strings or URLs as validated identifiers. Preserve existing malId compatibility.” “Add officialLinks as an additive dictionary of validated HTTP/HTTPS links from supported MangaDex link fields. Inspect actual upstream conventions. Reject malformed URLs, unsafe schemes, missing hosts and embedded credentials. Do not fetch these URLs or perform network validation.” “Add latestUploadedChapter to the Manga response model. Validate the upstream identifier safely. Do not interpret it as a chapter count.” “Harden title and description localization. Preserve requested-language and English precedence, then use original language and the first valid available text. Reject malformed and empty values. Keep Unknown/null defaults where appropriate.” “Deduplicate alternative titles, translated languages and tag groups deterministically. Preserve ordering, distinct localized titles and existing author/artist role separation. Do not introduce unsupported language inference.” “Inspect service, cache and response serialization paths. Add hermetic HTTP response and OpenAPI contract tests proving that the new fields survive FastAPI serialization. Verify detail, search/list and applicable bulk/library paths. Preserve existing response fields and access controls.” “Verify that no additional upstream requests or N+1 behavior are introduced. Expanded relationship includes may increase payload size; document this trade-off.” “Keep library persistence unchanged. Document which responses use stored metadata and which use live/cached MangaDex metadata. Test safe defaults for legacy stored records. Do not add migrations or per-item hydration calls.”
Checks: hermetic mapper/client/cache/service/API/OpenAPI/legacy-library regressions; Ruff check; Ruff format check; mypy; full pytest coverage gate; diff check; independent verification before read-only RDD assessment.

### S2 — Preserve repository and runtime boundaries
Acceptance: MangaDex remains primary; no integrations, migrations, client changes, dependency/hook/global config changes, remote operations, commits or deployment. Correct only the stale hook documentation to match `.pre-commit-config.yaml`; keep library persistence and existing access policy unchanged. Flutter/Kotlin runtime compatibility is not verified by this backend repository.
Exact corrective requirements: “Correct stale pre-commit instructions in AGENTS.md to match the actual repository configuration. Preserve all existing quality gates. Do not reinstall GGA or change hooks.” “No new providers, Jikan reactivation, statistics changes, chapter/volume aggregation, database migrations, frontend changes, dependency upgrades or infrastructure changes.” “No commit, push, MR, merge, deployment, Jira, Notion or PROD operations.” “No global Gentle AI/OpenCode configuration changes.”
Checks: inspect the versioned hook config, preserve same command/stage semantics, hermetic authorization/age/chapter/Jikan isolation regressions, local-only diff/status verification.

## Tasks
- T1 (S1-S2) — inline — completed — corrected empty-port URL validation; focused blocker regression passed; independent S1/S2 verification met; Risk: items 2 and 3; commit: none.
- T2 (S1-S2) — inline — completed — final read-only native assessment: medium/under_budget, review_due=false; no review START or consent; commit: none.

## Log
### L1 — User request (verbatim)
Implementa INK-296 — WU1: MangaDex Native Metadata Expansion.

Usa exclusivamente el flujo ODD nativo de Gentle AI 5.4.0 y sus agentes registrados. No utilices SDD, comandos sdd-* ni agentes inexistentes. Respeta AGENTS.md, las skills del proyecto y las instrucciones activas del gentle-orchestrator.

Repositorio: Inkscroller_backend.
Rama: feat/296-mangadex-native-metadata.
Baseline: ceb5a3a1c2e90ff2ab2029e73d378c9e03a829e4.
Precondiciones: rama correcta, worktree limpio y baseline exacto. Si no se cumplen, detente.

Objetivo: ampliar los metadatos nativos obtenidos de MangaDex mediante un contrato API aditivo y retrocompatible con Flutter y Android Kotlin.

Explora primero los modelos, mappers, clientes, servicios, caché y tests existentes. Reutiliza la evidencia y documentación versionada de INK-272 e INK-296. Delega únicamente cuando los triggers nativos ODD lo justifiquen.

Alcance funcional:
- Idioma original y títulos alternativos.
- Idiomas de traducción disponibles.
- Separación de autores y artistas.
- Clasificación de tags por género, temática, formato y contenido.
- Identificadores externos procedentes de MangaDex.
- Exposición consistente de los campos nuevos en los modelos y respuestas API pertinentes.
- Tratamiento seguro de valores ausentes, nulos, desconocidos o malformados.
- Preservar todos los campos existentes y su semántica.

Fuera de alcance: corrección de estadísticas, rankings y popularidad; nuevos cálculos de capítulos y volúmenes; relaciones entre obras; integración Kitsu, MangaUpdates, MAL o Jikan; cambios Flutter/Kotlin; infraestructura y CI/CD.

Restricciones:
- MangaDex sigue siendo el proveedor principal.
- No reactivar Jikan.
- No inventar metadatos ni inferir valores desconocidos.
- Preservar filtros de edad, autenticación, permisos y acceso a capítulos.
- No introducir llamadas externas innecesarias.
- No romper contratos API existentes.
- Tests herméticos sin dependencias de red.
- No modificar configuraciones globales de Gentle AI ni OpenCode.
- No ejecutar operaciones remotas, push, MR, merge, despliegues ni cambios en PROD.
- No crear commits todavía.

Aplica la política test-first de ODD. Implementa el menor cambio coherente que satisfaga el alcance. Ejecuta Ruff check, Ruff format check, mypy y pytest con el gate de cobertura existente. Mantén la documentación versionada y trazabilidad de INK-296 según las convenciones del repositorio.

Respeta el estado efectivo de RDD. Si procede una revisión nativa, sigue el mecanismo vigente de Gentle AI y sus controles de consentimiento. No inventes recibos ni fuerces revisiones repetidas. No ejecutes Judgment Day salvo que esté justificado por sus triggers nativos.

Optimiza el consumo de contexto: evita exploraciones duplicadas, delegaciones redundantes y lecturas completas de archivos innecesarios. No te detengas entre pasos ordinarios del alcance autorizado salvo bloqueo real, decisión de producto o consentimiento requerido.

Entrega final: resumen funcional, decisiones de diseño, archivos modificados, compatibilidad API, resultados reales de tests y cobertura, estado RDD, riesgos pendientes, git diff --stat y git status -sb. Confirma COMMIT_CREATED=NO, PUSH_EXECUTED=NO, DEPLOYMENT_MODIFIED=NO y PROD_MODIFIED=NO.

### L2 — Baseline and mapping evidence
Preconditions were confirmed exactly before edits: clean worktree on `feat/296-mangadex-native-metadata`, HEAD `ceb5a3a1c2e90ff2ab2029e73d378c9e03a829e4`. The repository contains versioned INK-272 metadata work but no local INK-296 artifact was found; this task file establishes the WU1 trace. MangaDex detail already requests author/artist relationships, while search/list/bulk requests requested only covers; mapped data is serialized through `Manga`, and user-library rows persist a fixed subset of fields. To avoid a new DB migration, this WU adds fields to MangaDex-derived API payloads without changing stored library metadata.

### L3 — TDD and implementation
RED: the newly added mapper/model/client tests failed against the baseline (7 failed, 14 passed); malformed `originalLanguage` also reproduced a `TypeError`. GREEN: focused command above passed (21 passed, one existing pytest config warning). New metadata is mapped without extra upstream calls: collection requests include authors/artists, validated alternate titles/languages and link values are retained, and tags are partitioned by MangaDex group. Existing genres, `malId`, IDs and other fields remain mapped.

### L4 — Final checks and RDD status
Final focused tests: 22 passed. Ruff check passed; Ruff format check passed (67 files); `venv/bin/mypy app/ main.py` passed; full coverage gate passed: 383 passed, 4 warnings, 84.76% coverage (75% required). Warnings are the existing unknown `asyncio_mode` pytest option and Pydantic `__fields_set__` deprecation in user-service tests. `gentle-ai review mode status` is on (global). Native `review assess` returned unassessable/high-risk because the new untracked task document needs an explicit intended-untracked selection. Selectorless STATUS returned `intended_untracked_selection_required`; no START, review lineage, or consent prompt was issued. The exact selection capture schema is not exposed by available tools. The installed `_shared/provider-defect-report.md` was absent, so no defect report or GitHub operation was made; preserve the assessment and STATUS output as evidence. Risk: none for the implemented code — only additive optional API fields and same-request MangaDex relationship inclusions; no auth, permission, stored-data, or existing field removal/change.

### L5 — User corrective request (verbatim)
Continue INK-296 / GitLab #58 — WU1 corrective implementation.

Use the native Gentle AI 5.4.0 ODD workflow. Do not use SDD. Reuse existing implementation and traceability. This is a continuation, not a new task.

## Baseline and candidate

Repository: Inkscroller_backend
Branch: feat/296-mangadex-native-metadata
HEAD: ceb5a3a1c2e90ff2ab2029e73d378c9e03a829e4

The worktree is intentionally dirty with the previous implementation: six modified tracked files and odd/tasks/ink-296-mangadex-native-metadata.md as an untracked document.

Previous gates: 383 tests passed, 84.76% coverage, Ruff and mypy PASS.

Do not discard, reset or overwrite existing work. Verify the expected candidate before editing.

## Corrective scope

1. Preserve existing additive field names: originalLanguage, altTitles, artists, themes, formats, content, availableTranslatedLanguages and externalIds.

2. Separate external identifiers from URLs. Validate supported MangaDex provider identifiers according to their actual formats. Preserve legitimate numeric-string IDs and provider slugs. Do not classify arbitrary strings or URLs as validated identifiers. Preserve existing malId compatibility.

3. Add officialLinks as an additive dictionary of validated HTTP/HTTPS links from supported MangaDex link fields. Inspect actual upstream conventions. Reject malformed URLs, unsafe schemes, missing hosts and embedded credentials. Do not fetch these URLs or perform network validation.

4. Add latestUploadedChapter to the Manga response model. Validate the upstream identifier safely. Do not interpret it as a chapter count.

5. Harden title and description localization. Preserve requested-language and English precedence, then use original language and the first valid available text. Reject malformed and empty values. Keep Unknown/null defaults where appropriate.

6. Deduplicate alternative titles, translated languages and tag groups deterministically. Preserve ordering, distinct localized titles and existing author/artist role separation. Do not introduce unsupported language inference.

7. Inspect service, cache and response serialization paths. Add hermetic HTTP response and OpenAPI contract tests proving that the new fields survive FastAPI serialization. Verify detail, search/list and applicable bulk/library paths. Preserve existing response fields and access controls.

8. Verify that no additional upstream requests or N+1 behavior are introduced. Expanded relationship includes may increase payload size; document this trade-off.

9. Keep library persistence unchanged. Document which responses use stored metadata and which use live/cached MangaDex metadata. Test safe defaults for legacy stored records. Do not add migrations or per-item hydration calls.

10. Correct stale pre-commit instructions in AGENTS.md to match the actual repository configuration. Preserve all existing quality gates. Do not reinstall GGA or change hooks.

11. Update odd/tasks/ink-296-mangadex-native-metadata.md with the corrective scope, actual test evidence and remaining limitations. Preserve historical logs. Replace unsupported risk-free assertions with an evidence-based risk assessment.

## Verification

Use test-first corrections and focused tests before running the full suite.

Run:
- Ruff check
- Ruff format check
- mypy app/ main.py
- Full pytest coverage gate, minimum 75%
- git diff --check

Verify authorization, age-gating, chapter access and optional Jikan isolation remain intact.

## RDD

Do not start a review yet. The candidate must be independently verified first.

The installed CLI supports:
- review assess --json
- --untracked-scope select
- --intended-untracked
- --expected-untracked-inventory

After completing all code and documentation changes, obtain a read-only assessment using the native selection protocol. Include the intended untracked task document. Obtain the inventory digest from the native response if required. Do not fabricate digests, selectors, consent, receipts or authority.

The historical authority inventory contains eleven quarantined semantic lineages and one invalidated lineage with a released lock. Do not repair, delete or modify historical review authority.

If assessment remains blocked, return the exact structured response and documented continuation options.

## Restrictions

No new providers, Jikan reactivation, statistics changes, chapter/volume aggregation, database migrations, frontend changes, dependency upgrades or infrastructure changes.

No commit, push, MR, merge, deployment, Jira, Notion or PROD operations.

No global Gentle AI/OpenCode configuration changes.

Optimize context and avoid redundant delegation. Complete the authorized corrective implementation and verification without unnecessary intermediate stops.

## Final report

Return:
- Corrections implemented per requirement.
- Final API field names, types and semantics.
- HTTP/OpenAPI and legacy library test evidence.
- Actual quality gate results and coverage.
- Compatibility limitations.
- RDD assessment and exact next transition, if available.
- git diff --stat and git status -sb.
- Remaining risks and blockers.

COMMIT_CREATED=NO
PUSH_EXECUTED=NO
REVIEW_STARTED=NO
DEPLOYMENT_MODIFIED=NO
PROD_MODIFIED=NO

Stop before commit and before initiating RDD review.

### L6 — Corrective implementation and test-first evidence
Candidate was rechecked before edits: branch `feat/296-mangadex-native-metadata`, HEAD `ceb5a3a1c2e90ff2ab2029e73d378c9e03a829e4`, six modified tracked files plus this intended untracked task document. Added RED mapper/model/service/HTTP/OpenAPI/legacy-library regressions. Initial result was 17 failed, 223 passed, 11 subtests; the failures covered absent fields, unsafe/mixed identifier-link handling, new localization fallback, and new serialization defaults. After implementation and aligning the existing description fallback expectation with the corrective spec, focused GREEN: `venv/bin/python -m pytest -q tests/services/test_manga_mapper.py tests/services/test_manga_mapper_content_rating.py tests/models/test_manga_content_rating.py tests/services/test_manga_service.py tests/api/test_routes_smoke.py tests/api/users/test_users_auth.py tests/sources/test_mangadex_client.py` — 234 passed, 4 warnings, 17 subtests.

Corrective behavior: IDs are accepted only from MangaDex's supported link keys and numeric/slug/ASIN patterns; URL-shaped values never enter `externalIds`. Direct supported link values enter `officialLinks` only after local HTTP/HTTPS parsing rejects credentials, unsafe schemes, invalid ports, missing hosts, whitespace/control characters and backslashes; no URL is fetched. Existing `malId` integer parsing remains unchanged. `latestUploadedChapter` is a nonempty string or `None`, never a count. Localization is requested → English → original language → first valid text, with `Unknown`/`None` defaults. Alternate title objects, translated language strings and each tag group are stable-order deduplicated; author and artist lists remain separate. Existing client requests still each make one MangaDex call; relationship includes increase response payload but avoid N+1 lookups. The service model-validation/cache path retains new values. The library route keeps its existing stored-column and score-null lazy-hydration behavior; legacy rows get safe model defaults, and no new hydration call or DB column was added.

MangaDex docs discovery: Context7's official `/docs/3-enumerations` result confirms `links` values can be provider IDs, slugs or full URLs. Direct key-by-key format details were not returned; the official page fetch was blocked by the site's browser-verification challenge. Code therefore uses a conservative supported-key/type allowlist (numeric `al`/`kt`/`mal`, slug tokens, 10-character Amazon ASIN, and safely parsed HTTP(S) links); do not claim client-runtime compatibility from this backend-only evidence.

Corrected `AGENTS.md` pre-commit instructions to match `.pre-commit-config.yaml`: commit stage uses `ruff check --fix` then `ruff format`; push stage uses the configured venv mypy and 75%-coverage pytest commands. No hooks or global configuration were changed. Evidence-based risk is item 2 (untrusted provider URL validation) and item 3 (the project agent-instruction contract changed); an independent verifier is required before the requested read-only RDD assessment. The earlier L4 `Risk: none` statement applies only to the initial implementation and is superseded for this corrective diff.

### L7 — Corrective candidate functional gates
After final source normalization, focused GREEN: 234 passed, 4 warnings, 17 subtests. Full gates: `ruff check app/ main.py tests/` PASS; `ruff format --check app/ main.py tests/` PASS (67 files); `venv/bin/python -m mypy app/ main.py` PASS (36 source files); `venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/` PASS (391 passed, 4 warnings, 85.32% coverage, 75% minimum); `git diff --check` PASS. Warnings are the existing unknown pytest `asyncio_mode` option and Pydantic `__fields_set__` deprecation in user-service tests. Authorization/age-gating/chapter/Jikan tests passed within this suite. Independent verification and native read-only assessment are still pending; no RDD review START or consent has occurred.

### L8 — Independent verifier finding
The first independent verifier returned S1 unmet due to `app/services/manga_mapper.py` accepting `https://example.com:` as `officialLinks` despite its empty explicit port. Its isolated probe showed `{'raw': 'https://example.com:'}`; the baseline did not expose `officialLinks`. The verifier also marked S1 unverified for independent detail/search/list/bulk/library HTTP flow, service/cache retention, legacy library persistence and auth/age/chapter/Jikan isolation probes; those exact areas must be resolved without repeating the full suite. S2 was met for hook docs and changed scope. Required targeted regression: `tests/services/test_manga_mapper.py::test_rejects_http_url_with_empty_port`. Verifier scratch dirs to remove after continuation: `/tmp/ink296-verify-u1htDU` and `/tmp/ink296-baseline-AhPBQQ`. No review or authority operation occurred.

### L9 — Independent verification and native read-only assessment
The targeted empty-port test was observed RED (one failed) before the correction and GREEN afterward (two URL cases passed). The resumed independent verifier returned S1 and S2 met. Its independent probes verified the corrected URL matrix; detail/search/list HTTP 200 fields; service/cache field retention with one cached lookup and zero Jikan calls; one bulk request; legacy library defaults with zero added hydration/persistence calls; old response fields; and auth/age/chapter isolation. No full suite was rerun by the verifier. Its scratch dirs were `/tmp/ink296-recheck-ISsxHB` and `/tmp/ink296-recheck-base-gNu8rM`.

After independent verification, native assessment used the intended untracked task file and the exact inventory digest returned by STATUS: `sha256:be8f0f1119880b09f89f94e8aa60d6eaefc5a44d7768fd3d64d9822bcb16a679`. Final `gentle-ai review assess` returned `risk: medium`, `review_due: false`, `review_due_reason: under_budget`, `changed_paths: 12`, `changed_lines: 954`; reason: executable change in `AGENTS.md`. No review START or consent was issued; no lifecycle `next_transition` was offered. The user required stopping before review, so assessment is the terminal RDD action.

### L10 — Final narrow correction and re-assessment
The targeted empty-port regression failed before the URL parser guard and passed afterward; the verifier independently confirmed the full 12-case URL matrix and all previously unverified S1/S2 route, cache, bulk, library and access/isolation probes. The parent spot-check passed. After this narrow correction, targeted Ruff lint/format (3 changed files), targeted mypy (2 changed source files), focused MangaDex include tests (4 passed), and `git diff --check` all passed. The full suite was not repeated for the one-condition correction, per correction bounds; L7 records the complete 391-pass suite immediately before it. The bulk client docstring now accurately says author/artist relationships are included. A final native assessment remains to be captured against this exact task document and candidate; no review will be started.

### L11 — Terminal read-only assessment
After L10 and all documentation/code changes, selectorless native STATUS supplied inventory digest `sha256:be8f0f1119880b09f89f94e8aa60d6eaefc5a44d7768fd3d64d9822bcb16a679`; read-only `review assess` selected the intended untracked task document with that exact digest. Result: `risk: medium`, `review_due: false`, `review_due_reason: under_budget`, `changed_paths: 12`, `changed_lines: 967`, reason `executable_change` at `AGENTS.md`. No `next_transition` was offered by assessment; no START, review lineage or consent prompt occurred. Per user instruction, stop before review.
