# Design: Settings Foundation (Placeholder Page + API + Persistence)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Stand up the smallest end-to-end "Settings" vertical slice by mirroring the existing `auth-foundation` modular-monolith skeleton: a new `app.modules.settings` package with `models.py` (single `UserSettings` row keyed by `user_id` carrying a JSONB `settings` blob), `schemas.py` (Pydantic `SettingsRead` / `SettingsUpdate` enforcing a top-level `version: int`), `services.py` (lazy-provision + replace operations on a SQLAlchemy `AsyncSession`), and `routes.py` (GET + PATCH `/api/v1/settings/me`, both behind `current_active_user`). The router is mounted in `app.api.main` next to the existing `auth_router`. On the frontend, a new authenticated route lives at `frontend/src/routes/_layout/settings.tsx` (auth-gated by the parent `_layout` per AUTH-1), backed by a thin `frontend/src/lib/settings.ts` API client mirroring `lib/auth.ts` (hand-rolled `fetch` + `currentUserQueryOptions`-style react-query helper) and surfaced via a new "Settings" entry in `frontend/src/components/Common/Sidebar.tsx`. The Alembic migration file ships with this spec but `alembic upgrade head` is HUMAN-GATED — tests use the existing `async_db_session` fixture (which calls `Base.metadata.create_all` on every test engine) so the test suite is independent of any human migration step. No new runtime dependencies on either side.

## Architecture

```mermaid
flowchart LR
    Browser["Browser /settings"] -->|GET| RouteFE["frontend route _layout/settings.tsx"]
    RouteFE -->|fetch| APIClient["lib/settings.ts (fetch + react-query)"]
    APIClient -->|"GET /api/v1/settings/me<br/>PATCH /api/v1/settings/me"| FastAPI["FastAPI router (settings)"]
    FastAPI -->|"Depends(current_active_user)"| Auth["auth.deps.current_active_user"]
    FastAPI --> Service["services.get_or_create / replace"]
    Service -->|AsyncSession| DB[("Postgres<br/>user_settings JSONB")]
    DB --> Service --> FastAPI --> APIClient --> RouteFE
    Sidebar["Sidebar.tsx navItems"] -.linksTo.-> RouteFE
```

## File plan

Files this feature will create or modify. Paths are absolute from the repo root (`/Users/netc/DEVELOPMENT/autointel/`).

### Create

Backend module:
- `backend/app/modules/settings/__init__.py` — empty marker (mirrors `app/modules/auth/__init__.py`).
- `backend/app/modules/settings/models.py` — `UserSettings` SQLAlchemy model (`user_id: UUID PK FK→users.id ON DELETE CASCADE`, `settings: JSONB` server-default `'{"version": 1}'::jsonb`, `created_at` / `updated_at` timestamptz).
- `backend/app/modules/settings/schemas.py` — `SettingsRead`, `SettingsUpdate` Pydantic v2 models with `settings: dict[str, Any]` + custom validator enforcing top-level `version: int`.
- `backend/app/modules/settings/services.py` — `get_or_create_settings(session, user_id) -> UserSettings` (lazy provision with `{"version": 1}`) and `replace_settings(session, user_id, payload) -> UserSettings` (full-replace + bumps `updated_at`).
- `backend/app/modules/settings/routes.py` — `APIRouter(prefix="/settings", tags=["settings"])` with `GET /me` and `PATCH /me`, both `Depends(current_active_user)` and `Depends(get_db)`.

Backend migration (HUMAN-GATED apply):
- `backend/alembic/versions/<rev>_create_user_settings.py` — `op.create_table("user_settings", ...)` in `upgrade()` and `op.drop_table("user_settings")` in `downgrade()`.

Backend tests:
- `backend/tests/modules/settings/__init__.py` — empty marker.
- `backend/tests/modules/settings/test_models.py` — REQ-1 round-trip + cascade-delete tests (DB).
- `backend/tests/modules/settings/test_schemas.py` — REQ-3 / REQ-4 schema-shape tests (no DB).
- `backend/tests/modules/settings/test_services.py` — REQ-2 lazy-provision + REQ-4 replace-semantics tests (DB).
- `backend/tests/modules/settings/test_routes.py` — REQ-3 / REQ-4 / REQ-5 / REQ-6 route tests via `httpx.AsyncClient` + cookie auth (DB).
- `backend/tests/modules/settings/test_integration.py` — REQ-1 through REQ-9 + REQ-10 file-existence summary asserts.

