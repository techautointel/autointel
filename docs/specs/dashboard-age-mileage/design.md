# Design: Vehicle Age & Mileage Dashboard

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Seven aggregate-stats endpoints land inside the existing `app/modules/vehicles/`
module (router + `stats.py` + `schemas.py`), each implemented as a single
`GROUP BY` against `vehicle_snapshots` joined to its lookup table where
applicable. Every endpoint reuses the snapshot-default contract
(`services.resolve_snapshot_date`), the `current_active_user` dependency, and
the byte-exact empty-DB-404 body cemented by `data-ingestion-tp` T10 and the
six existing `fleet-overview-dashboard` `/stats/*` endpoints. No new module,
no new auth surface, no Redis cache, no materialized views in v1.

The frontend ships a brand-new TanStack Router file at
`frontend/src/routes/_layout/age-mileage.tsx` that mirrors the
`fleet-overview-dashboard` shell pattern: gate on `/snapshots/latest` (404 →
friendly empty state, NO fan-out); on 200 fan out **seven** parallel
react-query queries and render the header strip + a responsive grid of seven
widgets. Six widgets reuse Recharts (existing dep — `<BarChart>` × 4 +
`<LineChart>` × 1, plus `<DataTable>` for the high-mileage segment table). The
seventh — the age × mileage heatmap — is intentionally chart-lib-free: a pure
Chakra `Grid` + per-cell color ramp keyed off the response's max `count`,
with `data-testid="age-mileage-matrix"` and per-cell `data-age-bucket` /
`data-mileage-bucket` so vitest + browser-probe can assert structure
(spec § Pre-resolved decision 6).

The four byte-frozen UI strings (`EMPTY_STATE_COPY`, `LOADING_ARIA_LABEL`,
`ERROR_COPY`, `HEADER_PATTERN`) are hoisted into module-level `const`s
referenced by both the component and its vitest assertions so drift is
impossible — same convention as `routes/_layout/index.tsx`. The sidebar's
existing `Age & Mileage` entry (currently pointing at `/age`) is repointed
to `/age-mileage` so REQ-9 is satisfied with a one-line change.

The seven age buckets `("<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20",
"unknown")` are ALREADY defined in `backend/app/modules/vehicles/stats.py`
as the module-private `_AGE_BUCKETS_ORDER` constant (shipped by
`fleet-overview-dashboard` T03). To honour spec § Pre-resolved decision 1
("DO NOT redefine") **without copy-pasting**, T01 of this loop promotes that
tuple to a module-public `AGE_BUCKETS_ORDER` (no underscore) and adds
sibling constants `MILEAGE_BUCKETS_ORDER` (the 7-bin schema from spec §
Pre-resolved decision 2) and `HIGH_MILEAGE_THRESHOLD_KM = 200_000` (spec §
Pre-resolved decision 3). The existing `stats_by_age` helper is updated in
the same task to read from the renamed constant — no behavioural change.
Subsequent tasks import these three constants instead of redeclaring them.

### Downstream consumer — AI-1 link

This dashboard is the **read-side substrate AI-1 (Parts Demand Estimation,
`docs/features.md` § AI-1, P0) layers a maintenance-schedule lookup over**.
Two endpoints in particular are AI-1's primary inputs:

- `GET /stats/age-mileage-matrix` — 42-cell (age × mileage) cohort grid. AI-1
  multiplies these counts by per-cohort parts-replacement frequencies to
  estimate demand volume.
- `GET /stats/high-mileage-segments` — top 20 (`MARKE`, `KOMERCINIS_PAV`)
  combinations among `RIDA > 200000` vehicles. AI-1 uses the (make, model,
  avg-age, avg-mileage) tuples to key into a maintenance-schedule lookup.

AI-1's predictive logic and maintenance data source remain out of scope here
(features.md flags both as open questions). DB-5 ships only the descriptive
cohort dimensions; the seven endpoints' contracts are designed to be
backwards-compatible additive — AI-1 does NOT need to reshape them.

## Architecture

