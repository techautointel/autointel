# Spec: Settings Foundation (Placeholder Page + API + Persistence)

> **Slug:** `settings-foundation`  **Priority:** P2  **Source:** ad-hoc product request (not in `docs/features.md`); follows the modular-monolith pattern from ADR-0003 and the auth foundation in `docs/specs/auth-foundation/`.

## Summary

Ship the smallest end-to-end "Settings" vertical slice so the platform can grow per-user preferences over time without re-architecting. v1 delivers a new `settings` bounded context on the backend (SQLAlchemy model, Pydantic schemas, GET + PATCH routes), a new authenticated `/settings` route in the React SPA, and a Sidebar entry that links to it. There are intentionally **no** concrete settings keys in v1 — the storage shape is a single user-scoped JSONB blob carrying a `version` field, and the frontend page renders a bare placeholder body. The point is to prove the wiring (Sidebar → route → API → DB → back) so subsequent specs can add real settings (theme, language, notification prefs, etc.) by extending the schema and the page, not by re-laying foundations.

## Depends on

- **Hard**: `auth-foundation` (the `User` model + `current_active_user` dependency this scopes settings to). `auth-1-frontend-login` (the `_layout` route guard + Sidebar this adds a link to).
- **Soft**: none.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

### Backend — model & persistence

- **REQ-1**: WHEN the settings module is imported, THE SYSTEM SHALL expose a `UserSettings` SQLAlchemy model at `backend/app/modules/settings/models.py` with fields `user_id: UUID` (PK + FK → `users.id`, ON DELETE CASCADE), `settings: JSONB` (NOT NULL, server-default `'{"version": 1}'::jsonb`, application-level default `{"version": 1}`), `created_at: datetime` (UTC, server-default `now()`), `updated_at: datetime` (UTC, server-default `now()`, auto-updated on row update).
  - **Acceptance**:
    - The persistence shape is a **single JSONB column** named `settings` (not typed columns, not a key-value side-table). Zero new migrations are needed when future specs add new setting keys — they extend the JSONB payload.
    - The JSONB payload always includes a top-level `version: int` field (defaulting to `1`); future schema migrations detect and lazily migrate older versions. A unit test asserts a freshly-provisioned row has `settings == {"version": 1}`.
    - Import `from app.modules.settings.models import UserSettings` succeeds with no side effects.
    - A unit test inserts a row for a seeded user and round-trips `settings = {"version": 1, "foo": "bar"}` (asserts the JSONB column accepts and returns nested dicts with the version field preserved).
    - Deleting the parent `User` row cascades and removes the corresponding `UserSettings` row (assert via SELECT count = 0).

- **REQ-2**: WHEN a client first reads or writes settings for a user that has no `UserSettings` row, THE SYSTEM SHALL transparently create the row with `settings = {"version": 1}` (lazy provisioning) so callers never observe a 404 for a valid authenticated user. Each `User` has zero or one `UserSettings` row — system-wide / global settings are explicitly out of scope (see Non-goals).
  - **Acceptance**:
    - Integration test: a freshly-seeded user with zero rows in `user_settings` calls `GET /api/v1/settings/me` and receives HTTP 200 with `settings == {"version": 1}`; a follow-up SELECT shows exactly one row was inserted.
    - The same lazy-create path is exercised by `PATCH /api/v1/settings/me` — calling PATCH on a user with no row succeeds and inserts the row with the patched payload (which must itself include `version`).
    - Database constraint or unique index on `user_id` (it is the PK) guarantees the per-user 0..1 cardinality.

### Backend — API surface

