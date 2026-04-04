# Design: Fleet Overview — Powertrain & Emission-Standard Widgets

> Realizes [spec.md](./spec.md). Written by `planner` agent. **Refined 2026-04-27** for the 8-bucket emission-standard scheme aligned with `dashboard-fuel-emissions`.

## Approach

This is an **additive extension** of the already-shipped `fleet-overview-dashboard`.
Two new aggregate-stats endpoints (`/stats/by-powertrain`,
`/stats/by-emission-standard`) land inside `backend/app/modules/vehicles/` next
to the 6 existing stats endpoints, and two new Recharts components
(`PowertrainChart` donut, `EmissionStandardChart` bar) land under
`frontend/src/components/FleetOverview/` next to the 5 existing charts. The
backend follows the canonical pattern established by the parent spec:
`routes.py` → `services.resolve_snapshot_date` (reused as-is) → `stats.py` helper
(single SQLAlchemy `SELECT ... GROUP BY` against `vehicle_snapshots`) → Pydantic
envelope schema. The two new charts are slotted into the existing
`<SimpleGrid data-testid="charts-grid">` in `routes/_layout/index.tsx` as the
6th and 7th tiles, and the two new react-query factories in `lib/dashboard.ts`
reuse the `dashboardStatsQueryKeyPrefix` so the existing single-spinner /
single-alert / Retry plumbing covers them via prefix-match without any change
to the loader / error / Retry handlers. No new module, no schema change, no
migration, no new dependency, no new TanStack route, no sidebar entry. The
4-element powertrain list is post-padded to a fixed order
(including zero-count buckets) and the **8-element** emission-standard list is
post-padded to fixed Euro-level order — both mirror the `stats_by_age` stable-
bucket helper rather than the `_grouped_stats_with_lookup` trim-NULL helper.

### Authoritative endpoint + helper (cross-dashboard contract)

Per spec § "Authoritative across the dashboard family" and § Constraints, two
artifacts shipped here are the **single source of truth** for the dashboard
family — `dashboard-fuel-emissions` (DB-4) imports them directly rather than
re-deriving the rules:

1. **`derive_powertrain(row) -> Literal["BEV", "Hybrid", "ICE", "Unknown"]`**
   in `backend/app/modules/vehicles/services.py`. Canonical Python
   implementation of the BEV → Hybrid → ICE → Unknown precedence over a
   `Mapping`-shaped row (the same shape `compute_derived_columns` already
   accepts). The CSV-ingest path does NOT call it (no derived column
   stored — see Pre-resolved decision 1), but downstream specs need it for
   per-row derivation in their own helpers.

2. **`GET /api/v1/vehicles/stats/by-emission-standard`** with the byte-exact
   8-bucket label set `["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5",
   "Euro 6", "Other", "Unknown"]` in fixed order. The bucketing rule (the
   case-insensitive `^EURO\s*([1-6])` regex normalisation) lives ONCE in
   `backend/app/modules/vehicles/services.py` as a small helper
   (`bucket_emission_standard(value)`) AND is mirrored by the SQL `CASE WHEN`
   in `stats.py`. A parity unit test asserts the Python helper and the SQL
   `CASE WHEN` agree on every fixture string so they cannot drift.