```mermaid
flowchart LR
    A[React<br/>routes/_layout/age-mileage.tsx] -->|GET /snapshots/latest| B[FastAPI<br/>vehicles.routes]
    B --> C[vehicles.services<br/>resolve_snapshot_date]
    C --> D[(Postgres<br/>vehicle_snapshots<br/>+ import_log)]
    A -->|404 → empty state| A
    A -->|200 → fan-out| E[7 react-query queries]
    E -->|/stats/by-production-year| B
    E -->|/stats/by-first-lt-reg-year| B
    E -->|/stats/by-mileage| B
    E -->|/stats/age-mileage-matrix| B
    E -->|/stats/by-body-type| B
    E -->|/stats/avg-mileage-by-age| B
    E -->|/stats/high-mileage-segments| B
    B --> F[vehicles.stats<br/>stats_by_production_year<br/>stats_by_first_lt_reg_year<br/>stats_by_mileage<br/>stats_age_mileage_matrix<br/>stats_by_body_type<br/>stats_avg_mileage_by_age<br/>stats_high_mileage_segments]
    F --> D
    E --> G[Widget grid:<br/>3 BarCharts + 1 LineChart<br/>+ 1 BarChart + 1 Chakra Grid heatmap<br/>+ 1 DataTable]
    G --> A
```

## Shared bucket / threshold constants (load-bearing)

Promoted into `backend/app/modules/vehicles/stats.py` as **module-public**
constants in T01 — every downstream task imports from this single source so
the spec's "DO NOT redefine" rule is enforced at the type level.

```python
# fleet-overview-dashboard REQ-6 — also REQ-4 / REQ-6 of dashboard-age-mileage
AGE_BUCKETS_ORDER: tuple[str, ...] = (
    "<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown",
)

# dashboard-age-mileage spec § Pre-resolved decision 2
MILEAGE_BUCKETS_ORDER: tuple[str, ...] = (
    "<50k", "50-100k", "100-200k", "200-300k", "300-500k", ">500k", "Unknown",
)

# dashboard-age-mileage spec § Pre-resolved decision 3
HIGH_MILEAGE_THRESHOLD_KM: int = 200_000
```

Half-open mileage boundaries (km): `<50k = RIDA < 50000`; `50-100k =
50000 ≤ RIDA < 100000`; `100-200k = 100000 ≤ RIDA < 200000`; `200-300k =
200000 ≤ RIDA < 300000`; `300-500k = 300000 ≤ RIDA < 500000`; `>500k =
RIDA ≥ 500000`; `Unknown = RIDA IS NULL`.

Production-year + first-LT-reg-year buckets (REQ-1 / REQ-2) are computed
per-request because the cap depends on `snapshot_year`. The helper
`_year_histogram_buckets(snapshot_year)` (private to `stats.py`, T03) returns
the stable `[Y-30, ..., Y, ">30 yrs", "Unknown"]` label sequence so the
route's response order is deterministic and zero-count-safe.

## File plan

### Create

- `backend/tests/vehicles/test_age_mileage_stats.py` — integration tests for
  the 7 stats endpoints (populated + empty-DB matrices, REQ-14).
- `backend/tests/vehicles/fixtures/sample-age-mileage.csv` — hand-crafted
  ≤30-row fixture covering all 7 age × 6 mileage cells, ≥9 distinct
  `KEB_PAVADINIMAS` values, ≥21 distinct (`MARKE`, `KOMERCINIS_PAV`)
  combinations with `RIDA > 200000`, ≥3 in-range production years + ≥1
  `>30 yrs` + ≥1 NULL row (REQ-14 acceptance).
- `frontend/src/components/AgeMileage/ProductionYearChart.tsx`
- `frontend/src/components/AgeMileage/FirstLtRegYearChart.tsx`
- `frontend/src/components/AgeMileage/MileageChart.tsx`
- `frontend/src/components/AgeMileage/AgeMileageMatrix.tsx` — Chakra `Grid`
  heatmap (NO Recharts).
- `frontend/src/components/AgeMileage/BodyTypeChart.tsx`
- `frontend/src/components/AgeMileage/AvgMileageByAgeLine.tsx`
- `frontend/src/components/AgeMileage/HighMileageSegmentsTable.tsx` — wraps
  `<DataTable>` from `frontend/src/components/DataTable/`.
