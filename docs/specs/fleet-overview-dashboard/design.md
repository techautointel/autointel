# Design: Fleet Overview Dashboard

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Six aggregate-stats endpoints land inside the existing `app/modules/vehicles/`
module (router + services + schemas), each implemented as a single
`GROUP BY` against `vehicle_snapshots` joined to its lookup table. The new
endpoints reuse the snapshot-default contract (`services.resolve_snapshot_date`)
and the `current_active_user` dependency already cemented by the
`/snapshots`, `/snapshots/latest`, and `/lookups/{table}` routes from
`data-ingestion-tp` T09–T11. No new module, no new auth surface.

The frontend rewrites `routes/_layout/index.tsx` (the existing placeholder)
into a TanStack Router-driven dashboard. A new `lib/dashboard.ts` mirrors the
hand-rolled-fetch pattern from `lib/auth.ts` / `lib/settings.ts` / `lib/table.ts`
(401 raises `AuthUnauthorizedError`; network errors raise
`AuthNetworkError`) and exposes 6 + 1 react-query `queryOptions` factories
(one per stats endpoint plus `/snapshots/latest`). The dashboard component
gates rendering on `/snapshots/latest`: 404 → friendly empty state (no
fan-out); 200 → fan out 6 parallel stats fetches and render the header + a
totals card + 5 small Recharts charts under
`components/FleetOverview/`. The four byte-frozen UI strings are hoisted
into module-level `const`s referenced by both the component and its
vitest assertions so drift is impossible. Sidebar gets a one-line label
update (`Overview` → `Fleet Overview`; the link target `/` is unchanged).

YoY indicators (`project.md` §6 Feature 1) are explicitly deferred to the
follow-up `delta-tracker` spec — they require ≥4 well-spaced snapshots,
which the platform won't have until late-2026. The contractual M3
obligation is preserved; only the timing shifts. No Redis caching in v1
(Postgres `GROUP BY` over 2.4M rows is <1s with the existing indexes from
`data-ingestion-tp` REQ-2; revisit only if measurements show otherwise).

## Architecture

```mermaid
flowchart LR
    A[React<br/>routes/_layout/index.tsx] -->|GET /snapshots/latest| B[FastAPI<br/>vehicles.routes]
    B --> C[vehicles.services<br/>resolve_snapshot_date<br/>get_latest_snapshot]
    C --> D[(Postgres<br/>vehicle_snapshots<br/>+ import_log)]
    A -->|404 → empty state| A
    A -->|200 → fan-out| E[6 react-query queries]
    E -->|GET /vehicles/stats/total| B
    E -->|GET /vehicles/stats/by-category| B
    E -->|GET /vehicles/stats/by-fuel| B
    E -->|GET /vehicles/stats/by-owner-type| B
    E -->|GET /vehicles/stats/by-county| B
    E -->|GET /vehicles/stats/by-age| B
    B --> F[vehicles.services<br/>stats_total<br/>stats_by_category<br/>stats_by_fuel<br/>stats_by_owner_type<br/>stats_by_county<br/>stats_by_age]
    F --> D
    E --> G[Recharts<br/>BarChart × 4 + PieChart × 1]
    G --> A
```

## File plan

### Create

- `backend/app/modules/vehicles/stats.py` — new module-internal stats
  service helpers (`stats_total`, `stats_by_category`, `stats_by_fuel`,
  `stats_by_owner_type`, `stats_by_county`, `stats_by_age`). Lives next
  to `services.py` to keep the existing module file from ballooning past
  1300 lines, but is imported by `routes.py` — same internal-import shape
  the module already uses for `models.py` / `schemas.py`.
- `backend/tests/vehicles/test_stats.py` — integration tests for the 6
  stats endpoints (populated + empty-DB matrices).
- `backend/tests/vehicles/fixtures/sample-stats.csv` — ~10-row hand-crafted
  fixture spanning all 6 dimensions per REQ-13 acceptance.
- `frontend/src/lib/dashboard.ts` — react-query `queryOptions` factories
  + types + retry-on-401 exclusion (mirrors `lib/settings.ts`).