**Stability rule** (load-bearing — encoded in the spec's Constraints): no
consumer-visible change to the powertrain enum (`BEV`, `Hybrid`, `ICE`,
`Unknown`), the 8-bucket emission-standard scheme, the fixed order, or the
byte-exact display labels is allowed without a coordinated `/refine` of
`dashboard-fuel-emissions/spec.md`. The `Other` bucket replaces the prior
"silently drop into Unknown" failure mode for non-Euro vendor tags — it is now
an explicit signal, NOT a safety-net for regex misses.

## Architecture

```mermaid
flowchart LR
    A[React<br/>routes/_layout/index.tsx] -->|GET /snapshots/latest| B[FastAPI<br/>vehicles.routes]
    B --> C[vehicles.services<br/>resolve_snapshot_date<br/>derive_powertrain ★<br/>bucket_emission_standard ★]
    C --> D[(Postgres<br/>vehicle_snapshots<br/>+ lookup tables)]
    A -->|404 → empty state| A
    A -->|200 → fan-out 8 queries| E[react-query useQuery × 8<br/>6 existing + 2 new]
    E -->|GET /vehicles/stats/total| B
    E -->|GET /vehicles/stats/by-category| B
    E -->|GET /vehicles/stats/by-fuel| B
    E -->|GET /vehicles/stats/by-owner-type| B
    E -->|GET /vehicles/stats/by-county| B
    E -->|GET /vehicles/stats/by-age| B
    E -->|GET /vehicles/stats/by-powertrain ★ new| B
    E -->|GET /vehicles/stats/by-emission-standard ★ new| B
    B --> F[vehicles.stats<br/>stats_by_powertrain ★<br/>stats_by_emission_standard ★<br/>+ 6 existing helpers]
    F --> D
    E --> G[Recharts grid<br/>BarChart × 5 + PieChart × 1 + BarChart × 1<br/>= 7 tiles]
    G --> A
```

Star (★) marks the new wiring + new authoritative helpers. The
`/snapshots/latest` pointer remains the single empty-state gate for the entire
fan-out — both new queries are gated behind the same `enabled: statsEnabled`
flag the existing 6 use.

## File plan

### Create

| Path | Purpose |
|---|---|
| `frontend/src/components/FleetOverview/PowertrainChart.tsx` | Recharts `<PieChart>` donut (`innerRadius` > 0). Up to 4 slices (`BEV`, `Hybrid`, `ICE`, `Unknown`). Filters out zero-count slices for visual cleanliness; underlying data array still carries 4 entries. Card title: `Powertrain mix`. `data-testid="chart-powertrain"`. |
| `frontend/src/components/FleetOverview/PowertrainChart.test.tsx` | Vitest unit test: assert `<PieChart>` primitive renders, byte-exact bucket labels (`BEV`, `Hybrid`, `ICE`, `Unknown`), data array length 4 in fixed order. |
| `frontend/src/components/FleetOverview/EmissionStandardChart.tsx` | Recharts `<BarChart>` with **all 8 bars** in the FIXED Euro-level order, including zero-count bars (mirrors `AgeChart`). Card title: `Emission standards`. `data-testid="chart-emission-standard"`. |
| `frontend/src/components/FleetOverview/EmissionStandardChart.test.tsx` | Vitest unit test: assert `<BarChart>` primitive renders, **8 byte-exact labels** in fixed order, data array length 8 preserved. |
| `backend/tests/vehicles/fixtures/sample-emissions.csv` | ≤14-row hand-crafted CSV spanning all 4 powertrain buckets AND **all 8** emission-standard buckets (≥1 row each for `EURO 1`..`EURO 5`, ≥1 `EURO6 AP` for the Euro 6 sub-class collapse, ≥1 non-Euro vendor tag like `STAGE V` for the new `Other` bucket, ≥1 NULL/empty/`--` for `Unknown`). |
| `backend/tests/vehicles/test_stats_emissions.py` | Dedicated test file for the 2 new endpoints (parity test + 6 endpoint tests). Lives next to the existing `test_stats.py` to avoid clobbering. |
| `backend/tests/vehicles/test_services_powertrain.py` | Pure-unit test for `derive_powertrain(row)` — covers each precedence tier explicitly with synthetic dicts (no DB needed). |

### Modify

| Path | Change |
|---|---|
| `backend/app/modules/vehicles/services.py` | Add `derive_powertrain(row: Mapping[str, Any]) -> Literal["BEV", "Hybrid", "ICE", "Unknown"]` (canonical Python helper). Add `bucket_emission_standard(value: str \| None) -> Literal["Euro 1".."Euro 6", "Other", "Unknown"]` (canonical Python helper for the 8-bucket regex normalisation). Both pure functions, no DB / no I/O. Update `__all__`. |
| `backend/app/modules/vehicles/stats.py` | Add `stats_by_powertrain` (CASE-WHEN over joined `elektrine_tp.code` → `hibridines_tp_kategorija.code` → `degalai.code` chain → bucket label, `GROUP BY label`, post-pad to 4 fixed buckets). Add `stats_by_emission_standard` (CASE-WHEN over case-insensitive `^EURO\s*[1-6]` regex on `vehicle_snapshots.tersalu_lygis` with explicit `Other` branch for non-empty non-Euro values, `GROUP BY label`, post-pad to **8** fixed buckets). Both follow the `stats_by_age` stable-bucket pattern. Module-level constants for the fixed orders. |
| `backend/app/modules/vehicles/schemas.py` | Add `PowertrainStatItem` + `StatsByPowertrain`, `EmissionStandardStatItem` + `StatsByEmissionStandard`. Pure-Pydantic, no DB import. Update `__all__`. |
| `backend/app/modules/vehicles/routes.py` | Mount `GET /stats/by-powertrain` + `GET /stats/by-emission-standard`. Both depend on `current_active_user`, accept optional `snapshot_date`, reuse `services.resolve_snapshot_date`, raise 404 with body `{"detail": "no snapshots ingested yet"}` on empty DB without explicit pin. |
| `frontend/src/lib/dashboard.ts` | Add `PowertrainStatItem` / `StatsByPowertrain` / `EmissionStandardStatItem` / `StatsByEmissionStandard` types, `URL_STATS_BY_POWERTRAIN` / `URL_STATS_BY_EMISSION_STANDARD` constants, `fetchStatsByPowertrain` / `fetchStatsByEmissionStandard` fetchers, `dashboardStatsByPowertrainQueryOptions` / `dashboardStatsByEmissionStandardQueryOptions` factories. Reuse `dashboardStatsQueryKeyPrefix`, `fetchJson`, `dashboardRetry` — no churn to existing exports. |
| `frontend/src/routes/_layout/index.tsx` | Add 2 `useQuery` calls (gated by existing `statsEnabled`). Append both queries to the `statsQueries` tuple so the existing single-spinner / single-alert / Retry logic covers them with no other change. Add `<PowertrainChart>` + `<EmissionStandardChart>` as the 6th + 7th tiles inside the existing `<SimpleGrid data-testid="charts-grid">`. |
| `frontend/src/routes/_layout/-fleet-overview-flow.test.tsx` | Mock the 2 new endpoints alongside the existing 6 in the happy-path test; assert both new `data-testid`s (`chart-powertrain`, `chart-emission-standard`) are in the DOM. Update the empty-state test to also assert the 2 new endpoints are NOT fetched on `/snapshots/latest` 404. Update the loading + error tests to keep them passing with the 2 new queries appended. |

No new files outside the boundaries listed above. No `pyproject.toml` / `package.json` change. No `alembic/versions/*` migration.

## Data model

No schema change. All bucketing is computed in SQL at query time against
existing `vehicle_snapshots` columns + lookup-table FKs.

### Powertrain derivation

Single SQL `CASE WHEN` over the existing `elektrine_tp_id`,
`hibridines_tp_kategorija_id`, `degalai_id` FKs joined to their lookup
tables for the `code` column:

```text
CASE
  WHEN elektrine_tp.code = 'Y'                                      THEN 'BEV'
  WHEN hibridines_tp_kategorija.code IS NOT NULL
       AND hibridines_tp_kategorija.code <> ''                      THEN 'Hybrid'
  WHEN degalai.code IS NOT NULL
       AND degalai.code <> ''
       AND degalai.code <> '--'                                      THEN 'ICE'
  ELSE                                                                    'Unknown'
END
```

Final list re-shaped to the FIXED order
`["BEV", "Hybrid", "ICE", "Unknown"]` with all 4 buckets present,
zero-count entries included.

The Python helper `derive_powertrain(row)` mirrors this exactly. `row` is a
`Mapping[str, Any]` keyed by the publisher's column names (`ELEKTRINE_TP`,
`HIBRIDINES_TP_KATEGORIJA`, `DEGALAI`) — same shape `compute_derived_columns`
already accepts. The helper is the canonical implementation for
`dashboard-fuel-emissions`.

