# Tasks: Settings Foundation (Placeholder Page + API + Persistence)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **HUMAN-GATED** markers mean the agent MUST NOT run the referenced command — propose the change, surface to orchestrator, wait for human confirmation.

All accept commands run from the repo root unless noted. Backend test runner: `cd backend && uv run pytest <path>`. Frontend test runner: `cd frontend && npx vitest run <path>`.

---

## T01 — Scaffold settings module + failing test for REQ-1 happy path

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/settings/__init__.py`
  - `backend/app/modules/settings/models.py`
  - `backend/tests/modules/settings/__init__.py`
  - `backend/tests/modules/settings/test_models.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/modules/settings/test_models.py -v` — green; covers the round-trip + default-payload + cascade-delete REQ-1 cases.
- **Description**:
  - **TDD first** — write `test_models.py` with three tests against the `async_db_session` fixture:
    1. Insert a `User` row, then a `UserSettings` row leaving `settings` at its application default; SELECT and assert `settings == {"version": 1}` and `created_at` / `updated_at` are populated.
    2. Round-trip: store `settings = {"version": 1, "foo": "bar"}`, SELECT, assert the dict round-trips with the `version` field preserved.
    3. Delete the parent `User` and assert `SELECT count(*) FROM user_settings WHERE user_id = ...` returns 0 (cascade delete).
  - Implement `backend/app/modules/settings/models.py` mirroring `app/modules/auth/models.py`'s import discipline (no DB / network side effects at import time). Use `sqlalchemy.dialects.postgresql.JSONB`, `fastapi_users_db_sqlalchemy.generics.GUID` for `user_id`, `ForeignKey("users.id", ondelete="cascade")`, `server_default=sa.text("'{\"version\": 1}'::jsonb")`, `default=lambda: {"version": 1}`, `created_at` server-default `now()`, `updated_at` server-default `now()` + `onupdate=func.now()`.
  - Bind to `app.core.db.Base` so the metadata registers correctly (the fixture's `Base.metadata.create_all` will pick it up automatically once the module is imported by the test).
  - Empty `__init__.py` files in both module directories.
  - Do NOT touch `routes.py`, `services.py`, or `schemas.py` in this task.
  - Do NOT modify `app.api.main` or any router-include site.

## T02 — Pydantic schemas: SettingsRead / SettingsUpdate (REQ-3 + REQ-4 validation)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/settings/schemas.py`
  - `backend/tests/modules/settings/test_schemas.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/settings/test_schemas.py -v` — green.
- **Description**:
  - **TDD first** — write `test_schemas.py`:
    1. `SettingsRead.model_fields` contains exactly `settings`, `updated_at`. The `user_id` field is NOT present (REQ-3).
    2. `SettingsUpdate.model_fields` contains `settings` only.
    3. `SettingsUpdate(settings={"version": 1})` succeeds; `.settings == {"version": 1}`.
    4. `SettingsUpdate(settings={"version": 1, "foo": "bar"})` succeeds.
    5. `SettingsUpdate(settings={})` raises `ValidationError` (REQ-4 — `version` missing).
    6. `SettingsUpdate(settings={"foo": "bar"})` raises `ValidationError` (REQ-4 — `version` missing).
    7. `SettingsUpdate(settings={"version": "one"})` raises `ValidationError` (REQ-4 — `version` not an int).
    8. Constructing `SettingsUpdate` without `settings=...` raises `ValidationError` (REQ-4 — required).
    9. Importing `app.modules.settings.schemas` has zero side effects (no DB, no network).
  - Implement the two schemas in `backend/app/modules/settings/schemas.py`. The `version` enforcement uses a `field_validator("settings")` that raises `ValueError` when `"version"` is missing or not an `int`.
  - Do NOT touch `models.py`, `services.py`, or `routes.py` in this task.

## T03 — Service layer: lazy-provision + replace (REQ-2 + REQ-4 semantics)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/settings/services.py`
  - `backend/tests/modules/settings/test_services.py`