- **REQ-3**: WHEN an authenticated client GETs `/api/v1/settings/me`, THE SYSTEM SHALL return HTTP 200 with a `SettingsRead` payload `{ settings: {...}, updated_at: <iso8601> }` for the current user.
  - **Acceptance**:
    - With a valid session cookie, `GET /api/v1/settings/me` returns 200 and a JSON body whose `settings` key matches the user's stored blob (or `{"version": 1}` if newly provisioned per REQ-2).
    - The `user_id` field is **not** included in the response (it's implicit from the session).
    - Schemas `SettingsRead` and `SettingsUpdate` live at `backend/app/modules/settings/schemas.py`; both reference a `settings: dict[str, Any]` field that must contain a top-level `version: int`.

- **REQ-4**: WHEN an authenticated client PATCHes `/api/v1/settings/me` with a JSON body `{ settings: {...} }`, THE SYSTEM SHALL replace the user's stored `settings` blob with the supplied object, bump `updated_at`, and return HTTP 200 with the new `SettingsRead` payload.
  - **Acceptance**:
    - `PATCH /api/v1/settings/me` with body `{ "settings": { "version": 1, "foo": "bar" } }` returns 200 and the response `settings` equals `{ "version": 1, "foo": "bar" }`.
    - A follow-up `GET /api/v1/settings/me` returns the same `settings`.
    - Sending an empty body `{}` or omitting `settings` returns HTTP 422 (Pydantic validation rejects missing required field).
    - A PATCH body whose `settings` payload is missing the `version` field returns HTTP 422 (Pydantic schema enforces presence of `version: int`).
    - The replace semantics are full-replace (not deep-merge) at v1 — calling PATCH with `{ "settings": { "version": 1, "x": 1 } }` after a stored value of `{ "version": 1, "y": 2 }` yields a stored value of `{ "version": 1, "x": 1 }`. (Deep-merge can be revisited as a separate spec when concrete settings exist.)

- **REQ-5**: WHEN an unauthenticated client (no cookie or invalid session) calls any `/api/v1/settings/*` endpoint, THE SYSTEM SHALL return HTTP 401 and SHALL NOT touch the database.
  - **Acceptance**:
    - `GET /api/v1/settings/me` with no cookie returns 401.
    - `PATCH /api/v1/settings/me` with no cookie returns 401.
    - Both routes use the existing `current_active_user` dependency from `modules/auth/deps.py` — verified by source inspection / dependency-override test.

- **REQ-6**: WHEN the FastAPI app boots, THE SYSTEM SHALL include the settings router under prefix `/api/v1/settings` and tag `settings` so the OpenAPI schema (and therefore the generated frontend client) advertises both endpoints.
  - **Acceptance**:
    - `app.openapi()["paths"]` contains `/api/v1/settings/me` with `get` and `patch` operations.
    - Both operations carry the tag `settings`.
    - Re-running `openapi-ts` against the running backend produces a typed client method for each (verifiable manually post-implementation; not a CI gate in this spec).

### Backend — migration (HUMAN-GATED apply)

- **REQ-10**: WHEN the spec is implemented, THE SYSTEM SHALL ship an Alembic migration file that creates the `user_settings` table (PK `user_id` FK→`users.id` ON DELETE CASCADE, JSONB `settings` column with server-default `'{"version": 1}'::jsonb`, `created_at`/`updated_at` timestamptz columns) under `backend/alembic/versions/`. Application of the migration via `alembic upgrade head` is **HUMAN-GATED** — neither implementer nor `/loop` runs it autonomously.
  - **Acceptance**:
    - A new migration file exists at `backend/alembic/versions/<rev>_create_user_settings.py` with `upgrade()` creating the table and `downgrade()` dropping it; `alembic check` (or equivalent autogenerate diff) reports no further drift.
    - The test suite does **not** depend on `alembic upgrade head` having been run — tests provision schema via the existing testcontainer fixture in `backend/tests/conftest.py` (which calls `Base.metadata.create_all` per the sqlalchemy-setup T07 wiring). REQ-1 / REQ-2 / REQ-3 / REQ-4 acceptance tests therefore pass under `make check-backend` without manual migration steps.
    - The planner's `tasks.md` includes a dedicated task whose Accept is the literal HUMAN-GATED command `cd backend && uv run alembic upgrade head` and whose Status remains `⬜ pending` (or annotated as human-gated) until a human operator confirms execution; the task explicitly notes that this step is the only path to apply the schema in dev/staging/prod environments.

### Frontend — route & page

- **REQ-7**: WHEN an authenticated user navigates to `/settings`, THE SYSTEM SHALL render a Settings page inside the existing authenticated `_layout` (so navbar + sidebar are present), with the heading `Settings` and a single placeholder paragraph reading exactly `Settings will appear here as features are added.`
  - **Acceptance**:
    - The route file lives at `frontend/src/routes/_layout/settings.tsx`.
    - With the auth guard satisfied (mocked `/users/me` returning 200), visiting `/settings` renders text matching `/^Settings$/` as the page heading (queryable via `screen.getByRole("heading", { name: "Settings" })`).
    - The page renders exactly one placeholder paragraph with the literal text `Settings will appear here as features are added.` — queryable via `screen.getByText("Settings will appear here as features are added.")`.
    - The page does **not** include fabricated sub-section stubs (no "Profile", "Notifications", "Display", or other section headings). v1 ships the wiring, not fake UX.
    - The page calls `GET /api/v1/settings/me` on mount via the generated client + react-query and renders a loading state while the request is in flight; on success, the placeholder paragraph is shown (the response body itself is not yet rendered because no concrete keys exist).

- **REQ-8**: WHEN an unauthenticated user navigates to `/settings`, THE SYSTEM SHALL redirect to `/login?redirect=%2Fsettings` (inherited from the existing `_layout` guard from `auth-1-frontend-login`).
  - **Acceptance**:
    - With `/users/me` mocked to return 401, visiting `/settings` results in `window.location.pathname === "/login"` and `?redirect=%2Fsettings` in the URL.
    - No auth-guard code is added to `settings.tsx` itself — protection comes from the layout-level guard.

### Frontend — Sidebar entry

- **REQ-9**: WHEN the authenticated layout renders, THE SYSTEM SHALL include a Sidebar nav item labeled `Settings` linking to `/settings`, using a settings-appropriate icon from `react-icons/fi` (e.g. `FiSettings`).
  - **Acceptance**:
    - `frontend/src/components/Common/Sidebar.tsx`'s `navItems` array includes an entry `{ label: "Settings", icon: FiSettings, to: "/settings" }`.
    - The rendered Sidebar contains a link with accessible name `Settings` whose `href` resolves to `/settings`.
    - When the current route is `/settings`, the Sidebar entry renders in the active state (matches the existing `isActive` styling pattern — `bg="blue.50"`, `color="ui.primary"`, `fontWeight="semibold"`).

## Non-goals

- **No concrete settings keys.** v1 does not define theme, language, notification, or any other specific preference — those are follow-up specs that extend `settings` and the page UI.
- **No admin-facing UI** for editing other users' settings.
- **No system-wide / global settings** table — settings are strictly per-user in v1 (Open question #2 RESOLVED). If system-wide settings (admin config, feature flags) ever land they will get their own spec/table; explicitly out of scope here.
- **No fabricated UI scaffold** — no "Profile", "Notifications", "Display" placeholder sections (Open question #3 RESOLVED). The page ships the heading + one paragraph and nothing else.
- **No settings-history / audit log** — `updated_at` is the only temporal record.
- **No deep-merge PATCH semantics** — full-replace only at v1 (REQ-4).
- **No JSON-Schema validation** of the `settings` blob shape beyond the required `version: int` field — the column is otherwise opaque JSONB at v1 (per-key validation arrives with the first concrete setting).
- **Alembic migration application is human-gated** (Open question #4 RESOLVED). The migration file ships with this spec (REQ-10) but `alembic upgrade head` is a separate HUMAN-GATED task; the implementer / `/loop` does not run it autonomously.
- **No frontend save UI / form** — v1 page only reads. Write surface (`PATCH`) is exposed at the API level so subsequent specs can wire a form, but no form ships in this spec.
- **No i18n / Lithuanian copy** — heading and placeholder text are English, matching the existing UI (revisit when language decision lands — `docs/features.md` open question #5).

## Constraints

- **Stack (backend)**: FastAPI + SQLAlchemy 2.x async + asyncpg + Pydantic v2; module layout per ADR-0003 (`backend/app/modules/settings/{models,schemas,services,routes,deps}.py` as needed). No new runtime dependencies — JSONB ships with `sqlalchemy.dialects.postgresql.JSONB`.
- **Stack (frontend)**: React 18, TanStack Router 1.19, Chakra UI 3, `@tanstack/react-query`, `openapi-ts`-generated client (already deps). No new runtime dependencies. Tests via `vitest` + `@testing-library/react`, with `vi.spyOn(global, "fetch")` for the GET mock (matches the convention resolved in `auth-1-frontend-login`).
- **Boundaries**:
  - Backend: only `backend/app/modules/settings/**`, a single line in the FastAPI router-include site (likely `backend/app/main.py` or the central router file — planner identifies), and one new file under `backend/alembic/versions/` for REQ-10. Tests under `backend/tests/modules/settings/`.
  - Frontend: only `frontend/src/routes/_layout/settings.tsx` (new file), one edit to `frontend/src/components/Common/Sidebar.tsx` (add nav item), one edit to `frontend/src/routes/__root.tsx`-adjacent route tree if `routeTree.gen.ts` doesn't auto-pick up the new file (TanStack Router file-based routing should handle this; planner verifies). Generated client regeneration is allowed.
- **Security**:
  - All settings routes require an authenticated session — no anonymous access (REQ-5).
  - A user can only read or modify their own settings — the route uses `current_active_user.id` for the lookup; there is no `/settings/{user_id}` admin endpoint in this spec.
  - The `settings` blob is treated as opaque user input (beyond the required `version: int`) — no `eval`, no template interpolation, no SQL string-concatenation (parameterized via SQLAlchemy as standard).
- **Performance**: GET / PATCH must complete in <50ms p95 at idle load (single indexed PK lookup or upsert on `user_settings.user_id`). The page must render its first paint in <100ms after mount, with the API request fired via react-query in parallel.
- **Compatibility**: Must run under the existing `uv`-managed FastAPI app and the existing Vite SPA. No runtime substitution.
- **Scope discipline**: If the JSONB column type or SQLAlchemy 2.x async pattern requires a deviation from what's described (e.g., choosing `Mapped[dict[str, Any]]` vs `Mapped[Any]` for the type annotation), the implementer defers to the project's existing SQLAlchemy idioms (mirroring `modules/auth/models.py`) and records the deviation in `design.md`. Observable acceptance criteria (HTTP codes, JSON shape, route paths, sidebar entry) remain authoritative.

## Open questions

- [x] **RESOLVED 2026-04-25**: (Original: *Storage shape — JSONB blob (recommended, this spec) vs typed columns per setting vs key-value side-table (`(user_id, key, value)`). Recommendation: JSONB blob because (a) v1 has zero concrete settings so a typed schema is speculation, (b) SQLAlchemy + asyncpg support JSONB natively with no new deps, (c) future migration to typed columns is mechanical if/when settings stabilize. Surface for planner / human confirmation before model lands.*) **JSONB blob** — single `settings` JSONB column on `user_settings`. Zero migrations needed when new setting keys are added later. Trade-off (no per-key type safety at the DB layer) is acceptable because Pydantic schemas at the API layer enforce structure. A top-level `version: int` field inside the JSONB enables lazy schema migrations later. Encoded in REQ-1.
- [x] **RESOLVED 2026-04-25**: (Original: *Per-user vs system-wide — The prose is silent. Recommendation: per-user only at v1 (each `User` has their own `UserSettings` row). System-wide settings (e.g. feature flags, tenant config) would be a separate `SystemSettings` table in a future spec; cleanly separable. Surface for confirmation.*) **Per-user only** — each `User` has zero or one `UserSettings` row, lazily provisioned on first GET. System-wide settings (admin config, feature flags) are explicitly out of scope; if they ever land they will get their own spec/table. Encoded in REQ-2 and Non-goals.
- [x] **RESOLVED 2026-04-25**: (Original: *Page placeholder content — Heading `Settings` plus a one-line placeholder is the minimum (REQ-7). Acceptable, or does the user want a visible scaffold (e.g. section headings like "Profile", "Notifications", "Display" with empty bodies) to telegraph future structure? Recommendation: minimum placeholder at v1 to avoid implying settings that don't exist yet; revisit when the first concrete setting lands.*) **Bare placeholder** — heading "Settings" + one paragraph: "Settings will appear here as features are added." No fabricated sub-sections (no "Profile / Notifications / Display" stubs). The spec ships the wiring, not fake UX. Encoded in REQ-7 and Non-goals.
- [x] **RESOLVED 2026-04-25**: (Original: *Migration timing & strategy — A new `user_settings` table requires an Alembic migration. Per `CLAUDE.md`, `alembic upgrade` is HUMAN-GATED. Recommendation: planner produces the migration file as part of `tasks.md` but flags the `alembic upgrade head` step as a separate human-gated task; tests run against an ephemeral Postgres where the migration is applied as part of the test fixture (mirroring how `auth-foundation` is expected to handle this). Confirm with planner.*) **Alembic migration file lands in the spec; `alembic upgrade head` is HUMAN-GATED.** Tests use the testcontainer fixture which calls `Base.metadata.create_all` directly (already wired in `backend/tests/conftest.py` from sqlalchemy-setup T07), so the test suite does NOT depend on the migration being applied. The planner must flag the human step explicitly in `tasks.md` (one task with HUMAN-GATED Accept). Encoded in REQ-10 and Non-goals.

## References

- `docs/scope.md` — contract scope (no settings deliverable; this is foundation infra)
- `docs/features.md` — no matching feature (ad-hoc request)
- `docs/findings.md` — n/a (no vehicle dataset interaction)
- ADR-0003 — modular-monolith backend layout
- ADR-0007 / ADR-0014 / ADR-0018 — auth foundation this depends on
- ADR-0012 — TanStack Router file-based routing
- `docs/specs/auth-foundation/spec.md` — `User` model + `current_active_user` dependency this consumes
- `docs/specs/auth-1-frontend-login/spec.md` — `_layout` route guard + Sidebar pattern this extends
- `frontend/src/components/Common/Sidebar.tsx` — file edited in REQ-9
- `frontend/src/routes/_layout/` — directory the new route file lands in (REQ-7)

## Change log

- 2026-04-25 — initial spec; 9 REQs covering backend model, GET + PATCH API, lazy provisioning, frontend route, Sidebar entry, auth gating; 4 open questions deferred to planner (storage shape, per-user vs system-wide, placeholder content depth, migration timing).
- 2026-04-25 — all 4 open questions resolved (JSONB+version, per-user only, bare placeholder, HUMAN-GATED alembic upgrade); spec ready for `/plan`. Added REQ-10 (alembic migration ships in spec, apply step human-gated); tightened REQ-1 (JSONB column named `settings` with server-default + required `version: int`), REQ-2 (lazy-provision payload `{"version": 1}`, per-user 0..1 cardinality), REQ-3/REQ-4 (response/request key renamed `data` → `settings`, `version` field validated), REQ-7 (exact heading + literal placeholder paragraph, no fabricated sub-sections); expanded Non-goals to enumerate the resolved decisions.