- `frontend/src/components/FleetOverview/CategoryChart.tsx`
- `frontend/src/components/FleetOverview/FuelChart.tsx`
- `frontend/src/components/FleetOverview/OwnerTypeChart.tsx`
- `frontend/src/components/FleetOverview/CountyChart.tsx`
- `frontend/src/components/FleetOverview/AgeChart.tsx`
- `frontend/src/components/FleetOverview/CategoryChart.test.tsx`
- `frontend/src/components/FleetOverview/FuelChart.test.tsx`
- `frontend/src/components/FleetOverview/OwnerTypeChart.test.tsx`
- `frontend/src/components/FleetOverview/CountyChart.test.tsx`
- `frontend/src/components/FleetOverview/AgeChart.test.tsx`
- `frontend/src/routes/_layout/-index.test.tsx` — vitest unit tests for
  the dashboard route (loading / error / empty / populated states). The
  `-` prefix is mandatory inside `routes/_layout/` so TanStack Router's
  file-based discovery does NOT treat the test file as a route (per
  settings-foundation T08 + AUTH-1 T12 convention).
- `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` —
  end-to-end-shaped vitest integration test that mounts the dashboard
  with all 7 fetches mocked + asserts header / totals / 5 charts render.

### Modify

- `backend/app/modules/vehicles/routes.py` — add 6 `GET /stats/*` route
  handlers + their auth guards. Each handler accepts an optional
  `snapshot_date=YYYY-MM-DD` query param and delegates to a stats helper.
- `backend/app/modules/vehicles/schemas.py` — add 6 response models
  (`StatsTotal`, `StatsByCategory`, `StatsByFuel`, `StatsByOwnerType`,
  `StatsByCounty`, `StatsByAge`) + their item rows (`CategoryStatItem`
  etc.). All include `snapshot_date` and an `items` list as appropriate.
- `frontend/src/routes/_layout/index.tsx` — replace the placeholder with
  the Fleet Overview dashboard component.
- `frontend/src/components/Common/Sidebar.tsx` — rename the `/`-route nav
  entry's label from `Overview` to `Fleet Overview` (the link target is
  unchanged).
- `frontend/src/components/Common/Sidebar.test.tsx` (if present — discover
  during T07; otherwise no change) — update label assertion.
- `docs/specs/fleet-overview-dashboard/notes.md` — implementer + reviewer
  + qa-engineer working notes.

### Out of scope (do NOT touch)

- `backend/app/modules/vehicles/models.py` — schema is shipped + frozen
  at revision `a278cfc66b69`.
- `backend/alembic/` — no migration in this spec.
- `pyproject.toml` / `package.json` — no dep adds (Recharts already
  shipped + knip-ignored).
- `backend/app/core/` — no cross-cutting changes.
- Existing `/api/v1/vehicles/snapshots*` and `/lookups/*` routes — not
  modified, just consumed.

## Data model

No new database tables or migrations. The 6 stats endpoints read existing
tables only.

### Backend response shapes (Pydantic, all ship with `model_config = ConfigDict(from_attributes=True)`)

```python
class StatsTotal(BaseModel):
    snapshot_date: date
    total_active: int        # rows where dae_statusas.code == "T"
    total_deregistered: int  # rows where dae_statusas.code == "N"
    total: int               # sum

class CategoryStatItem(BaseModel):
    kategorija_klase_code: str            # "Unknown" sentinel for NULL FK
    kategorija_klase_description_en: str | None
    count: int

class StatsByCategory(BaseModel):
    snapshot_date: date
    items: list[CategoryStatItem]   # sorted desc by count

# StatsByFuel / FuelStatItem — same shape with degalai_*
# StatsByOwnerType / OwnerTypeStatItem — vald_tipas_code + count (no description)
# StatsByCounty / CountyStatItem — apskritis_code + apskritis_description_en + count

class AgeStatItem(BaseModel):
    age_bucket: str   # one of the 7 fixed labels (REQ-6)
    count: int

class StatsByAge(BaseModel):
    snapshot_date: date
    items: list[AgeStatItem]   # always 7 items in REQ-6 fixed order
```

### Frontend types (`lib/dashboard.ts` mirrors backend)

TypeScript interfaces transpiled from backend Pydantic shapes verbatim
(no rename across the boundary — same convention as `lib/table.ts`'s
`Page<TRow>` keeping `page_size` snake-case). Each `*QueryOptions()`
factory pins `staleTime: 30_000` (matches `settingsQueryOptions`) and
disables retry-on-401 via `retry: (n, err) => !(err instanceof AuthUnauthorizedError)`.

## API contract

All routes mounted at `/api/v1/vehicles/stats/*` (the `/api/v1/vehicles`
prefix is applied at the app + router level; this design only owns the
new `/stats/*` segments). All require `current_active_user`.

