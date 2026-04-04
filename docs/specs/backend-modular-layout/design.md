# Design: Backend modular-monolith layout scaffold

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Scaffold the directory skeleton mandated by ADR-0003 (extended by ADR-0017) without introducing any real runtime behavior. The existing `backend/app/core/` package already exists (with `config.py` present and a stale `db.py` that must be replaced by a docstring-only placeholder per REQ-6). We add the missing `core/` files (`dependencies.py`, `exceptions.py`, `logging.py`) as empty-but-importable stubs, create the `backend/app/modules/{ingestion,analytics,recommendations,auth}/` tree with `routes.py` (single `APIRouter` with per-context `prefix` + `tags`), `models.py`, `schemas.py` (empty), and `services.py` (CQS section markers only), then rewire `backend/app/main.py` to mount each module router under `/api/v1/<context>`. The existing `/api/v1/utils/health-check/` route stays at `backend/app/api/utils/` per REQ-8's conservative default (open question 4 resolution); the six stub endpoints in `backend/app/api/routes/vehicles.py` relocate into `backend/app/modules/analytics/routes.py` because every endpoint is a <10-line empty-dict stub (qualifies as "placeholder scaffold, <20 lines of stub" per REQ-8's rubric). All tests are synchronous `TestClient`-based smoke tests that prove the mount point is live (404 on bare GET, `router.prefix` attribute check). No new dependencies (pytest + fastapi.testclient are both already present). This unblocks every downstream backend spec by making `Boundary: backend/app/modules/<context>/**` a load-bearing glob for the autonomous loop.

## Architecture

```mermaid
flowchart LR
    A[TestClient / HTTP client] -->|GET /api/v1/<ctx>/| B[app.main.app]
    B --> C[api_router /api/v1]
    C --> D1[ingestion router /ingestion]
    C --> D2[analytics router /analytics]
    C --> D3[recommendations router /recommendations]
    C --> D4[auth router /auth]
    C --> E[legacy utils router /utils/health-check/]
    D1 -.empty.-> F[services.py CQS markers]
    D2 -.relocated stubs.-> F
    D3 -.empty.-> F
    D4 -.empty.-> F
```

## File plan

### Create

- `backend/app/core/dependencies.py` — empty module (docstring only); FastAPI dependencies land here in future specs.
- `backend/app/core/exceptions.py` — empty module (docstring only); shared error types land here in future specs.
- `backend/app/core/logging.py` — module with a single `logger = logging.getLogger("app")` (module-level logger allowed per REQ-7).
- `backend/app/modules/__init__.py` — empty.
- `backend/app/modules/ingestion/__init__.py` — empty.
- `backend/app/modules/ingestion/routes.py` — `router = APIRouter(prefix="/ingestion", tags=["ingestion"])`.
- `backend/app/modules/ingestion/models.py` — empty (docstring only).
- `backend/app/modules/ingestion/schemas.py` — empty (docstring only).
- `backend/app/modules/ingestion/services.py` — CQS section markers only.
- `backend/app/modules/analytics/__init__.py` — empty.
- `backend/app/modules/analytics/routes.py` — `router = APIRouter(prefix="/analytics", tags=["analytics"])` + relocated vehicles stub endpoints (see REQ-8 decision below).
- `backend/app/modules/analytics/models.py` — empty (docstring only).
- `backend/app/modules/analytics/schemas.py` — empty (docstring only).
- `backend/app/modules/analytics/services.py` — CQS section markers only.
- `backend/app/modules/recommendations/__init__.py` — empty.
- `backend/app/modules/recommendations/routes.py` — `router = APIRouter(prefix="/recommendations", tags=["recommendations"])`.
- `backend/app/modules/recommendations/models.py` — empty (docstring only).
- `backend/app/modules/recommendations/schemas.py` — empty (docstring only).
- `backend/app/modules/recommendations/services.py` — CQS section markers only.
- `backend/app/modules/auth/__init__.py` — empty.
- `backend/app/modules/auth/routes.py` — `router = APIRouter(prefix="/auth", tags=["auth"])`.
- `backend/app/modules/auth/models.py` — empty (docstring only).
- `backend/app/modules/auth/schemas.py` — empty (docstring only).
- `backend/app/modules/auth/services.py` — CQS section markers only.
- `backend/tests/__init__.py` — empty.
- `backend/tests/modules/__init__.py` — empty.
- `backend/tests/modules/ingestion/__init__.py` — empty.
- `backend/tests/modules/ingestion/test_ingestion_router.py` — smoke test (TestClient, 404 on `/api/v1/ingestion/`, prefix assertion).
- `backend/tests/modules/analytics/__init__.py` — empty.
- `backend/tests/modules/analytics/test_analytics_router.py` — smoke test.
- `backend/tests/modules/recommendations/__init__.py` — empty.
- `backend/tests/modules/recommendations/test_recommendations_router.py` — smoke test.
- `backend/tests/modules/auth/__init__.py` — empty.
- `backend/tests/modules/auth/test_auth_router.py` — smoke test.
- `backend/tests/modules/test_health_preserved.py` — regression test that `/api/v1/utils/health-check/` still returns 200 (REQ-9).
- `docs/specs/backend-modular-layout/notes.md` — REQ-8 pre-existing code survey + decisions.