### Emission-standard bucketing — **8 fixed buckets**

Single SQL `CASE WHEN` over the free-text `tersalu_lygis` column on
`vehicle_snapshots`. **Order of WHEN clauses is load-bearing**: the explicit
empty/`--`/NULL → `Unknown` branch is evaluated first so the regex never sees
a sentinel; then the six Euro-N regex branches (anchored on a distinct digit
each); finally the catch-all `Other` for any non-empty value that did not
match a Euro pattern.

```text
CASE
  WHEN tersalu_lygis IS NULL
       OR TRIM(tersalu_lygis) = ''
       OR TRIM(tersalu_lygis) = '--'              THEN 'Unknown'
  WHEN tersalu_lygis ~* '^\\s*EURO\\s*1\\b'        THEN 'Euro 1'
  WHEN tersalu_lygis ~* '^\\s*EURO\\s*2\\b'        THEN 'Euro 2'
  WHEN tersalu_lygis ~* '^\\s*EURO\\s*3\\b'        THEN 'Euro 3'
  WHEN tersalu_lygis ~* '^\\s*EURO\\s*4\\b'        THEN 'Euro 4'
  WHEN tersalu_lygis ~* '^\\s*EURO\\s*5\\b'        THEN 'Euro 5'
  WHEN tersalu_lygis ~* '^\\s*EURO\\s*6'           THEN 'Euro 6'   -- collapses bare EURO 6 + sub-classes (AP/AG/AJ/...)
  ELSE                                                  'Other'
END
```