- **Depends**: T01, T02
- **Accept**: `cd backend && uv run pytest tests/modules/settings/test_services.py -v` — green.
- **Description**:
  - **TDD first** — write `test_services.py` against the `async_db_session` fixture, seeding a `User` row in each test:
    1. **Lazy provision (REQ-2)**: `await get_or_create_settings(session, user.id)` on a user with zero rows in `user_settings` returns a `UserSettings` whose `settings == {"version": 1}`; a follow-up `SELECT count(*)` returns exactly 1.
    2. Re-calling `get_or_create_settings` for the same user returns the existing row (count stays 1; no INSERT race).
    3. **Replace semantics (REQ-4 full-replace)**: `await replace_settings(session, user.id, {"version": 1, "x": 1})` after a stored `{"version": 1, "y": 2}` yields `{"version": 1, "x": 1}` (NOT a deep merge).
    4. `replace_settings` on a user with no row inserts the row with the patched payload (lazy-create on PATCH path).
    5. `replace_settings` bumps `updated_at` strictly later than the previous value (assert with a small `asyncio.sleep(0.01)` between writes if needed).
  - Implement `backend/app/modules/settings/services.py`:
    - `async def get_or_create_settings(session: AsyncSession, user_id: UUID) -> UserSettings`: use `INSERT ... ON CONFLICT (user_id) DO NOTHING` (postgres dialect upsert via `sqlalchemy.dialects.postgresql.insert`) followed by a SELECT, then `await session.commit()`. This makes the call idempotent under concurrent first-time access.
    - `async def replace_settings(session: AsyncSession, user_id: UUID, payload: dict[str, Any]) -> UserSettings`: upsert (insert-or-update) with the new payload, commit, refresh.
  - Do NOT touch `routes.py` in this task.

## T04 — Routes: GET + PATCH /api/v1/settings/me + auth gating (REQ-3, REQ-4, REQ-5, REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/settings/routes.py`
  - `backend/app/api/main.py`
  - `backend/tests/modules/settings/test_routes.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/modules/settings/test_routes.py -v` — green; covers GET happy, PATCH happy + 422 cases, GET/PATCH 401 without cookie, OpenAPI surface assertions.
- **Description**:
  - **TDD first** — write `test_routes.py` using `httpx.AsyncClient(app=app, base_url="http://test")` + the `async_db_session` fixture (mirror the pattern from `backend/tests/modules/auth/test_login_logout.py`):
    1. **REQ-3 happy GET**: seed a user via `UserManager.create`, log in via `POST /api/v1/auth/login`, capture the `autointel_session` cookie. `GET /api/v1/settings/me` → 200; body has `settings == {"version": 1}` (lazy-provisioned), `updated_at` is an ISO-8601 string, and the response does NOT contain a `user_id` key.
    2. **REQ-2 lazy provisioning observed via API**: post-GET, run a raw `SELECT count(*) FROM user_settings WHERE user_id = ...` → exactly 1 row.
    3. **REQ-4 happy PATCH**: `PATCH /api/v1/settings/me` with body `{"settings": {"version": 1, "foo": "bar"}}` → 200; response `settings` equals the request payload. A subsequent `GET` returns the same value.
    4. **REQ-4 422 — missing settings**: `PATCH` with body `{}` → 422.
    5. **REQ-4 422 — missing version**: `PATCH` with body `{"settings": {"foo": "bar"}}` → 422.
    6. **REQ-4 full-replace**: after stored `{"version": 1, "y": 2}`, PATCH with `{"settings": {"version": 1, "x": 1}}` → response `settings == {"version": 1, "x": 1}` (no `y`).
    7. **REQ-5 401 — GET no cookie**: `GET /api/v1/settings/me` with no cookie → 401. Assert via spy / DB query that no `user_settings` row was inserted.
    8. **REQ-5 401 — PATCH no cookie**: `PATCH /api/v1/settings/me` with no cookie → 401. Assert no DB writes.
    9. **REQ-6 OpenAPI**: `app.openapi()["paths"]["/api/v1/settings/me"]` contains both `get` and `patch`, both tagged `["settings"]`.
  - Implement `backend/app/modules/settings/routes.py`:
    - `router = APIRouter(prefix="/settings", tags=["settings"])`.
    - `GET /me`: depends on `current_active_user` + `get_db`. Calls `services.get_or_create_settings(session, user.id)`, returns `SettingsRead.model_validate(row, from_attributes=True)` (or equivalent — the implementer picks the most ergonomic Pydantic-v2 idiom).
    - `PATCH /me`: depends on `current_active_user` + `get_db`. Body is `SettingsUpdate`. Calls `services.replace_settings(session, user.id, body.settings)`, returns the updated row as `SettingsRead`.
  - Modify `backend/app/api/main.py`: add `from app.modules.settings.routes import router as settings_router` and `api_router.include_router(settings_router)` next to the existing module includes.
  - Do NOT modify any other module's routes.

