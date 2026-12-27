# INK-297 — MangaDex Statistics, Ratings & Popularity (WU2)
Branch: `feat/297-mangadex-statistics` · Delivery: one coherent local candidate, no commit · Runner: `pytest`
Scope: native MangaDex statistics model/mapping, bulk collections and individual detail enrichment; no schema migration, provider additions, remote operations, or frontend changes.

## Specs

### S1 — Preserve and expose native statistics
Authorized scope: Manga model, MangaDex statistics client, mapping/service/cache/API paths, hermetic tests and this task document. Add `ratingAverage: float | None = None`, `ratingBayesian: float | None = None`, `ratingVotes: int | None = None`, and `follows: int | None = None`. These fields represent MangaDex-native statistics only. Preserve WU1 and legacy field types. Validate finite ratings within MangaDex's documented 1–10 range; reject booleans, invalid strings, NaN, infinities, and out-of-range values. Follows is a non-negative integer, not bool. Preserve zero as distinct from missing. Compute votes only from a complete, valid 1–10 distribution; malformed/partial/missing distribution gives null. Do not treat Bayesian-only rating as average.
Checks: synthetic One Piece Kids and Death Note fixtures; absent/null/zero/invalid values and distributions; HTTP/OpenAPI and legacy serialization.

### S2 — Backward compatibility, cache and request shape
Keep `score` preferring valid Bayesian then valid average. Keep legacy `popularity` and `favorites` as follows aliases when known; do not fabricate zero, rank, or members. Unknown upstream values must not erase previously valid statistics. MangaDex canonical fields cannot be overwritten by optional Jikan enrichment. Use bulk statistics for collections and one individual statistics request for uncached details; no per-item fan-out. A bulk result without distributions must not prevent a later detailed result, and incomplete data must not replace complete cached data. Preserve resilience, timeout, rate limiting, cursors, order, pagination, age gating, authentication, privacy and library compatibility. No DB changes or external calls in tests.
Checks: bulk one-call tests, detail one-call tests, cache cold/hot and collection-to-detail transition, error isolation, ordering/cursors/pagination and access regressions.

### S3 — Evidence and scope boundaries
Use existing verified audit artifacts without modifying them or reissuing HTTP requests. Confirm upstream contract semantics before deriving `ratingVotes`; if not verifiable, leave it null and document that. Do not reactivate Jikan or implement WU3/providers. Run repository gates: Ruff check and format check, Mypy, full pytest coverage gate (minimum 75%), and `git diff --check`. Evaluate effective RDD after final candidate; never invent consent or alter RDD state. No commit, push, MR, merge, deployment, Jira, Notion, DB, frontend, CI/config/dependency, or PROD changes.

