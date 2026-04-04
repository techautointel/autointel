# Spec: Backend modular-monolith layout scaffold

> **Slug:** `backend-modular-layout`  **Priority:** P0  **Source:** ADR-0003 (`docs/decisions/0003-adopt-modular-monolith-backend-layout.md`), ADR-0017 (extends ADR-0003 to include `auth`)

## Summary

Scaffold the modular-monolith directory layout mandated by ADR-0003 (as extended by ADR-0017) inside `backend/app/`. Create a cross-cutting `core/` package and four bounded-context modules (`ingestion`, `analytics`, `recommendations`, `auth`), each exposing a single `APIRouter`, plus smoke tests that prove each router is wired into the FastAPI app under `/api/v1/<context>`. This unblocks every downstream backend spec — per-task `Boundary:` globs become trivially expressible as `backend/app/modules/<context>/**`, which is a loop-safety mechanism per `CLAUDE.md`. No database wiring, no real endpoints, no real auth — only the skeleton.

## Requirements (EARS-lite)

- **REQ-1**: WHEN the backend source tree is inspected after this spec is implemented, THE SYSTEM SHALL expose the directory layout prescribed by ADR-0003 (extended by ADR-0017) under `backend/app/`.
  - **Acceptance**:
    - `backend/app/core/` exists and contains `__init__.py`, `config.py`, `db.py`, `dependencies.py`, `exceptions.py`, `logging.py`.
    - `backend/app/modules/__init__.py` exists.
    - `backend/app/modules/<context>/` exists for each of `ingestion`, `analytics`, `recommendations`, `auth`, and each contains `__init__.py`, `routes.py`, `models.py`, `schemas.py`, `services.py`.

- **REQ-2**: WHEN any module's `routes` module is imported, THE SYSTEM SHALL expose a module-level `router` attribute that is an instance of `fastapi.APIRouter` with `prefix="/<context>"` and `tags=["<context>"]`.
  - **Acceptance**:
    - `from app.modules.<context>.routes import router` succeeds for each of the four contexts.
    - `router.prefix == "/<context>"` and `"<context>" in router.tags` hold for each.