### Modify

- `backend/app/core/db.py` — **overwrite** with a single module-level docstring `"""Placeholder. Real async SQLAlchemy session factory lands in sqlalchemy-setup spec."""` (REQ-6). The current contents (engine, async_sessionmaker, get_db) are unused by any route today; they are removed to guarantee zero side effects at import time. The sibling `sqlalchemy-setup` spec restores real wiring.
- `backend/app/api/main.py` — add `include_router(...)` calls for the four module routers under their `/<context>` prefixes. Remove the `include_router(vehicles.router, prefix="/vehicles", tags=["vehicles"])` line (vehicles stubs relocated to analytics). Keep the health-check inclusion.
- `backend/app/api/routes/__init__.py` — remove the implicit `vehicles` re-export if present (file is currently empty, so no change needed — noted here for completeness).
- `backend/app/api/routes/vehicles.py` — **delete** after its contents relocate to `backend/app/modules/analytics/routes.py`.

### REQ-8 pre-existing code survey (recorded here, copied to notes.md)

| File | Contents | Verdict |
|---|---|---|
| `backend/app/api/main.py` | `APIRouter` aggregator; includes `health` and `vehicles` | **keep-as-scaffold** — rewire to include the four module routers; remove `vehicles` inclusion |
| `backend/app/api/routes/__init__.py` | empty | **keep-as-scaffold** — no action |
| `backend/app/api/routes/health.py` | `/utils/health-check/` route returning `{"status":"ok"}` | **keep-as-scaffold at current path** per REQ-8 conservative default (open question 4); move deferred |
| `backend/app/api/routes/vehicles.py` | 6 stub endpoints returning empty dicts (52 lines total, each endpoint <10 lines) | **move-to-analytics** — qualifies as "<20 lines of stub" per REQ-8 rubric; relocated into `backend/app/modules/analytics/routes.py` with prefix `/analytics` (not `/vehicles`); frontend client will regenerate and pick up the new path under `/api/v1/analytics/*` |
| `backend/app/core/config.py` | Pydantic Settings; load-bearing | **keep-as-scaffold** — not touched by this spec |
| `backend/app/core/db.py` | engine + async_sessionmaker + `get_db` | **keep-as-scaffold, overwrite to docstring-only** per REQ-6; real wiring lands in `sqlalchemy-setup` spec |
| `backend/app/core/__init__.py` | empty | **keep-as-scaffold** |
| `backend/app/models/__init__.py` | empty | **keep-as-scaffold** — per ADR-0003, per-module models live in `modules/<ctx>/models.py`; the top-level `models/` folder remains empty and may be deleted by a later spec |
| `backend/app/main.py` | FastAPI app bootstrap, CORS, mounts `api_router` | **keep-as-scaffold** — no edits in this spec (rewiring happens in `api/main.py`, which `main.py` already imports) |

The `frontend/` OpenAPI client will regenerate on next `make generate-client`; the `/api/v1/vehicles/*` paths disappear and `/api/v1/analytics/*` paths appear. This is out of scope for this spec (no endpoint logic is being added or removed — only renamed), but the implementer SHOULD note this in the final commit message so whoever picks up DB-1 knows the prefix changed.

## Data model

None. This spec introduces no models, schemas, or database access.

## API contract

