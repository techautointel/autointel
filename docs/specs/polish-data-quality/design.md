# Design: Polish — Data Quality (Wave 1 cross-cutting backend rework)

> Realizes [spec.md](./spec.md). Written by `planner` agent. Implements
> [ADR-0025](../../decisions/0025-redefine-domestic-bucket-using-registration-date-signals.md)
> (Domestic-bucket redefinition) and
> [ADR-0028](../../decisions/0028-bucket-production-year-on-derived-field-with-asterisk-provenance.md)
> (production-year derivation + asterisk provenance).

## Approach

Pure-SQL surgery on two existing helpers — no new endpoints, no new
modules, no migration. `stats_by_production_year` (in
`backend/app/modules/vehicles/stats.py`) gets rewritten to GROUP BY a
derived `snapshot_date.year - vehicle_age_years` SQL expression instead
of raw `gamybos_metai`; the existing `_year_histogram_buckets(snapshot_year)`
33-label sequence and `BucketCountItem[]` envelope stay byte-stable, so
the frontend Age & Mileage chart continues to consume an unchanged
contract. The `stats_origin_bloc_breakdown` Domestic CASE branch (in
`backend/app/modules/vehicles/services.py`) gets rewritten to the
ADR-0025 4-bucket rule via a new private SQL-expression builder
`_classify_origin_bloc()`; the 5 sibling origin endpoints
(`stats_by_origin`, `stats_origin_by_year`, `stats_origin_by_county`,
`stats_brand_by_origin`, `stats_avg_age_by_origin`) are explicitly NOT
touched per Decision 2 — they keep raw-`KILMES_SALIS` semantics. The
fleet-database row-page projection in
`backend/app/modules/vehicles/queries.py:_build_row_page_query` adds two
new SELECT columns (`production_year_derived`,
`vehicle_age_years_source`) that flow through the route-layer dict
projection in `backend/app/modules/vehicles/routes.py:1175-1196` and
land on the `VehicleRow` Pydantic schema in
`backend/app/modules/vehicles/schemas.py`. The frontend mirror in
`frontend/src/lib/fleet.ts` adds the same two TS fields to
`VehicleRow`; the table cell at `frontend/src/routes/_layout/fleet.explore.tsx:295`
swaps `formatInt(row.gamybos_metai)` for a small inline render that
appends `"*"` when `vehicle_age_years_source !== 'gamybos_metai'` and
shows an em-dash when `production_year_derived` is null. A footer note
under the table carries the byte-exact frozen string per REQ-3
acceptance.

The 48 existing tests across `backend/tests/vehicles/test_stats_origins.py`
(30 tests) and `backend/tests/vehicles/test_age_mileage_stats.py`
(18 tests) need real rewrites — bucket distributions shift because the
classification rule shifts. Both fixtures
(`backend/tests/vehicles/fixtures/sample-origins.csv` and
`backend/tests/vehicles/fixtures/sample-age-mileage.csv`) get refreshed
in early tasks so subsequent test rewrites can drive against ADR-0025
triplets and ADR-0028 source-tier rows. No alembic migration is
required: `vehicle_age_years` and `vehicle_age_years_source` already
land on `vehicle_snapshots` per the shipped `vehicle-age-fallback` spec.

## Architecture

```mermaid
flowchart LR
    A[Client] -->|GET /stats/by-production-year| B[FastAPI route]
    A -->|GET /stats/origin-bloc-breakdown| B
    A -->|POST /vehicles/query| B
    B -->|resolve_snapshot_date| C[services.py]
    B -->|stats_by_production_year| D[stats.py]
    B -->|stats_origin_bloc_breakdown<br/>+ _classify_origin_bloc helper| C
    B -->|query_vehicles<br/>+ _build_row_page_query| E[queries.py]
    D -->|GROUP BY snapshot_year - vehicle_age_years| F[(vehicle_snapshots)]
    C -->|GROUP BY _classify_origin_bloc CASE| F
    E -->|SELECT vehicle_age_years,<br/>vehicle_age_years_source| F
    B -->|VehicleRow + 2 new fields| A
    A -->|Fleet Database table cell| G[frontend/src/routes/_layout/fleet.explore.tsx]
    G -->|year* asterisk + footer note| A
```

## File plan

Files this feature creates or modifies. No new modules; everything is an
edit-in-place on an existing module.

### Modify (backend)

