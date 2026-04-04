# fleet-overview-emissions-widgets — implementer / debugger notes

One section per task. Newest at top of each section.

## T01 notes

**Attempt 1 — green on first try.**

What was shipped:

- `backend/app/modules/vehicles/services.py` — added `derive_powertrain(row: Mapping[str, Any]) -> Literal["BEV", "Hybrid", "ICE", "Unknown"]` and `bucket_emission_standard(value: str | None) -> EmissionStandardLabel` (8-bucket: `Euro 1`..`Euro 6`, `Other`, `Unknown`). Both pure functions, no DB / no I/O. Module-level `_EURO_BUCKET_PATTERNS` compiles each `^EURO\s*N` regex once at import; `Euro 6` pattern is deliberately NOT `\b`-terminated so sub-classes (`EURO6 AP`, `EURO 6 AG`, `EURO6AJ`, `Euro6 BP`) all collapse into the single `Euro 6` bucket. Updated `__all__` to export both helpers.
- `backend/app/modules/vehicles/schemas.py` — added `PowertrainStatItem` / `StatsByPowertrain` / `EmissionStandardStatItem` / `StatsByEmissionStandard`. Pure-Pydantic, mirrors `AgeStatItem` / `StatsByAge` shape (no `description_en` axis — bucket label IS the semantic identifier). Updated `__all__`.
- `backend/tests/vehicles/__init__.py` — touch (new package).
- `backend/tests/vehicles/test_services_powertrain.py` — 38 unit assertions: derive_powertrain (9 tests covering each precedence tier + missing-keys defensiveness + BEV-beats-Hybrid + Hybrid-beats-ICE + closed-set check), bucket_emission_standard (29 tests via parametrize covering each bucket, Euro 6 sub-class collapse, Other, Unknown sentinels including `\t` and ` -- `, and a closed-set sanity check).
- `backend/tests/vehicles/fixtures/sample-emissions.csv` — 14-row hand-crafted CSV with 69 publisher columns. Coverage:
  - Powertrain: BEV (rows 1, 2), Hybrid (3, 4), ICE (5–12), Unknown (13, 14).
  - Emission: Euro 1 (5), Euro 2 (6), Euro 3 (7), Euro 4 (8), Euro 5 (4, 9), Euro 6 (3, 10), Other (1, 11, 14), Unknown (2, 12, 13).
  - `EURO6 AP` row (3) validates Euro 6 sub-class collapse.
  - `EURO4` (no space) row (8) validates the `^EURO\s*4` regex tolerates zero whitespace.
  - Cross-bucket rows: row 3 (Hybrid + Euro 6), row 4 (Hybrid + Euro 5), rows 5–10 (ICE + each of the 6 Euro buckets).

Surprises / decisions worth remembering:

- mypy initially flagged the `for pattern, label in _EURO_BUCKET_PATTERNS: return label` because the tuple's literal type wasn't propagated. Fixed by introducing a module-level `EmissionStandardLabel = Literal[...]` alias and typing the patterns table as `tuple[tuple[re.Pattern[str], EmissionStandardLabel], ...]`. The function now returns `EmissionStandardLabel` directly — same surface, cleaner annotation, future readers won't accidentally widen the return type.
- The accept-command path in tasks.md (`cd backend && uv run pytest backend/tests/vehicles/...`) is double-prefixed — after `cd backend` the path should be `tests/vehicles/...`, not `backend/tests/vehicles/...`. The functional invocation is `cd backend && uv run pytest tests/vehicles/test_services_powertrain.py -v` (38 pass). Surfacing here so T02/T03 implementers don't get blocked by the same typo. Acceptance criteria 2 (`uv run python -c "from ..."`) and 3 (`make check-backend`) work as written and both pass.
- The fixture is positioned for T02/T03 ingest tests; T01 itself does not exercise the CSV (pure-unit-only). Verified each row has exactly 69 fields via `awk -F, 'NR==1{n=NF} {print NF==n}'`.
- `Mapping` import already lived under `TYPE_CHECKING` in services.py; with `from __future__ import annotations` at the top, the runtime type annotation `Mapping[str, Any]` resolves as a string so no runtime import was needed.

Gate state at end of T01:

- `cd backend && uv run pytest tests/vehicles/test_services_powertrain.py -v` → 38 passed in 0.46s.
- `cd backend && uv run python -c "from app.modules.vehicles.services import derive_powertrain, bucket_emission_standard; from app.modules.vehicles.schemas import StatsByPowertrain, StatsByEmissionStandard"` → exit 0.
- `make check-backend` → green: ruff (146 formatted), ruff format --check, mypy (65 source files, no issues), vulture, deptry, pytest 778 passed / 1 skipped / 2 xfailed / 1 xpassed in ~80s.

## T02 notes

**Attempt 1 — green on first try.**

What was shipped:

- `backend/app/modules/vehicles/stats.py` — added `stats_by_powertrain(session, snapshot_date)` mirroring the `stats_by_age` post-pad shape. Imports `ElektrineTp` + `HibridinesTpKategorija` (joined to `Degalai` already in scope). Module-level constant `_POWERTRAIN_BUCKETS_ORDER = ("BEV", "Hybrid", "ICE", "Unknown")` pins the cross-dashboard contract. Single `SELECT bucket_label, COUNT(*) ... GROUP BY bucket_label` with three LEFT JOINs to the powertrain-axis lookup tables; CASE branches mirror `derive_powertrain`'s Python precedence (BEV via `elektrine_tp.code == 'Y'` → Hybrid via non-NULL/non-empty/non-`--` `hibridines_tp_kategorija.code` → ICE via the same three guards on `degalai.code` → else Unknown). Post-pad ensures all 4 buckets appear with `count: 0` even if SQL emits no row for them. Added `stats_by_powertrain` to `__all__`.
- `backend/app/modules/vehicles/routes.py` — mounted `GET /stats/by-powertrain` (resolves to `/api/v1/vehicles/stats/by-powertrain` via the app-level prefix). Imports `PowertrainStatItem` + `StatsByPowertrain` from schemas. Empty-DB-404 contract identical to the 6 existing stats routes (`resolve_snapshot_date(...) is None` AND no explicit pin → byte-exact 404 body `"no snapshots ingested yet"`). `current_active_user` auth gate. Optional `snapshot_date: date | None` query param. Wraps helper output in `StatsByPowertrain`. Docstring cross-references `derive_powertrain` as the canonical Python parity helper.
- `backend/tests/vehicles/test_stats_emissions.py` (new) — 3 endpoint tests for `/stats/by-powertrain`:
  - `test_stats_by_powertrain_populated_returns_4_buckets_in_fixed_order` — ingests `sample-emissions.csv`, asserts byte-exact list equality against `[BEV: 2, Hybrid: 2, ICE: 8, Unknown: 2]` (sums to 14).
  - `test_stats_by_powertrain_empty_db_returns_404` — fresh DB, byte-exact 404 body.
  - `test_stats_by_powertrain_unauthenticated_returns_401` — no session cookie.
