# dashboard-import-origins notes

### T06 notes

- Implemented `services.stats_brand_by_origin` with 3 round-trips: top-10
  brand picker (count desc, MARKE asc), top-5 origin picker (NULL/empty
  excluded), per-(marke, kilmes_salis) GROUP BY filtered to top-10 brand
  set. Python rollup buckets out-of-top-5 origins (incl. NULL/empty) into
  `Other` per brand; per-brand `counts` always carry the stable key set
  `[*top_origins, "Other"]`.
- Mounted `GET /api/v1/vehicles/stats/brand-by-origin` on the existing
  vehicles router; empty-DB-404 contract reuses `resolve_snapshot_date`.
- Surprise: ruff RUF002/RUF003 flagged `×` (multiplication sign) in
  comments/docstrings — replaced with ASCII `x` across new code and the
  T06 test block.

### T07 notes

- Implemented `services.stats_avg_age_by_origin` as a single SQL `GROUP BY
  KILMES_SALIS` with `COUNT(*)` and `AVG(vehicle_age_years) FILTER (...)`,
  ordered by count desc + code asc, `LIMIT TOP_N_ORIGIN_HEATMAP=10`.
  NULL/empty `KILMES_SALIS` excluded via `WHERE` clause.
- Mounted `GET /api/v1/vehicles/stats/avg-age-by-origin` reusing the
  existing 404-on-no-snapshots pattern.
- Hand-computed reference: snapshot 2026-01-01 yields ages from
  `gamybos_metai` (most rows) and one `pirm_reg_data` fallback for AUDI Q5
  (CHE, age=5). DEU mean = (11+9)/2 = 10.0 verified against fixture.

### T08 notes

- Implemented `services.stats_origin_bloc_breakdown` as a single SQL
  `GROUP BY` over a SQLAlchemy `case()` expression projecting NULL/'' →
  Unknown, 'LTU' → Domestic, IN(EU_MEMBER_ISO3) → EU, else → Non-EU.
- Python post-step seeds all 4 buckets via `dict.fromkeys(_BLOC_ORDER, 0)`
  so missing buckets always render as count=0 in fixed Domestic / EU /
  Non-EU / Unknown order.
- Fixture exercises all 4 buckets: Domestic=1 (LTU), EU=10 (DEU×2 + 8
  singletons), Non-EU=8 (USA/JPN/KOR/GBR/CHE/NOR/CAN/AUS), Unknown=1
  (empty). Sum=20.
- Mounted `GET /api/v1/vehicles/stats/origin-bloc-breakdown` reusing the
  shared 404-on-no-snapshots resolver pattern.

### T09 notes

- Mirrored `lib/regional.ts` shape: shared `AuthUnauthorizedError` /
  `AuthNetworkError` / re-imported `DashboardEmptyError` (no new local
  subclasses). 6 `*QueryOptions()` factories for the owned endpoints; the
  `/snapshots/latest` factory is intentionally NOT redefined — callers
  import `dashboardSnapshotPointerQueryOptions` from `lib/dashboard.ts`.
- 13 TS interfaces match backend Pydantic snake_case verbatim;
  `BlocBreakdownItem.bloc` narrows to the `"Domestic"|"EU"|"Non-EU"|"Unknown"`
  literal union (mirrors backend `Literal[...]`).
- Tests parametrize 200/401/404/network across all 6 factories (24 cases)
  + 6 factory-shape cases + type-surface checks = 34 vitest tests, all
  green; eslint/tsc/prettier clean.

### T10 notes

- `OriginBlocDonut` mirrors `Regional/UrbanRuralDonut`: 4-slice PieChart
  (innerRadius 50, outerRadius 90), insertion order preserved verbatim
  from backend (`Domestic` -> `EU` -> `Non-EU` -> `Unknown`); 1 fill per
  bloc via a typed `Record<bloc, token>` (primary / secondary / warning /
  text.secondary).
- `OriginBar` mirrors `AgeMileage/MileageChart`: BarChart with primary
  fill, border-stroke grid, compact `k`/`M` Y-tick formatter, and
  `Intl.NumberFormat("en-US")` tooltip values.
- 5 vitest tests pass (donut: 4 slices + 4 byte-exact labels + testid;
  bar: 17 bars for top-15+Other+Unknown + byte-exact "Other" + testid).
- Scoped gate green: vitest, eslint, tsc, prettier.

### T11 notes

- 6-color palette (primary / secondary / success / warning / error /
  text.secondary) shared between `OriginByYearArea` and
  `BrandByOriginBar` so origin-color identity is consistent across the
  stacked-area + stacked-bar pair; `Other` always lands on the
  text.secondary slate (palette index 5).
- `AvgAgeByOriginBar` is a single-series BarChart on `avg_age_years`
  with a `years` tooltip suffix; null `avg_age_years` propagates as
  Recharts missing-value (test asserts no throw).
