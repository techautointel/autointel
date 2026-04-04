# Tasks: Backend modular-monolith layout scaffold

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Scaffold core/ + modules/ directory skeleton with failing integration test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/__init__.py`
  - `backend/app/modules/ingestion/__init__.py`
  - `backend/app/modules/analytics/__init__.py`
  - `backend/app/modules/recommendations/__init__.py`
  - `backend/app/modules/auth/__init__.py`
  - `backend/tests/__init__.py`
  - `backend/tests/modules/__init__.py`
  - `backend/tests/modules/ingestion/__init__.py`
  - `backend/tests/modules/analytics/__init__.py`
  - `backend/tests/modules/recommendations/__init__.py`
  - `backend/tests/modules/auth/__init__.py`
  - `backend/tests/modules/test_integration_layout.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/modules/test_integration_layout.py -v` runs and fails with a clear `ModuleNotFoundError` or missing-router assertion (TDD red).
- **Description**:
  - Write the failing integration test first (REQ-1 happy path): it imports `app.main.app`, collects all route paths, and asserts each of the four `/api/v1/<context>` prefixes is present in `app.routes`. The test is expected to FAIL at this point because no module routers exist yet.
  - Create all empty `__init__.py` files listed in Boundary to make the directories importable Python packages.
  - Do NOT create `routes.py`, `services.py`, `schemas.py`, `models.py`, or any other code in this task. Those come in T04–T07.
  - Do NOT touch `backend/app/main.py` or `backend/app/api/main.py` in this task.
  - The `test_integration_layout.py` file is the canonical final-gate test; subsequent tasks will make it go green incrementally.

## T02 — Rewrite core/db.py to docstring-only placeholder (REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/db.py`
  - `backend/tests/modules/test_core_imports.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/test_core_imports.py -v` green.
- **Description**:
  - Write failing test first: imports `app.core.db` and asserts (a) no `engine`, `async_engine`, `async_session`, or `get_db` symbol is exported; (b) `db.__doc__` equals the exact string mandated by REQ-6.
  - Overwrite `backend/app/core/db.py` so its entire content is the single module-level docstring `"""Placeholder. Real async SQLAlchemy session factory lands in sqlalchemy-setup spec."""` and nothing else (no imports, no symbols).
  - Verify no existing backend code imports the removed symbols by doing a final grep before overwrite (document results inline in the test comment if anything turns up — if so, flag to orchestrator and pause).
  - Do NOT touch any other `core/` file in this task.

## T03 — Add core/dependencies.py, core/exceptions.py, core/logging.py stubs (REQ-7)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/dependencies.py`
  - `backend/app/core/exceptions.py`
  - `backend/app/core/logging.py`
  - `backend/tests/modules/test_core_imports.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/modules/test_core_imports.py -v` green; all four core modules importable with no side effects.
- **Description**:
  - Extend `test_core_imports.py`: add a test that `from app.core import dependencies, exceptions, logging` succeeds, and that `logging.logger` is a `logging.Logger` instance named `"app"`.
  - Create `dependencies.py` with a module-level docstring only (`"""FastAPI dependencies. Populated by future specs."""`).
  - Create `exceptions.py` with a module-level docstring only.
  - Create `logging.py` with `import logging as _logging` + `logger = _logging.getLogger("app")` + a module-level docstring. No handler configuration, no file I/O.
  - REQ-7 constraint: zero network/file/DB side effects at import time.

## T04 — Ingestion module: routes + schemas + services skeleton + smoke test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/ingestion/routes.py`
  - `backend/app/modules/ingestion/models.py`
  - `backend/app/modules/ingestion/schemas.py`
  - `backend/app/modules/ingestion/services.py`
  - `backend/tests/modules/ingestion/test_ingestion_router.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/ingestion/test_ingestion_router.py -v` green.
- **Description**:
  - Write failing smoke test first (REQ-2, REQ-5): imports `app.modules.ingestion.routes.router`, asserts `router.prefix == "/ingestion"` and `"ingestion" in router.tags`. Then `TestClient(app).get("/api/v1/ingestion/")` — expect 404 (mount exists, no route matched). Test will fail until T08 wires `main.py`.
  - Create `routes.py` with `from fastapi import APIRouter` + `router = APIRouter(prefix="/ingestion", tags=["ingestion"])`. No endpoints.
  - Create `models.py`, `schemas.py` with module-level docstrings only.
  - Create `services.py` with exactly two CQS section marker lines in order: `# --- Queries ---` then (blank line) `# --- Commands ---` (REQ-4). No other executable code.
  - Do NOT edit `backend/app/main.py` or `backend/app/api/main.py` in this task — wiring lands in T08.
  - Note: the TestClient part of the smoke test will still fail until T08; split the assertions so the `router.prefix` / `tags` assertions pass here and the HTTP assertion is skipped-but-present (pytest `xfail` or guarded with a TODO comment). The implementer should pick `xfail(strict=False, reason="wired in T08")` so it auto-flips to green at T08.

