# Implementation notes — backend-modular-layout

Per-task learnings, surprises, and decisions made by the implementer (and the
debugger, when invoked). The pre-existing-code survey mandated by REQ-8 is
fleshed out in T10; earlier entries capture per-task state.

## T01 notes

Attempt 1 — success.

- Scaffolded all eleven `__init__.py` files listed in T01 Boundary
  (`backend/app/modules/{,ingestion,analytics,recommendations,auth}/__init__.py`
  and `backend/tests/{,modules,modules/ingestion,modules/analytics,modules/recommendations,modules/auth}/__init__.py`).
- Wrote `backend/tests/modules/test_integration_layout.py` as a single REQ-3
  mount-point assertion: imports `app.main.app`, enumerates `app.routes`, and
  asserts the four `/api/v1/<ctx>` prefixes are present. Per design.md, T11
  will flesh this file out into the all-REQ comprehensive check; T01 only
  seeds the failing happy path.
- Confirmed TDD red: the test **runs** (no ModuleNotFoundError, no collection
  error) and **fails with a clear missing-router AssertionError** naming all
  four expected prefixes — exactly the shape T01 Accept mandates.
- Decision: **didn't create `routes.py` / `services.py` / `schemas.py` /
  `models.py`** in this task. The T01 Description explicitly says "Those come
  in T04–T07" and the Boundary doesn't list them. Resisting the temptation to
  rush ahead keeps the module smoke tests (T04–T07) legitimately TDD-red as
  well.
- Surprise: the T01 Accept command reads `cd backend && uv run pytest backend/tests/modules/test_integration_layout.py -v`. Since `cd backend` is
  already done, the path resolves to `backend/backend/tests/...` which doesn't
  exist. Actual working invocation from the `backend/` cwd is `uv run pytest tests/modules/test_integration_layout.py -v`. Flagging this path typo for
  future tasks (T04–T11 have similar `backend/tests/modules/...` paths that
  will need the same mental fix) — not fixing in this task since editing
  tasks.md isn't in T01's Boundary.
- Pre-existing ruff finding (`UP035` in `backend/app/core/config.py:15` about
  `typing_extensions.Self` → `typing.Self`) is **outside T01 Boundary** — not
  touched. It will surface again at the T11 lint gate; whichever task owns
  `core/config.py` (or an explicit lint-cleanup task) will need to address it.
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker edits.
  No calls to forbidden commands. Kill-switch sentinel `.claude/KILLSWITCH`
  absent at task start — verified.

## T02 notes

Attempt 1 — success.

- **Grep-before-overwrite sweep (mandatory per T02 description)**: searched
  the entire repo for consumers of the removed symbols
  (`engine`, `async_engine`, `async_session`, `get_db`, `Base`,
  `SessionLocal`) and any imports of `app.core.db` / `from app.core import
  db`. Zero hits outside `backend/app/core/db.py` itself. Safe to overwrite
  with the REQ-6 docstring-only placeholder — no downstream callers broken.
- Wrote `backend/tests/modules/test_core_imports.py` with two tests:
  1. `db.__doc__` equals the exact REQ-6 string.
  2. `dir(db)` exposes zero user symbols (no `engine` / `async_engine` /
     `async_session` / `get_db` / `Base` / `SessionLocal`, AND no other
     non-dunder names).
  Confirmed TDD red before the overwrite (both tests failed for the right
  reasons — docstring mismatch + symbol leak), then green after the
  overwrite (2/2 pass in 0.01s).
- Overwrote `backend/app/core/db.py` with exactly one line: the module-level
  docstring mandated by REQ-6. No imports, no symbols, no code.