- Surprise: Recharts cartesian `<Legend>` collapses plot height to 0 in
  jsdom for stacked Area/Bar charts (XAxis tick measurement is unstable
  → `<rect ... height="0">` for the chart body, 0 area-area / bar-rect
  elements). Replaced with a Chakra `<HStack>` legend BELOW the chart
  for both stacked components — keeps byte-exact "Other" in DOM AND
  gives Recharts the full plot rect. `OriginBar`/`AvgAgeByOriginBar`
  don't need this since they're single-series.
- 10 new vitest tests (3 area + 3 stacked bar + 4 avg-age) all green;
  scoped gate clean (vitest, eslint, tsc, prettier); `make
  check-frontend` exit 0.

### T13 notes

- Mirrored `_layout/age-mileage.tsx` shell verbatim: pointer-gates 6
  stats fan-out via `enabled: pointerQuery.data !== undefined &&
  !pointerQuery.isError`; empty-DB sentinel via `instanceof
  DashboardEmptyError`; Retry invalidates the shared
  `importOriginsQueryKeyPrefix = ["vehicles","stats","import-origins"]`
  prefix so all 6 stats queries refetch in one shot.
- 4 frozen UI strings hoisted byte-exact (em-dash U+2014 in
  HEADER_PATTERN). 5 vitest cases (loading / empty + no-fetch /
  error + Retry-prefix / header byte-exact / charts-grid placeholder)
  all green; eslint, tsc, prettier clean.
- routeTree.gen.ts regenerated by `npx vite build` (TanStack Router
  plugin); file is gitignored so no commit churn.

### T12 notes

- `OriginCountyMatrix` mirrors `AgeMileage/AgeMileageMatrix` styling
  pattern: Chakra `<Grid>` (no Recharts), single-hue ramp on `ui.primary`
  via inline `style={{ opacity }}`, tier integer 0..4 surfaced as
  `data-color-tier` for jsdom-friendly assertions.
- Defensive zero-fill via `Map<"county|origin", number>`: REQ-3 lets the
  backend omit zero-count tuples; absent cells render `0` and tier 0.
- 6 vitest tests cover root testid, 100-cell shape, byte-exact testid
  pattern `cell-{county}-{origin}`, Cartesian coverage, peak tier=4, and
  the absence-as-zero contract on a sparse 3-item fixture.
- Scoped gate green: vitest 6/6, eslint, tsc, prettier all clean.

### T14 notes

- Replaced the `<div data-testid="charts-grid" />` placeholder with a
  Chakra `<SimpleGrid columns={{base:1, md:2, lg:3}} gap={4}>` carrying
  the canonical 6-widget order: bloc donut, origin bar, year area,
  county matrix, brand stacked bar, avg-age bar.
- Each widget wrapped in `<Box data-testid="…">` for integration-test
  reach; non-null `data!` assertions are safe because Branches 3 (any
  stats pending) + 4 (any stats error) short-circuit before Branch 5.
- Sibling pattern (`age-mileage.tsx`) used `{base:1, lg:2}`; T14 uses
  `{base:1, md:2, lg:3}` per task spec — desktop renders 3 cols, fits 6
  widgets in two rows, identical to the rest of the dashboard fleet.
- Scoped gate green: vitest 6/6 (1 new + 5 carried), eslint, tsc,
  prettier all clean. Attempt 1 succeeded.

### T15 notes

- Added new `{ label: "Import Origins", icon: FiGlobe, to: "/import-origins" }`
  to `Sidebar.tsx` immediately after the legacy `Import Origins → /origins`
  placeholder; existing entries unchanged in label/target/order/icon.
- Sidebar now has TWO links labelled "Import Origins" (legacy `/origins`
  + new dashboard `/import-origins`); test uses `getAllByRole(...)` and
  asserts both hrefs are present. Total nav items: 9 → 10.
- Updated `Sidebar.test.tsx` synthetic router to register `/import-origins`
  + extended the post-T14 list-equality assertion to include the new row.
- Scoped gate green: vitest 23/23, eslint, tsc, prettier all clean.
  Attempt 1 succeeded.

### T16 notes

- Mirrored `-age-mileage-flow.test.tsx`: synthetic router re-parents real
  `_layout` + `/import-origins` routes; `vi.spyOn(globalThis, "fetch")`
  with fresh-`Response`-per-call; ResizeObserver + getBoundingClientRect
  polyfills for Recharts.
- Two tests: (a) happy-path — header byte-exact, all 6 chart-wrapper
  testids, 4 `.recharts-pie-sector` slices, 4 byte-exact bloc labels,
  no spinner, no error; (b) empty — pointer 404 → byte-exact copy + 0
  `/stats/*` requests.
- Surprise: `Unknown` collides between the bloc legend and the OriginBar
  X-axis tick (REQ-1's `Unknown` rollup). Scoped the bloc-label lookup
  to `within(getByTestId("chart-origin-bloc"))` instead of global
  `getByText` so the assertion stays unambiguous.
- Scoped gate green: vitest 2/2, eslint, tsc, prettier all clean.
  Attempt 1 succeeded.

### T17 notes

- DROPPED — lean-mode Tier 1 #3 (browser-probe deferred to integration tests).