| Method | Path | Request | Response (200) | 404 body | Auth |
|---|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/total` | `?snapshot_date=YYYY-MM-DD` (optional) | `StatsTotal` | `{"detail": "no snapshots ingested yet"}` | session cookie |
| GET | `/api/v1/vehicles/stats/by-category` | same | `StatsByCategory` | same | same |
| GET | `/api/v1/vehicles/stats/by-fuel` | same | `StatsByFuel` | same | same |
| GET | `/api/v1/vehicles/stats/by-owner-type` | same | `StatsByOwnerType` | same | same |
| GET | `/api/v1/vehicles/stats/by-county` | same | `StatsByCounty` | same | same |
| GET | `/api/v1/vehicles/stats/by-age` | same | `StatsByAge` | same | same |

The 404 body is identical to `/snapshots/latest` per `data-ingestion-tp`
REQ-11 — fires only when no `snapshot_date` was supplied AND no
successful snapshot exists. When `snapshot_date` IS supplied but the
snapshot has 0 rows (e.g. typo'd date), the endpoint returns 200 with
zero-count items (NOT 404) — the explicit pin shifts the burden of
existence-checking to the caller.

OpenAPI delta is auto-generated; the dashboard frontend deliberately
uses `lib/dashboard.ts` (hand-rolled fetch) NOT the generated client —
the carve-out matches the precedent from `lib/auth.ts` /
`lib/settings.ts` / `lib/table.ts`. `make generate-client` MAY still be
run to keep the generated `client/` in sync but the dashboard does NOT
import from it.

## Test strategy

### Backend (`make check-backend`)

- **Unit** — none required. The 6 stats helpers are thin wrappers over
  SQLAlchemy `select(...).group_by(...)` joins; pure-function helpers
  (e.g. age-bucket CASE expression builder) get inline coverage from
  the integration tests below.
- **Integration** (`backend/tests/vehicles/test_stats.py`):
  - **Fixture seeding helper** — loads `sample-stats.csv` via
    `services.stream_ingest` against the `async_db_session` testcontainer
    (existing pattern from `test_services.py`). Fixture spans ≥2
    categories, ≥2 fuels, both owner types, ≥2 counties, ≥4 age
    buckets (different `GAMYBOS_METAI`), ≥1 active + ≥1 deregistered.
  - **6 populated tests** — one per endpoint. Mount the FastAPI app via
    `httpx.AsyncClient` (or the existing test-client fixture, whichever
    `tests/vehicles/test_routes.py` uses); authenticate via the existing
    test-user seeding helper; assert response shape + bucket counts.
  - **6 empty-DB tests** — drop into the same fixture WITHOUT seeding the
    CSV; assert each endpoint returns 404 with the byte-exact body.
  - **Sort assertions** — REQ-2/3/4/5 require `count` desc; the test
    asserts the response items list is sorted.
  - **Age-bucket order test** — REQ-6 requires the fixed 7-bucket order
    INCLUDING zero-count buckets; the test asserts `[item["age_bucket"]
    for item in body["items"]]` matches the fixed list verbatim.

### Frontend (`make check-frontend`)

- **Per-chart unit tests** (`components/FleetOverview/*.test.tsx`) — each
  test mounts the chart with a hand-crafted data prop and asserts:
  - The Recharts primitive (`<BarChart>` / `<PieChart>`) is rendered
    (use `container.querySelector(".recharts-bar-rectangle")` or similar
    DOM hooks; Recharts emits stable class names).
  - Data flows through (e.g. "10 bars rendered for 10-county input").
  - Test invocation pattern matches the existing
    `components/Common/Header.test.tsx` (or wherever vitest specs live).
- **Dashboard route unit tests** (`routes/_layout/-index.test.tsx`):
  - **Loading state** — mock all 7 fetches as pending; assert
    `getByLabelText("Loading dashboard data")` returns a spinner.
  - **Error state** — mock `/snapshots/latest` 200 + at least one
    `/stats/*` 500; assert `getByText("Failed to load dashboard data.")`
    appears AND clicking the Retry button calls
    `queryClient.invalidateQueries({queryKey: ['vehicles', 'stats']})`
    (or equivalent). Use a `vi.spyOn(queryClient, 'invalidateQueries')`.
  - **Empty state** — mock `/snapshots/latest` 404; assert
    `getByText("No vehicle data has been imported yet. Contact your administrator.")`
    appears AND `fetch` was NOT called for any `/stats/*` URL.
  - **Header byte-exact** — populated mock; assert
    `getByText("Lithuanian vehicle fleet — data as of 2026-01-01")`.
- **Integration test** (`routes/_layout/-fleet-overview-flow.test.tsx`):
  - Mount the dashboard with all 7 fetches mocked happy-path; assert
    header text + totals card text + each chart's container is in the DOM.

### E2E (qa-engineer browser-probe per ADR-0020 / REQ-15)

NOT a `/loop` gate. Two-pass:

1. **Empty pass** — fresh DB; navigate to `/`; assert byte-exact
   empty-state copy + sidebar label.
2. **Populated pass** — `cd backend && uv run python -m
   app.modules.vehicles.cli ingest --csv tests/fixtures/sample-50.csv
   --snapshot-date 2026-01-01` (qa-engineer runs this between passes via
   Bash); navigate to `/`; assert header byte-exact + Recharts SVGs
   present + no console errors + all 6 `/stats/*` returned 200. The CLI
   already exists from `data-ingestion-tp` T08; if no `sample-50.csv`
   fixture exists, qa-engineer creates one inline (~50 rows extracted
   from `src/data/Atviri_TP_parko_duomenys.csv`).

## Risks & rollback

- **Risk: empty-DB rendering**. The 6 stats endpoints MUST return 404
  (NOT 200 with empty items) when no snapshot exists, mirroring
  `/snapshots/latest`. The frontend treats 404 from `/snapshots/latest`
  as the empty-state trigger and skips the fan-out entirely. Easy to
  forget — both backend (REQ-7) and frontend (REQ-9) tests assert the
  contract. **Mitigation**: T01 establishes the empty-DB-404 pattern via
  TDD; T02–T03 reuse it for the remaining 5 endpoints.
- **Risk: frozen UI string drift**. Four strings must appear byte-exact
  in the DOM. **Mitigation**: hoist all 4 into module-level `const`s in
  `routes/_layout/index.tsx` referenced by tests; vitest assertions use
  `getByText` with the exact string literal (NOT `toMatch(/.../)` regex)
  so any drift is caught by `make check-frontend`.
- **Risk: Recharts data-shape mismatch**. Recharts expects
  `[{name, value}, ...]` by default; the API returns
  `[{kategorija_klase_code, kategorija_klase_description_en, count},
  ...]`. **Mitigation**: each chart component owns its transform — the
  unit test (`*Chart.test.tsx`) feeds the API shape and asserts the
  rendered DOM contains the expected number of bars/slices. No
  abstraction; transforms are 1-line `map()` calls in each chart.
- **Risk: sidebar test churn**. T07 modifies the existing Sidebar test
  AND its source. **Mitigation**: T07's Boundary lists both files; the
  failing test is updated FIRST (TDD), then the source.
- **Risk: stats endpoint perf regression**. Postgres `GROUP BY` over
  2.4M rows is <1s with the existing indexes from `data-ingestion-tp`
  REQ-2 (per spec § Pre-resolved #9). **Mitigation**: integration tests
  log query duration; if any single query exceeds 500ms locally,
  surface in `notes.md` rather than silently adding caching (the spec
  forbids caching in v1).
- **Risk: browser-probe two-pass requires CLI ingest**. The qa-engineer
  must run a real CLI command between passes. **Mitigation**: REQ-15
  spells out the exact command; qa-engineer has Bash. If
  `tests/fixtures/sample-50.csv` doesn't exist, qa-engineer creates it
  inline by `head -n 51 src/data/Atviri_TP_parko_duomenys.csv >
  tests/fixtures/sample-50.csv` (preserves header).
- **Rollback**: `git revert <commit>` is safe end-to-end. No alembic
  down-migration needed (no schema change). Disabling the dashboard
  reverts `routes/_layout/index.tsx` back to its placeholder; the
  6 stats endpoints can be left in place (orphaned) or revert-deleted
  with the route restoration.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/data-ingestion-tp/spec.md` — schema + indexes + CLI ingest
  + `/snapshots/latest` + `services.resolve_snapshot_date` (all shipped).
- `docs/specs/auth-1-frontend-login/spec.md` — `current_active_user`
  guard + 401 client wiring (shipped).
- `docs/specs/settings-foundation/spec.md` — `lib/*.ts` hand-rolled-fetch
  pattern reused for `lib/dashboard.ts` (shipped).
- `docs/specs/table-foundation/spec.md` — `<DataTable>` retry button
  styling reused for the error-state Retry button (shipped).

## Decisions recorded

No new ADRs. The spec reuses existing decisions only:
- ADR-0001 (FastAPI), 0003 (modular monolith), 0005 (uv), 0006 (gate
  aggregation), 0007 (auth), 0011 (observability), 0012 (TanStack
  Router), 0014 (Argon2), 0020 (browser-probe).