Frontend:
- `frontend/src/lib/settings.ts` — `fetchSettings` / `updateSettings` + `settingsQueryKey` + `settingsQueryOptions()`; `SettingsUnauthorizedError` mirrors AUTH-1's pattern.
- `frontend/src/lib/settings.test.ts` — unit tests for `fetchSettings` / `updateSettings` happy + 401 cases (`vi.spyOn(global, 'fetch')`).
- `frontend/src/routes/_layout/settings.tsx` — placeholder page (heading "Settings" + literal paragraph) firing `useQuery(settingsQueryOptions())` on mount.
- `frontend/src/routes/_layout/-settings.test.tsx` — page-render test (auth-mocked fetch); `-` prefix per the AUTH-1 T06 convention so the TanStack Router file plugin ignores it.
- `frontend/src/components/Common/Sidebar.test.tsx` — Sidebar render test asserting the new "Settings" entry, its `href`, and `isActive` styling when `currentPath === "/settings"`.

### Modify

Backend:
- `backend/app/api/main.py` — import `settings_router` from `app.modules.settings.routes` and `api_router.include_router(settings_router)` next to existing module includes.
- `backend/alembic/env.py` — add `from app.modules.settings import models as _settings_models  # noqa: F401` so the new metadata is registered for `target_metadata = Base.metadata`.

Frontend:
- `frontend/src/components/Common/Sidebar.tsx` — extend `navItems` with `{ label: "Settings", icon: FiSettings, to: "/settings" }`; add `FiSettings` to the `react-icons/fi` import line.

