# Design: Fleet Overview — Trends Widgets

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Add 1 new aggregate endpoint (`GET /api/v1/vehicles/stats/registrations-by-month`) and widen the existing `/stats/top-brands` endpoint with an OPTIONAL `limit` query param (1..20, default 20 for backward compat) — both following the established `vehicles/{routes,services,stats,schemas}` modular-monolith shape (ADR-0003) and the snapshot-pointer-gated empty-DB-404 contract every other `/stats/*` endpoint already enforces. On the frontend, append two `*QueryOptions()` factories to `lib/dashboard.ts` (re-using `dashboardStatsQueryKeyPrefix` so the existing Retry button invalidates them via prefix-match), ship two new Recharts components under `components/FleetOverview/` mirroring the existing `CategoryChart` / `BrandModel/TopBrandsChart` styling patterns, and grow the `_layout/index.tsx` fan-out from 8 → 10 query slots inserting both widgets ABOVE the 7-chart grid (full-width, ADR-0027). The two new widgets fold into the existing shared loading + error state machine — no new frozen UI strings, no per-widget partial rendering, no Retry-button code change.

## Architecture

```mermaid
flowchart LR
    A[Browser /] -->|fan-out 10 queries| B[lib/dashboard.ts factories]
    B -->|GET /stats/registrations-by-month| C1[routes.get_stats_registrations_by_month]
    B -->|GET /stats/top-brands?limit=10| C2[routes.get_stats_top_brands]
    C1 --> D1[services.resolve_snapshot_date]
    C2 --> D1
    C1 --> E1[stats.stats_registrations_by_month]
    C2 --> E2[stats.stats_top_brands<br/>limit param widened]
    E1 --> F[(Postgres<br/>vehicle_snapshots)]
    E2 --> F
    C1 -->|MonthlyRegItem[]| G1[<MonthlyRegistrationsChart><br/>Recharts LineChart]
    C2 -->|TopBrandItem[]| G2[<TopBrandsKPI><br/>Recharts horizontal Bar]
```

## File plan

Files this feature will create or modify. Grouped by module.

### Create