- `backend/app/modules/vehicles/stats.py` — rewrite
  `stats_by_production_year` + the underlying `_stats_by_year_histogram`
  caller path to bucket on `snapshot_date.year - vehicle_age_years`
  instead of `gamybos_metai`. The shared 33-label sequence helper
  `_year_histogram_buckets` stays byte-stable. The sibling
  `stats_by_first_lt_reg_year` is OUT OF SCOPE (it already buckets on
  `pirm_reg_data_lt`, not `gamybos_metai`).
- `backend/app/modules/vehicles/services.py` — rewrite the SQL CASE
  inside `stats_origin_bloc_breakdown` (currently at lines 3816-3825)
  by extracting a private `_classify_origin_bloc()` SQL-expression
  builder that returns the 4-bucket CASE per ADR-0025. The function's
  outer envelope, `_BLOC_ORDER` constant, and Python post-pad logic
  stay byte-stable. The 5 sibling origin helpers
  (`stats_by_origin`, `stats_origin_by_year`, `stats_origin_by_county`,
  `stats_brand_by_origin`, `stats_avg_age_by_origin`) are EXPLICITLY
  NOT TOUCHED per Decision 2 / REQ-5.
- `backend/app/modules/vehicles/queries.py` — extend
  `_build_row_page_query`'s SELECT projection (currently at
  lines 347-373) with two additional columns: `vehicle_age_years` and
  `vehicle_age_years_source`. The orchestrator's row dict that the
  route layer consumes carries the two new fields through.
- `backend/app/modules/vehicles/routes.py` — extend the route-layer
  row dict projection (currently at lines 1175-1196) with
  `production_year_derived` (computed inline as
  `snapshot_year - row.vehicle_age_years` when both are non-null) and
  `vehicle_age_years_source` (passthrough).
- `backend/app/modules/vehicles/schemas.py` — extend
  :class:`VehicleRow` with two new fields:
  `production_year_derived: int | None` and
  `vehicle_age_years_source: str | None`. Existing
  `gamybos_metai: int | None` field UNCHANGED in name, type, and value
  per Decision 3.

### Modify (backend tests + fixtures)

- `backend/tests/vehicles/fixtures/sample-origins.csv` — refresh per
  REQ-6: ≥1 row per ADR-0025 bucket (Domestic, EU, Non-EU, Unknown),
  each constructed from explicit `(PIRM_REG_DATA_LT, PIRM_REG_DATA,
  KILMES_SALIS)` triplets that match the target predicate. Preserves
  the publisher's 69-column CSV header.
- `backend/tests/vehicles/fixtures/sample-age-mileage.csv` — refresh
  per REQ-6: ≥2 rows where `vehicle_age_years_source !=
  'gamybos_metai'` (one per `pirm_reg_data` and `pirm_reg_data_lt`
  source tier) AND ≥1 row with `vehicle_age_years_source =
  'gamybos_metai'`. Total row count and other test invariants
  (top-8 body types, 21 high-mileage segments) stay achievable.
- `backend/tests/vehicles/test_stats_origins.py` — rewrite the
  ~30 tests that touched the Domestic CASE. Tests previously asserting
  `'LTU' → Domestic` get rewritten to drive the new ADR-0025 rule via
  triplets. Tests on the 5 sibling origin endpoints stay valid (per
  REQ-5: those endpoints don't introduce bloc concepts).
- `backend/tests/vehicles/test_age_mileage_stats.py` — rewrite the
  ~18 tests in the `test_*production_year*` family. Tests previously
  asserting `GAMYBOS_METAI=Y` → bucket `"Y"` get rewritten to drive
  the new bucketing through `vehicle_age_years` + `snapshot_date`
  arithmetic. The unrelated 30+ tests (mileage, body-type, age-mileage
  matrix, etc.) stay valid because they don't touch the production-year
  axis.

### Modify (frontend)

- `frontend/src/lib/fleet.ts` — extend the `VehicleRow` TypeScript
  interface with two new fields:
  `production_year_derived: number | null` and
  `vehicle_age_years_source: string | null`. Existing
  `gamybos_metai: number | null` UNCHANGED.
- `frontend/src/routes/_layout/fleet.explore.tsx` — replace the single
  table cell at line ~295 with the new render logic per REQ-3:
  - When `production_year_derived` is null → render em-dash `—`.
  - When `vehicle_age_years_source === 'gamybos_metai'` → render the
    integer `production_year_derived`.
  - Otherwise → render `{production_year_derived}*`.
  - Add a `<Text>` footer note (or `<Card>` caption) below the table
    with the byte-exact frozen string from REQ-3 acceptance.
  - Frozen string and source-tier sentinel hoisted into module-level
    `const`s so any future drift trips both render path AND vitest
    assertion in one shot.
- `frontend/src/routes/_layout/-fleet-explore.test.tsx` (if it
  exists; otherwise add an inline test in the existing nearest-test
  file under `frontend/src/components/FleetDatabase/`) — add 4
  assertions: (a) row with `vehicle_age_years_source === 'gamybos_metai'`
  → cell text is the bare year, (b) row with source tier
  `'pirm_reg_data'` → cell text is `"{year}*"`, (c) row with
  `production_year_derived === null` → cell text is `—`, (d) the
  footer note is byte-exact present in the DOM.

### Out of scope (do NOT touch)

- `backend/app/modules/vehicles/models.py` — schema is shipped + frozen.
  `vehicle_age_years` and `vehicle_age_years_source` columns already
  exist (from `vehicle-age-fallback` spec).
- `backend/alembic/` — no migration in this spec (Constraints
  section explicitly forbids).
- `pyproject.toml` / `package.json` — no dep adds.
- `backend/app/core/` — no cross-cutting changes.
- The 5 sibling origin helpers (`stats_by_origin`,
  `stats_origin_by_year`, `stats_origin_by_county`,
  `stats_brand_by_origin`, `stats_avg_age_by_origin`) — EXPLICITLY
  out per REQ-5 / Decision 2. They keep raw-`KILMES_SALIS` semantics.
- The sibling `stats_by_first_lt_reg_year` helper — out (it buckets
  on `pirm_reg_data_lt`, not `gamybos_metai`).
- `EU_MEMBER_ISO3` frozenset — its membership stays the same; the
  inline comment "LTU intentionally excluded — it's the Domestic
  bucket" is now stale (LTU still excluded but routes to Non-EU when
  present per Decision 4) but a comment edit is allowed within
  `_classify_origin_bloc`'s task boundary.