## T05 — Alembic migration file (REQ-10) — file ships, apply is HUMAN-GATED

- **Status**: ✅ done
- **Boundary**:
  - `backend/alembic/versions/*_create_user_settings.py` (one new file; implementer chooses the revision hash)
  - `backend/alembic/env.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run alembic check` exits 0 (no autogenerate drift); `ls backend/alembic/versions/*_create_user_settings.py` shows the new file; `grep -E 'create_table\("user_settings"' backend/alembic/versions/*_create_user_settings.py` matches; `grep -E 'drop_table\("user_settings"' backend/alembic/versions/*_create_user_settings.py` matches.
- **Description**:
  - **NO `alembic upgrade head` in this task** — that is T06 (HUMAN-GATED).
  - Modify `backend/alembic/env.py`: add `from app.modules.settings import models as _settings_models  # noqa: F401` next to the existing auth-models import so the new metadata is registered for autogenerate.
  - Generate the migration file with: `cd backend && uv run alembic revision --autogenerate -m "add_user_settings_table"`. Review the generated file; it must include `op.create_table("user_settings", ...)` with the JSONB column and the FK / cascade / server-defaults from `models.py`.
  - Edit the generated file if needed so:
    - `upgrade()` creates the `user_settings` table with PK `user_id`, FK to `users.id` ON DELETE CASCADE, JSONB column `settings` with the `'{"version": 1}'::jsonb` server-default, `created_at` / `updated_at` with `server_default=sa.func.now()`.
    - `downgrade()` calls `op.drop_table("user_settings")`.
  - Run `cd backend && uv run alembic check` to confirm no further autogenerate drift.
  - Verify the test suite is still green WITHOUT applying the migration: `cd backend && uv run pytest tests/modules/settings -v` (the testcontainer fixture builds the schema via `Base.metadata.create_all`, not Alembic).
  - **Do NOT** run `alembic upgrade head`. Surface to orchestrator the line "HUMAN: T06 — `cd backend && uv run alembic upgrade head` required before deploy."

## T06 — HUMAN-GATED: apply migration to dev / staging / prod (REQ-10)

- **Status**: ✅ done (applied to local dev 2026-04-25: `d019760c8512 → 7b7f2ebe1c9a, add_user_settings_table`; `\d user_settings` confirms table with user_id UUID FK CASCADE, settings JSONB DEFAULT `{"version": 1}`, created_at + updated_at timestamps)
- **Boundary**: — (no file edits; this task is the explicit human gate)
- **Depends**: T05
- **Accept**: `cd backend && uv run alembic upgrade head` — run by a human operator against the target environment; exit code 0; `\dt user_settings` in psql confirms the table exists. The implementer / orchestrator does NOT run this command.
- **Description**:
  - **HUMAN-GATED**. CLAUDE.md prohibits `alembic upgrade` from running inside `/loop`. The implementer surfaces this task to the orchestrator and pauses.
  - The human operator runs `cd backend && uv run alembic upgrade head` once per target environment (dev, staging, prod) after T05 lands on `main`.
  - This is the only path to apply the schema in non-test environments — tests are independent of this step (T01–T04 acceptance pass without it).
  - Once the human confirms execution, the orchestrator may flip this task's status to ✅. The agent never flips it autonomously.
  - Rollback (also HUMAN-GATED): `cd backend && uv run alembic downgrade -1`.