(Generated client at `frontend/src/client/` will be regenerated via `make generate-client` once the backend routes are in place; the page consumes a hand-rolled `fetch` per AUTH-1's transport carve-out so the regen is non-blocking. Generated client regen is an out-of-loop manual step the human runs against a live backend.)

## Data model

### Backend — SQLAlchemy

```python
# backend/app/modules/settings/models.py
class UserSettings(Base):
    __tablename__ = "user_settings"

    user_id: Mapped[UUID] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="cascade"), primary_key=True
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False,
        server_default=text("'{\"version\": 1}'::jsonb"),
        default=lambda: {"version": 1},
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False
    )
```

### Backend — Pydantic

```python
# backend/app/modules/settings/schemas.py
class _SettingsBlob(BaseModel):
    # We do NOT use this as a separate schema — kept here as a doc anchor.
    # The Pydantic shape on the route is `dict[str, Any]` + validator.
    version: int

class SettingsRead(BaseModel):
    settings: dict[str, Any]   # validator asserts presence of `version: int`
    updated_at: datetime
    # NOTE: `user_id` deliberately omitted — implicit from the session cookie.

class SettingsUpdate(BaseModel):
    settings: dict[str, Any]   # validator asserts presence of `version: int`
```

The implementer chooses the most idiomatic enforcement of the `version: int` contract — either a Pydantic `field_validator("settings")` or a typed-dict `TypedDict` with `total=True`. Acceptance is observable: a PATCH body whose `settings` lacks `version` returns HTTP 422 (REQ-4).

### Frontend — TypeScript

```ts
// frontend/src/lib/settings.ts
export interface SettingsBlob {
  version: number
  [key: string]: unknown
}

export interface SettingsRead {
  settings: SettingsBlob
  updated_at: string  // ISO-8601
}

export class SettingsUnauthorizedError extends Error { readonly status = 401 }
export class SettingsNetworkError extends Error {}

export async function fetchSettings(): Promise<SettingsRead> { /* GET /api/v1/settings/me */ }
export async function updateSettings(body: { settings: SettingsBlob }): Promise<SettingsRead>
export const settingsQueryKey = ["settings", "me"] as const
export function settingsQueryOptions() { /* react-query queryOptions */ }
```

## API contract

| Method | Path | Auth | Request body | Response 200 | Errors |
|---|---|---|---|---|---|
| `GET` | `/api/v1/settings/me` | `current_active_user` (cookie) | — | `SettingsRead` (`{ settings, updated_at }`) | 401 (no/invalid cookie) |
| `PATCH` | `/api/v1/settings/me` | `current_active_user` (cookie) | `SettingsUpdate` (`{ settings: { version: int, ... } }`) | `SettingsRead` (the new value) | 401 (no/invalid cookie); 422 (missing `settings` or missing `version`) |

OpenAPI surface (REQ-6):
- `app.openapi()["paths"]["/api/v1/settings/me"]` carries both `get` and `patch` with `tags: ["settings"]`.
- Operation IDs flow through the existing `custom_generate_unique_id` (`{tag}-{name}` shape).

OpenAPI delta is auto-generated; the typed frontend client is regenerated via `make generate-client` (not a `/loop` gate). The page itself uses the hand-rolled `lib/settings.ts` per the AUTH-1 transport carve-out — the spec does not require the page to consume the generated client at v1.

## Test strategy

- **Unit (backend)**: `test_schemas.py` asserts Pydantic shape + `version` validation without DB; `test_services.py` exercises lazy-provision + replace semantics against a transient session.
- **Integration (backend)**: `test_models.py` (round-trip JSONB + cascade delete) + `test_routes.py` (login as a seeded user via the existing fastapi-users login endpoint, follow with GET/PATCH, assert 401 on missing cookie). All DB tests consume the `async_db_session` fixture from `backend/tests/conftest.py` (testcontainer + `Base.metadata.create_all`) — no manual `alembic upgrade` required.
- **Frontend (unit)**: `lib/settings.test.ts` — `vi.spyOn(global, 'fetch')` for happy + 401 paths.
- **Frontend (component)**: `routes/_layout/-settings.test.tsx` — render the route component with a primed `currentUser` cache + mocked `/api/v1/settings/me` 200 response; assert heading `Settings` (regex `/^Settings$/`) and the literal placeholder paragraph; assert `Sidebar.test.tsx` shows the new entry + `isActive` styling on `/settings`.
- **E2E (browser-probe)**: ADR-0020 — final task uses `qa-engineer` + Playwright MCP to navigate to `/settings` against the live dev stack, confirm the heading + placeholder render, the Sidebar shows the entry highlighted, and a `GET /api/v1/settings/me` request fires (visible in DevTools / network panel).
- **Migration**: `test_integration.py` asserts the migration file exists at `backend/alembic/versions/*_create_user_settings.py`, contains the literal `create_table("user_settings"` and `drop_table("user_settings"` strings, and references the JSONB column. We do **not** run `alembic upgrade head` in the test suite — that's HUMAN-GATED.

## Risks & rollback

- **Risk**: JSONB server-default literal differs by SQLAlchemy version.
  - **Mitigation**: use `sqlalchemy.text("'{\"version\": 1}'::jsonb")` (works across asyncpg + psycopg paths). Implementer mirrors `app.modules.auth.models` for typed-column idioms; documents any deviation in `notes.md`.
- **Risk**: Pydantic's `dict[str, Any]` would happily accept a payload missing `version`. Spec REQ-4 requires 422 in that case.
  - **Mitigation**: implementer adds a `field_validator("settings")` that raises `ValueError("settings.version is required and must be an int")` when `version` is missing or not an `int`. Test coverage: PATCH with `{ "settings": { "foo": "bar" } }` → 422.
- **Risk**: The route's GET path issues an INSERT on first call (lazy provisioning); two concurrent first-time GETs from the same user could race.
  - **Mitigation**: use `INSERT ... ON CONFLICT (user_id) DO NOTHING` (Postgres upsert), then SELECT, in the service. The PK uniqueness guarantees idempotence; both callers observe the same row.
- **Risk**: Sidebar test stability — the existing Sidebar uses `useRouterState()` which requires a real router context.
  - **Mitigation**: the test wires a minimal `RouterProvider` with `createMemoryHistory({ initialEntries: ['/settings'] })`, mirroring the harness pattern from `_layout.test.tsx` (AUTH-1 T08). Implementer can also use TanStack Router's `createRouter` + `RouterProvider` directly without registering all routes — only the routes the test asserts need to exist.
- **Risk**: TanStack Router file-based discovery picks up `*.test.tsx` files inside `routes/`.
  - **Mitigation**: per AUTH-1 T06, prefix test files in `routes/` with `-` (e.g. `-settings.test.tsx`) so the vite plugin skips them. Sidebar tests live under `components/Common/` and need no prefix.
- **Rollback**: `git revert <commit-range>` is safe if the migration was NOT applied (no `user_settings` table exists). If a human ran `alembic upgrade head`, the rollback path is `cd backend && uv run alembic downgrade -1` (HUMAN-GATED — same gate as upgrade). The frontend revert is unconditionally safe — Sidebar simply loses one entry.

## Dependencies

Upstream specs that must be done first:
- `docs/specs/auth-foundation/spec.md` — `User` model + `current_active_user` dependency consumed by the routes.
- `docs/specs/auth-1-frontend-login/spec.md` — `_layout` route guard + Sidebar pattern + `lib/auth.ts` + react-query wiring + `currentUser` cache + the `-`-prefix test convention.
- `docs/specs/sqlalchemy-setup` — provides `async_db_session` fixture (testcontainer + `Base.metadata.create_all`) used by every DB test in this spec.

## Decisions recorded

- ADR-0003 (modular-monolith layout) — followed verbatim for `backend/app/modules/settings/`.
- ADR-0007 / ADR-0014 / ADR-0018 (auth) — `current_active_user` dependency reused.
- ADR-0012 (TanStack Router file-based routing) — new route lands under `_layout/` to inherit the guard.
- No new ADR is created by this spec.