- All other frontend dashboards (Age & Mileage chart, etc.) — they
  consume contract-stable response envelopes; no chart-component
  changes needed.

## Data model

No new database tables, columns, or migrations.

The two new fields on `VehicleRow` are projection-time additions that
already exist as columns on `vehicle_snapshots`:

- `vehicle_age_years: int | None` — populated by the 3-tier fallback in
  `services.compute_derived_columns` (vehicle-age-fallback REQ-1).
- `vehicle_age_years_source: str | None` — one of `'gamybos_metai'`,
  `'pirm_reg_data'`, `'pirm_reg_data_lt'`, or NULL. Populated by the
  same fallback helper.

`production_year_derived` is computed at query time as
`snapshot_date.year - vehicle_age_years` (NULL when
`vehicle_age_years` is NULL); never persisted, never indexed.

### Backend response shape extension (Pydantic)

```python
class VehicleRow(BaseModel):
    # ...existing 12 fields unchanged...
    gamybos_metai: int | None             # raw publisher field — NOT removed (Decision 3)
    # ---- new (REQ-2) ----
    production_year_derived: int | None
    vehicle_age_years_source: str | None  # 'gamybos_metai' | 'pirm_reg_data' | 'pirm_reg_data_lt' | None
```

### Frontend type extension (TypeScript)

```ts
export interface VehicleRow {
  // ...existing 12 fields unchanged...
  gamybos_metai: number | null
  // ---- new (REQ-2) ----
  production_year_derived: number | null
  vehicle_age_years_source: string | null
}
```

## API contract