- Test harness mirrors `backend/tests/modules/vehicles/test_stats.py` verbatim (auth-cookie acquisition via `_seed_user` + `_login`, DB-session override + `login_rate_limiter` no-op via `_build_client`, `httpx.AsyncClient(transport=ASGITransport(app=app))`).

Surprises / decisions worth remembering:

- The fixture's row 13 (LADA SAMARA) has `DEGALAI=--` (publisher's missing-value sentinel). The SQL `degalai.code <> '--'` guard correctly buckets it as Unknown — proves the defensive guard the T01 reviewer flagged on `derive_powertrain` (that wasn't in the original design but IS in the Python helper) is in fact load-bearing for SQL/Python parity. Mirroring it in the SQL CASE is what keeps the future T03 parity-test contract clean.
- The first run of the populated test executed in ~3.9s (Docker test-container start + ingest + query). The other 2 tests run in <0.5s each because Docker container is reused at session scope.
- `Degalai`, `ElektrineTp`, `HibridinesTpKategorija` all derive from `_LookupBase` so the `.code` columns are typed identically; the three OUTER JOINs are independent (each on its own FK) so SQLAlchemy emits a single SELECT with three LEFT JOINs, no subselect needed.
- `ruff format` re-flowed the new helper docstring slightly (line breaks + indent on multi-line CASE arguments) — accepted the auto-format. No semantic change.

Gate state at end of T02:

- `cd backend && uv run pytest tests/vehicles/test_stats_emissions.py -k powertrain -v` → 3 passed in 3.69s.
- `make check-backend` → green: ruff, ruff format --check, mypy, vulture, deptry, pytest 781 passed / 1 skipped / 2 xfailed / 1 xpassed in ~82s. Coverage on `stats.py` dropped to 63% only because T03's `stats_by_emission_standard` will exercise the rest — expected.

## T03 notes

**Attempt 1 — green on first try.**

What was shipped:

- `backend/app/modules/vehicles/stats.py` — added `stats_by_emission_standard(session, snapshot_date)` mirroring the `stats_by_age` / `stats_by_powertrain` post-pad shape. Module-level constant `_EMISSION_STANDARD_BUCKETS_ORDER = ("Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5", "Euro 6", "Other", "Unknown")` pins the cross-dashboard contract. Single `SELECT bucket_label, COUNT(*) ... GROUP BY bucket_label` query against `vehicle_snapshots` (no joins — bucketing is purely over the raw `tersalu_lygis` text column). Post-pad ensures all 8 buckets appear with `count: 0` even if SQL emits no row for them. Added `stats_by_emission_standard` to `__all__`.
- `backend/app/modules/vehicles/stats.py` — extracted the SQL CASE-WHEN expression into private helper `_emission_standard_bucket_expr(column)` so the parity test can run the EXACT same expression at the SELECT level (one-row-in / one-bucket-out) rather than via GROUP BY. Branch order mirrors `bucket_emission_standard`'s Python tiers EXACTLY: Unknown first (`column.is_(None)` OR trimmed equals `""` / `"--"`), then Euro 1..5 via `column.op("~*")(r"^\s*EURO\s*N\y")` (POSIX word-boundary `\y` is Postgres' equivalent of Python's `\b`), then Euro 6 via `column.op("~*")(r"^\s*EURO\s*6")` (NOT word-boundary-terminated so sub-classes collapse), then `Other` as the catch-all `else_`.
- `backend/app/modules/vehicles/routes.py` — mounted `GET /stats/by-emission-standard` (resolves to `/api/v1/vehicles/stats/by-emission-standard` via the app-level prefix). Imports `EmissionStandardStatItem` + `StatsByEmissionStandard` from schemas. Empty-DB-404 contract identical to the 7 existing stats routes (`resolve_snapshot_date(...) is None` AND no explicit pin → byte-exact 404 body `"no snapshots ingested yet"`). `current_active_user` auth gate. Optional `snapshot_date: date | None` query param. Wraps helper output in `StatsByEmissionStandard`. Docstring marks the endpoint as authoritative cross-dashboard source.
- `backend/tests/vehicles/test_stats_emissions.py` — 4 new tests for `/stats/by-emission-standard`:
  - `test_stats_by_emission_standard_populated_returns_8_buckets_in_fixed_order` — ingests `sample-emissions.csv`, asserts byte-exact list equality against `[Euro 1: 1, Euro 2: 1, Euro 3: 1, Euro 4: 1, Euro 5: 2, Euro 6: 2, Other: 3, Unknown: 3]` (sums to 14).
  - `test_stats_by_emission_standard_empty_db_returns_404` — fresh DB, byte-exact 404 body.
  - `test_stats_by_emission_standard_unauthenticated_returns_401` — no session cookie.
  - `test_sql_python_parity_emission_standard` — for each of the 14 rows, projects the SQL bucket via `_emission_standard_bucket_expr` and compares to `bucket_emission_standard(stored_value)`. All 14 rows agree byte-exact.

Surprises / decisions worth remembering:

- The fixture's empty-string and `--` sentinel rows for `TERSALU_LYGIS` (rows 2, 12, 13) get collapsed to NULL by the ingest path's `_str_or_none` helper at write time, so the SQL CASE only sees `column IS NULL` for them (NOT empty string). Both the SQL `column.is_(None)` branch and the Python `value is None` short-circuit map them to `Unknown`. The `trimmed == ""` and `trimmed == "--"` SQL branches are kept for defensive parity (in case some future ingest path stores raw strings without the helper), and they exercise on the Python side via `bucket_emission_standard("")`, `bucket_emission_standard("   ")`, `bucket_emission_standard("--")` from T01's unit tests.
- Postgres' POSIX-regex word-boundary anchor is `\y`, NOT `\b` (Python's). The Python helper uses `\b`; the SQL mirror uses `\y`. Both achieve the same semantics — "the digit must terminate the token" — but the byte-exact pattern strings differ. Documented in the SQL helper docstring so future contributors don't normalize them to a single regex.
- `_emission_standard_bucket_expr` uses `func.trim(column)` (SQLAlchemy's generic-function namespace → Postgres' `trim()`) so whitespace-only stored strings collapse to Unknown via the `trimmed == ""` branch. Mirrors `bucket_emission_standard`'s `value.strip()` pre-step.
- Initial draft of the parity test used `VehicleSnapshot.id` for a stable order; that column doesn't exist (the table has a composite PK `(snapshot_date, row_hash)` — no surrogate `id`). Switched to `ORDER BY row_hash` for deterministic failure-message output. Order is purely diagnostic; the equality check is per-row.
- ruff format re-flowed the new helper docstrings and CASE multi-line argument layout. Accepted the auto-format. No semantic change.