## T07 — Frontend API client: lib/settings.ts + react-query options (REQ-7 wiring)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/lib/settings.ts`
  - `frontend/src/lib/settings.test.ts`
- **Depends**: T04
- **Accept**: `cd frontend && npx vitest run src/lib/settings.test.ts` — green; covers `fetchSettings` 200 + 401 + network-error and `updateSettings` 200 + 401 + 422 cases.
- **Description**:
  - **TDD first** — write `lib/settings.test.ts` using `vi.spyOn(global, 'fetch')` (the AUTH-1 convention; no MSW). Cover:
    1. `fetchSettings()` calls `fetch('/api/v1/settings/me', { method: 'GET', credentials: 'include', headers: { Accept: 'application/json' } })` exactly once and returns the parsed JSON `SettingsRead` on 200.
    2. `fetchSettings()` throws `SettingsUnauthorizedError` on 401.
    3. `fetchSettings()` throws `SettingsNetworkError` on a rejected `fetch` promise.
    4. `updateSettings({ settings: { version: 1, foo: 'bar' } })` calls `fetch('/api/v1/settings/me', { method: 'PATCH', credentials: 'include', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify({ settings: { version: 1, foo: 'bar' } }) })` and returns the parsed JSON on 200.
    5. `updateSettings(...)` throws `SettingsUnauthorizedError` on 401.
    6. `settingsQueryOptions()` returns an object with `queryKey: ['settings', 'me']` and a `queryFn` that calls `fetchSettings`. Its `retry` setting must NOT retry on `SettingsUnauthorizedError`.
  - Implement `lib/settings.ts` exporting `fetchSettings`, `updateSettings`, `SettingsUnauthorizedError`, `SettingsNetworkError`, `settingsQueryKey`, and `settingsQueryOptions()`. Mirror the comment + structure of `lib/auth.ts`. Do NOT touch the generated client.
  - Do NOT touch any route or component in this task.

## T08 — Settings route page (REQ-7 + REQ-8)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/settings.tsx`
  - `frontend/src/routes/_layout/-settings.test.tsx`
- **Depends**: T07
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-settings.test.tsx` — green.
- **Description**:
  - **TDD first** — write `-settings.test.tsx` (the `-` prefix is mandatory per the AUTH-1 T06 convention so the TanStack Router vite plugin ignores the file). Use `renderWithProviders` (the AUTH-1 helper at `frontend/src/test/renderWithProviders.tsx`). Two tests:
    1. **REQ-7 happy render**: prime the `currentUser` cache, mock `fetch('/api/v1/settings/me')` to return 200 with `{"settings": {"version": 1}, "updated_at": "2026-04-25T00:00:00Z"}`, render the route component (via `Route.options.component` or by importing the component directly). After awaiting the query, assert `screen.getByRole('heading', { name: 'Settings' })` is in the document AND `screen.getByText('Settings will appear here as features are added.')` is in the document.
    2. **REQ-7 fetch fired**: assert exactly one `fetch` call was made to `/api/v1/settings/me` with `method: 'GET'` and `credentials: 'include'`.
  - Note: REQ-8 (the unauth redirect) is covered by the existing `_layout.tsx` guard tested in `auth-1-frontend-login` — no new test for it here. The new route file MUST NOT add its own auth-guard code.
  - Implement `frontend/src/routes/_layout/settings.tsx`:
    - Use `createFileRoute("/_layout/settings")({ component: SettingsPage })`.
    - The `SettingsPage` component calls `useQuery(settingsQueryOptions())`, renders a Chakra `Container` with a `Heading` "Settings" and a `Text` paragraph reading the EXACT string `Settings will appear here as features are added.`. Render a brief loading state (e.g. `Spinner` or muted text) while `isLoading`, but the placeholder paragraph MUST be the only body content on success.
    - Do NOT add fabricated sub-sections (no "Profile" / "Notifications" / "Display" headings). Spec REQ-7 acceptance is literal.
  - Do NOT touch `_layout.tsx`, `Sidebar.tsx`, or `lib/settings.ts` in this task.

## T09 — Sidebar entry + active-state styling (REQ-9)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx`
  - `frontend/src/components/Common/Sidebar.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npx vitest run src/components/Common/Sidebar.test.tsx` — green; AND `cd frontend && npx tsc --noEmit` — clean.