- `frontend/src/components/AgeMileage/ProductionYearChart.test.tsx`
- `frontend/src/components/AgeMileage/FirstLtRegYearChart.test.tsx`
- `frontend/src/components/AgeMileage/MileageChart.test.tsx`
- `frontend/src/components/AgeMileage/AgeMileageMatrix.test.tsx`
- `frontend/src/components/AgeMileage/BodyTypeChart.test.tsx`
- `frontend/src/components/AgeMileage/AvgMileageByAgeLine.test.tsx`
- `frontend/src/components/AgeMileage/HighMileageSegmentsTable.test.tsx`
- `frontend/src/routes/_layout/age-mileage.tsx` — TanStack Router file route
  + page component (REQ-9..REQ-13).
- `frontend/src/routes/_layout/-age-mileage.test.tsx` — vitest unit tests
  for the route shell (loading / empty / error / header byte-exact). The
  `-` prefix is mandatory inside `routes/_layout/` so TanStack Router does
  NOT treat it as a route.
- `frontend/src/routes/_layout/-age-mileage-flow.test.tsx` —
  integration-shaped vitest test that mounts the page with all 8 fetches
  (`/snapshots/latest` + 7 stats) mocked happy-path and asserts header +
  each widget's `data-testid` is in the DOM (REQ-15).

### Modify

- `backend/app/modules/vehicles/stats.py` — promote `_AGE_BUCKETS_ORDER` to
  the public name `AGE_BUCKETS_ORDER`; add `MILEAGE_BUCKETS_ORDER` and
  `HIGH_MILEAGE_THRESHOLD_KM` constants; add 7 new helpers
  (`stats_by_production_year`, `stats_by_first_lt_reg_year`,
  `stats_by_mileage`, `stats_age_mileage_matrix`, `stats_by_body_type`,
  `stats_avg_mileage_by_age`, `stats_high_mileage_segments`) plus the
  private `_year_histogram_buckets` helper.
- `backend/app/modules/vehicles/routes.py` — add 7 `GET /stats/*` route
  handlers. Each accepts optional `snapshot_date=YYYY-MM-DD`, requires
  `current_active_user`, and uses the empty-DB-404 pattern already in
  the file (`/stats/total` is the canonical reference).
- `backend/app/modules/vehicles/schemas.py` — add 7 response models
  (`StatsByProductionYear`, `StatsByFirstLtRegYear`, `StatsByMileage`,
  `StatsAgeMileageMatrix`, `StatsByBodyType`, `StatsAvgMileageByAge`,
  `StatsHighMileageSegments`) plus their `*Item` row models.
- `frontend/src/lib/dashboard.ts` — extend with 7 new `*QueryOptions()`
  factories + matching TS interfaces (`StatsByProductionYear`,
  `ProductionYearItem`, `StatsByMileage`, `MileageItem`,
  `StatsAgeMileageMatrix`, `AgeMileageMatrixCell`, etc). Reuse the existing
  `dashboardStatsQueryKeyPrefix = ["vehicles", "stats"] as const` so the
  Retry button's `invalidateQueries({queryKey: ["vehicles", "stats"]})`
  refetches the new queries too (no second key prefix needed — the
  fleet-overview queries and the age-mileage queries share the same prefix).
- `frontend/src/components/Common/Sidebar.tsx` — change the existing
  `Age & Mileage` nav entry's `to` from `/age` to `/age-mileage`. Label
  unchanged. Spec § Pre-resolved decision 12.

### Untouched (reused verbatim)

- `backend/app/modules/vehicles/services.py` — `resolve_snapshot_date` is
  imported as-is. NO new helpers land here.
- `backend/app/modules/vehicles/models.py` — `vehicle_age_years` is the
  materialized derived column from `data-ingestion-tp` REQ-1; this spec
  reads it. **DO NOT recompute, DO NOT add a column.**
- `frontend/src/components/DataTable/` — reused by the high-mileage
  segments widget without modification.
- `frontend/src/lib/auth.ts` — `AuthUnauthorizedError` / `AuthNetworkError`
  re-imported by the new `lib/dashboard.ts` factories; no edits.

## Data model

Backend response shapes (snake_case preserved across the boundary, mirrors
existing `lib/dashboard.ts` types):