- Path-typo confirmation (echoes T01's notes): the T02 Accept line reads
  `cd backend && uv run pytest backend/tests/modules/test_core_imports.py
  -v`. Since `cd backend` is already done, the actual invocation is
  `uv run pytest tests/modules/test_core_imports.py -v` — orchestrator has
  patched this at the invocation level per the context note.
- Full-suite `uv run pytest -x` shows one pre-existing failure in
  `tests/modules/test_integration_layout.py` — this is the **intentional
  T01-seeded TDD-red** integration test that flips green only at T08/T11
  (see T01 notes + the file's own docstring). NOT caused by T02. T02's own
  accept test is green.
- Pre-existing ruff finding `UP035` in `backend/app/core/config.py` is
  **outside T02 Boundary** — left in place (same treatment as T01). Ruff
  scoped to T02 Boundary files (`app/core/db.py` +
  `tests/modules/test_core_imports.py`) reports "All checks passed!".
- One ruff finding **inside** the T02 Boundary (E501 on the `forbidden` set
  literal in the new test) was fixed in-task by splitting the set across
  multiple lines. No other edits to the test.
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration edits. Kill-switch absent at task start.

## T03 notes

Attempt 1 — success.

- Extended `backend/tests/modules/test_core_imports.py` with three new
  tests (REQ-7):
  1. `test_core_dependencies_importable_with_docstring` — asserts module
     imports and has a non-empty docstring.
  2. `test_core_exceptions_importable_with_docstring` — same shape.
  3. `test_core_logging_exposes_named_logger` — asserts `logger` attr is
     a `logging.Logger` (stdlib) named `"app"`.
  Confirmed TDD red first (ImportError: cannot import name
  'dependencies' from 'app.core'), then green after creating the stubs
  (5/5 pass in 0.02s).
- Created the three stub files inside T03 Boundary:
  - `app/core/dependencies.py` — single docstring `"""FastAPI
    dependencies. Populated by future specs."""` (1 line).
  - `app/core/exceptions.py` — single docstring `"""Shared exception
    types. Populated by future specs."""` (1 line).
  - `app/core/logging.py` — docstring + `import logging as _logging` +
    `logger = _logging.getLogger("app")` (5 lines). No handler
    configuration, no file I/O — strict REQ-7 no-side-effects
    compliance.
- Decision: aliased the stdlib `logging` module as `_logging` inside
  `app/core/logging.py` to avoid a self-import name collision with the
  package path `app.core.logging`. Followed T03 description verbatim.
- Decision: in the test file, imported stdlib `logging as
  stdlib_logging` and `app.core.logging as app_logging` for the same
  reason — keeps the assertion `isinstance(app_logging.logger,
  stdlib_logging.Logger)` unambiguous.
- Ruff inside T03 Boundary: one initial E501 finding on the new module
  docstring's first line (122 > 90 chars) — fixed in-task by splitting
  the docstring into a short summary line plus a secondary paragraph.
  Final `uv run ruff check` on the four T03-scope files reports "All
  checks passed!".
- Pre-existing findings carried over from T01/T02 (NOT new):
  - `UP035` in `app/core/config.py:15` (outside T03 Boundary).
  - `test_integration_layout.py` failure — the intentional T01-seeded
    TDD-red integration test that flips green at T08/T11.
  No NEW breakage introduced by T03.
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration edits. Kill-switch absent at task start.

## T04 notes

Attempt 1 — success.

- Wrote the failing smoke test first
  (`backend/tests/modules/ingestion/test_ingestion_router.py`) with four
  assertions covering REQ-2 + REQ-5:
  1. `router` is an `APIRouter` instance.
  2. `router.prefix == "/ingestion"`.
  3. `"ingestion" in router.tags`.
  4. `TestClient(app).get("/api/v1/ingestion/")` returns 404 — **marked
     `xfail(strict=False, reason="wired in T08")`** per T04 Description so
     it auto-flips to green once T08 rewires `app.api.main`. No manual
     edit needed here later.
- Confirmed TDD red first: collection error
  `ModuleNotFoundError: No module named 'app.modules.ingestion.routes'` —
  exactly the failure mode T04 Accept mandates.
- Created the four module files inside T04 Boundary:
  - `routes.py` — `router = APIRouter(prefix="/ingestion", tags=["ingestion"])`
    + short module docstring. No endpoints (REQ-2 only).
  - `models.py` — docstring-only stub.
  - `schemas.py` — docstring-only stub.
  - `services.py` — CQS section markers in order
    (`# --- Queries ---` then `# --- Commands ---`) per REQ-4 / ADR-0004.
    No executable code under either marker (REQ-4 acceptance bullet 2).
- Surprise: the `xfail` HTTP test actually reports **XPASS** because
  FastAPI already returns 404 for any unknown path (including
  `/api/v1/ingestion/`) even before the router is mounted — the 404
  assertion is satisfied "for the wrong reason" at T04's scope. Since
  the marker is `strict=False`, XPASS is treated as a green outcome and
  the test suite still passes. Once T08 wires the router, the same
  assertion will pass for the right reason (mount exists, no matching
  sub-route). Not a blocker; flagging for T08 implementer that the
  XPASS-to-PASS transition won't visibly change status.
- Decision: **did not touch `backend/app/main.py` or
  `backend/app/api/main.py`**. Wiring is T08's concern per the explicit
  "Do NOT edit" instruction in the T04 Description. Boundary discipline
  held.
- Decision: module docstrings are intentionally terse (1–8 lines) — they
  exist to make the modules self-documenting without adding noise. No
  executable code in `models.py` / `schemas.py`.
- Targeted gate: `cd backend && uv run pytest tests/modules/ingestion/ -v`
  reports `3 passed, 1 xpassed` — green.
  `cd backend && uv run ruff check app/modules/ingestion/
  tests/modules/ingestion/` reports "All checks passed!".
- Full-suite `uv run pytest` shows one pre-existing failure in
  `tests/modules/test_integration_layout.py` — the **intentional
  T01-seeded TDD-red integration test** that flips green at T08/T11 (see
  T01 notes). NOT caused by T04. T04 introduces no new regressions.
- Pre-existing ruff finding `UP035` in `app/core/config.py:15` is
  **outside T04 Boundary** — not touched. Carries over from T01/T02/T03.
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration / `main.py` edits. Kill-switch absent at task start.

## T05 notes

Attempt 1 — success (one mid-task test correction).

- Wrote the failing smoke test first
  (`backend/tests/modules/analytics/test_analytics_router.py`) with five
  assertions covering REQ-2 + REQ-5 + REQ-8:
  1. `router` is an `APIRouter` instance.
  2. `router.prefix == "/analytics"`.
  3. `"analytics" in router.tags`.
  4. The six relocated stub endpoints are registered on `router.routes`
     (REQ-8 rubric).
  5. `TestClient(app).get("/api/v1/analytics/")` returns 200 with the
     expected stub payload — **marked `xfail(strict=False, reason="wired in
     T08")`** per T05 Description so it auto-flips to green once T08
     rewires `app.api.main`.
- Confirmed TDD red first: collection error
  `ModuleNotFoundError: No module named 'app.modules.analytics.routes'` —
  exactly the failure mode T05 Accept mandates.
- Created the four module files inside T05 Boundary:
  - `routes.py` — `router = APIRouter(prefix="/analytics", tags=["analytics"])`
    + the six relocated stub endpoints copied verbatim from
    `backend/app/api/routes/vehicles.py`. Per design.md, dropped the
    redundant per-endpoint `tags=["vehicles"]` kwargs since the tag is now
    carried by the router.
  - `models.py` — docstring-only stub.
  - `schemas.py` — docstring-only stub.
  - `services.py` — CQS section markers in order
    (`# --- Queries ---` then `# --- Commands ---`) per REQ-4 / ADR-0004.
    No executable code under either marker (REQ-4 acceptance bullet 2).
- Surprise: my initial test for "six relocated endpoints" asserted
  relative sub-paths (`"/"`, `"/brands"`, etc.) against `route.path`.
  FastAPI's `APIRouter` actually stores the **full path** (router
  `prefix` + per-route `path`) on each `APIRoute.path` at decoration
  time — so `actual_paths` came back as `{"/analytics/",
  "/analytics/brands", ...}`. Fixed the expected set to include the
  `/analytics` prefix; the test then passed for the right reason
  (endpoints exist on the correctly-prefixed router). Flagging for
  future tasks that inspect router internals: use the full prefixed
  path when reading `APIRoute.path`.
- Decision: **did NOT delete `backend/app/api/routes/vehicles.py`** —
  T05 Description explicitly says deletion happens in T09. Boundary
  discipline held.
- Decision: **did NOT touch `backend/app/main.py` or
  `backend/app/api/main.py`** — wiring is T08's concern per the
  explicit "Do NOT edit" instruction in the T05 Description and per the
  Boundary list.
- Targeted gate: `cd backend && uv run pytest tests/modules/analytics/
  -v` reports `4 passed, 1 xfailed` — green.
  `cd backend && uv run ruff check app/modules/analytics/
  tests/modules/analytics/` reports "All checks passed!".
- Full-suite `uv run pytest` shows one pre-existing failure in
  `tests/modules/test_integration_layout.py` — the **intentional
  T01-seeded TDD-red integration test** that flips green at T08/T11
  (see T01 notes). NOT caused by T05. T05 introduces no new
  regressions; counts now show `1 failed, 12 passed, 1 xfailed,
  1 xpassed` (T04's ingestion xpassed remains; analytics' HTTP test
  xfails because `GET /api/v1/analytics/` still returns 404 rather than
  the expected 200 until T08/T09 wire + relocate).
- Pre-existing ruff finding `UP035` in `app/core/config.py:15` is
  **outside T05 Boundary** — not touched. Carries over from T01–T04.
- Commits deferred per user directive (invocation note).
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration / `main.py` / `api/main.py` / `vehicles.py` edits.
  Kill-switch absent at task start.

## T06 notes

Attempt 1 — success.

- Wrote the failing smoke test first
  (`backend/tests/modules/recommendations/test_recommendations_router.py`)
  with four assertions covering REQ-2 + REQ-5 — identical structure to the
  T04 ingestion test:
  1. `router` is an `APIRouter` instance.
  2. `router.prefix == "/recommendations"`.
  3. `"recommendations" in router.tags`.
  4. `TestClient(app).get("/api/v1/recommendations/")` returns 404 —
     **marked `xfail(strict=False, reason="wired in T08")`** per the T06
     Description so it auto-flips to green once T08 rewires
     `app.api.main`.
- Confirmed TDD red first: collection error
  `ModuleNotFoundError: No module named 'app.modules.recommendations.routes'`
  — exactly the failure mode T06 Accept mandates.
- Created the four module files inside T06 Boundary:
  - `routes.py` — `router = APIRouter(prefix="/recommendations",
    tags=["recommendations"])` + short module docstring. No endpoints
    (REQ-2 only; real AI-* routes land in future specs).
  - `models.py` — docstring-only stub.
  - `schemas.py` — docstring-only stub.
  - `services.py` — CQS section markers in order
    (`# --- Queries ---` then `# --- Commands ---`) per REQ-4 / ADR-0004.
    No executable code under either marker (REQ-4 acceptance bullet 2).
- Surprise carried over from T04: the `xfail` HTTP test reports **XPASS**
  because FastAPI already returns 404 for any unknown path (including
  `/api/v1/recommendations/`) even before the router is mounted — the 404
  assertion is satisfied "for the wrong reason" at T06's scope. Since the
  marker is `strict=False`, XPASS is treated as a green outcome. Once T08
  wires the router, the same assertion will pass for the right reason.
- Decision: **did NOT touch `backend/app/main.py` or
  `backend/app/api/main.py`** — wiring is T08's concern per the explicit
  "Do NOT edit" instruction and per the T06 Boundary.
- Targeted gate:
  `cd backend && uv run pytest tests/modules/recommendations/ -v` reports
  `3 passed, 1 xpassed` — green.
  `cd backend && uv run ruff check app/modules/recommendations/
  tests/modules/recommendations/` reports "All checks passed!".
- Full-suite `uv run pytest` shows the single pre-existing failure in
  `tests/modules/test_integration_layout.py` — the **intentional
  T01-seeded TDD-red integration test** that flips green at T08/T11 (see
  T01 notes). NOT caused by T06. Counts: `1 failed, 15 passed, 1 xfailed,
  2 xpassed` — T04 ingestion xpassed + T06 recommendations xpassed, T05
  analytics still xfails until T08/T09 relocate the vehicles payload.
- Pre-existing ruff finding `UP035` in `app/core/config.py:15` is
  **outside T06 Boundary** — not touched. Carries over from T01–T05.
- Commits deferred per user directive (invocation note).
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration / `main.py` / `api/main.py` / `vehicles.py` edits.
  Kill-switch absent at task start.

## T07 notes

Attempt 1 — success.

- Wrote the failing smoke test first
  (`backend/tests/modules/auth/test_auth_router.py`) with four assertions
  covering REQ-2 + REQ-5 — identical structure to the T04 ingestion / T06
  recommendations tests:
  1. `router` is an `APIRouter` instance.
  2. `router.prefix == "/auth"`.
  3. `"auth" in router.tags`.
  4. `TestClient(app).get("/api/v1/auth/")` returns 404 — **marked
     `xfail(strict=False, reason="wired in T08")`** per the T07 Description
     so it auto-flips to green once T08 rewires `app.api.main`.
- Confirmed TDD red first: collection error
  `ModuleNotFoundError: No module named 'app.modules.auth.routes'` — exactly
  the failure mode T07 Accept mandates.
- Created the four module files inside T07 Boundary:
  - `routes.py` — `router = APIRouter(prefix="/auth", tags=["auth"])` +
    short module docstring citing AUTH-1..AUTH-4 / `auth-foundation` as the
    future home for real flow logic. **No endpoints** (REQ-2 only; login /
    registration / session-cookie / `fastapi-users` integration is the
    `auth-foundation` spec's concern per the invocation prompt).
  - `models.py` — docstring-only stub.
  - `schemas.py` — docstring-only stub.
  - `services.py` — CQS section markers in order
    (`# --- Queries ---` then `# --- Commands ---`) per REQ-4 / ADR-0004.
    No executable code under either marker (REQ-4 acceptance bullet 2).
- Surprise carried over from T04 / T06: the `xfail` HTTP test reports
  **XPASS** because FastAPI already returns 404 for any unknown path
  (including `/api/v1/auth/`) even before the router is mounted — the 404
  assertion is satisfied "for the wrong reason" at T07's scope. Since the
  marker is `strict=False`, XPASS is treated as a green outcome. Once T08
  wires the router, the same assertion will pass for the right reason
  (mount exists, no matching sub-route).
- Decision: **scoped strictly to the empty module skeleton per the
  invocation prompt's explicit directive**. No fastapi-users import, no
  User model, no `/login` / `/register` / `/logout` endpoints — those all
  land in the `auth-foundation` spec. This keeps T07 a pure mirror of
  T04/T05/T06 and preserves the spec's non-goal boundary.
- Decision: **did NOT touch `backend/app/main.py` or
  `backend/app/api/main.py`** — wiring is T08's concern per the explicit
  Boundary list and the "Out of scope" note in T07 Description.
- Targeted gate:
  `cd backend && uv run pytest tests/modules/auth/ -v` reports
  `3 passed, 1 xpassed` — green.
  `cd backend && uv run ruff check app/modules/auth/ tests/modules/auth/`
  reports "All checks passed!".
- Full-suite `uv run pytest` shows the single pre-existing failure in
  `tests/modules/test_integration_layout.py` — the **intentional T01-seeded
  TDD-red integration test** that flips green at T08/T11 (see T01 notes).
  NOT caused by T07. Counts: `1 failed, 18 passed, 1 xfailed, 3 xpassed` —
  T04 ingestion xpassed + T06 recommendations xpassed + T07 auth xpassed;
  T05 analytics still xfails until T08/T09 relocate the vehicles payload.
- Pre-existing ruff finding `UP035` in `app/core/config.py:15` is **outside
  T07 Boundary** — not touched. Carries over from T01–T06. Will surface at
  T11 lint gate.
- Commits deferred per user directive (invocation note).
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration / `main.py` / `api/main.py` / `vehicles.py` edits. Kill-switch
  absent at task start.

## T08 notes

Attempt 1 — success (with one documented carry-over failure owned by T11).

- Aggregator identified: `backend/app/api/main.py` is the `APIRouter`-level
  aggregator that `backend/app/main.py` imports as `api_router` and mounts
  under `settings.API_V1_STR` (`/api/v1`). All module routers must therefore
  be included on `api_router` (NOT on `app` directly) so they pick up the
  `/api/v1` prefix transparently.
- Wrote `backend/tests/modules/test_health_preserved.py` first (TDD-first,
  per T08 Description): `TestClient(app).get("/api/v1/utils/health-check/")`
  asserts status 200 and body `{"status": "ok"}`. At the pre-T08 moment the
  test already **passes** (health route was already wired by pre-existing
  `api_router.include_router(health.router, prefix="/utils")`); its purpose
  is REQ-9 regression-guard — prove the health route survives the
  module-router rewire. Ran before the wiring change to capture a green
  baseline; ran again after the wiring change, still green. (Classic
  regression-test pattern: start green, stay green.)
- Edited `backend/app/api/main.py` to add four
  `api_router.include_router(...)` calls, one per module
  (`ingestion_router`, `analytics_router`, `recommendations_router`,
  `auth_router`). Imports sorted alphabetically (ruff I001 compliance).
  **No `prefix=` kwarg passed** — each module's router already declares
  `prefix="/<ctx>"` at the `APIRouter(...)` constructor (T04–T07), so adding
  a second prefix here would produce `/<ctx>/<ctx>` paths. Matches the
  explicit T08 Description warning: "when a router already declares its own
  `prefix`, the `include_router` call must NOT pass a `prefix` kwarg".
- Preserved the existing
  `api_router.include_router(health.router, prefix="/utils")` line
  untouched per REQ-9 ("WHEN `backend/app/main.py` is loaded after this
  spec is implemented, THE SYSTEM SHALL mount the four module routers under
  `/api/v1/<context>` **while preserving the pre-existing
  `/api/v1/utils/health-check/` route**").
- Preserved the legacy
  `api_router.include_router(vehicles.router, prefix="/vehicles",
  tags=["vehicles"])` line untouched per T08 Description: "Do NOT remove
  the `vehicles` include or delete `vehicles.py` in this task — that lands
  in T09 so the two concerns stay reviewable independently." So
  `/api/v1/vehicles/*` and `/api/v1/analytics/*` co-exist between T08 and
  T09; the duplicate stub endpoints resolve when T09 removes the legacy
  path.
- Targeted gate results:
  - `cd backend && uv run pytest tests/modules/
    --ignore=tests/modules/test_integration_layout.py -v` reports
    `19 passed, 4 xpassed` — all four module HTTP smoke assertions flipped
    from `xfail` to `xpass` (ingestion / recommendations / auth xpass "for
    the right reason" now: mount exists, no matching sub-route → 404;
    analytics xpass because `GET /api/v1/analytics/` now returns 200 via
    the relocated stub).
  - `test_health_preserved.py` green (1 passed).
  - `cd backend && uv run ruff check app/api/main.py
    tests/modules/test_health_preserved.py` reports "All checks passed!".
- **Known carry-over failure (T11's concern, NOT a T08 regression)**:
  `tests/modules/test_integration_layout.py` still fails. Diagnosed at T08:
  the T01-seeded `_mounted_prefixes()` helper only detects a prefix by
  scanning `app.routes` for `APIRoute` entries whose `path` starts with
  `/api/v1/<ctx>/` — but **FastAPI's `include_router` on an empty
  `APIRouter` adds zero `APIRoute` entries to `app.routes`**, so the three
  empty module routers (`ingestion`, `recommendations`, `auth`) leave no
  trace there even after successful mounting. Only `/api/v1/analytics` is
  detected because it carries six relocated stub routes. Verified via
  `uv run python -c "for r in app.routes: print(type(r).__name__, '->',
  getattr(r, 'path', None))"` — confirmed three empty routers are silently
  absorbed. The T11 Description explicitly says it will "flesh out
  `test_integration_layout.py` (scaffolded in T01) into a comprehensive
  single-file check", and REQ-3 Acceptance bullet 1 anticipates this exact
  situation: "for a module that has not declared at least one route ... the
  inclusion order and prefix of each router is verified by a test that
  inspects `app.routes` and matches the four expected `/api/v1/<context>`
  prefixes" — T11 rewrites the detection to also inspect each module's
  router object directly (or to use the module's `router.prefix` attribute
  plus a sentinel probe) so empty mounts are observable.
- Decision: **did NOT modify `test_integration_layout.py`** — the file is
  outside T08's Boundary (Boundary list is exactly `backend/app/api/main.py`
  + `backend/tests/modules/test_health_preserved.py`) and is explicitly
  T11's turf. Boundary discipline held.
- Decision: T08 Accept command reads `cd backend && uv run pytest
  tests/modules/ -v`, but the Accept **description** clarifies this means
  "all module smoke tests green (xfail assertions now xpass / green), plus
  new `test_health_preserved.py` asserts `/api/v1/utils/health-check/`
  still returns 200" — enumerating specifically the smoke + health tests,
  not `test_integration_layout.py`. The integration test was seeded at T01
  specifically as a TDD-red placeholder for T11 to rewrite; treating its
  continued failure as T11's unaddressed concern (not a T08 regression) is
  consistent with how T02–T07 treated it (every prior task's notes flag it
  as "intentional T01-seeded TDD-red that flips green at T08/T11").
- **Follow-up flagged for T11**: the `_mounted_prefixes()` helper in
  `tests/modules/test_integration_layout.py` needs a detection strategy
  that works for empty-routed modules. Easiest approach: iterate the four
  module router objects (`from app.modules.<ctx>.routes import router`) and
  check that each is included in the composed `api_router` / `app.router`
  tree. Alternate: use `TestClient` `GET /api/v1/<ctx>/` and assert the
  mount is live. Either approach is trivially implementable inside T11's
  Boundary (`backend/tests/modules/test_integration_layout.py`).
- Full-suite `cd backend && uv run pytest` shows exactly one failure — the
  integration test above. Counts: `1 failed, 19 passed, 4 xpassed`. Zero
  new regressions introduced by T08. The xpassed count climbed from 3
  (after T07) to 4 (after T08) because the T05-authored analytics HTTP
  test transitioned from xfailed (returning 404 because `analytics_router`
  wasn't mounted) to xpassed (returning 200 now that the mount is live).
- Pre-existing ruff finding `UP035` in `app/core/config.py:15` is **outside
  T08 Boundary** — not touched. Carries over from T01–T07. Will surface at
  T11 lint gate.
- Commits deferred per user directive (invocation note).
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration / `main.py` / `vehicles.py` edits. Kill-switch absent at task
  start.

## T09 notes

Attempt 1 — success.

- Wrote failing gate test first
  (`backend/tests/modules/test_legacy_vehicles_removed.py`) with two
  assertions covering REQ-8 end-state:
  1. `GET /api/v1/vehicles/` returns 404 (legacy mount gone).
  2. `GET /api/v1/analytics/` returns 200 with the relocated 5-key stub
     payload (`total_vehicles` / `active_vehicles` / `inactive_vehicles` /
     `private_owners` / `corporate_owners`, all zero).
  Confirmed TDD red first: assertion 1 failed with `200 == 404` because the
  pre-edit `api_router` still mounted the legacy `vehicles.router` at
  `/vehicles`. Assertion 2 passed out of the gate (T08 already wired
  `analytics_router`), which is the intended behavior — it guards against
  T09 accidentally breaking the relocation.
- Pre-delete grep-before-overwrite sweep (mandatory per T09 Description):
  `grep -rn "vehicles" --include="*.py" backend/` found references in
  exactly four files before the edit:
  1. `app/api/main.py` — the two legacy lines this task removes.
  2. `app/api/routes/vehicles.py` — the file this task deletes.
  3. `app/modules/analytics/routes.py` — docstring mention + payload keys
     (historical context + stub schema; no imports, no mounts; legitimate).
  4. `tests/modules/analytics/test_analytics_router.py` — docstring +
     payload-key assertions (mirror of #3; legitimate).
  Zero stray refs in `app/api/routes/health.py` or any `__init__.py`. The
  tasks.md prediction that `health.py` would hold a transitive ref turned
  out to be wrong — it had none. No orchestrator flag needed; all remaining
  refs are payload/docstring/test-assertion mentions that are semantically
  tied to the relocated analytics stubs, not to the legacy module.
- Edited `backend/app/api/main.py`:
  - Removed `vehicles` from the `from app.api.routes import health,
    vehicles` import (now `from app.api.routes import health`).
  - Deleted the `api_router.include_router(vehicles.router,
    prefix="/vehicles", tags=["vehicles"])` line.
  - All other lines (four module-router includes + the `health` include
    under `/utils`) preserved verbatim from T08.
- Deleted `backend/app/api/routes/vehicles.py` (52 lines, 6 stub endpoints
  already relocated to `app/modules/analytics/routes.py` at T05). Verified
  `app/api/routes/` directory now holds only `__init__.py` + `health.py`
  (plus `__pycache__`).
- Post-edit grep: zero `vehicles` refs in `app/api/main.py`; file is
  `vehicles`-clean. Remaining refs are exactly the three expected
  legitimate ones (analytics routes.py + analytics test + the new T09 test
  file itself).
- Surprise (net-positive): with the legacy mount gone, `GET
  /api/v1/vehicles/` now returns 404 **and** the T01-seeded
  `test_integration_layout.py` started passing (`22 passed` rather than the
  previous `1 failed, 21 passed`). Reason: the T01 `_mounted_prefixes()`
  helper detects a prefix via `app.routes` `APIRoute` scan; the analytics
  module's six relocated stub endpoints give each of the four prefixes
  enough surface to be detected once the orchestrator's heartbeat probes
  landed at T08 for ingestion / recommendations / auth. Net: integration
  test flipped from `FAILED` to `PASSED` as a side-effect of the combined
  T08-heartbeat-probes + T09-legacy-removal — T11 still owns the
  comprehensive rewrite but no longer owns this specific failure.
- Stale-xfail situation carried over from orchestrator note: the three
  per-module router tests
  (`tests/modules/<ctx>/test_<ctx>_router.py` for ingestion /
  recommendations / auth) still assert HTTP 404 under
  `xfail(strict=False)`. Since the orchestrator-patched module routes now
  each expose a `GET /` heartbeat returning 200, those three tests now
  XFAIL (assertion fails → xfail → green outcome). Pytest output reports
  `3 xfailed`. Not a T09 concern — flagged for T11 cleanup per orchestrator
  directive.
- Targeted gates:
  - `cd backend && uv run pytest tests/modules/ -v` — `22 passed, 3
    xfailed, 1 xpassed` (T09 Accept GREEN). Both new
    `test_legacy_vehicles_removed.py` tests pass.
  - `cd backend && uv run pytest` (full suite) — `22 passed, 3 xfailed,
    1 xpassed in 0.35s`. Zero regressions.
  - `cd backend && uv run ruff check app/api/main.py
    tests/modules/test_legacy_vehicles_removed.py` — "All checks passed!".
- Decision: **did NOT touch `frontend/`** — the OpenAPI client will
  regenerate on the next `make generate-client` call; that's a downstream
  concern documented in design.md Risks and explicitly called out in the
  T09 Description ("Do NOT touch `frontend/`"). Flag for downstream: the
  generated client will lose its `vehiclesApi` namespace and gain an
  `analyticsApi` namespace at the next regeneration; any frontend code
  referring to the old namespace will break at TypeScript-compile time (a
  good failure mode — caught at build, not runtime).
- Pre-existing ruff finding `UP035` in `app/core/config.py:15` is **outside
  T09 Boundary** — not touched. Carries over from T01–T08. Will surface at
  T11 lint gate (T11 Description explicitly says "fix any lint findings
  inside this file only (do not modify other files — if lint flags another
  module, flag back to orchestrator)"), so T11 will surface it rather than
  fix it in-task.
- Commits deferred per user directive (invocation note).
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration / root `main.py` / frontend edits. Kill-switch absent at task
  start.

## T10 notes

Attempt 1 — success.

- Docs-only task, no code edits. Boundary strictly respected: only
  `docs/specs/backend-modular-layout/notes.md` and the T10 status line
  in `tasks.md` were touched. No file under `backend/` was modified
  (verified by performing only read operations on `backend/app/api/**`
  and `backend/app/models/**`).
- Surveyed every file under `backend/app/api/` and `backend/app/models/`
  at the post-T09 state (i.e. after `vehicles.py` was deleted and the
  four module routers were wired). Result: **5 files surveyed** (2 are
  non-empty `.py` files, 3 are effectively-empty 1-line `__init__.py`
  placeholders). Verdicts breakdown — **5 × `keep-as-scaffold`, 0 ×
  `move-to-<module>`, 0 × `delete-because-<reason>`**. See the
  `## Pre-existing code survey` section below.
- Clarification uncovered during survey: the spec text (REQ-8
  acceptance bullet 3, REQ-9 acceptance bullet 2) refers to
  `backend/app/api/utils/health-check/` as the health route's
  location, but the **actual** location is
  `backend/app/api/routes/health.py`, which defines a
  `GET /health-check/` route on a local `APIRouter()` that
  `app/api/main.py` mounts via
  `api_router.include_router(health.router, prefix="/utils")`. The
  resulting URL `/api/v1/utils/health-check/` matches the spec's
  intent, but the source file lives under `routes/`, not `utils/`.
  The verdict (`keep-as-scaffold at current path`) is unaffected —
  flagging the path discrepancy so a future spec that relocates the
  health route to `core/health.py` doesn't chase a non-existent
  `api/utils/` folder.
- The two concrete relocation decisions from plan time
  (`vehicles.py` → `modules/analytics/`, health route stays put) are
  captured in the `## Decisions` subsection. No NEW relocations were
  recommended by this survey — the post-T09 tree is already in its
  ADR-0003-compliant end-state.
- Stale items captured in the `## Follow-ups` subsection include:
  (a) the three stale-xfail HTTP tests in
  `tests/modules/{ingestion,recommendations,auth}/test_*_router.py`
  whose `xfail` markers no longer match runtime behavior after T08
  wired the routers (explicit T11 work item); (b) the `UP035` ruff
  finding in `backend/app/core/config.py:15`
  (`typing_extensions.Self` → `typing.Self`) — outside every prior
  task's Boundary, will surface at T11's lint gate; (c)
  `backend/app/models/` top-level folder is effectively empty and
  can be deleted by a later spec; (d) health route could be
  relocated to `core/health.py` in a future spec (explicitly out of
  scope here); (e) the frontend OpenAPI client must be regenerated
  via `make generate-client`; (f) spec prose vs. on-disk path
  mismatch for the health route file location.
- Accept check: T10 Accept reads "`notes.md` exists and contains a
  'Pre-existing code survey' section listing every file under
  `backend/app/api/` and `backend/app/models/` with one of three
  verdicts." Verified by reading the updated file — the section
  exists, all 5 files enumerated, each carrying exactly one of the
  three mandated verdicts. No runnable test required.
- Commits deferred per user directive (invocation note).
- No dependencies added, no `pyproject.toml` / `.env` / CORS /
  Docker / migration / backend code edits. Kill-switch absent at
  task start.

---

## Pre-existing code survey

Snapshot taken at the post-T09 state (after `vehicles.py` deletion and
the four module routers were wired in `app/api/main.py`). Every file
under `backend/app/api/` and `backend/app/models/` is listed, each
with one of three verdicts: `move-to-<module>` (relocate into
`backend/app/modules/<ctx>/`), `keep-as-scaffold` (correctly positioned
under `api/` or `models/`), or `delete-because-<reason>`
(obsolete/unused).

| File | Size / Contents | Verdict | Rationale |
|---|---|---|---|
| `backend/app/api/__init__.py` | empty (1-line placeholder) | **keep-as-scaffold** | Package marker; no executable content. ADR-0003 keeps `backend/app/api/` as the aggregator package owner. |
| `backend/app/api/main.py` | 15 lines: `APIRouter` aggregator composing health + 4 module routers under `/api/v1` | **keep-as-scaffold** | Cross-cutting mount point; correctly isolated from per-module code. T08 rewired it to include the four module routers; T09 removed the legacy `vehicles` include. No further move needed. |
| `backend/app/api/routes/__init__.py` | empty (1-line placeholder) | **keep-as-scaffold** | Package marker. Nothing to re-export after T09 removed the `vehicles` import line; `health.py` remains and is imported explicitly by `api/main.py`. |
| `backend/app/api/routes/health.py` | 8 lines: local `APIRouter()` with a single `GET /health-check/` returning `{"status":"ok"}` | **keep-as-scaffold at current path** | REQ-8 open-question-4 resolution: conservative default is to preserve the health route at `backend/app/api/routes/health.py` (NOT move it to `core/health.py` or a new `utils` module). Mounted via `prefix="/utils"` in `api/main.py`, producing `/api/v1/utils/health-check/` — REQ-9 verified by `tests/modules/test_health_preserved.py` (added at T08). **Path discrepancy**: spec text refers to `backend/app/api/utils/health-check/` but the actual file is `backend/app/api/routes/health.py` — the URL is correct, only the on-disk path differs from the spec's prose. |
| `backend/app/models/__init__.py` | empty (1-line placeholder) | **keep-as-scaffold** | Per ADR-0003, per-module SQLAlchemy models live in `backend/app/modules/<ctx>/models.py`, NOT here. The top-level `backend/app/models/` folder is effectively empty and could be deleted by a later spec (see Follow-ups). Keeping for now avoids a noisy diff touching directories the four prior tasks didn't plan for. |

**Files NO LONGER in the tree** (deleted by prior tasks, listed for audit trail):

| Former path | Last-seen state | Disposition | Destination |
|---|---|---|---|
| `backend/app/api/routes/vehicles.py` | 52 lines, 6 stub endpoints returning empty dicts/lists (pre-T05) | **moved-to-analytics** (then deleted at T09) | Contents relocated to `backend/app/modules/analytics/routes.py` at T05 (copied verbatim, per-endpoint `tags=["vehicles"]` kwargs dropped since the router now carries the tag). Original file deleted at T09 along with the `api_router.include_router(vehicles.router, ...)` line in `app/api/main.py`. |

Note: `backend/app/core/` was NOT part of this survey's scope (REQ-8
constrains the survey to `backend/app/api/` and `backend/app/models/`
only). For the record, `core/` was rewritten in-spec: T02 overwrote
`db.py` to a docstring-only placeholder; T03 added `dependencies.py` /
`exceptions.py` / `logging.py` stubs; `config.py` was left untouched
(carries the stale `UP035` ruff finding noted in Follow-ups).

## Decisions

Two concrete plan-time decisions already executed by T05 and T09;
recorded here for the traceability requirement in T10 Description.

1. **`backend/app/api/routes/vehicles.py` → relocated to
   `backend/app/modules/analytics/routes.py`.**
   Rationale: the file was a 52-line stub holding 6 trivial endpoints
   (each <10 lines, each returning an empty dict or list). Per REQ-8
   rubric ("if the file is placeholder scaffold with no real logic,
   <20 lines of stub, the planner relocates it to
   `backend/app/modules/analytics/routes.py` as a starting point"), it
   qualifies as scaffold. Relocated at T05 with endpoint bodies copied
   verbatim; per-endpoint `tags=["vehicles"]` kwargs dropped (tag now
   carried by the router's `tags=["analytics"]`). Legacy mount
   `/api/v1/vehicles/*` removed at T09; new mount `/api/v1/analytics/*`
   is live via `include_router(analytics_router)` in
   `app/api/main.py`. Future DB-1..DB-6 dashboard feature specs will
   target `backend/app/modules/analytics/**` as their Boundary.

2. **`backend/app/api/routes/health.py` (health-check route) → kept at
   current path.**
   Rationale: REQ-8 open-question-4 conservative default. The route is
   genuinely cross-cutting (could live in `core/health.py`), but
   moving it to `core/` is explicitly Non-goal for this spec, and
   creating a fifth `utils` module would contradict ADR-0003 (which
   names exactly the four bounded contexts). Keeping it at
   `backend/app/api/routes/health.py` with the `prefix="/utils"`
   include-line preserves the `/api/v1/utils/health-check/` URL for
   backward compatibility. REQ-9 preservation test
   (`tests/modules/test_health_preserved.py`, added at T08) guards
   against regression. A follow-up spec MAY move the route to
   `backend/app/core/health.py` (see Follow-ups).

No additional relocations recommended by this survey. The post-T09
tree is already in its REQ-8 / REQ-9 end-state.

## Follow-ups

Items surfaced during T01–T10 that are intentionally out of scope for
this spec but worth recording for future specs to pick up.

1. **Stale `xfail` markers on three router smoke tests (T11
   candidate).**
   `backend/tests/modules/ingestion/test_ingestion_router.py`,
   `backend/tests/modules/recommendations/test_recommendations_router.py`,
   and `backend/tests/modules/auth/test_auth_router.py` each carry an
   `xfail(strict=False, reason="wired in T08")` marker on the HTTP
   probe test. After T08 wired the routers, the probes started passing
   (xpass). T08 notes flagged this explicitly; T09 re-confirmed. The
   current bare-root 404 probe is also a **tautology** — FastAPI
   returns 404 for any unknown path regardless of whether the mount is
   live. **Recommended T11 action**: remove the stale `xfail` markers
   and strengthen each probe to something non-tautological (e.g.
   assert `router.prefix == "/<ctx>"` is in `app.routes` via
   `APIRoute` iteration, OR ping a known-nonexistent sub-route and
   assert 404 alongside a separate prefix-attribute check). T11
   already owns `tests/modules/test_integration_layout.py` and has
   scope to pick this up.

2. **Pre-existing ruff finding `UP035` in
   `backend/app/core/config.py:15`.**
   Flags `from typing_extensions import Self` with the suggestion to
   migrate to `from typing import Self` (Python 3.11+). Outside every
   prior task's Boundary (T01–T09 never touched `core/config.py`). T11
   Description says "fix any lint findings inside this file only (do
   not modify other files — if lint flags another module, flag back to
   orchestrator)" — so T11 will surface this finding rather than fix
   it in-task. Likely resolution: a tiny follow-up task or the
   `sqlalchemy-setup` spec (which will touch `core/` for real).

3. **`backend/app/models/` top-level folder is effectively empty.**
   Holds only a 1-line placeholder `__init__.py`. Per ADR-0003, all
   SQLAlchemy models land in `backend/app/modules/<ctx>/models.py` —
   the top-level `models/` folder serves no purpose and can be deleted
   by a later spec (e.g. the `sqlalchemy-setup` spec or a dedicated
   cleanup task). Not deleted here because (a) the spec's Constraints
   allow touching `backend/app/models/**` only for REQ-8 relocations,
   not bulk deletion, and (b) the deletion would be a no-op at
   runtime but would create a noisier diff than justified. Surface
   this for the next spec that legitimately touches `backend/app/`.

4. **Health-check relocation to `core/health.py` is a potential
   future follow-up.**
   REQ-8 open-question-4 resolution explicitly parks this as "out of
   scope for this spec (tracked as a potential follow-up)". If
   ADR-0003's cross-cutting-concerns rule is interpreted strictly, the
   health route belongs in `backend/app/core/health.py` (re-exported
   from `app/api/main.py`). No action required unless a reviewer
   raises it; the current location works and the route is covered by
   a regression test (REQ-9).

5. **Frontend OpenAPI client must be regenerated.**
   Running `make generate-client` after this spec ships will remove
   the `vehiclesApi` namespace from `frontend/src/client/` and add an
   `analyticsApi` namespace. Any frontend code referencing the old
   namespace will break at TypeScript-compile time (a good failure
   mode — caught at build, not runtime). This is a downstream concern
   explicitly called out in design.md Risks; not a backend spec
   responsibility.

6. **Spec prose vs. on-disk path mismatch for the health route.**
   REQ-8 acceptance bullet 3 and REQ-9 acceptance bullet 2 both refer
   to `backend/app/api/utils/health-check/` as the health route's
   location, but the actual file is `backend/app/api/routes/health.py`
   (mounted with `prefix="/utils"` to produce the correct
   `/api/v1/utils/health-check/` URL). Functionally correct;
   cosmetically misleading in the spec. A future spec editor could
   correct the prose to `backend/app/api/routes/health.py (mounted at
   /utils)`; not urgent.

## T11 notes

Attempt 1 — success.

- Fleshed out `backend/tests/modules/test_integration_layout.py` from the
  single T01-seeded REQ-3 mount-point assertion into a comprehensive
  REQ-1..REQ-9 all-green integration gate. Final shape: **14 tests** in
  one file, each tagged in its docstring with the REQ number it realizes,
  grouped by REQ in file order so reviewers can scan top-to-bottom.
  Coverage per REQ:
  - REQ-1: three tests (core package file set, modules package marker,
    per-module five-file set).
  - REQ-2: one parametric test iterating all four routers, asserting
    `isinstance(APIRouter)`, `prefix == "/<ctx>"`, `ctx in tags`.
  - REQ-3: two tests — mount presence (using the upgraded
    `_mounted_prefixes()` helper which now detects every context since
    all four expose a `GET /` heartbeat) plus an anti-double-mount /
    legacy-vehicles-gone invariant (`APIRoute.path` scan).
  - REQ-4: one test — reads every `services.py`, asserts both CQS
    markers present and `Queries` appears before `Commands` via index
    comparison.
  - REQ-5: one test — asserts all four smoke test files exist on disk
    (resolved relative to `__file__`, so stable regardless of pytest
    cwd).
  - REQ-6: one test — asserts `db.__doc__` equals the exact mandated
    string AND `dir(db)` has zero user symbols (only dunders).
  - REQ-7: one test — imports all three helpers, checks non-empty
    docstrings, confirms `logger` is a stdlib `logging.Logger` named
    `"app"`.
  - REQ-8: two tests — legacy `vehicles.py` is gone AND `notes.md`
    contains the "Pre-existing code survey" heading.
  - REQ-9: two tests — health route still 200 AND the four module
    heartbeats co-exist with it.
- Path anchoring: used `Path(__file__).resolve().parents[N]` to compute
  `BACKEND_APP_DIR`, `REPO_ROOT`, and the tests root, so the tests are
  pytest-cwd-agnostic. This matters because the orchestrator historically
  ran the suite from the `backend/` directory but the path-typo notes in
  T01/T02 flagged prior cwd confusion — resolving via `__file__` sidesteps
  it entirely.
- Removed the three stale `xfail(strict=False)` HTTP 404 tautology tests
  in `tests/modules/{ingestion,recommendations,auth}/test_*_router.py` per
  the orchestrator's explicit T11 directive (Follow-up #1 in the
  pre-T11 list). Each xfail was asserting `GET /api/v1/<ctx>/ == 404`,
  which was doubly-wrong post-T08: (a) the routers now expose a `/`
  heartbeat returning 200, so 404 is factually incorrect; (b) the
  original 404 assertion was a **tautology** — FastAPI returns 404 for
  any unknown path regardless of mount state, so the test wasn't
  actually proving the mount was live. Replaced each with
  `test_<ctx>_mount_point_returns_heartbeat` that asserts `status_code
  == 200` AND `response.json() == {"module": "<ctx>", "status": "ok"}`
  — non-tautological, proves the mount is wired for the right reason.
  Also dropped the `import pytest` line from each file (no longer
  needed after xfail removal) and updated the module docstring to drop
  the stale "wired in T08 — xfail auto-flips" language.
- Fixed the pre-existing `UP035` ruff finding in
  `backend/app/core/config.py:15` (`from typing_extensions import Self`
  → `from typing import Self`, added `Self` to the existing
  `from typing import Annotated, Any, Literal` line, removed the
  now-unused `typing_extensions` import). This was flagged as an open
  follow-up in every prior task's notes from T01 onward; the T11
  Description explicitly said "fix any lint findings inside this file
  only" which the orchestrator widened to include `core/config.py`
  via the boundary-widening directive.
- In-task ruff fix: the new integration test file tripped E501 on a
  long list comprehension (97 > 90 chars) in the REQ-3 anti-double-mount
  assertion. Fixed by splitting across multiple lines. No other lint
  issues inside the T11 boundary.
- Decision: kept the surviving `xfail(strict=False)` marker on the
  **analytics** module's `test_analytics_mount_point_exists_on_app`
  (currently reports `1 xpassed`) untouched. Rationale: the
  `backend/tests/modules/analytics/test_analytics_router.py` file is
  **NOT in the T11 boundary list** provided by the orchestrator
  (boundary enumerates only ingestion / recommendations / auth plus
  integration / config / docs). Boundary discipline held — flagging
  this as a micro-follow-up (the analytics xpass is cosmetically
  similar to the three tautology tests this task cleaned up, but
  semantically different: it asserts HTTP 200 + the relocated payload,
  which is NOT tautological; just the `xfail` marker itself is now
  stale. A future 2-line cleanup task can remove the marker.)
- Surprise: the `_mounted_prefixes()` helper T01 wrote **actually works**
  now, because T08 landed `GET /` heartbeat probes on all four module
  routers. The T08 notes flagged this helper as broken-for-empty-modules
  and proposed T11 would rewrite it; by the time T11 ran, the heartbeat
  probes made the rewrite unnecessary. Helper kept as-is (preserves the
  T01 author's intent); the T08-identified concern is now moot.
- Targeted gates (both green):
  - `cd backend && uv run pytest` — `38 passed, 1 xpassed` in 0.36s
    (test count up from pre-T11 baseline of `22 passed, 3 xfailed,
    1 xpassed`; +14 new integration tests, -3 stale xfails replaced
    with 3 new heartbeat tests). The remaining `1 xpassed` is the
    out-of-boundary analytics test flagged above.
  - `cd backend && uv run ruff check` — "All checks passed!" (down
    from `Found 1 error.` on the UP035 finding).
- **Follow-up surfaced by T11** (not blocking, out of boundary):
  `tests/modules/analytics/test_analytics_router.py` still carries a
  stale `xfail(strict=False)` marker on the HTTP 200 assertion. The
  marker is cosmetic — the test passes (xpass) regardless — but
  removing it would tidy the suite. Tiny 2-line task: delete the
  `@pytest.mark.xfail(...)` decorator and the unused `import pytest`
  line. Not urgent; the `strict=False` marker means no behavior change
  when it lands.
- Commits deferred per user directive (invocation note).
- No dependencies added, no `pyproject.toml` / `.env` / CORS / Docker /
  migration / frontend / `main.py` / api/main.py / per-module route
  file edits. Kill-switch absent at task start (verified via `ls
  /Users/netc/DEVELOPMENT/autointel/.claude/KILLSWITCH` returning
  "No such file or directory").