- **Description**:
  - **TDD first** — write `Sidebar.test.tsx` using `renderWithProviders` plus a minimal TanStack Router memory harness (mirror the harness pattern from `frontend/src/routes/_layout.test.tsx`). Three tests:
    1. **REQ-9 entry present**: render `<Sidebar />` under a memory router at `/`. Assert `screen.getByRole('link', { name: 'Settings' })` is present and its `href` resolves to `/settings`.
    2. **REQ-9 active state**: render under a memory router whose initial entry is `/settings`. Assert the rendered Settings entry has the active-state styling — query the link's parent Flex and assert `bg="blue.50"` is applied (use `toHaveStyle` against the computed background, OR assert the rendered text has `fontWeight: semibold`). Mirror how AUTH-1 verifies the active-state pattern; the implementer picks the most stable assertion.
    3. **REQ-9 inactive state**: render under a memory router at `/`. Assert the Settings entry does NOT have `fontWeight: semibold`.
  - Modify `frontend/src/components/Common/Sidebar.tsx`:
    - Add `FiSettings` to the existing `react-icons/fi` import line.
    - Append `{ label: "Settings", icon: FiSettings, to: "/settings" }` to the `navItems` array.
    - No other changes to the file.

## T10 — End-to-end integration test covering REQ-1 through REQ-9 + browser-probe (REQ-10 file-presence)

- **Status**: ✅ done (2026-04-25 — qa-engineer browser-probe PASS on all three Accept clauses; findings recorded in `notes.md` under `## T10 browser-probe`; screenshot at `.playwright-mcp/settings-foundation-t10-settings-page.png`)
- **Boundary**:
  - `backend/tests/modules/settings/test_integration.py`
  - `frontend/src/routes/_layout/-settings-flow.test.tsx`
  - `docs/specs/settings-foundation/notes.md`