- `backend/tests/vehicles/test_stats_registrations_by_month.py` — REQ-1 + REQ-3 integration tests (happy path + empty-DB-404 + window-edge zero-fill).
- `backend/tests/vehicles/test_stats_top_brands_limit.py` — REQ-2 backward-compat regression + `limit=10` happy path + 422 boundaries.
- `frontend/src/components/FleetOverview/MonthlyRegistrationsChart.tsx` — Recharts `<LineChart>` over the 24-bucket payload. Card-wrapped, theme-token-styled, `cursor="default"`.
- `frontend/src/components/FleetOverview/MonthlyRegistrationsChart.test.tsx` — vitest unit test (REQ-8 #1).
- `frontend/src/components/FleetOverview/TopBrandsKPI.tsx` — Recharts horizontal `<BarChart>` (top-10 + optional `Other`); mirrors `BrandModel/TopBrandsChart` pattern.
- `frontend/src/components/FleetOverview/TopBrandsKPI.test.tsx` — vitest unit test (REQ-8 #2).

### Modify

- `backend/app/modules/vehicles/schemas.py` — add `MonthlyRegistrationItem` + `StatsRegistrationsByMonth` Pydantic models (append-only at the bottom of the file per the established convention).
- `backend/app/modules/vehicles/stats.py` — add `stats_registrations_by_month()` helper; widen `stats_top_brands()` to accept an optional `limit: int | None = None` parameter and thread it through `_top_n_with_other_bucket` (default branch keeps `_TOP_BRANDS_LIMIT = 20` byte-equivalent behaviour).
- `backend/app/modules/vehicles/routes.py` — add `GET /vehicles/stats/registrations-by-month` route handler; add `limit: int | None = Query(default=None, ge=1, le=20)` query param to `get_stats_top_brands` and forward it to the helper.
- `frontend/src/lib/dashboard.ts` — append `MonthlyRegistrationItem` / `StatsRegistrationsByMonth` types, `URL_STATS_REGISTRATIONS_BY_MONTH` const, `fetchStatsRegistrationsByMonth()` + `fetchStatsTopBrandsKpi()` (calls `/stats/top-brands?limit=10`), 2 new query keys, 2 new `*QueryOptions()` factories: `dashboardStatsRegistrationsByMonthQueryOptions()` + `dashboardStatsTopBrandsKpiQueryOptions()`.
- `frontend/src/routes/_layout/index.tsx` — import 2 new factories + 2 new components; add 2 new `useQuery` calls; grow `statsQueries` tuple from 8 → 10; render `<MonthlyRegistrationsChart>` and `<TopBrandsKPI>` between the 3-card `SimpleGrid` and the existing `<VStack data-testid="charts-grid">` block in the success branch.
- `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` — extend mocks to cover `/stats/registrations-by-month` + `/stats/top-brands` (`?limit=10` variant); assert both new widgets render in success; assert no requests to either new endpoint when pointer 404s; assert both fire on Retry.

## Data model

No DB schema changes. Two new wire-format Pydantic models (mirrored 1:1 by frontend TS interfaces in `lib/dashboard.ts`):

```python
class MonthlyRegistrationItem(BaseModel):
    month: str        # "YYYY-MM" zero-padded
    count: int        # >= 0

class StatsRegistrationsByMonth(BaseModel):
    snapshot_date: date
    items: list[MonthlyRegistrationItem]   # exactly 24 entries, chronological ASC
```

The existing `StatsTopBrands` schema (from `dashboard-brand-model`) is unchanged — only the route's query-param surface gains `limit`.

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/registrations-by-month` | `?snapshot_date=YYYY-MM-DD` (optional) | `StatsRegistrationsByMonth` (24-bucket items) · 404 `{"detail":"no snapshots ingested yet"}` byte-exact | `current_active_user` |
| GET | `/api/v1/vehicles/stats/top-brands` | `?limit=N` (optional, 1..20) + existing filter envelope | `StatsTopBrands` (top-N + optional `Other`); `limit` omitted → top-20 byte-equivalent to today | `current_active_user` |

OpenAPI delta is auto-generated; frontend client regenerated via `make generate-client` if used (this feature uses the hand-rolled `lib/dashboard.ts` carve-out, so the openapi-ts client is informational only).

## Test strategy

- **Backend integration** (`backend/tests/vehicles/test_stats_registrations_by_month.py`): hand-crafted fixture (≤20 rows) spanning ≥3 distinct months inside the trailing 24-month window relative to a pinned snapshot date, ≥1 row outside the window, ≥1 row with NULL `PIRM_REG_DATA_LT`. Asserts: 24 entries, chronological ASC order, last entry's month equals `<snapshot_date.year>-<snapshot_date.month>`, zero-fill for absent months, NULL + out-of-window rows excluded. Empty-DB test: 404 byte-exact.
- **Backend backward-compat regression** (`backend/tests/vehicles/test_stats_top_brands_limit.py`): a SEPARATE test asserting `GET /stats/top-brands` (no `limit`) returns the existing top-20 + `Other` envelope byte-equivalent to the `dashboard-brand-model` REQ-3 contract; a happy-path test for `?limit=10`; 422 tests for `limit=0` and `limit=21`. Fixture extends or reuses `backend/tests/vehicles/fixtures/sample-stats.csv` so it carries ≥11 distinct brands.
- **Frontend unit** (vitest): each new component (`MonthlyRegistrationsChart` + `TopBrandsKPI`) renders a Recharts primitive (`<LineChart>` / `<BarChart>` resp.) with mocked data; assertions cover X-axis label format (`MMM YYYY` for monthly) + count formatting via `Intl.NumberFormat("en-US")` (e.g., `1,234`).
- **Frontend integration flow** (`-fleet-overview-flow.test.tsx`): extended to mock the 2 new endpoints in success / empty / error / retry paths.
- **No e2e Playwright** — out of `/loop` gate scope (ADR-0002).

## Risks & rollback

- **Risk A — backward-compat regression on `/stats/top-brands`**. The endpoint is currently consumed by `dashboard-brand-model` REQ-3 (the Brand & Model dashboard). Widening it with an optional `limit` MUST keep the no-`limit` response byte-equivalent.
  - **Mitigation**: T03 below ships the regression test FIRST (assertion: GET with no `limit` returns `len(items) <= 21` and the response shape matches the existing schema verbatim, including the `applied_filters` envelope). T03 must be ✅ before T04 widens the helper signature. Pin the helper's `limit` default to `None` and thread it through `_top_n_with_other_bucket`'s already-parametric `limit` argument so the no-arg path runs the byte-identical SQL `LIMIT (limit + 1) = 21` plan.
- **Risk B — fan-out grows from 8 → 10 queries**. More parallel queries means more chances for one to flake and trip the shared error state. The existing 7 already share this contract; adding 2 keeps the same blast radius.
  - **Mitigation**: re-use `dashboardStatsQueryKeyPrefix` so Retry already invalidates the 2 new ones. No code path change in the Retry handler.
- **Risk C — 24-month bucket layout drift between SQL and Python pad**. The endpoint groups by `date_trunc('month', pirm_reg_data_lt)` in SQL but emits zero-filled buckets via a Python loop. A drift in the loop's start/end month vs the SQL window predicate would silently lose or duplicate rows.
  - **Mitigation**: derive both the SQL `BETWEEN` window and the Python iteration from a SINGLE Python helper (`_compute_24_month_window(snapshot_date)`) so the two cannot drift. The integration test's fixture covers a row exactly on each edge (1st-of-month boundaries) to lock the inclusive-vs-exclusive semantics.
- **Risk D — performance at 2.4M rows on the line-chart query**. Group-by on `date_trunc('month', pirm_reg_data_lt)` over a 24-month window relies on the existing `(pirm_reg_data_lt)` index from `data-ingestion-tp` REQ-2.
  - **Mitigation**: spec § Constraints sets a <500ms p95 target. If exceeded, follow-up spec adds Redis caching (deferred — Fleet Overview decision 9). T01 banner comment in `stats.py` should call out the index dependency for future maintainers.
- **Rollback**: `git revert <commits>` is safe — no schema changes, no migrations, no destructive ops. Frontend revert is independent of backend revert (the no-`limit` no-new-endpoint state is byte-equivalent to today). Backend revert without frontend revert leaves the frontend's 2 new queries 404'ing, which surfaces the shared error UI — degraded but not broken.

## Dependencies

Upstream specs that must be done first:
- `docs/specs/feature-fleet-overview-trends/spec.md` (this feature) — done (8 REQs, 0 open questions).
- `docs/specs/fleet-overview-dashboard/spec.md` — shipped; supplies the route shell, the snapshot-pointer fan-out pattern, frozen UI strings, and the empty-DB-404 contract this feature reuses.
- `docs/specs/dashboard-brand-model/spec.md` — shipped; supplies the existing `/stats/top-brands` endpoint widened in REQ-2.
- `docs/specs/data-ingestion-tp/spec.md` — shipped; supplies `services.resolve_snapshot_date`, the `(pirm_reg_data_lt)` index, and the byte-exact 404 body.

## Decisions recorded

- ADR-0021 (Chakra UI v3) — both new components use Chakra components + theme tokens only; no hardcoded hex colors.
- ADR-0027 (single graph per row) — the 2 new widgets each occupy their own full-width row above the existing chart grid.
- No new ADR is required by this feature; all conventions are pre-resolved by existing decisions and the spec's Pre-resolved decisions section.