Final list re-shaped to the FIXED order
`["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5", "Euro 6", "Other",
"Unknown"]` with all **8** buckets present, zero-count entries included.

**Note on the `Euro 6` collapse**: the regex anchored on `EURO\s*6` is
deliberately NOT `\b`-terminated, so `EURO6 AP`, `EURO 6 AG`, `EURO6AJ`, and
plain `EURO 6` all collapse into the single `Euro 6` bucket. The previous
`Euro 6+` label (used in the pre-refine plan) is retired.

The Python helper `bucket_emission_standard(value)` mirrors this exactly. A
parity unit test (`test_bucket_emission_standard_parity`) iterates a fixture of
sample strings and asserts the Python helper and the SQL `CASE WHEN` agree on
every input — guarding against drift between the two implementations.

### Pydantic shapes

```python
class PowertrainStatItem(BaseModel):
    powertrain: str   # one of {"BEV", "Hybrid", "ICE", "Unknown"}
    count: int

class StatsByPowertrain(BaseModel):
    snapshot_date: date
    items: list[PowertrainStatItem]   # ALWAYS 4 items, fixed order

class EmissionStandardStatItem(BaseModel):
    emission_standard: str   # one of {"Euro 1".."Euro 6", "Other", "Unknown"}
    count: int

class StatsByEmissionStandard(BaseModel):
    snapshot_date: date
    items: list[EmissionStandardStatItem]   # ALWAYS 8 items, fixed order
```