| Method | Path | Request | Response (200) | 404 body | Auth |
|---|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/by-production-year` | `?snapshot_date=YYYY-MM-DD` (optional) | `StatsByProductionYear` (envelope unchanged; bucket counts shift) | `{"detail": "no snapshots ingested yet"}` | session cookie |
| GET | `/api/v1/vehicles/stats/origin-bloc-breakdown` | same | `StatsOriginBlocBreakdown` (envelope unchanged; bucket counts shift) | same | same |
| POST | `/api/v1/vehicles/query` | `VehiclesQueryRequest` body | `VehiclesQueryResponse` (each row gains 2 fields) | same | same |

REQ-1 / REQ-4 acceptance: the `BucketCountItem[]` and 4-bucket
`Domestic / EU / Non-EU / Unknown` envelopes are byte-stable across
this spec — only counts shift. REQ-2 acceptance: the `gamybos_metai`
field on each row is unchanged in name, type, and value (Decision 3);
the two new fields are present on every row but may be `null` for the
~3% of rows where `vehicle_age_years` is NULL.

OpenAPI delta is auto-generated; the frontend deliberately uses the
hand-rolled `lib/fleet.ts` (NOT the generated client) so the TS
mirror is updated by hand in T08. `make generate-client` MAY still
be run to keep `client/` in sync.

## Test strategy

### Backend (`make check-backend` at end of spec)

- **Unit / pure-helper**: none — both new helpers
  (`_classify_origin_bloc()` SQL-expression builder, and the
  `production_year_derived` SELECT-expression injection inside
  `stats_by_production_year`) are thin SQLAlchemy `case(...)` /
  arithmetic-expression wrappers; pure-function correctness gets inline
  coverage from the integration tests below.
- **Integration — fixture refresh** (T02 + T03): two pytest tests pin
  the new fixture coverage:
  - `test_origins_fixture_covers_all_blocs` — parses
    `sample-origins.csv` (no DB) and asserts ≥1 row per ADR-0025
    bucket via stdlib comparisons against the four predicates.
  - `test_age_mileage_fixture_covers_source_tiers` — parses
    `sample-age-mileage.csv` (no DB) and asserts ≥1 row per source-tier
    branch (`gamybos_metai`, `pirm_reg_data`, `pirm_reg_data_lt`) via
    stdlib row inspection.
- **Integration — `stats_by_production_year`** (T04):
  - 1 populated test: bucket counts match a Python-computed reference
    over the refreshed fixture using the new `production_year_derived`
    arithmetic. Pinned to `snapshot_date=2026-01-01` for determinism.
  - 1 distinctness test: a row with `vehicle_age_years=8` and
    `snapshot_date=2026-01-01` lands in bucket `"2018"`, regardless of
    its raw `GAMYBOS_METAI`. A row with `vehicle_age_years=None` lands
    in `"Unknown"`.
  - 1 envelope-shape test: the response carries 33 items in the same
    sequence as before (31 numeric years, `">30 yrs"`, `"Unknown"`)
    AND the empty-DB-404 byte-exact body is preserved.
- **Integration — `stats_origin_bloc_breakdown`** (T06):
  - 1 populated test: bucket counts match a Python-computed reference
    using the 4-rule predicate over the refreshed fixture; Domestic
    is non-zero (regression guard against the pre-ADR-0025 zero state
    per REQ-4 acceptance).
  - 1 LTU-passthrough test: a row with `KILMES_SALIS='LTU'` and no
    `PIRM_REG_DATA_LT` lands in `Non-EU` (per Decision 4), NOT
    `Domestic`.
  - 1 envelope-shape test: the response carries 4 items in the fixed
    order `Domestic / EU / Non-EU / Unknown`, byte-stable.
  - 1 empty-DB-404 test: byte-exact `{"detail": "no snapshots
    ingested yet"}`.
- **Integration — `/vehicles/query` row projection** (T08):
  - 1 populated test: every row in the response carries the new
    `production_year_derived` and `vehicle_age_years_source` fields;
    raw `gamybos_metai` is unchanged in name/type/value.
  - 1 source-tier test: a row from the fixture with
    `source='gamybos_metai'` carries that source value AND a row with
    `source='pirm_reg_data_lt'` carries that one.
  - 1 null-tier test: a row with `vehicle_age_years=None` carries
    `production_year_derived=None` AND
    `vehicle_age_years_source=None`.
- **Regression sweep** (covered transitively by T05 + T07): the
  refreshed `test_stats_origins.py` and `test_age_mileage_stats.py`
  must remain green at end of spec under `make check-backend`. The
  per-test diffs are spelled out in tasks.md § "Test impact".

### Frontend (`make check-frontend` at end of spec)

- **Component / route shell unit test** (T09):
  - 4 vitest assertions in the existing test surface:
    - Row with `vehicle_age_years_source === 'gamybos_metai'` and
      `production_year_derived === 2018` → cell text is `"2018"` (no
      asterisk).
    - Row with `vehicle_age_years_source === 'pirm_reg_data'` and
      `production_year_derived === 2018` → cell text is `"2018*"`.
    - Row with `production_year_derived === null` → cell text is
      `"—"` (em-dash).
    - Footer note text is byte-exact:
      `"* estimated from first registration date when production year is missing in source data"`
      AND uses `ui.text.secondary` (Chakra theme token, not hex).

### E2E

NOT a `/loop` gate per ADR-0002. The qa-engineer browser-probe
(per ADR-0020) is OUT OF SCOPE for this spec — no new route, no new
chart, no layout shift. Manual smoke is sufficient: ingest a fixture,
hit `/fleet/explore`, eyeball one or two table cells.

## Risks & rollback

- **Risk: bucket-count drift on Wave 2 dependents**.
  `polish-fleet-database`, `polish-brand-model`, `polish-age-mileage`,
  and `polish-import-origins` all consume the new contracts. **Mitigation**:
  this spec is explicitly the **sequential blocker** for Wave 2 per the
  spec's "Risk / dependency surface" subsection. Wave 2 specs cannot
  start until this lands. Tasks.md last task is the end-to-end
  integration test that exercises every REQ in one pass.
- **Risk: SQL CASE branch ordering for `_classify_origin_bloc`**.
  The 4 buckets are evaluated top-down per ADR-0025. NULL three-valued
  logic must be respected: explicit `IS NULL` guards on the Domestic
  predicate prevent the `KILMES_SALIS = ''` branch from silently
  shadowing it under SQL three-valued logic. **Mitigation**: extract
  the helper as a single-source `case(...)` builder; test the LTU-
  passthrough edge case (Decision 4) AND the bare-empty-string
  `KILMES_SALIS` edge case explicitly.
- **Risk: derived expression performance**. `snapshot_date.year -
  vehicle_age_years` is a cheap integer subtraction per row; SQL
  planner handles it without an extra index. **Mitigation**: per
  Constraints, if `stats_by_production_year` regresses past its
  current latency budget on the 2.4M-row dataset, planner /
  implementer SHALL flag and consider a generated column
  (human-gated migration). End-of-spec gate run flags this if it
  surfaces.
- **Risk: frontend asterisk-string drift**. The footer note text is
  byte-exact frozen per REQ-3 acceptance. **Mitigation**: hoist to
  module-level `const FOOTER_NOTE = "* estimated from first
  registration date when production year is missing in source data"`
  and reference it from BOTH the JSX render and the vitest
  `getByText(FOOTER_NOTE)` assertion in the same task. Drift trips
  the gate.
- **Risk: test-rewrite churn underestimation**. ~48 tests across two
  files need updates. **Mitigation**: tasks.md splits the rewrites
  into two scoped tasks (T05 origins, T07 age-mileage), each of which
  enumerates its per-test diff sketch under "Test impact". Each task
  is independently `pytest -k`-runnable for fast iteration.
- **Rollback**: `git revert <commits>` is safe end-to-end. No alembic
  down-migration needed (no schema change). The two new VehicleRow
  fields are additive on the wire — older frontends that don't read
  them simply ignore them. The Domestic-bucket rewrite restores the
  old `KILMES_SALIS == 'LTU'` branch under revert; the dashboard
  re-exhibits the pre-spec zero-Domestic state but does not break.

## Dependencies

Upstream specs that must be done first (HARD ordering):

- `docs/specs/data-ingestion-tp/spec.md` — ships `vehicle_snapshots`
  schema + indexes + `services.resolve_snapshot_date` + the 8
  secondary indexes (shipped).
- `docs/specs/vehicle-age-fallback/spec.md` — ships
  `vehicle_age_years` + `vehicle_age_years_source` columns on
  `vehicle_snapshots` AND the 3-tier fallback in
  `services.compute_derived_columns`. THIS spec consumes those
  columns directly via projection / GROUP BY (shipped).
- `docs/specs/dashboard-import-origins/spec.md` — ships the
  `stats_origin_bloc_breakdown` helper this spec rewrites (shipped).
- `docs/specs/dashboard-age-mileage/spec.md` — ships the
  `stats_by_production_year` helper this spec rewrites (shipped).
- `docs/specs/fleet-database/spec.md` — ships the `query_vehicles`
  orchestrator + `_build_row_page_query` helper this spec extends
  (shipped).

Downstream specs blocked on this:

- `docs/specs/polish-fleet-database/`
- `docs/specs/polish-brand-model/`
- `docs/specs/polish-age-mileage/`
- `docs/specs/polish-import-origins/`

## Decisions recorded

- [ADR-0025](../../decisions/0025-redefine-domestic-bucket-using-registration-date-signals.md)
  — Domestic-bucket rule via registration-date signals.
- [ADR-0028](../../decisions/0028-bucket-production-year-on-derived-field-with-asterisk-provenance.md)
  — Production-year derivation + asterisk provenance UI convention.

No new ADRs in this spec. The 5 pinned decisions in spec.md § Decisions
are operational refinements of these two ADRs and are captured in the
EARS-lite acceptance criteria, not as separate ADRs.

## Change log

- 2026-04-29 — initial design. 9 tasks (T01 fixture-shape RED test +
  T02 origins-fixture refresh + T03 age-mileage-fixture refresh +
  T04 production-year backend rewrite + T05 stats_origins test
  rewrites + T06 origin-bloc backend rewrite + T07 age-mileage test
  rewrites + T08 row-projection extend + T09 frontend table cell +
  T10 end-to-end integration). Sequential blocker for Wave 2.