## Tasks
- T1 (S1-S3) — inline — partial (S1/S2 verified; S3's native RDD inventory selection is blocked) — Risk: item 3 (legacy response values for missing follows change from fabricated zero to null); commit: none.

## Log
### L1 — User request (verbatim)
Implementa INK-297 / GitLab #59 — WU2: MangaDex Statistics, Ratings & Popularity en Inkscroller_backend.

## Workflow obligatorio

Usa el flujo ODD nativo de Gentle AI 5.4.0 y gentle-orchestrator disponible en el entorno. OpenCode 1.18.35. No uses SDD ni inventes comandos, agentes o capacidades. Consulta AGENTS.md y las instrucciones efectivas del repositorio.

Agrupa exploración interna, especificación, implementación test-first, integración, validación y evaluación RDD en una única sesión eficiente. Evita repetir auditorías ya realizadas y delegaciones redundantes.

## Baseline

- Rama: feat/297-mangadex-statistics
- HEAD inicial: 947e9b126bb72ea3764a684ba1d9a187c322db4f
- Worktree inicialmente limpio.
- WU1 INK-296 cerrada.
- Baseline CI: 392 tests, cobertura 85.49%.
- No modificar develop ni la rama de INK-296.

## Evidencias existentes

Auditoría bulk:
`/tmp/ink-297-wu2-audit.7moIGgZD`

Auditoría individual:
`/tmp/ink-297-wu2-audit.7moIGgZD/single-statistics.6Zp1m9xa`

Verifica ambos SHA256SUMS. No modifiques las evidencias originales ni repitas las peticiones HTTP.

Resultados confirmados:

- Bulk /statistics/manga: seis registros, una petición, average, bayesian y follows disponibles; distribución ausente.
- Individual /statistics/manga/{uuid}: distribución completa con claves 1–10.
- One Piece Kids: average=null, bayesian=8.04959183829508, follows=20, distribución con suma 0.
- Death Note: average=8.9491, bayesian=8.912837140611414, follows=15717, distribución con suma 2827.

## Objetivo funcional

Añadir al modelo Manga:

- ratingAverage: float | None = None
- ratingBayesian: float | None = None
- ratingVotes: int | None = None
- follows: int | None = None

Los campos nuevos representan exclusivamente estadísticas nativas de MangaDex.

Conservar todos los campos de WU1 y los tipos de los campos legados.

## Normalización

- Validar puntuaciones finitas dentro del rango documentado.
- Rechazar booleanos, strings no válidos, NaN, infinitos y valores fuera de rango.
- Validar follows como entero no negativo, sin aceptar booleanos.
- Distinguir cero real de ausencia.
- No fabricar puntuaciones, seguidores ni votos.
- ratingVotes representa la suma de los recuentos de una distribución completa y válida. Confirmar su semántica en el contrato upstream disponible; si no es verificable, documentarlo y mantener null.
- Distribución ausente, parcial o malformada: ratingVotes=null.
- No interpretar una puntuación bayesiana sin votos como media de valoraciones.

## Retrocompatibilidad

- score conserva preferencia por bayesiana válida y fallback a media válida.
- popularity y favorites conservan temporalmente el alias legado de follows cuando sea conocido.
- No fabricar cero cuando follows esté ausente.
- No inventar rank ni members.
- No sobrescribir estadísticas legítimas previamente persistidas o procedentes de otros providers con datos desconocidos.
- Documentar cualquier cambio observable en valores legados.
- No reactivar Jikan.
- Los campos canónicos MangaDex no pueden ser sobrescritos por enriquecimiento Jikan.

## Transporte e integración

Audita los consumidores existentes de apply_statistics y get_statistics.

Mantén bulk para búsqueda, listado, union scan y demás colecciones. No introducir N+1.

Añade soporte para estadísticas individuales en detalle, sustituyendo la consulta bulk de un único ID donde corresponda. Conserva las garantías de resiliencia, timeouts, rate limiting y degradación no bloqueante.

Inspecciona la caché real antes de decidir cambios. Evita que una respuesta bulk sin distribución impida obtener votos posteriormente en detalle, y que un resultado incompleto sobrescriba estadísticas completas válidas.

Preserva cursores, ordenación, paginación, límites y estabilidad. No simules ranking global reordenando páginas individuales.

Mantén age-gating, autenticación, privacidad y compatibilidad de biblioteca. No añadir columnas, migraciones ni consultas por ítem.

## Tests herméticos

Usa fixtures sintéticas representativas de las evidencias verificadas.

Cubrir:

- One Piece Kids: cero votos, average null, bayesiana válida.
- Death Note: distribución completa con 2827 votos.
- Bulk sin distribución.
- Valores ausentes, null, cero y tipos incorrectos.
- Distribuciones incompletas, negativas o malformadas.
- NaN, infinitos y booleanos.
- Fallos upstream y aislamiento por registro.
- Una petición bulk por lote.
- Una petición de estadísticas individual por detalle no cacheado, sin fan-out.
- Caché fría/caliente y transición colección a detalle.
- Orden popular/rating, empates, cursores y paginación.
- HTTP/OpenAPI y compatibilidad de campos anteriores.
- Biblioteca, enriquecimiento opcional y controles de acceso.
- Regresión completa de WU1.

## Documentación y RDD

Crear `odd/tasks/ink-297-mangadex-statistics.md` conforme al workflow real del repositorio.

Registrar decisiones, evidencia, contratos, alcance, pruebas, limitaciones, compatibilidad y evaluación RDD efectiva.

No inventar aprobaciones RDD ni alterar su estado interno para superar controles. Si requiere consentimiento, detenerse y reportarlo.

## Quality gates

Ejecutar desde el entorno virtual existente:

- ruff check app/ main.py tests/
- ruff format --check app/ main.py tests/
- mypy app/ main.py
- pytest --cov=app --cov-report=term-missing tests/
- git diff --check

Cobertura mínima: 75%. Evitar regresiones respecto al baseline y explicar cualquier descenso.

## Restricciones

No modificar frontend, Android, Flutter, infraestructura, CI/CD, dependencias, configuración, DB, Coolify ni PROD.

No implementar WU3 ni proveedores externos.

No realizar peticiones reales durante tests.

No commit, push, MR, merge ni despliegue. No modificar Jira ni Notion.

No realizar refactors ajenos al alcance.

## Entrega

Dejar candidato local sin commit y presentar:

1. Resultado funcional y decisiones adoptadas.
2. Archivos modificados y diff stat.
3. Tests nuevos y resultados completos de quality gates.
4. Garantías de compatibilidad y número de peticiones.
5. Resultado efectivo ODD/RDD.
6. Limitaciones y riesgos pendientes.
7. Estado Git y confirmación de que no hubo operaciones remotas ni cambios en PROD.

Si aparece un bloqueo real de arquitectura, contrato o seguridad, no ampliar unilateralmente el alcance. Reportarlo con evidencia.

### L2 — Baseline, audit checksum and upstream contract
The expected branch and HEAD match exactly and the worktree was clean. SHA256SUMS in both provided audit directories passed for all listed files; evidence was read-only and no HTTP was repeated. Official MangaDex API docs (Context7 `/websites/api_mangadex`, GET `/statistics/manga` and `/statistics/manga/{uuid}`) show rating average/bayesian and a rating distribution keyed 1–10; distribution values are rating counts, making their complete valid sum the vote count. The official docs also describe Bayesian smoothing separately, so a bayesian value does not imply an average or votes.

### L3 — Existing flow and effective RDD
WU1 mapper initializes score/rank/popularity/members/favorites as null; existing `apply_statistics` maps bayesian or average to score and follows to popularity/favorites. Collections use bulk `get_statistics`; union scan postpones bulk stats until the requested page. Detail uses `get_by_id` and caches base Manga records, so current detail cache can retain an incomplete bulk response. RDD global mode is on. Initial assess on the unchanged, clean candidate returned unassessable/high-risk because there were no pending changes; final candidate must be assessed after implementation. No review or consent initiated.

### L4 — Test-first implementation and functional gates
RED: the new hermetic statistics tests failed against the baseline (20 failures, 2 passed); failures covered absent canonical fields, unsafe `score` boolean fallback, invalid distributions/follows, and detail using the bulk endpoint. GREEN: focal regression command `venv/bin/python -m pytest -q tests/services/test_manga_statistics.py tests/sources/test_mangadex_client.py tests/services/test_manga_service.py tests/services/test_manga_mapper.py tests/api/test_routes_smoke.py` passed (151 passed, 1 existing pytest config warning, 31 subtests). Full suite passed: 406 passed, 4 existing warnings, 85.68% coverage (baseline 85.49%, minimum 75%). `ruff check app/ main.py tests/` passed; `ruff format --check app/ main.py tests/` passed (68 files). `venv/bin/mypy app/ main.py` first found one unreachable defensive branch due to a too-narrow helper annotation; the helper now accepts `object`, and Mypy passed for all 36 source files. A post-correction focused rerun passed: 123 passed, 1 existing warning, 31 subtests. `git diff --check` passed before the task-log update.

Implementation: Manga now exposes the four optional native fields. Mapper accepts only finite numeric 1–10 ratings, non-boolean non-negative integer follows, and an exact 1–10 distribution with non-boolean non-negative integer counts. It sums valid distribution counts (Death Note fixture 2827; One Piece Kids fixture 0), keeps absent/invalid data unknown and retains prior valid values. Legacy `score` remains Bayesian-first then average; the observable correction is that missing/invalid `follows` no longer fabricates legacy zero aliases. Detail now uses one rate-limited/retried `/statistics/manga/{uuid}` request; collections retain one batch `/statistics/manga` request. A cold detail makes one manga metadata plus one individual stats request; a warm detail is served from cache without either. Canonical fields are excluded from optional Jikan enrichment. No ranking, DB, access-control or provider changes.

The focused tests also verify model serialization/JSON schema exposure, optional Jikan isolation, malformed per-record isolation, collection-to-detail distribution recovery, and cold/hot detail cache behavior. Existing WU1 regressions passed in the full suite. Final `git diff --check` and RDD assessment remain pending.

### L5 — Independent verification and HTTP/OpenAPI probe
The required independent verifier returned S1 unmet only because no HTTP response-model serialization probe existed; S2 was met from diff and logged tests; S3 was unmet because final candidate gates/RDD were pending. Following its exact blocker, added a hermetic `FastAPI` route using the application `Manga` response model, asserted HTTP 200 and preservation of canonical plus legacy fields, and asserted the generated OpenAPI schema contains the new field. Targeted HTTP probe passed (1 passed, 1 existing pytest config warning). Its workspace read-only check reported HEAD still at the baseline and no unrelated paths. The verifier did not rerun broad suite or RDD. No remote activity.

### L6 — Final functional gates after HTTP probe
Final candidate gates: `ruff check app/ main.py tests/` PASS; `ruff format --check app/ main.py tests/` PASS (68 files); `venv/bin/mypy app/ main.py` PASS (36 source files); `venv/bin/python -m pytest --cov=app --cov-report=term-missing tests/` PASS (407 passed, 4 existing warnings, 85.68% coverage; baseline 85.49%, minimum 75%); `git diff --check` passed before this log update. Warnings remain the existing unknown `asyncio_mode` pytest option and Pydantic `__fields_set__` deprecation. Independent verifier recheck of the HTTP blocker and native final RDD assessment remain pending.

### L7 — Independent recheck and effective RDD terminal state
The verifier rechecked only its HTTP/OpenAPI blocker in an isolated scratch copy: the exact response-model test passed (1 passed, 1 existing config warning), and generated OpenAPI included all four canonical fields. S1 and S2 are met. The verifier did not rerun broad checks or start RDD.

RDD mode remains on (global). The first final `review status` invocation was rejected as `invalid_request` because lens flags were attached before the native transition offered START; the corrected selectorless v2 STATUS was run exactly as the returned failure instructed. STATUS returned `applicability: unrelated` and `next_transition.kind: collect`, reason `intended_untracked_selection_required`, with an exact `external.select_intended_untracked` capture operation and eligible paths `odd/tasks/ink-297-mangadex-statistics.md` and `tests/services/test_manga_statistics.py`, bound to inventory `sha256:25b7c26abed581c445c6903aa1241af05b2c96faed6c399c4930ed7d2696fb9e`. No tool for that capture operation is available in this runtime. No inventory selection was fabricated; no assess with hand-built selection flags, START, consent, reviewer, lineage or authority was run. S3 remains partial solely because native inventory selection/final assessment could not be completed. This is not a review approval or consent decision.

### L8 — Independent numeric overflow correction

Independent terminal inspection reproduced an OverflowError when
converting an extremely large integer rating to float. A focused
regression test reproduced the failure before correction.

The mapper now rejects failed numeric conversions without losing
other valid statistics from the same upstream record. Focused
regression tests and static checks passed.

This correction remains within S1 defensive normalization. Final
full-suite verification and effective RDD assessment are pending.
No review consent or approval has been granted.
