# Implementation notes — feature-fleet-overview-trends

> One LEAN-pass commit covering all 9 tasks (2026-04-29).

## T01 + T02 — `/stats/registrations-by-month` (REQ-1, REQ-3)

- New 17-row fixture `backend/tests/vehicles/fixtures/sample-stats.csv`
  spanning 12 distinct brands and 11 distinct months inside the
  trailing 24-month window (snapshot pinned to 2026-01-01). Includes
  one out-of-window row (LADA, 2010-09-25) and one NULL `PIRM_REG_DATA_LT`
  row (NISSAN) to exercise the exclusion paths.
- `_compute_24_month_window(snapshot_date)` returns
  `(window_start_inclusive, window_end_exclusive, labels)` so the SQL
  `BETWEEN`-style predicate (`>= start AND < end_exclusive`) and the
  Python zero-fill iteration share a SINGLE source of truth (Risk C).
  The `< end_exclusive` form ensures the snapshot's month is fully
  included regardless of the snapshot's day-of-month (e.g.
  snapshot=2026-01-01 still captures rows registered on 2026-01-31).
- `date_trunc('month', ...)` returns a `datetime`/`date` at the 1st of
  the month — formatted via `strftime("%Y-%m")` to match the canonical
  label.
- Added the runtime `from datetime import date` to `stats.py` (was
  TYPE_CHECKING-only) since `_compute_24_month_window` constructs
  `date(...)` instances at runtime.

## T03 + T04 — widening `/stats/top-brands` with `limit` (REQ-2)

- **Load-bearing FastAPI quirk**: `Annotated[BrandModelFilters, Query()]`
  STOPS expanding the Pydantic model into individual query params as
  soon as ANY sibling scalar `Query(...)` param is added to the same
  handler. This produced a request-time 422
  (`loc=["query","filters"]: Field required`). The known
  `Depends(BrandModelFilters)` workaround crashes on default-factory
  list fields (`Input should be a valid list, input_value=<factory>`)
  per the existing T03/T04 comment.
- Resolution: introduced a `_brand_model_filters_query` Depends factory
  in `routes.py` that re-declares the 8 envelope axes as individual
  query-param signatures. The factory then constructs `BrandModelFilters`
  so the model's `model_validator` (year-inversion 422) still fires.
  Pydantic `ValidationError` is caught and re-raised as
  `fastapi.RequestValidationError` so the HTTP boundary returns the
  standard 422 the existing tests expect.
- `stats_top_brands(..., *, limit: int | None = None)` falls back to
  `_TOP_BRANDS_LIMIT = 20` when `limit is None` so legacy callers see
  byte-equivalent behaviour.

## T05 — `lib/dashboard.ts` factories (REQ-5)

- 2 new `*QueryOptions()` factories appended at the end of the file.
- Top-brands KPI query key carries an object suffix
  (`["vehicles", "stats", "top-brands", { limit: 10 }]`) so this
  Fleet Overview KPI fetch is distinguishable from any future
  filter-aware top-brands query (per spec REQ-5).
- Local `StatsRegistrationsByMonth` / `StatsTopBrands` interfaces are
  NOT exported (knip would flag them otherwise — they're file-local).
  The `MonthlyRegistrationItem` + `TopBrandItem` row interfaces ARE
  exported so the components can `import type {...}`.
- The fetch helpers `fetchStatsRegistrationsByMonth` /
  `fetchStatsTopBrandsKpi` are also file-local for the same reason.

## T06 + T07 — `<MonthlyRegistrationsChart>` + `<TopBrandsKPI>`

- Recharts X-axis tick text gets word-wrapped into separate `<tspan>`
  elements; jsdom's `textContent` concatenates them WITHOUT spaces.
  The `MMM YYYY` test therefore matches a regex shape
  `/^(Jan|...|Dec)\s?\d{4}$/` rather than a byte-exact `Feb 2024`
  string — the visual rendering still includes the space because the
  `<tspan dx>` adds horizontal spacing on the rendered SVG, but
  jsdom strips it during `textContent` extraction.
- `formatMonthLabel` is hand-rolled to avoid the `new Date("2024-02")`
  Safari parsing quirk (Safari treats day-less ISO dates differently).
  Uses `Date.UTC(year, month - 1, 1)` so the formatter is timezone-
  independent.
- `TopBrandsKPI` mirrors the `BrandModel/BrandsChart` styling pattern:
  `BarChart layout="vertical"`, theme tokens via
  `system.token.var(...)`, `Other` bar gets `ui.text.muted` fill (same
  rule as Brand & Model). Tooltip exported as `TopBrandsKPITooltip` so
  the unit test asserts byte-exact `1,234` formatting without driving
  a synthetic mouse-over.

## T08 — Wire into `routes/_layout/index.tsx`

- Statistics queries grew from 8 → 10 entries. Both new widgets ride the
  same `statsEnabled` predicate as the existing 7 — pointer-gated.
- Both new widgets render full-width on their own row (per ADR-0027)
  between the 3-card totals `<SimpleGrid>` and the existing
  `<VStack data-testid="charts-grid">`.
- The Retry button's existing
  `invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })` covers
  the 2 new queries via prefix-match — NO Retry handler change.

## T09 — Flow-test extension

- Updated `-fleet-overview-flow.test.tsx` to mock the 2 new endpoints
  and assert (a) both render in the success branch, (b) NEITHER fires
  when the pointer 404s, (c) the shared error UI fires when one stats
  query fails, (d) Retry re-fetches the failing query.
- Also updated `-index.test.tsx` (downstream test of the same route)
  from "exactly 9 fetches" → "exactly 11 fetches" + added the 2 new
  endpoint URL assertions. This is necessary maintenance for the route
  wiring change in T08.

## Gate

- `make check-backend` green except the pre-existing
  `test_index_ddl_constant` (explicitly not in scope).
- `make check-frontend` green (exit 0).