The `_code` / `_description_en` lookup-keyed envelope used by
`StatsByCategory` / `StatsByFuel` / `StatsByOwnerType` / `StatsByCounty` is
deliberately NOT used here: there is no lookup table for either dimension —
the bucket label IS the semantic identifier (matching the `StatsByAge`
precedent).

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/by-powertrain` | optional `?snapshot_date=YYYY-MM-DD` | `200 StatsByPowertrain` (4 items, fixed order, zero-count included) · `404 {"detail":"no snapshots ingested yet"}` (empty DB + no explicit pin) · `401` (unauthed) | session cookie via `current_active_user` |
| GET | `/api/v1/vehicles/stats/by-emission-standard` | optional `?snapshot_date=YYYY-MM-DD` | `200 StatsByEmissionStandard` (**8 items**, fixed order, zero-count included) · `404 {"detail":"no snapshots ingested yet"}` (empty DB + no explicit pin) · `401` (unauthed) | session cookie via `current_active_user` |

Both endpoints reuse the byte-exact 404 body string `"no snapshots ingested yet"` from the parent spec (REQ-7) so the frontend's existing `DashboardEmptyError` 404 detector treats them uniformly.

OpenAPI delta is auto-generated by FastAPI; the openapi-ts client at
`frontend/src/client/` is NOT used by the dashboard's hand-rolled fetch
carve-out (per `lib/dashboard.ts`'s precedent). Skip `make generate-client` for
this spec — the new fetchers are typed manually inside `lib/dashboard.ts` and
there are no breaking changes to existing operations.

## Test strategy

- **Backend pure-unit** (`backend/tests/vehicles/test_services_powertrain.py`,
  pytest, no DB):
  - `test_derive_powertrain_bev` / `_hybrid` / `_ice` / `_unknown` — one
    test per precedence tier with a synthetic dict; asserts byte-exact label.
  - `test_derive_powertrain_precedence` — a row that satisfies multiple
    tiers (e.g., `ELEKTRINE_TP=Y` AND `HIBRIDINES_TP_KATEGORIJA="P"`) returns
    `"BEV"` (BEV beats Hybrid).
  - `test_bucket_emission_standard_each_bucket` — one assertion per of the 8
    target labels with at least one canonical input each.
  - `test_bucket_emission_standard_euro6_subclasses` — `EURO6 AP`,
    `EURO 6 AG`, `EURO6AJ` all collapse into `"Euro 6"`.
  - `test_bucket_emission_standard_other` — non-empty non-Euro values like
    `STAGE V`, `EEV`, `Conventional` all collapse into `"Other"`.
- **Backend integration** (`backend/tests/vehicles/test_stats_emissions.py`,
  pytest + testcontainer Postgres + `Base.metadata.create_all`):
  - `test_stats_by_powertrain_populated_returns_4_buckets_in_fixed_order`
    — ingests `sample-emissions.csv`, asserts response shape, fixed
    4-bucket order, per-bucket counts.
  - `test_stats_by_emission_standard_populated_returns_8_buckets_in_fixed_order`
    — ingests same fixture, asserts **8 buckets in fixed order including
    zero-count entries with `count: 0` (mirrors `stats_by_age` shape)**, the
    `EURO6 AP` row collapses into `Euro 6`, the non-Euro vendor tag
    collapses into `Other`, the NULL/`--` row collapses into `Unknown`.
  - `test_sql_python_parity_emission_standard` — for each row in the
    fixture, asserts SQL `CASE WHEN` output equals
    `bucket_emission_standard(row.tersalu_lygis)` Python output.
  - `test_stats_by_powertrain_empty_db_returns_404` /
    `test_stats_by_emission_standard_empty_db_returns_404` — fresh DB,
    assert byte-exact 404 body.
  - `test_stats_by_powertrain_unauthenticated_returns_401` /
    `test_stats_by_emission_standard_unauthenticated_returns_401` — no
    session cookie, assert 401.
- **Frontend unit** (vitest, jsdom):
  - `PowertrainChart.test.tsx` — mount with hand-crafted 4-item array
    where 1 bucket has `count: 0`. Assert `<PieChart>` primitive renders;
    `container.querySelectorAll(".recharts-pie-sector").length === 3`
    (zero-count slice filtered out visually); each of the 4 byte-exact
    bucket labels appears in the rendered legend / data; card title
    `Powertrain mix` is present byte-exact; `data-testid="chart-powertrain"`
    on `Card.Root`.
  - `EmissionStandardChart.test.tsx` — mount with hand-crafted **8-item**
    array in fixed order (some zero-count). Assert `<BarChart>` primitive
    renders; **all 8 bars** render (`recharts-bar-rectangle` count === 8);
    all 8 byte-exact labels (`Euro 1`..`Euro 6`, `Other`, `Unknown`) appear
    in the x-axis tick labels in the input order; card title
    `Emission standards` is present byte-exact;
    `data-testid="chart-emission-standard"` on `Card.Root`.
- **Frontend route integration** (vitest, `_layout/-fleet-overview-flow.test.tsx`):
  - Update happy-path test to mock 8 endpoints (the 6 existing + 2 new),
    assert both new `data-testid`s (`chart-powertrain`,
    `chart-emission-standard`) appear, assert no spinner / no error.
  - Update empty-state test (`/snapshots/latest` → 404) to assert the 2 new
    `/stats/*` endpoints are NOT called.
  - Update loading-state test: 2 new endpoints kept pending — assert single
    spinner with byte-exact `Loading dashboard data` aria-label.
  - Update error-state test: mock `/stats/by-powertrain` as 500, assert
    byte-exact `Failed to load dashboard data.` alert + Retry refires the
    endpoint via prefix-match.
- **End-to-end** (qa-engineer browser-probe, ADR-0020):
  - Two-pass shape mirrors `fleet-overview-dashboard` REQ-15.
  - Pass 1 (populated): ingest `tests/fixtures/sample-50.csv`, log in,
    navigate to `/`, screenshot, assert all 7 chart `data-testid`s + both
    new endpoints returned 200 + no console errors + ≥1 visible donut slice
    + **8 bars** in fixed Euro-level order.
  - Pass 2 (empty): truncate `vehicle_snapshots` + `import_log`, navigate
    to `/`, assert byte-exact empty-state copy + neither new `/stats/*`
    endpoint called.
  - Findings (screenshots + network log + console log) appended to
    `notes.md`. Per ADR-0002 this is NOT a `/loop` gate.

## Risks & rollback

- **Risk**: The Euro-bucketing regex misses an undocumented `TERSALU_LYGIS`
  shape. With the new `Other` bucket, it is now an **explicit signal** that
  the corpus contains a non-Euro value — it no longer silently masquerades as
  `Unknown` (which the prior plan suffered from). However, the regex could
  still mis-classify a malformed Euro string (e.g., `Euro-3`, `EURO_5`) into
  `Other` instead of its intended Euro-N bucket.
  - **Mitigation**: the `sample-emissions.csv` fixture covers all 8 buckets
    plus the `EURO6 AP` collapse + a non-Euro vendor tag for `Other`. When
    real-world drift surfaces, run a corpus query
    (`SELECT DISTINCT tersalu_lygis FROM vehicle_snapshots LIMIT 100`),
    inspect the `Other` bucket counts in production, and tighten the regex
    in `services.bucket_emission_standard` (and the SQL mirror) — no
    migration needed (logic is in `services.py` + `stats.py`). The Python /
    SQL parity test catches drift between implementations.
- **Risk**: `Other` and `Unknown` semantically diverge in consumer specs.
  `Unknown` MUST stay reserved for "publisher gave us no value at all"
  (NULL / empty / `--`); `Other` MUST stay reserved for "publisher gave us a
  value that does NOT match a Euro 1..6 pattern". Future contributors might
  conflate them and shrink the bucket set.
  - **Mitigation**: the cross-dashboard stability rule in spec § Constraints
    pins both labels byte-exact + ordered. Tests assert on byte-exact label
    strings (no normalisation in assertions). Any future shape change
    requires a coordinated `/refine` of `dashboard-fuel-emissions/spec.md`.
- **Risk**: `derive_powertrain(row)` and the SQL `CASE WHEN` for powertrain
  drift apart silently — the helper lives in `services.py`, the SQL lives
  in `stats.py`, and only `dashboard-fuel-emissions` exercises the helper
  in production code paths.
  - **Mitigation**: the precedence is small enough (4 tiers) and is unit-
    tested in `test_services_powertrain.py` against synthetic dicts. The
    integration tests assert the SQL aggregate against the same fixture,
    so any drift surfaces as a count mismatch. If drift becomes a real
    risk later, add a parity test analogous to
    `test_sql_python_parity_emission_standard` that runs the helper over
    each fixture row and compares per-row labels to the SQL CASE output.
- **Risk**: Powertrain CASE precedence inverted — e.g. an electric hybrid
  flagged as `BEV` when the user expected `Hybrid`.
  - **Mitigation**: precedence is BEV→Hybrid→ICE→Unknown per spec
    Pre-resolved decision 1 (mirrors regulator usage: a vehicle with
    `ELEKTRINE_TP=Y` has zero ICE emissions regardless of any hybrid
    annotation). The precedence test in `test_services_powertrain.py` is
    explicit; tests fail loudly if precedence drifts.
- **Risk**: SQL LEFT-JOIN expansion makes the powertrain query O(N × lookup-
  joins) and breaks the <1s p95 target at 2.4M rows.
  - **Mitigation**: all three FKs (`elektrine_tp_id`, `hibridines_tp_kategorija_id`,
    `degalai_id`) are nullable Integer columns with btree indexes from
    `data-ingestion-tp` REQ-2. The CASE expression is short-circuited in
    Postgres so the LEFT JOIN to `degalai` is only consulted when
    `elektrine_tp.code <> 'Y'`. Verify with `EXPLAIN ANALYZE` during T03
    review; no caching planned for v1.
- **Risk**: Adding 2 charts pushes the dashboard above the 7-widget soft cap
  in some future spec.
  - **Mitigation**: spec § Pre-resolved decision 10 explicitly CLOSES the
    cap. Future powertrain / emission breakdowns belong on a new dedicated
    DB-4 dashboard, not in-place additions.
- **Rollback**: `git revert <commit>` is safe — no schema change, no
  migration, no new dependency. The dashboard reverts to 5 charts; the 2 new
  endpoints disappear from the OpenAPI surface; no data loss. **Coordination
  caveat**: if `dashboard-fuel-emissions` has shipped and is importing
  `derive_powertrain` / consuming `/stats/by-emission-standard`, a revert
  here would break that consumer — coordinate any rollback with that spec.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/fleet-overview-dashboard/spec.md` — already shipped (parent)
- `docs/specs/data-ingestion-tp/spec.md` — already shipped (provides
  `vehicle_snapshots` columns + lookup tables + indexes)
- `docs/specs/data-ingestion-tp-perf/spec.md` — already shipped (perf
  baseline at 2.4M rows; no regression risk for these <1s p95 endpoints)

Downstream consumers (this spec's contracts MUST stay stable for them):

- `docs/specs/dashboard-fuel-emissions/spec.md` (DB-4) — imports
  `derive_powertrain(row)` from `services.py` and consumes
  `/api/v1/vehicles/stats/by-emission-standard` directly. Bucket scheme,
  fixed order, byte-exact labels, and powertrain enum values are
  cross-dashboard contracts.

## Decisions recorded

No new ADR. The spec re-uses ADR-0001 (FastAPI), ADR-0003 (modular monolith),
ADR-0005 (uv), ADR-0006 (gate aggregation), ADR-0007 / ADR-0014 / ADR-0019
(auth), ADR-0002 (browser-probe NOT a gate), ADR-0020 (browser-probe shape).