## T05 — Analytics module: routes (with relocated vehicles stubs) + services skeleton + smoke test (REQ-8)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/analytics/routes.py`
  - `backend/app/modules/analytics/models.py`
  - `backend/app/modules/analytics/schemas.py`
  - `backend/app/modules/analytics/services.py`
  - `backend/tests/modules/analytics/test_analytics_router.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/analytics/test_analytics_router.py -v` green.
- **Description**:
  - Write failing smoke test first: asserts `router.prefix == "/analytics"`, `"analytics" in router.tags`, and that the relocated six stub endpoints (`/`, `/brands`, `/regions`, `/fuel-types`, `/age-distribution`, `/origins`) are registered on the router (inspect `router.routes`). HTTP assertions via TestClient are `xfail` until T09 removes the legacy `vehicles` inclusion and `main.py` is wired.
  - Create `routes.py` with `router = APIRouter(prefix="/analytics", tags=["analytics"])` and the six relocated stub endpoint functions copied verbatim from `backend/app/api/routes/vehicles.py` (same bodies: `return {...}` with empty dicts/lists). Remove the redundant per-endpoint `tags=["vehicles"]` kwargs (tags are now on the router).
  - Create `models.py`, `schemas.py` as docstring-only stubs.
  - Create `services.py` with the two CQS markers in order (REQ-4).
  - Do NOT delete `backend/app/api/routes/vehicles.py` in this task — deletion happens in T09 where `main.py` is rewired atomically.

## T06 — Recommendations module: routes + services skeleton + smoke test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/recommendations/routes.py`
  - `backend/app/modules/recommendations/models.py`
  - `backend/app/modules/recommendations/schemas.py`
  - `backend/app/modules/recommendations/services.py`
  - `backend/tests/modules/recommendations/test_recommendations_router.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/recommendations/test_recommendations_router.py -v` green.
- **Description**:
  - Write failing smoke test first: asserts `router.prefix == "/recommendations"`, `"recommendations" in router.tags`. HTTP assertion via TestClient is `xfail` until T08/T09.
  - Create `routes.py` with `router = APIRouter(prefix="/recommendations", tags=["recommendations"])`. No endpoints.
  - Create `models.py`, `schemas.py` as docstring-only stubs.
  - Create `services.py` with the two CQS markers in order (REQ-4).

## T07 — Auth module: routes + services skeleton + smoke test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/auth/routes.py`
  - `backend/app/modules/auth/models.py`
  - `backend/app/modules/auth/schemas.py`
  - `backend/app/modules/auth/services.py`
  - `backend/tests/modules/auth/test_auth_router.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/auth/test_auth_router.py -v` green.
- **Description**:
  - Write failing smoke test first: asserts `router.prefix == "/auth"`, `"auth" in router.tags`. HTTP assertion via TestClient is `xfail` until T08/T09.
  - Create `routes.py` with `router = APIRouter(prefix="/auth", tags=["auth"])`. No endpoints.
  - Create `models.py`, `schemas.py` as docstring-only stubs.
  - Create `services.py` with the two CQS markers in order (REQ-4).
  - Out of scope: any login/registration/session-cookie logic — that is the `auth-foundation` spec's job.

## T08 — Wire four module routers into app.api.main (REQ-3, REQ-9)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/api/main.py`
  - `backend/tests/modules/test_health_preserved.py`
- **Depends**: T04, T05, T06, T07
- **Accept**: `cd backend && uv run pytest tests/modules/ -v` — all module smoke tests green (xfail assertions now xpass / green), plus new `test_health_preserved.py` asserts `/api/v1/utils/health-check/` still returns 200.
- **Description**:
  - Write failing test first (REQ-9): `backend/tests/modules/test_health_preserved.py` uses `TestClient(app)` and asserts `GET /api/v1/utils/health-check/` returns 200 with `{"status":"ok"}`.
  - Edit `backend/app/api/main.py` to import the four module routers and include each under its own `/<context>` prefix. Important: when a router already declares its own `prefix`, the `include_router` call must NOT pass a `prefix` kwarg (or the final path becomes `/<ctx>/<ctx>`). Since the routers in T04–T07 set `prefix="/<ctx>"`, the main should call `api_router.include_router(<module>.router)` with no extra prefix.
  - Keep the existing `api_router.include_router(health.router, prefix="/utils")` line untouched (REQ-9 preservation).
  - Do NOT remove the `vehicles` include or delete `vehicles.py` in this task — that lands in T09 so the two concerns stay reviewable independently.
  - After this task, the four smoke test HTTP assertions should flip from `xfail` to `xpass`/green (the `xfail(strict=False)` marker lets this happen automatically).