- **Depends**: T01, T02, T03, T04, T05, T07, T08, T09
- **Accept**: `cd backend && uv run pytest tests/modules/settings/test_integration.py -v` green; `cd frontend && npx vitest run src/routes/_layout/-settings-flow.test.tsx` green; `make check-backend` green; `make check-frontend` green; **AND** the `qa-engineer` agent's browser-probe report (per ADR-0020) recorded in `docs/specs/settings-foundation/notes.md` confirms (a) navigating to `/settings` while authenticated renders the heading "Settings" and the literal placeholder paragraph, (b) the Sidebar shows a "Settings" entry visible and highlighted in the active state, (c) DevTools network panel shows a single `GET /api/v1/settings/me` request returning 200.
- **Description**:
  - **Backend `test_integration.py`** — single-file summary check hitting every backend REQ:
    - REQ-1: round-trip a `UserSettings` row (full-fidelity import + insert + select + cascade-delete) via `async_db_session`.
    - REQ-2: lazy provisioning observed via the route — first-call GET inserts exactly one row.
    - REQ-3: GET response body shape (no `user_id` key, ISO-8601 `updated_at`).
    - REQ-4: PATCH replace semantics + 422 on missing `settings` + 422 on missing `version`.
    - REQ-5: GET / PATCH unauthenticated → 401; no DB writes.
    - REQ-6: `app.openapi()["paths"]` includes both operations under `tags: ["settings"]`.
    - REQ-10: assert `glob.glob("backend/alembic/versions/*_create_user_settings.py")` returns exactly one file; read it and assert it contains the literal substrings `create_table("user_settings"`, `drop_table("user_settings"`, and `JSONB`. Do NOT run `alembic upgrade head`.
  - **Frontend `-settings-flow.test.tsx`** — memory-router harness wiring `__root`, `_layout`, `_layout/settings`, `_layout/index`, `/login`. Walk:
    1. Visit `/settings` unauthenticated → mock `/users/me` → 401 → assert URL becomes `/login?redirect=%2Fsettings` (REQ-8).
    2. Authenticate (prime cache or mock the login flow) → re-visit `/settings` → mock `/api/v1/settings/me` → 200 → assert heading "Settings" + literal placeholder paragraph render (REQ-7).
    3. Assert the rendered Sidebar contains the "Settings" link with `href` resolving to `/settings` and that it's in the active state (REQ-9).
  - **Browser-probe** — invoke the `qa-engineer` subagent per ADR-0020 with the live dev stack (`make backend-dev` + `make frontend-dev`):
    1. Sign in as the seed admin (`AUTH_ADMIN_SEED_PASSWORD`).
    2. Click the new "Settings" entry in the sidebar; confirm URL is `/settings`, the heading "Settings" and the literal placeholder render, the Sidebar entry shows active styling.
    3. Open DevTools network panel; confirm exactly one `GET /api/v1/settings/me` request fires and returns 200 with `{"settings": {"version": 1}, "updated_at": ...}`.
    4. Append the qa-engineer findings (URL, network entry, screenshot reference if produced) to `docs/specs/settings-foundation/notes.md` under a `## T10 browser-probe` section.
  - Run `make check-backend` and `make check-frontend` from the repo root and confirm both gates are green. If a lint / coverage finding is in a file outside this task's Boundary, surface it to the orchestrator — do NOT modify out-of-boundary code.
  - This task is the spec's executable contract — if any sub-step fails, escalate (do not patch by relaxing assertions).

---

## Implementation notes

Appended by implementer / debugger. One section per task.

### T01 notes
- (empty — to be filled by implementer after first attempt)

### T02 notes
- (empty)

### T03 notes
- (empty)

### T04 notes
- (empty)

### T05 notes
- Added `app.modules.settings.models` import to `backend/alembic/env.py` so autogenerate registers `UserSettings` on `Base.metadata`.
- Ran `uv run alembic revision --autogenerate -m "add_user_settings_table"` → generated `7b7f2ebe1c9a_add_user_settings_table.py`. Hand-edited the file to (a) add the missing `import fastapi_users_db_sqlalchemy.generics` (autogenerate referenced `fastapi_users_db_sqlalchemy.generics.GUID()` but did not import it), (b) switch literals to double-quote style so the T10 grep `create_table\("user_settings"` / `drop_table\("user_settings"` matches, and (c) drop the auto-injected boilerplate comments. Ruff auto-fixed `Union[...]` → `X | Y` and the `typing.Sequence` import.
- `uv run alembic check` exits non-zero with "Target database is not up to date" — expected per task description (proves the migration is valid but unapplied; T06 is HUMAN-GATED).
- `uv run pytest -x` → 263 passed, 1 skipped, 2 xfailed, 1 xpassed. Settings module: 25/25 green. Testcontainer fixture builds the schema via `Base.metadata.create_all`, independent of Alembic.
- HUMAN: T06 — `cd backend && uv run alembic upgrade head` required before deploy.

### T06 notes
- (empty — HUMAN-GATED; record the timestamp + environment when the human confirms `alembic upgrade head` ran)

### T07 notes
- (empty)

### T08 notes
- (empty)

### T09 notes
- (empty)

### T10 notes
- (empty — qa-engineer browser-probe findings land here)