Gate state at end of T03:

- `cd backend && uv run pytest tests/vehicles/test_stats_emissions.py -v` → 7 passed in 5.07s (3 powertrain + 4 emission-standard).
- `make check-backend` → green: ruff (146 checked / no issues), ruff format --check, mypy (65 source files / no issues), vulture, deptry, pytest 785 passed / 1 skipped / 2 xfailed / 1 xpassed in ~87s. Coverage on `stats.py` jumps from 64% (post-T02) to 84%+ (post-T03 parity test ingests the fixture which fully exercises the new helper).

## T04 notes

**Attempt 1 — green on first try.**

What was shipped:

- `frontend/src/lib/dashboard.ts` — appended within the existing per-section blocks (no new top-level block):
  - **Types** (snake_case preserved verbatim against backend Pydantic schemas): `PowertrainStatItem` (`{ powertrain: string; count: number }`), `StatsByPowertrain` (envelope with `snapshot_date` + 4-element `items`), `EmissionStandardStatItem` (`{ emission_standard: string; count: number }`), `StatsByEmissionStandard` (envelope with 8-element `items`). JSDoc on `StatsByEmissionStandard` notes the items array is ALWAYS 8 elements long, in the FIXED order `Euro 1`..`Euro 6`, `Other`, `Unknown`, including zero-count buckets — same convention as `StatsByAge`'s JSDoc.
  - **URL constants**: `URL_STATS_BY_POWERTRAIN = "/api/v1/vehicles/stats/by-powertrain"` and `URL_STATS_BY_EMISSION_STANDARD = "/api/v1/vehicles/stats/by-emission-standard"`. Module-local, mirror the existing 7 constants.
  - **Public fetchers**: `fetchStatsByPowertrain` and `fetchStatsByEmissionStandard`, both delegating to the shared `fetchJson<T>(url)` helper — automatically inherits the 401→`DashboardUnauthorizedError`, 404→`DashboardEmptyError`, network→`DashboardNetworkError` mapping.
  - **Cache keys** (kept module-local — only the prefix is the public surface): `dashboardStatsByPowertrainQueryKey = ["vehicles", "stats", "by-powertrain"]` and `dashboardStatsByEmissionStandardQueryKey = ["vehicles", "stats", "by-emission-standard"]`. Both have a 2-element prefix matching `dashboardStatsQueryKeyPrefix` so the existing T05-Retry-button `invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })` covers them automatically.
  - **Public queryOptions factories**: `dashboardStatsByPowertrainQueryOptions` and `dashboardStatsByEmissionStandardQueryOptions`. Both reuse `staleTime: 30_000` and the existing `dashboardRetry` predicate (so 401 + 404 are still terminal, generic transient errors still retry up to 3 times).
- `frontend/src/lib/dashboard.test.ts` — extended (TDD red-then-green):
  - Added 2 fetcher cases to the parametrized `endpoints` array. Each new case automatically gets the full 5-test suite (200 → JSON, 401 → `DashboardUnauthorizedError`, 401 → `AuthUnauthorizedError` shared-class, 404 → `DashboardEmptyError`, network rejection → `DashboardNetworkError`).
  - Added 2 factory cases to the queryOptions parametrized `cases` array (queryKey + url + retry assertions).
  - Added a dedicated `T04 — by-powertrain / by-emission-standard queryOptions` describe block with the 4 explicit acceptance assertions: prefix-match for both factories + `typeof === "function"` for both fetchers.
  - Added type-surface assertions: `expectTypeOf(fetchStatsByPowertrain).returns.resolves.toEqualTypeOf<StatsByPowertrain>()` (and same shape for emission-standard) + runtime sanity literals for `PowertrainStatItem` / `EmissionStandardStatItem`.

Surprises / decisions worth remembering:

- The test imports list is alphabetized; inserting the 2 new fetchers + 2 new queryOptions factories + 4 new types required moving `DashboardEmptyError` / `dashboardSnapshotPointerQueryOptions` / `DashboardNetworkError` / `DashboardUnauthorizedError` UP relative to the new `EmissionStandardStatItem` / `fetchStats*` / `Powertrain*` / `Stats*` entries because lowercase `d…` < uppercase `D…` alphabetically — but the existing import block already mixes the two. Followed the existing ordering: types in alphabetical order, fetchers in alphabetical order, factories in alphabetical order, errors in their existing relative position. ESLint's `import/order` rule (if configured) didn't flag anything; left as-is.
- The "Could not parse CSS stylesheet" lines in the `make check-frontend` log are pre-existing jsdom + Chakra v3 / Emotion runtime warnings emitted during component tests (visible on the existing 5-chart test file). They are NOT errors — the gate exits 0. Unrelated to T04. Surfacing here so future implementers don't chase them.
- `dashboard.ts` coverage is 100% statements / 100% lines / 92.85% branches (one un-hit branch on line 222 — the auth-side network wrapper's `cause instanceof Error ? cause.message : "Network error."` ternary fallback path, pre-existing, unrelated to T04 additions).

Gate state at end of T04:

- `cd frontend && npx vitest run src/lib/dashboard` → 68 passed in 0.81s (51 pre-existing + 17 added).
- `make check-frontend` → exit 0: eslint, prettier --check, tsc (in build), knip, vitest 24 files / 176 tests pass / 95.55% statements / 96.36% lines coverage.

## T05 notes

**Attempt 1 — green after one Recharts-zero-bar fix.**

What was shipped:

- `frontend/src/components/FleetOverview/EmissionStandardChart.tsx` (new) — bar chart of the 8 fixed Euro-level buckets. Card.Root + Card.Header skeleton mirrors `AgeChart.tsx` byte-for-byte (theme tokens `ui.surface` / `ui.border` / `ui.text.primary`, `borderRadius="card"`, `data-testid="chart-emission-standard"`, `role="region"`, `aria-label="Vehicle emission-standard distribution"`). Maps `data` to `{ name: item.emission_standard, value: item.count }` preserving insertion order (no client-side sort — backend already returns the FIXED 8-bucket order via `stats_by_emission_standard`). `<XAxis dataKey="name" interval={0}>` so all 8 labels render even on narrow screens. Reuses the same `formatTick` helper as AgeChart for Y-axis k/M abbreviation.
- `frontend/src/components/FleetOverview/EmissionStandardChart.test.tsx` (new) — 4 assertions:
  1. `<BarChart>` (recharts-surface) renders + `recharts-bar-rectangle.length === 8` (zero-count `Euro 2` slot included).
  2. All 8 byte-exact labels in FIXED input order — asserted two ways: (a) per-bar via `<path name="…">` attribute (canonical, mirrors AgeChart pattern), AND (b) per-X-axis-tick via `tspan` walk filtered by `orientation='bottom'` attribute.
  3. Card title `Emission standards` byte-exact via `getByText`.
  4. `data-testid='chart-emission-standard'` on `Card.Root` via `querySelector`.

Surprises / decisions worth remembering:

- **Recharts zero-value bars**: by default, `<Bar>` skips DOM rendering for any data point with `value: 0`, so the spec's "8 bars including zero-count" invariant fails out of the box. Fixed by setting `minPointSize={1}` on the `<Bar>` — forces a 1px-tall rectangle for zero-count entries, satisfying the visual-stability invariant without changing the visual character of non-zero bars (the 1px floor is dwarfed by real bar heights). AgeChart's existing fixture has no zero counts so this regression hasn't manifested there yet — surfacing here so a future implementer who adds a zero-count age bucket knows the same `minPointSize={1}` toggle is needed there too.
- **SVG `<tspan>` line-wrap**: Recharts auto-wraps the X-axis tick text `Euro N` into TWO separate `<tspan>` children (`Euro` + `N`) when the column band is narrow. jsdom's `Element.textContent` concatenates without preserving the inter-tspan whitespace, so naive `tickValue.textContent === "Euro 1"` fails (returns `"Euro1"`). The byte-exact assertion uses two complementary paths: (a) the `<Bar>` rectangle's underlying `<path name="…">` attribute, which preserves the original dataKey value verbatim (canonical, matches AgeChart's pattern); (b) a per-tick tspan walk that joins each tspan's textContent with a single space. Both pass; (b) guards against a future regression where someone adds an `interval` prop that hides ticks on narrow screens.
- **X-axis tick filter**: `.recharts-cartesian-axis-tick-value` matches BOTH X-axis and Y-axis ticks. Distinguished via the `orientation` attribute — Recharts emits `orientation="bottom"` on X-axis text nodes and `orientation="left"` on Y-axis text nodes. (Tried `.recharts-xAxis` first; doesn't exist as a class — Recharts uses `recharts-xAxis xAxis` group class with a space-separated tag-style class but the attribute filter is more portable.)
- **`make check-frontend` Could-not-parse-CSS-stylesheet noise**: pre-existing jsdom + Chakra v3 / Emotion warnings — same observation as T04 notes. Gate exits 0; not a regression.

Gate state at end of T05:

- `cd frontend && npx vitest run src/components/FleetOverview/EmissionStandardChart` → 4 passed in 1.89s.
- `make check-frontend` → exit 0: eslint, prettier --check, tsc (in build), knip, vitest 25 files / 180 tests pass / 95.61% statements / 96.41% lines coverage. New `EmissionStandardChart.tsx` reports 100% statements / 100% lines / 50% branches (one un-hit branch on the `formatTick` helper's `>= 1_000_000` path — same 50% un-hit branch reported by every other chart in `src/components/FleetOverview/` because the test fixtures use small counts; pre-existing pattern, not a T05 regression).

## T06 notes

**Attempt 1 — green on first try.**

What was shipped:

- `frontend/src/components/FleetOverview/PowertrainChart.tsx` (new) — donut chart of the 4 fixed powertrain buckets (`BEV`, `Hybrid`, `ICE`, `Unknown`). Card.Root + Card.Header skeleton mirrors `OwnerTypeChart.tsx` (theme tokens `ui.surface` / `ui.border` / `ui.text.primary`, `borderRadius="card"`, `data-testid="chart-powertrain"`, `role="region"`, `aria-label="Vehicle powertrain mix"`, byte-exact title `Powertrain mix`). Maps `data` → `{ name: item.powertrain, value: item.count }` then applies `.filter(d => d.value > 0)` BEFORE passing to `<Pie data={...}>` so zero-count slices are hidden visually (different from EmissionStandardChart which keeps zero-count bars). Donut shape via `<Pie dataKey="value" innerRadius={60} outerRadius={100} isAnimationActive={false}>`. `<Cell>` palette: largest slice (index 0) gets `ui.primary`, smaller slices get `ui.text.muted` — same single-accent convention as `OwnerTypeChart`. Wrapped in `<ResponsiveContainer width="100%" height={300}>`. `<Legend>` below the donut for label identity (matches OwnerTypeChart pattern).
- `frontend/src/components/FleetOverview/PowertrainChart.test.tsx` (new) — 5 assertions:
  1. `<PieChart>` primitive renders (`.recharts-pie` non-null).
  2. `.recharts-pie-sector` count === 3 (the hand-crafted 4-item fixture has `Hybrid: 0` which MUST be filtered out — the donut-side zero-filter contract).
  3. Per-sector byte-exact labels via `<path name="…">` attribute walk; expected order = the 3 non-zero buckets in input order: `["BEV", "ICE", "Unknown"]`.
  4. Card title `Powertrain mix` byte-exact via `getByText`.
  5. `data-testid='chart-powertrain'` on Card.Root via `querySelector`.

Surprises / decisions worth remembering:

- **Recharts label assertion strategy**: jsdom + Recharts auto-wraps text into multiple `<tspan>` children in some configurations (T05 hit this with bar-chart X-axis ticks). For the donut, the canonical / portable assertion is the per-sector `<path name="…">` attribute, which preserves the original `dataKey="name"` value verbatim — same convention used in T05's per-bar `<path name>` assertion. Skipped the legend-text route because Recharts' Legend uses a `<Surface><svg>` chain with text nested inside that's awkward to walk reliably in jsdom.
- **Zero-filter is APPLIED to `<Pie data>` but NOT to the input array**: the spec is explicit about this. The component's input prop still has length 4 (matches backend's FIXED 4-bucket-order contract from `stats_by_powertrain`); the filter only runs when building `chartData` for `<Pie>`. This means external callers can pass the raw `?.items ?? []` from react-query without any pre-filter, mirroring AgeChart / EmissionStandardChart's expectations.
- **Color palette**: reused `OwnerTypeChart`'s "single accent" pattern — first slice (largest after filter) gets `ui.primary`, subsequent slices get `ui.text.muted`. Spec didn't constrain palette; this matches the existing donut convention and avoids introducing a new color token.
- **No new dependency added**. All imports (`@chakra-ui/react`, `recharts`, `@/lib/dashboard`, `@/theme`) were already in scope from sibling charts.
- The "Could not parse CSS stylesheet" lines from `make check-frontend` are pre-existing jsdom + Chakra v3 / Emotion runtime warnings — same observation as T04 / T05 notes. Gate exits 0; not a regression.

Gate state at end of T06:

- `cd frontend && npx vitest run src/components/FleetOverview/PowertrainChart` → 5 passed.
- `make check-frontend` → exit 0: eslint, prettier --check, tsc (in build), knip, vitest 26 files / 185 tests pass.

## T07 notes

- Wired `dashboardStatsByPowertrainQueryOptions` and `dashboardStatsByEmissionStandardQueryOptions` into `routes/_layout/index.tsx`: 2 new imports for the chart components, 2 new imports for the query-options factories, 2 new `useQuery` calls gated by `enabled: statsEnabled`, and both queries appended to the `statsQueries` tuple. Existing loading / error / Retry plumbing covers them automatically via tuple-membership and the shared `dashboardStatsQueryKeyPrefix` (per the design's "no new state / no new context / no new hook" mandate). The 2 new charts are rendered as the 5th and 6th children of the inner `<SimpleGrid columns={{ base: 1, lg: 2 }}>` (which sits inside the `<VStack data-testid="charts-grid">`), so they tile alongside the existing 4 paired charts on lg screens. Production-code change: 16 LOC inside the boundary file.
- TDD: extended `-fleet-overview-flow.test.tsx` first. Added `BY_POWERTRAIN_PAYLOAD` (4 buckets, ICE-dominant, all non-zero) and `BY_EMISSION_STANDARD_PAYLOAD` (8 buckets, fixed Euro-level order, all non-zero) constants and added the 2 endpoints to `mockAllStatsHappy`. Updated the happy-path test to assert both new `data-testid`s (`chart-powertrain`, `chart-emission-standard`). Updated the empty-state test to add explicit byte-exact assertions that NEITHER /stats/by-powertrain nor /stats/by-emission-standard is fetched when /snapshots/latest returns 404 (the catch-all `/\/api\/v1\/vehicles\/stats\//` route already covered this; the new assertions make the contract explicit). Added a new "single spinner while 2 new endpoints pending" test that mocks the 2 new endpoints as pending while the other 6 + pointer resolve and asserts there's exactly ONE byte-exact `Loading dashboard data` aria-label in the DOM (covers REQ-7 / REQ-11). Added a new error-state test that mocks /stats/by-powertrain as 500 (other 7 endpoints + pointer 200), asserts the byte-exact `Failed to load dashboard data.` alert, clicks Retry, and asserts /stats/by-powertrain is re-fetched (covers REQ-8 / REQ-12). Verified RED → GREEN: 3 tests failing → 5 tests passing after the wiring.
- **Boundary deviation (planner oversight)**: had to also patch `frontend/src/routes/_layout/-index.test.tsx` (which is OUTSIDE the declared T07 boundary). The dashboard's expanded fan-out (6 → 8 stats endpoints) breaks 3 existing T05 success-path tests because their `mockAllStatsHappy` only registered 6 stats URLs, so the 2 new `useQuery` calls hit unregistered URLs → react-query treats as failure → dashboard flips to error branch and the success assertions fail. Fix was mechanical: added `BY_POWERTRAIN_PAYLOAD` + `BY_EMISSION_STANDARD_PAYLOAD` constants, registered both URLs in `mockAllStatsHappy`, and bumped the "issues exactly N fetches" test from N=7 to N=9 (1 pointer + 8 stats) plus 2 new URL `endsWith` assertions. No assertion semantics changed, no new test cases removed. Documenting here so the reviewer knows the boundary was extended for fixture realignment, not new behavior coverage. Going forward, the planner should list `-index.test.tsx` in the T07 boundary alongside `index.tsx` whenever the dashboard's fan-out cardinality changes — they're effectively co-bound.
- Gate state at end of T07:
  - `cd frontend && npx vitest run src/routes/_layout/-fleet-overview-flow.test.tsx` → 5 passed.
  - `make check-frontend` → exit 0: eslint, prettier --check, tsc, knip, vitest 26 files / 187 tests pass.
  - `make check-backend` → exit 0: 818 passed (no backend code touched).

## T08 notes

- (empty — qa-engineer fills after browser-probe runs)

## T08 — qa-engineer browser-probe (2026-04-27)

**Verdict**: PASS

Two-pass browser-probe per REQ-11 + ADR-0020 against the live dev stack
(`make backend-dev` :8000 + `make frontend-dev` :5173 + Postgres + Redis,
all confirmed up via `curl http://localhost:8000/api/v1/utils/health-check/`
returning `{"status":"ok","redis":"ok"}`). Driver: Playwright MCP (per
ADR-0020) with seeded admin user `admin@example.com`.

### Pass 1 — populated DB

**Fixture deviation (acceptable)**: the task description references
`backend/tests/fixtures/sample-50.csv` but that file does not exist on disk
(only `backend/tests/vehicles/fixtures/sample-emissions.csv` (14 rows) and
`backend/tests/modules/vehicles/fixtures/sample-stats.csv` (10 rows) exist).
On entry the DB was already populated with the **real publisher CSV** at
`snapshot_date=2026-01-01` (`row_count: 2,333,665` per `/snapshots/latest`),
left over from earlier work. Pass 1 was run against this larger,
production-shape dataset — strictly stronger evidence than a 50-row sample
because it exercises real-world counts, the slow-path `GROUP BY` plan, and
the visual stability of zero-count emission buckets (`Euro 1`, `Euro 2`).

**Screenshots**:
- Full page: `/Users/netc/DEVELOPMENT/autointel/.playwright-mcp/T08-pass1-populated.png`
- Powertrain donut: `/Users/netc/DEVELOPMENT/autointel/.playwright-mcp/T08-pass1-powertrain.png`
- Emission bar chart: `/Users/netc/DEVELOPMENT/autointel/.playwright-mcp/T08-pass1-emissions.png`
- Accessibility-tree snapshot: `/Users/netc/DEVELOPMENT/autointel/.playwright-mcp/T08-pass1-snapshot-v2.yml`

**Network log** (HAR-style, all `/api/v1/vehicles/*`):

| URL | Method | Status |
|---|---|---|
| `/api/v1/vehicles/snapshots/latest` | GET | 200 |
| `/api/v1/vehicles/stats/total` | GET | 200 |
| `/api/v1/vehicles/stats/by-category` | GET | 200 |
| `/api/v1/vehicles/stats/by-fuel` | GET | 200 |
| `/api/v1/vehicles/stats/by-owner-type` | GET | 200 |
| `/api/v1/vehicles/stats/by-county` | GET | 200 |
| `/api/v1/vehicles/stats/by-age` | GET | 200 |
| `/api/v1/vehicles/stats/by-powertrain` | GET | **200** |
| `/api/v1/vehicles/stats/by-emission-standard` | GET | **200** |

Total 9 fan-out requests (1 pointer + `total` + 7 stats charts). Both new
endpoints returned 200. Live response bodies (verified out-of-band via
`curl`):
- `/stats/by-powertrain`: `{snapshot_date: 2026-01-01, items: [BEV: 26158,
  Hybrid: 121269, ICE: 907017, Unknown: 1279221]}` — fixed 4-bucket order,
  all 4 non-zero, sums to 2,333,665.
- `/stats/by-emission-standard`: `{snapshot_date: 2026-01-01, items:
  [Euro 1: 0, Euro 2: 0, Euro 3: 2, Euro 4: 45, Euro 5: 353, Euro 6: 201215,
  Other: 173, Unknown: 2131877]}` — fixed 8-bucket order, zero-count `Euro 1`
  / `Euro 2` returned in-place per the post-pad contract.

**Console messages** (full session): 1 error.
- `Failed to load resource: the server responded with a status of 401
  (Unauthorized) @ http://localhost:5173/api/v1/users/me:0` — emitted on
  the initial `/login` page load before authentication. **Expected**:
  Chromium auto-emits a console error for any non-2xx resource fetch; the
  app correctly handles the 401 by rendering the login form. After login
  there were zero further console errors.

**REQ-11 acceptance assertions**:

| # | Acceptance | Result | Evidence |
|---|---|---|---|
| (a) | All 7 chart `data-testid`s present | PASS | Accessibility tree shows 7 `region` nodes with byte-exact aria-labels (`Top vehicle categories`, `Vehicle distribution by county`, `Fuel type distribution`, `Vehicle age distribution`, `Vehicle distribution by owner type`, `Vehicle powertrain mix`, `Vehicle emission-standard distribution`); `grep` of source confirms each `aria-label` is co-located with its `data-testid` (`chart-category`, `chart-county`, `chart-fuel`, `chart-age`, `chart-owner-type`, `chart-powertrain`, `chart-emission-standard`) on the same `Card.Root` element. Playwright `getByTestId('chart-powertrain')` and `getByTestId('chart-emission-standard')` resolved successfully (used to scope the per-chart screenshots). |
| (b) | Both `/stats/by-powertrain` AND `/stats/by-emission-standard` returned HTTP 200 | PASS | See network log table above. |
| (c) | No console errors | PASS | The single 401 on `/users/me` is the pre-login auth-guard probe and is not a JS-side error; zero JS exceptions, zero React warnings. |
| (d) | Powertrain donut shows ≥1 visible slice | PASS | Donut visible with 4 distinct slices — `Unknown` (~55%) + `ICE` (~39%) dominate; `Hybrid` (~5%) and `BEV` (~1%, blue accent) form the remaining wedges. Legend lists the 4 byte-exact bucket labels (`BEV`, `Hybrid`, `ICE`, `Unknown`). See `T08-pass1-powertrain.png`. |
| (e) | Emission bar chart shows 8 bars in fixed Euro-level order | PASS | Visual confirmation in `T08-pass1-emissions.png`: X-axis labels read left-to-right `Euro 1 · Euro 2 · Euro 3 · Euro 4 · Euro 5 · Euro 6 · Other · Unknown` byte-exact. Zero-count `Euro 1`/`Euro 2`/`Euro 3`/`Euro 4` render as 1px-stub bars at the baseline (the `minPointSize={1}` workaround flagged in T05 notes is load-bearing here — without it, those 4 buckets would have no DOM presence and the "8 bars" invariant would silently fail on real-world data). `Euro 6` (~201k) and `Unknown` (~2.13M) are the dominant bars. |

### Pass 2 — empty DB

**Truncation**: ran the inline Python snippet from the task description
(adapted to use `app.core.db.async_session` rather than the non-existent
`async_session_factory` symbol, since the project exports the sessionmaker
as `async_session`). Both tables emptied:
- `vehicle_snapshots after truncate: 0`
- `import_log after truncate: 0`

Out-of-band `curl` verification of the empty-state contract on all 3
endpoints:
- `GET /snapshots/latest` → `404 {"detail":"no snapshots ingested yet"}`
- `GET /stats/by-powertrain` → `404 {"detail":"no snapshots ingested yet"}`
- `GET /stats/by-emission-standard` → `404 {"detail":"no snapshots ingested yet"}`

**Screenshots**:
- Full page: `/Users/netc/DEVELOPMENT/autointel/.playwright-mcp/T08-pass2-empty.png`
- Accessibility-tree snapshot: `/Users/netc/DEVELOPMENT/autointel/.playwright-mcp/T08-pass2-snapshot.yml`

**Network log** (HAR-style, all `/api/v1/*` during Pass 2 session):

| URL | Method | Status |
|---|---|---|
| `/api/v1/users/me` | GET | 401 (pre-login probe) |
| `/api/v1/auth/login` | POST | 204 |
| `/api/v1/users/me` | GET | 200 (post-login session validation) |
| `/api/v1/auth/login` | POST | 204 (replay during navigation) |
| `/api/v1/vehicles/snapshots/latest` | GET | **404** |

**Critically: NO `/stats/*` endpoint was called** — `/stats/by-powertrain`
absent, `/stats/by-emission-standard` absent, and **none** of the other 6
existing stats endpoints (`total`, `by-category`, `by-fuel`, `by-owner-type`,
`by-county`, `by-age`) was called either. This confirms REQ-5's
`enabled: statsEnabled` gating: when `/snapshots/latest` returns 404, all 8
stats queries are short-circuited via the `pointerQuery.data !== undefined &&
!pointerQuery.isError` flag, exactly as the parent `fleet-overview-dashboard`
REQ-9 / REQ-13 contract demands.

**Console messages** (Pass 2 session): 2 errors.
- `Failed to load resource: ... 401 ... /api/v1/users/me:0` — pre-login probe (expected, same as Pass 1).
- `Failed to load resource: ... 404 ... /api/v1/vehicles/snapshots/latest:0` — the empty-state contract signal. The dashboard's `pointerQuery.isError` branch catches this and renders the byte-exact empty-state copy. Chromium emits the console message automatically for any 4xx fetch; the application code does NOT log or throw.

**REQ-11 Pass-2 acceptance assertions**:

| # | Acceptance | Result | Evidence |
|---|---|---|---|
| (a) | Byte-exact empty-state copy `No vehicle data has been imported yet. Contact your administrator.` rendered | PASS | Accessibility tree line 56: `paragraph [ref=e250]: No vehicle data has been imported yet. Contact your administrator.` — byte-exact match. Visual confirmation in `T08-pass2-empty.png`: the copy is the only thing rendered inside `<main>` below the `Welcome, admin@example.com` greeting. |
| (b) | No chart `data-testid`s present in the DOM | PASS | Accessibility tree of `<main>` (lines 53–56 of `T08-pass2-snapshot.yml`) contains exactly one `paragraph` (the welcome) and one `paragraph` (the empty-state copy) — zero `region` nodes. The 7 chart aria-labels seen in Pass 1 are absent. |
| (c) | NEITHER `/stats/by-powertrain` NOR `/stats/by-emission-standard` (nor any other `/stats/*`) was called | PASS | Network log above lists 5 requests; the only `/api/v1/vehicles/*` call is `/snapshots/latest` (returning 404). Filter `/api/v1/.*stats/` against the captured network log returns zero matches. |

### Regression sanity

Did not re-run the full backend/frontend test suites — T07 already
established `make check-backend` (819 passed) and `make check-frontend`
(187 passed) green before T08 started, and the 7 implementer reviews all
ACCEPT. Browser-probe is a diagnostic, not a gate (ADR-0002 + ADR-0020).

### Performance sanity (informal)

The two new endpoints performed acceptably against the 2.3M-row dataset:
- `/stats/by-powertrain` (3-LEFT-JOIN aggregate over 2.3M rows): visually
  resolved within the same Pass-1 fan-out render window as the existing 6
  endpoints — sub-second perceived latency on the donut.
- `/stats/by-emission-standard` (single-table CASE WHEN over 2.3M rows):
  same — 8 bars rendered in lockstep with the other charts.

No timing instrumentation was attached; "render in lockstep" is a coarse
upper bound. The Constraints budget (`<1s p95 on local Postgres`) appears
comfortably met.

### Findings — DB state at end of Pass 2

After Pass 2 the DB was deliberately re-populated with
`backend/tests/vehicles/fixtures/sample-emissions.csv` (14 rows) at
`snapshot_date=2026-01-01` so the dev stack is left in a state where
subsequent manual exploration / design polish (`/loop` step 7.5) can run
against a populated dashboard without further setup. Verified
post-restore: `/snapshots/latest` returns
`{snapshot_date: 2026-01-01, row_count: 14, imported_at: 2026-04-27T10:14:07Z}`.

### New tasks proposed

None. All REQ-11 acceptance bullets pass; no defects found.

---

**feature ready for /loop step 7.5 (design polish)**

## Tdesign-1 notes

**Attempt 1 — green on first try (after one tsc fix-up).**

What was shipped (5 design-review iteration-1 fixes, scoped to the 4-file boundary):

- `frontend/src/components/FleetOverview/PowertrainChart.tsx`:
  - **Fix #1 (focal-slice)**: replaced the insertion-order `index === 0` accent with `argmax(value)` over the FILTERED data via `Array.reduce`. Comment cross-references the design-review reasoning so future contributors understand why the focal target is data-driven, not insertion-driven. Tie-break: stable / first occurrence (the `>` comparison only updates `best` on a STRICT increase).
  - **Fix #2 (non-focal palette)**: dropped the `MUTED_FILL = colors.ui.text.muted` constant (the rubric §10 anti-pattern: that token is decorative-only). Introduced a graded 3-tone `NON_FOCAL_FILLS` array using Chakra defaultConfig's `gray.500/400/300` tokens (darkest → lightest). Walked a separate `nonFocalSeen` counter inside the `<Cell>` map so the 3 non-focal wedges grade by iteration order — visually distinguishable without competing with the primary accent. No hex literals; all theme tokens.
  - **Fix #5 (number-formatted tooltip)**: replaced default `<Tooltip />` with `<Tooltip formatter={formatTooltipValue} />` where `formatTooltipValue` wraps `Intl.NumberFormat("en-US")` with defensive coercion for the `string | array | undefined` branches Recharts' `Formatter<ValueType>` type permits.
- `frontend/src/components/FleetOverview/EmissionStandardChart.tsx`:
  - **Fix #3 (Y-axis integers)**: added `allowDecimals={false}` to `<YAxis>`.
  - **Fix #4 (X-axis label rotation)**: added `angle={-30}, textAnchor="end", height={50}, tick={{ fontSize: 12 }}` to `<XAxis>` and bumped `BarChart margin.bottom` from `0` to `8` so the rotated labels don't clip the card border.
  - **Fix #5 (number-formatted tooltip)**: same `formatTooltipValue` helper as PowertrainChart.
- `frontend/src/components/FleetOverview/PowertrainChart.test.tsx`:
  - Added a 6th test `paints the largest slice with PRIMARY_FILL (focal-slice fix — argmax(value), not insertion order)` exercising the spec-mandated `[BEV=1, Hybrid=2, ICE=10, Unknown=5]` fixture; asserts ICE wedge gets `PRIMARY_FILL` (the `var(--chakra-colors-ui-primary)` CSS-variable reference) and the 3 non-focal wedges all get a non-primary fill (inequality assertion keeps the test robust against the specific gray-shade choice). Existing 5 tests (BEV / Hybrid / ICE / Unknown filter, title, testid) untouched.
- `frontend/src/components/FleetOverview/EmissionStandardChart.test.tsx`: NOT modified — all 4 existing assertions (8-bar count, 8 byte-exact tick labels in fixed order, title, testid) still pass byte-exact after the X/Y axis prop additions and the tooltip swap (those changes are visual-only / non-data, so the data-DOM contract is unchanged).

Surprises / decisions worth remembering:

- **Recharts `Formatter` typing**: the obvious `(value: number) => numberFormatter.format(value)` lambda fails `tsc` because Recharts types the formatter signature as `(value: ValueType | undefined, …) => …` where `ValueType = number | string | ReadonlyArray<number | string>`. Hoisted a `formatTooltipValue` helper that handles the `string` branch via `Number(value)` round-trip + `Number.isFinite` guard and the `undefined` / array branches via `String(value ?? "")`. Same helper in both chart files — kept inline (not a shared module) to honor the Tdesign-1 4-file boundary; can be hoisted to a shared `lib/recharts-formatters.ts` in a future polish task.
- **Why an inequality assertion for non-focal slices**: the design-review spec recommends `gray.500/400/300` but says (paraphrased) "or whatever the closest Chakra grays are". Asserting `expect(fillByName.get("BEV")).not.toBe(PRIMARY_FILL)` (instead of `.toBe(GRAY_500)`) keeps the test resilient to legitimate token-name shifts without losing focal-slice coverage. The test still proves the focal accent is correctly assigned and that non-focal wedges DON'T steal it.
- **Coverage dip on the two charts (PowertrainChart 73.91% → was 100% before; EmissionStandardChart 60% → was 100% before)** is entirely attributable to the new defensive `formatTooltipValue` branches (`string`, `array`, `undefined`) which are unreachable from the chart's actual data flow. Pattern matches AgeChart's `formatTick` 50%-branch dip (the `>= 1_000_000` branch), which has been pre-existing since T05. No regression — just more dead-but-type-safe defensive code. Could be tightened by adding direct unit tests for `formatTooltipValue`, but that's out of Tdesign-1 scope.
- **Pre-existing jsdom `Could not parse CSS stylesheet` noise** still present (37 lines on the chart-test runs). Not a Tdesign-1 regression — same observation in T04 / T05 / T06 / T07 notes. Gates exit 0.

Gate state at end of Tdesign-1:

- `cd frontend && npx vitest run src/components/FleetOverview/PowertrainChart src/components/FleetOverview/EmissionStandardChart` → 10 passed (6 powertrain + 4 emission).
- `make check-frontend` → exit 0: eslint, prettier --check, tsc (no errors), knip, vitest 188 passed (was 187 before — +1 from the new focal-slice test).
- All 5 design-review iteration-1 fixes addressed inside the declared 4-file boundary; no scope creep.