## T09 — Remove legacy vehicles.py and its legacy mount point

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/api/main.py`
  - `backend/app/api/routes/vehicles.py` (deletion)
  - `backend/tests/modules/test_legacy_vehicles_removed.py`
- **Depends**: T08
- **Accept**: `cd backend && uv run pytest tests/modules/ -v` green; `GET /api/v1/vehicles/` returns 404; `GET /api/v1/analytics/` returns 200 with the relocated stub payload.
- **Description**:
  - Write failing test first: `test_legacy_vehicles_removed.py` asserts `TestClient(app).get("/api/v1/vehicles/").status_code == 404` AND `TestClient(app).get("/api/v1/analytics/").status_code == 200` with the expected stub payload shape (`{"total_vehicles": 0, ...}`).
  - Remove `from app.api.routes import ... vehicles` import from `backend/app/api/main.py` and delete the `api_router.include_router(vehicles.router, prefix="/vehicles", tags=["vehicles"])` line.
  - Delete `backend/app/api/routes/vehicles.py`.
  - Before the delete, run a final grep inside `backend/` for literal `"vehicles"` to catch any stray reference (the `health.py` file should be the only remaining one touched, and only transitively via `__init__.py`).
  - Do NOT touch `frontend/`. The OpenAPI client will regenerate on the next `make generate-client` call; that's a downstream concern documented in design.md Risks.

## T10 — Record REQ-8 pre-existing code survey in notes.md

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/backend-modular-layout/notes.md`
- **Depends**: T09
- **Accept**: `docs/specs/backend-modular-layout/notes.md` exists and contains a "Pre-existing code survey" section listing every file under `backend/app/api/` and `backend/app/models/` (before this spec's changes) with one of three verdicts: `move-to-<module>`, `keep-as-scaffold`, or `delete-because-<reason>`.
- **Description**:
  - Copy the survey table from `design.md` "REQ-8 pre-existing code survey" into `notes.md` under a `## Pre-existing code survey` heading.
  - Add a `## Decisions` subsection recording the two concrete choices made at plan time:
    1. `vehicles.py` → relocated to `modules/analytics/routes.py` (rationale: 52-line stub file, 6 trivial endpoints, each <10 lines; qualifies as "<20 lines of stub" per REQ-8 rubric).
    2. `health-check/` → kept at `backend/app/api/utils/` per REQ-8 open-question-4 conservative default.
  - Add a `## Follow-ups` subsection noting: (a) `backend/app/models/` top-level folder is empty and can be deleted by a later spec; (b) health-check relocation to `core/health.py` is a potential follow-up; (c) the frontend OpenAPI client must be regenerated after this spec to pick up the `/api/v1/analytics/*` prefix rename.
  - This task is doc-only — no code edits permitted.

## T11 — End-to-end integration test covering all 9 REQs + lint gate

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/test_integration_layout.py`
- **Depends**: T02, T03, T04, T05, T06, T07, T08, T09, T10
- **Accept**: `cd backend && uv run pytest && uv run ruff check` — all tests green and lint passes.
- **Description**:
  - Flesh out `test_integration_layout.py` (scaffolded in T01) into a comprehensive single-file check hitting every REQ:
    - REQ-1: assert every mandated file exists on disk (iterate over the path list via `pathlib.Path.exists()`).
    - REQ-2: import each of the four module routers and assert `router.prefix` and `tags`.
    - REQ-3: collect `app.routes`, assert the four `/api/v1/<ctx>` prefixes appear and each appears exactly once (no double-mounting).
    - REQ-4: open each `services.py`, assert both CQS marker lines are present and `# --- Queries ---` appears before `# --- Commands ---`.
    - REQ-5: confirm all four `backend/tests/modules/<ctx>/test_<ctx>_router.py` files exist and were run (via pytest's collection output — acceptable to just assert the files exist).
    - REQ-6: assert `app.core.db.__doc__ == "Placeholder. Real async SQLAlchemy session factory lands in sqlalchemy-setup spec."` and `dir(app.core.db)` contains no user symbols (only dunders).
    - REQ-7: `from app.core import dependencies, exceptions, logging` — succeeds; `logging.logger.name == "app"`.
    - REQ-8: assert `backend/app/api/routes/vehicles.py` no longer exists AND `docs/specs/backend-modular-layout/notes.md` exists.
    - REQ-9: `GET /api/v1/utils/health-check/` returns 200; the four module prefixes are present.
  - Ensure the entire `cd backend && uv run pytest` suite is green (no pre-existing regressions).
  - Run `cd backend && uv run ruff check` and fix any lint findings inside this file only (do not modify other files — if lint flags another module, flag back to orchestrator).

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty)

### T09 notes

- (empty)

### T10 notes

- (empty)

### T11 notes

- (empty)