| Endpoint | Response model | Item shape |
|---|---|---|
| `/stats/by-production-year` | `StatsByProductionYear` | `{bucket: str, count: int}` |
| `/stats/by-first-lt-reg-year` | `StatsByFirstLtRegYear` | `{bucket: str, count: int}` |
| `/stats/by-mileage` | `StatsByMileage` | `{bucket: str, count: int}` |
| `/stats/age-mileage-matrix` | `StatsAgeMileageMatrix` | `{age_bucket: str, mileage_bucket: str, count: int}` |
| `/stats/by-body-type` | `StatsByBodyType` | `{bucket: str, count: int}` |
| `/stats/avg-mileage-by-age` | `StatsAvgMileageByAge` | `{age_bucket: str, avg_rida_km: float \| null, count_with_rida: int}` |
| `/stats/high-mileage-segments` | `StatsHighMileageSegments` | `{marke: str, komercinis_pav: str, count_high_mileage: int, avg_rida_km: float, avg_age_years: float \| null}` |

Every envelope additionally carries a top-level `snapshot_date: date`.

No new DB tables, no new columns, no new indexes. Existing indexes on
`vehicle_snapshots(snapshot_date)`, `(snapshot_date, …)`, `gamybos_metai`,
and `pirm_reg_data_lt` (shipped by `data-ingestion-tp` REQ-2) cover all
seven `GROUP BY` queries.

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/by-production-year` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsByProductionYear` · 404 empty-DB | `current_active_user` |
| GET | `/api/v1/vehicles/stats/by-first-lt-reg-year` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsByFirstLtRegYear` · 404 empty-DB | `current_active_user` |
| GET | `/api/v1/vehicles/stats/by-mileage` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsByMileage` · 404 empty-DB | `current_active_user` |
| GET | `/api/v1/vehicles/stats/age-mileage-matrix` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsAgeMileageMatrix` (42 items) · 404 empty-DB | `current_active_user` |
| GET | `/api/v1/vehicles/stats/by-body-type` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsByBodyType` (top 8 + Other + Unknown) · 404 empty-DB | `current_active_user` |
| GET | `/api/v1/vehicles/stats/avg-mileage-by-age` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsAvgMileageByAge` (7 items) · 404 empty-DB | `current_active_user` |
| GET | `/api/v1/vehicles/stats/high-mileage-segments` | `?snapshot_date=YYYY-MM-DD` (opt) | `StatsHighMileageSegments` (≤20 items) · 404 empty-DB | `current_active_user` |

OpenAPI delta is auto-generated by FastAPI; the frontend client is
regenerated via `make generate-client` (existing convention). Note that
`lib/dashboard.ts` is hand-rolled (per the precedent set by
`fleet-overview-dashboard`) — the OpenAPI client is not the consumer for
this surface, but the schema delta still drives `openapi.json` for
downstream tooling.

## Test strategy

- **Unit (backend, services-level)**: pure-function tests for
  `_year_histogram_buckets(snapshot_year)` — assert label sequence is
  `[str(Y-30), …, str(Y), ">30 yrs", "Unknown"]` (33 labels) for a fixed
  `Y`. Lives at top of `backend/tests/vehicles/test_age_mileage_stats.py`.
- **Integration (backend, route + DB)**: 7 happy-path tests (one per
  endpoint) ingesting `sample-age-mileage.csv` via the existing
  testcontainer fixture pattern from `fleet-overview-dashboard` REQ-13;
  7 empty-DB tests asserting `404 {"detail": "no snapshots ingested
  yet"}`; 7 explicit-pin tests asserting 200 + correctly-empty bodies.
  All gated behind `make check-backend` (REQ-14).
- **Unit (frontend, per-widget)**: 7 vitest files (one per widget under
  `components/AgeMileage/`) asserting the expected primitive renders
  (`<BarChart>` / `<LineChart>` / `<DataTable>` / Chakra `Grid` for the
  matrix) given a hand-crafted prop. The matrix test ALSO asserts exactly
  42 cells with `data-age-bucket` + `data-mileage-bucket` covering the
  full Cartesian product exactly once (REQ-15 acceptance).
- **Integration (frontend)**:
  `frontend/src/routes/_layout/-age-mileage-flow.test.tsx` mounts the
  route inside a `RouterProvider` with all 8 fetches mocked happy-path,
  asserts the header byte-exact, asserts each of the 7
  `data-testid`s is present, and asserts that the empty-state copy is
  ABSENT. A second test mocks `/snapshots/latest` to 404 and asserts the
  empty-state copy is present + that no `/stats/*` request was issued.
  A third test asserts the loading + error states' byte-exact strings.
- **Browser-probe (qa-engineer, ADR-0020)**: a single qa-engineer task at
  the end runs the two-pass populated + empty probe per REQ-16, captures
  console + network + DOM snapshots, and appends findings to `notes.md`.
  NOT a `/loop` gate (per ADR-0002).

## Risks & rollback

- **Risk**: REQ-7's `(MARKE, KOMERCINIS_PAV)` GROUP BY runs over a
  ~2.4M-row table and the spec budgets <1.5s p95 — slightly tighter than
  the other six endpoints' <1s budget.
  - **Mitigation**: the existing `ix_vehicle_snapshots_snapshot_date`
    index narrows the scan to ~2.4M rows; the GROUP BY happens in memory.
    If p95 misses, fall back to a partial index on
    `(snapshot_date, marke, komercinis_pav) WHERE rida > 200000` —
    deferred until measurement justifies it.
- **Risk**: Heatmap color ramp drift between vitest (jsdom — no real CSS)
  and browser (real Chakra theme). Vitest unit test would pass while the
  visible cell colors are wrong.
  - **Mitigation**: vitest asserts only structural invariants (cell
    count, `data-*` attributes, `data-testid`); the qa-engineer browser-
    probe (REQ-16) is the source of truth for visual rendering and
    captures populated + empty screenshots into `notes.md`.
- **Risk**: Production-year + first-LT-reg-year endpoints encode a
  31-year cap relative to `snapshot_year` — a fixture pinned to a
  hard-coded snapshot date drifts as time passes (the `>30 yrs` overflow
  bucket grows).
  - **Mitigation**: the integration tests assert the bucket SEQUENCE
    (oldest year first) and the `>30 yrs` + `"Unknown"` overflow placement
    relative to `snapshot_year` — NOT absolute year labels — so the
    fixture stays correct without time-mocking.
- **Risk**: The `Nuasmeninta` literal can land in `marke` /
  `komercinis_pav` per `findings.md` and would surface in REQ-7's table.
  - **Mitigation**: pre-resolved decision 14 — pass-through, no special
    UI handling. The fixture deliberately does NOT include
    `Nuasmeninta` rows; a follow-up note in `notes.md` flags the
    behaviour for the qa-engineer's manual review.
- **Rollback**: `git revert <commit>` is safe — no Alembic migration, no
  schema change, no new dependencies. The 7 new `/stats/*` endpoints are
  additive; reverting them does not affect the six existing
  fleet-overview-dashboard endpoints. The frontend route is purely
  additive (new file); reverting drops it without affecting the existing
  routes. The Sidebar `to: /age` → `to: /age-mileage` edit is the only
  user-visible change to existing UI; reverting restores the dead link
  to its prior dead state.

## Dependencies

Upstream specs that must be done first (all already shipped):

- `docs/specs/data-ingestion-tp/spec.md` — REQ-1 (`vehicle_age_years`
  derived column), REQ-2 (indexes), REQ-11
  (`services.resolve_snapshot_date` + `/snapshots/latest`).
- `docs/specs/fleet-overview-dashboard/spec.md` — REQ-6 (the 7 age
  buckets, currently `_AGE_BUCKETS_ORDER` in `stats.py`), REQ-7 (404
  empty-state contract), REQ-12 (`<DataTable>` retry-button styling),
  REQ-15 (two-pass browser-probe pattern).
- `docs/specs/table-foundation/spec.md` — `<DataTable>` primitive used by
  REQ-11 widget 7.

Downstream consumer (out of scope for this spec):

- `docs/features.md` § AI-1 — Parts Demand Estimation. Reads the seven
  endpoints shipped here.

## Decisions recorded

No new ADRs. This spec relies on existing ADRs:

- ADR-0001 (FastAPI), ADR-0003 (modular monolith), ADR-0005 (uv),
  ADR-0006 (gate aggregation), ADR-0007 (auth), ADR-0012 (TanStack
  Router), ADR-0014 / ADR-0019 (Argon2 / pwdlib), ADR-0020 (browser-probe).