- **REQ-3**: WHEN the FastAPI application boots, THE SYSTEM SHALL mount each bounded-context router under `/api/v1/<context>` exactly once.
  - **Acceptance**:
    - `app.main.app.openapi()["paths"]` (or equivalent route inspection) contains no path prefixed with `/api/v1/<context>` for a module that has not declared at least one route, but the inclusion order and prefix of each router is verified by a test that inspects `app.routes` and matches the four expected `/api/v1/<context>` prefixes.
    - `GET /api/v1/<context>/` on a module that has declared no routes responds with HTTP 404 (FastAPI's default no-match), confirming the mount point exists without implying endpoints.
    - No module's router is mounted under more than one prefix.

- **REQ-4**: WHEN `services.py` is opened in any module, THE SYSTEM SHALL contain the CQS section comment markers mandated by ADR-0004 so future query/command code lands in the right place.
  - **Acceptance**:
    - Each `backend/app/modules/<context>/services.py` contains the literal lines `# --- Queries ---` and `# --- Commands ---` (in that order).
    - No executable code is required under those markers at this spec's scope.

- **REQ-5**: WHEN the backend test suite is run, THE SYSTEM SHALL include one smoke test per bounded context that asserts the module's router is mounted under the expected prefix and the app is importable.
  - **Acceptance**:
    - `backend/tests/modules/<context>/test_<context>_router.py` exists for each of the four contexts.
    - Each smoke test instantiates `TestClient(app)`, issues `GET /api/v1/<context>/`, and asserts the response status is 404 (no route matched) rather than a connection or import error — proving the mount is live.
    - Each smoke test additionally asserts that the module's `router.prefix` equals `/<context>` (direct attribute check), so a misconfigured prefix fails fast.
    - `cd backend && uv run pytest backend/tests/modules` exits 0.

- **REQ-6**: WHEN `backend/app/core/db.py` is imported, THE SYSTEM SHALL succeed without attempting any database connection, exposing a docstring-only module that the sibling `sqlalchemy-setup` spec replaces with real wiring.
  - **Acceptance**:
    - `from app.core import db` succeeds at import time with no database connection attempted, no network I/O, and no side effects.
    - The file contents consist of exactly the module-level docstring `"""Placeholder. Real async SQLAlchemy session factory lands in sqlalchemy-setup spec."""` and nothing else — no imports, no `Base`, no `engine`, no function definitions.
    - The `sqlalchemy-setup` spec can overwrite this file without any downstream import breakage, because no symbols are yet exported.

- **REQ-7**: WHEN `backend/app/core/{dependencies,exceptions,logging}.py` are imported, THE SYSTEM SHALL succeed without side effects beyond module-level logger creation.
  - **Acceptance**:
    - `python -c "from app.core import dependencies, exceptions, logging"` exits 0.
    - No network calls, no file I/O, no database connections are triggered by the imports (verified by the module contents being import-only stubs at this scope).

- **REQ-8**: WHEN the existing contents of `backend/app/api/` and `backend/app/models/` are surveyed at plan time, THE SYSTEM SHALL either (a) relocate feature code into the appropriate module or (b) leave scaffold-only code in place, with the planner's decision recorded in `notes.md`.
  - **Acceptance**:
    - `docs/specs/backend-modular-layout/notes.md` contains a "Pre-existing code survey" section listing every file under `backend/app/api/` and `backend/app/models/` with one of three verdicts: `move-to-<module>`, `keep-as-scaffold`, or `delete-because-<reason>`.
    - For `backend/app/api/routes/vehicles.py` specifically: if the file is placeholder scaffold (no real logic, <20 lines of stub), the planner relocates it to `backend/app/modules/analytics/routes.py` as a starting point and rewrites imports; if it has non-trivial logic, the planner leaves it in place with a `TODO` note, and the first analytics feature spec relocates it.
    - For `backend/app/api/utils/health-check/` (or equivalent): the planner **keeps it at its current `backend/app/api/utils/` location** for backward compatibility. Moving it to `core/health.py` is explicitly out of scope for this spec (tracked as a potential follow-up).
    - If any file is moved, the tasks in `tasks.md` describe the move and update `backend/app/main.py` / `backend/app/api/main.py` imports accordingly.
    - After the spec is implemented, `cd backend && uv run pytest` still passes (no regressions in any pre-existing smoke tests, e.g. the health-check route).

- **REQ-9**: WHEN `backend/app/main.py` is loaded after this spec is implemented, THE SYSTEM SHALL mount the four module routers under `/api/v1/<context>` while preserving the pre-existing `/api/v1/utils/health-check/` route at its current location per REQ-8.
  - **Acceptance**:
    - The four `/api/v1/<context>` mount points are present in `app.routes`.
    - `GET /api/v1/utils/health-check/` still returns HTTP 200 (route retained at `backend/app/api/utils/`).

## Non-goals

- Real database engine / session wiring, real SQLAlchemy models, Alembic migrations (lands in the sibling `sqlalchemy-setup` spec).
- Real authentication flow, user model, session-cookie handling, `fastapi-users` integration (lands in a future `auth-foundation` spec per AUTH-1/AUTH-2 in `docs/features.md`).
- Real ingestion / analytics / recommendation endpoints beyond the router mount points (lands in DL-*, DB-*/QB-*, AI-* specs respectively).
- Renaming or deleting `backend/app/api/` for its own sake — only REQ-8's survey may move files, and only with a documented reason.
- Relocating `backend/app/api/utils/health-check/` into `core/` or a new `utils` module — explicitly deferred (resolved open question 4).
- New runtime dependencies in `backend/pyproject.toml`. SQLAlchemy is already present (ADR-0005); no new additions.
- Docker Compose, `.env`, or `CLAUDE.md` edits (CLAUDE.md `## Stack > Backend layout` is already synced per ADR-0003 / ADR-0017).

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x (already declared in `backend/pyproject.toml`); no new runtime deps; no new dev deps unless the planner finds `pytest` alone is insufficient for the smoke tests (in which case it must be surfaced as a human-gated dependency change per `CLAUDE.md` → Autonomous loop safety).
- **Tests**: use the existing pytest framework. `pytest-asyncio` is **not** currently a declared dev dependency; smoke tests must use `fastapi.testclient.TestClient` (synchronous) rather than `httpx.AsyncClient` / `pytest-asyncio` unless the planner adds the dep via the human-gated path.
- **Boundary discipline**: this spec's tasks may touch only `backend/app/core/**`, `backend/app/modules/**`, `backend/app/main.py`, `backend/app/api/**` (relocations only, per REQ-8), `backend/app/models/**` (relocations only, per REQ-8), and `backend/tests/modules/**`. No edits to `docker-compose.yml`, `.env*`, `Makefile`, `pyproject.toml` runtime deps, `docs/scope.md`, `docs/features.md`, `docs/findings.md`, or `CLAUDE.md`.
- **ADR-0003 / ADR-0017 rule**: `core/` is reserved for genuinely cross-cutting concerns (config, db, deps, exceptions, logging). No module-specific helpers may be placed in `core/`. `auth` is a first-class bounded context per ADR-0017.
- **ADR-0004 rule**: every `services.py` starts life with the `# --- Queries ---` / `# --- Commands ---` section markers (REQ-4); CQRS is deferred (no separate command bus, no event store) but the placement convention is enforced now.
- **Gate parity**: `make check-backend` must be green before any task flips to ✅ (ADR-0006 / `CLAUDE.md` → Gates).

## Open questions

All open questions have been resolved as of 2026-04-24. Preserved for history.

- [x] **RESOLVED 2026-04-24: ADR-0017 additively extends ADR-0003 to include `auth` as a fourth bounded context. Spec proceeds as originally written (four modules: ingestion, analytics, recommendations, auth). No further planner action required on this item.** (Original: *`auth` module vs. ADR-0003 scope. ADR-0003 names the initial bounded contexts as `ingestion`, `analytics`, `recommendations` — `auth` is not listed, and `CLAUDE.md` → Stack → "Backend layout" enumerates the same three. The invocation prompt for this spec, however, mandates four contexts including `auth`. ADR-0003 itself states: "New bounded contexts are created when a new feature family appears in `features.md`, not opportunistically" — and `features.md` does now contain an `Auth` feature family (AUTH-1..AUTH-4, P0). Treating `auth` as a new bounded context therefore satisfies ADR-0003's rule, but the ADR's Decision block has not been amended to enumerate it. Proceed with the four-module scaffold per the invocation prompt, but surface this for the planner: either amend ADR-0003 to list `auth` explicitly, or add an ADR-0003-sequel ADR before `/implement`. If the decision is to defer `auth` until the `auth-foundation` spec, REQ-1, REQ-2, REQ-3, REQ-4, REQ-5, and REQ-9 shrink from four to three modules.*)

- [x] **RESOLVED 2026-04-24: minimal no-op stub with a docstring pointing to `sqlalchemy-setup` spec. Exact content: a module-level docstring `"""Placeholder. Real async SQLAlchemy session factory lands in sqlalchemy-setup spec."""` and nothing else (no imports, no `Base`, no `engine`). Import must not fail, must not attempt any DB connection. REQ-6 updated accordingly.** (Original: *Placeholder shape for `core/db.py`. The invocation prompt says "async SQLAlchemy session factory — placeholder only". The planner must pick between (a) a `get_session` dependency that raises `NotImplementedError`, (b) an un-bound `async_sessionmaker` reference, or (c) a module with only a docstring. REQ-6 allows any of these; name and exact shape locked at plan time and documented in `design.md`.*)

- [x] **RESOLVED 2026-04-24: planner surveys at plan time. If the file is placeholder scaffold (no real logic, <20 lines of stub), move it to `backend/app/modules/analytics/routes.py` as a starting point and rewrite imports. If it has non-trivial logic, leave it in place with a `TODO` note and let the first analytics feature spec relocate it. Decision recorded in `notes.md`. REQ-8 updated with the explicit rubric.** (Original: *Retain or move `backend/app/api/routes/vehicles.py`? It currently holds six scaffold stub endpoints returning empty dicts (not feature code, but addressable via `/api/v1/vehicles/*`). REQ-8 requires the planner to survey and decide: (a) relocate into `modules/analytics/routes.py` (the DB-1..DB-6 dashboards will eventually live there), (b) delete as un-used scaffold, or (c) keep until the first analytics spec cannibalizes it. Decision must be recorded in `notes.md`.*)

- [x] **RESOLVED 2026-04-24: keep under `backend/app/api/utils/` for backward compat. Do not move as part of this spec. A follow-up spec can relocate to `core/health.py` if desired, but that's out of scope here. REQ-8 and REQ-9 updated; Non-goals augmented.** (Original: *Retain `backend/app/api/routes/health.py`? The existing `/utils/health-check/` route is genuinely cross-cutting. Options: (a) move to `backend/app/core/` as a tiny router re-exported from `main.py`, (b) create a fifth module `utils`, or (c) leave at `backend/app/api/routes/health.py` and let `main.py` keep importing it. Planner decides; REQ-9 only requires that the endpoint still responds 200 wherever it lands.*)

- [x] **RESOLVED 2026-04-24: no special pytest config needed. pytest auto-discovers nested test dirs via `testpaths` or default discovery. Planner confirms `backend/pyproject.toml` `[tool.pytest.ini_options]` (or equivalent) covers the nested path; no new config written unless discovery actually fails.** (Original: *Test layout nesting. `CLAUDE.md` → Code says backend tests live in `backend/tests/<feature>/`. The invocation prompt specifies `backend/tests/modules/<context>/` (nested under `modules/`). This spec adopts the invocation's layout for consistency with `backend/app/modules/`; the planner should confirm no existing `conftest.py` or pytest config (e.g. `rootdir`, `testpaths`) needs updating.*)

## References

- `docs/decisions/0003-adopt-modular-monolith-backend-layout.md` — mandates the layout this spec scaffolds
- `docs/decisions/0004-*.md` — mandates the `# --- Queries --- / # --- Commands ---` section markers in `services.py` (REQ-4)
- `docs/decisions/0005-use-sqlalchemy-over-sqlmodel.md` — SQLAlchemy 2.x is the ORM stubbed in `core/db.py`
- `docs/decisions/0006-*.md` — `make check-backend` gate parity
- `docs/decisions/0017-*.md` — additively extends ADR-0003 to include `auth` as a fourth bounded context (resolves open question 1)
- `docs/features.md` — DL-*, DB-*/QB-*, AI-*, AUTH-* feature families that map 1:1 to the four bounded contexts
- `CLAUDE.md` — `## Stack > Backend layout`, `## Conventions > Task shape > Boundary`, `## Autonomous loop safety > Gates`
- `docs/specs/sqlalchemy-setup/spec.md` — sibling spec that replaces the `core/db.py` placeholder with real wiring (dependency of DL-1, DB-*, AI-*)

## Change log

- 2026-04-24 — initial spec; 9 REQs covering directory scaffold, router mounts, CQS markers, smoke tests, and pre-existing code survey; 5 open questions surfacing the `auth` module / ADR-0003 gap, placeholder shape for `core/db.py`, and planner-time decisions on relocating existing `backend/app/api/` code
- 2026-04-24 — all 5 open questions resolved; spec ready for /plan. ADR-0017 unblocks the auth-context question; remaining four items resolved with conservative defaults. REQ-6 tightened to a docstring-only stub; REQ-8 gained explicit rubrics for `vehicles.py` and `health-check/`; REQ-9 narrowed to preserve the health-check route at its current `backend/app/api/utils/` location; Non-goals and References updated to cite ADR-0017.