No new runtime endpoints. Four mount points become available under:

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/ingestion/` | — | HTTP 404 (no route matched) | open |
| GET | `/api/v1/analytics/` | — | HTTP 200 `{total_vehicles: 0, ...}` (inherited from relocated `vehicles.py` root stub) | open |
| GET | `/api/v1/analytics/brands` | — | HTTP 200 `{brands: []}` (inherited) | open |
| GET | `/api/v1/analytics/regions` | — | HTTP 200 `{regions: []}` (inherited) | open |
| GET | `/api/v1/analytics/fuel-types` | — | HTTP 200 `{fuel_types: []}` (inherited) | open |
| GET | `/api/v1/analytics/age-distribution` | — | HTTP 200 `{distribution: []}` (inherited) | open |
| GET | `/api/v1/analytics/origins` | — | HTTP 200 `{origins: []}` (inherited) | open |
| GET | `/api/v1/recommendations/` | — | HTTP 404 | open |
| GET | `/api/v1/auth/` | — | HTTP 404 | open |
| GET | `/api/v1/utils/health-check/` | — | HTTP 200 `{status:"ok"}` (**preserved**) | open |

Note: the smoke tests for `ingestion`, `recommendations`, and `auth` expect 404 on the bare `GET /api/v1/<context>/`, which confirms the mount exists without requiring endpoints. The `analytics` smoke test instead asserts 200 on `GET /api/v1/analytics/` (because the relocated root stub lives there) AND asserts `router.prefix == "/analytics"` to prove the mount is correct.

OpenAPI delta regenerates via `make generate-client` (out of scope here; called by whoever next runs the frontend build).

## Test strategy

- **Unit / smoke** (`backend/tests/modules/<ctx>/test_<ctx>_router.py`): one file per module. Each asserts:
  1. `from app.modules.<ctx>.routes import router` succeeds.
  2. `router.prefix == "/<ctx>"` and `"<ctx>" in router.tags`.
  3. `TestClient(app).get("/api/v1/<ctx>/")` returns a non-error response (404 for three, 200 for analytics because of the relocated root stub).
- **Regression** (`backend/tests/modules/test_health_preserved.py`): `TestClient(app).get("/api/v1/utils/health-check/")` returns 200 with `{"status":"ok"}` — REQ-9 guard.
- **Import-only probe** (inside each smoke test, at module load): `from app.core import db, dependencies, exceptions, logging` — REQ-7 guard that no side effects fire.
- **Integration**: the full-tree integration test (`backend/tests/modules/test_integration_layout.py`) lives in the final task and asserts all four mount prefixes are present in `app.routes` exactly once, plus none are mounted at any other prefix (REQ-3 "no module's router is mounted under more than one prefix").
- **E2E**: not applicable at this scope.
- **Gate**: `cd backend && uv run pytest` exits 0 (REQ-5, REQ-8 acceptance).
- **Lint**: `cd backend && uv run ruff check` green.

No new dev deps: `fastapi.testclient.TestClient` (synchronous) is sufficient per spec Constraints. `pytest-asyncio` is explicitly **not** added.

## Risks & rollback

- **Risk**: relocating `vehicles.py` to `/api/v1/analytics/*` breaks the frontend if a call site already expects `/api/v1/vehicles/*`.
  - **Mitigation**: search `frontend/src/` for literal `"/api/v1/vehicles"` before starting; if found, flag as a human-gated decision. (Current survey shows the generated client is under `frontend/src/client/` and will regenerate.)
- **Risk**: overwriting `backend/app/core/db.py` to docstring-only breaks any consumer that imports `engine`, `async_session`, or `get_db`.
  - **Mitigation**: grep `backend/app/` for these symbols before the overwrite. Current survey shows zero consumers (the file is unused by any route). The sibling `sqlalchemy-setup` spec will restore the symbols; any DL-* / DB-* / AI-* spec depends on `sqlalchemy-setup`, not this one.
- **Risk**: the autonomous loop implementer misreads "CQS section markers" and adds executable code under them.
  - **Mitigation**: REQ-4 acceptance bullet 2 ("No executable code is required under those markers at this spec's scope") is echoed verbatim in the T04–T07 task descriptions.
- **Risk**: `pytest` test discovery misses `backend/tests/modules/` (nested layout).
  - **Mitigation**: add `__init__.py` to every test dir (explicit package) so default discovery picks them up. Do **not** add pytest config to `pyproject.toml` unless discovery actually fails (open question 5 resolution).
- **Rollback**: `git revert <commit-range>` is safe. No alembic migrations, no data changes. Frontend OpenAPI regeneration is idempotent.

## Dependencies

Upstream specs that must be done first:
- None — this is the foundational spec that unblocks all other backend specs.

Downstream specs that depend on this:
- `docs/specs/sqlalchemy-setup/spec.md` — replaces the `core/db.py` docstring with real async engine + session wiring.
- All future DL-*, DB-*/QB-*, AI-*, AUTH-* specs — will target `backend/app/modules/<context>/**` as their Boundary.

## Decisions recorded

- `docs/decisions/0003-adopt-modular-monolith-backend-layout.md` — the layout this spec scaffolds.
- `docs/decisions/0004-*.md` — CQS section markers in `services.py` (REQ-4).
- `docs/decisions/0005-use-sqlalchemy-over-sqlmodel.md` — SQLAlchemy 2.x is the ORM stubbed in `core/db.py`.
- `docs/decisions/0017-*.md` — adds `auth` as a fourth bounded context.

No new ADRs produced by this spec.
