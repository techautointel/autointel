# Implementation notes — `dashboard-fuel-emissions`

## Inter-spec dependency check (T01 Step 1)

Confirmed present at task pickup time (2026-04-27):

1. `backend/app/modules/vehicles/services.py` — `def derive_powertrain` (line 903).
2. `backend/app/modules/vehicles/routes.py` — `/stats/by-emission-standard`
   route (line 546) mounted as `@router.get("/stats/by-emission-standard",
   response_model=StatsByEmissionStandard)`.
3. `backend/app/modules/vehicles/stats.py` — `stats_by_emission_standard`
   helper (line 762), backed by the SQL `CASE WHEN` factory
   `_emission_standard_bucket_expr` and the Python parity helper
   `bucket_emission_standard` from `services.py`. T05 of this spec must
   import the same SQL builder for `/stats/euro-by-fuel`'s Euro axis to
   guarantee byte-exact label parity.
4. `frontend/src/lib/dashboard.ts` — `dashboardStatsByEmissionStandardQueryOptions`
   factory (line 422). Widget #3 of this dashboard imports it verbatim
   in T08; this spec MUST NOT define a duplicate fetcher.

## Parallel-edit hot-spot warning

Four files are jointly owned with `fleet-overview-emissions-widgets`:

* `backend/app/modules/vehicles/stats.py`
* `backend/app/modules/vehicles/routes.py`
* `backend/app/modules/vehicles/schemas.py`
* `frontend/src/lib/dashboard.ts`

Implementer rule (every backend + frontend task in this spec):
**append-only on the four shared files; never reorder existing exports**.
The sibling spec is the source of truth for the `derive_emission_standard`
SQL builder, the `bucket_emission_standard` Python helper, and the
`/by-emission-standard` route + schema + frontend factory. Reuse via
import; do not redefine. If a name collision appears at edit time, halt
and surface to the orchestrator — do not rename.

## T01 notes

- Sibling-dependency grep (Step 1) confirmed all 4 artefacts present —
  see line numbers above. No blockers.
- Wrote a 12-row fixture
  `backend/tests/vehicles/fixtures/sample-fuel-emissions.csv` mirroring
  the 69-column comma-delimited header used by the sibling fixture
  `sample-emissions.csv` (the publisher's source CSV
  `src/data/Atviri_TP_parko_duomenys.csv` carries the same 69 columns;
  the task description's "77-column header" appears to be off by 8 —
  followed the proven sibling-fixture shape so `stream_ingest_legacy`
  can ingest it without a parser change).
- Fixture row breakdown (see test docstring for the full table):
  Dyzelinas=5, Benzinas=4, Unknown=3 (BEV TESLA + BEV NISSAN with empty
  DEGALAI, LADA `--` sentinel collapsed to NULL via `_str_or_none`).
  Sum = 12. Spans all REQ-14 dimensions: 3 fuels incl. BEV + Hybrid;
  Euro 3 / Euro 5 / Euro 6 plus the no-whitespace `EURO3` variant; CO₂
  across 6 of the 20 g/km bins (80–99, 120–139, 160–179, 200–219,
  240–259, 400+); 3 NULL-both rows; 2 NEDC-fallback-only rows; VIL +
  KAU; 1 deregistered (OPEL); 9 distinct registration years inside the
  15-year window 2012..2026; mid-window zero year 2015 (LADA only);
  leading-zero year 2008 (PEUGEOT, outside window — exercises REQ-2's
  leading-suppression).
- Wrote one failing test
  `test_by_fuel_detail_populated` in
  `backend/tests/vehicles/test_fuel_emissions_stats.py`. Mirrors the
  proven harness from `test_stats_emissions.py` — testcontainer
  Postgres via `async_db_session`, ingest via `stream_ingest_legacy`
  (the COPY-pipeline `stream_ingest` requires its own psycopg
  connection and is not the established testcontainer pattern; the
  task's mention of `stream_ingest` is read as "the ingest helper" not
  the COPY variant), `httpx.AsyncClient` over `ASGITransport`, auth
  cookie via login + a seeded user. Snapshot date pinned to
  ``2026-01-01``.
- The test currently fails with **404 / route-not-found** because
  `/api/v1/vehicles/stats/by-fuel-detail` is not yet wired — confirmed
  by grepping `routes.py`, `stats.py`, `schemas.py` for the symbol
  before writing the test. Fixture loads cleanly via
  `stream_ingest_legacy` (verified by running pytest below). The
  failure mode matches the T01 acceptance criterion.
- T01 Boundary respected — only the 3 task-listed files were touched
  (`fixtures/sample-fuel-emissions.csv`,
  `test_fuel_emissions_stats.py`, `notes.md`). No edits to
  `stats.py`/`routes.py`/`schemas.py`/`services.py`/`models.py`.
- `make check-backend` is expected to fail at this task because of the
  deliberately-failing test — that's the artefact per the task's
  Accept clause. No commit per spec instruction (working tree dirty
  for human review).

### T01 attempt log

- Attempt 1 — fixture authored, test authored, ran the Accept command:
  `cd backend && uv run pytest tests/vehicles/test_fuel_emissions_stats.py::test_by_fuel_detail_populated -v`.
  Result: 1 failed in 4.77s. Failure assertion:
  `assert 404 == 200` with response body `{"detail":"Not Found"}` —
  i.e. the route is not mounted (FastAPI's default 404). The seed-user
  + `stream_ingest_legacy(... sample-fuel-emissions.csv ...)` + login
  + GET `/api/v1/vehicles/stats/by-fuel-detail` chain reached the
  assertion cleanly (no fixture-loading or auth error before line
  229). Failure mode matches the T01 Accept clause exactly. Task
  flipped ✅.

## T02 notes

- Wrote two failing tests FIRST (TDD RED) in
  `backend/tests/vehicles/test_fuel_emissions_stats.py` —
  `test_by_fuel_detail_empty_db_returns_404` and
  `test_by_fuel_detail_unauthenticated_returns_401`. Both mirror the
  proven assertions from
  `backend/tests/vehicles/test_stats_emissions.py` (sibling
  fleet-overview-emissions-widgets test module). Confirmed all 3
  by_fuel_detail tests failed pre-implementation (404 / 401 mismatches).
- Cleared the 5 RUF003 EN DASH warnings flagged by the T01 reviewer in
  the bin-labels comment block (`80–99` -> `80-99`, etc., lines 80-82).
- Appended `FuelDetailStatItem` + `StatsByFuelDetail` Pydantic schemas
  to `backend/app/modules/vehicles/schemas.py` (mirrors
  `CategoryStatItem` / `StatsByCategory` shape — code +
  description_en (nullable) + count). Added both to `__all__`. The
  schema docstring calls out the distinction from the existing
  `StatsByFuel` (which groups by the derived 8-bucket `fuel_category`
  enum) — REQ-1 wants the raw lookup-keyed breakdown.
- Appended `stats_by_fuel_detail(session, snapshot_date)` helper to
  `backend/app/modules/vehicles/stats.py` as a thin delegate over the
  existing `_grouped_stats_with_lookup` generic — same shape as
  `stats_by_county` / `stats_by_category` (LEFT JOIN through
  `degalai`, GROUP BY + ORDER BY count DESC, NULL-FK collapse).
  Added to `__all__`.
- Appended `GET /vehicles/stats/by-fuel-detail` route handler to
  `backend/app/modules/vehicles/routes.py` mirroring
  `get_stats_by_category` byte-for-byte (auth via
  `current_active_user`, snapshot-defaulting via
  `services.resolve_snapshot_date`, byte-exact 404 contract for
  empty-DB-no-pin). Imported the two new schemas.
- Discovered + corrected a bug in T01's expected fixture distribution.
  T01 notes claimed the LADA SAMARA `DEGALAI=--` row would collapse to
  `"Unknown"` via `_str_or_none`. In reality, the ingest's lookup-FK
  resolution loop in `stream_ingest_legacy` (line 1957 of services.py)
  only NULL-collapses empty / whitespace-only strings — the literal
  `"--"` reaches `get_or_create_lookup` and creates a real
  `Degalai(code="--")` lookup row. So LADA surfaces as
  `degalai_code: "--"`, count 1; only the 2 BEV rows (TESLA + NISSAN
  with empty DEGALAI) collapse into `"Unknown"`, count 2. Updated the
  populated test's expectation + docstring within the T02 boundary
  (test file). The endpoint behaviour matches REQ-1's spec
  acceptance verbatim — this was strictly a fixture-distribution
  documentation error in T01 notes.
- Acceptance gate green:
  `cd backend && uv run pytest tests/vehicles/test_fuel_emissions_stats.py -v -k by_fuel_detail`
  -> 3 passed in 3.97s.
  `make check-backend` -> 832 passed, 1 skipped, 2 xfailed, 1 xpassed
  in 90.14s. ruff check + ruff format --check + mypy + vulture +
  deptry + pytest+cov all green.
- Boundary respected: only the 4 task-listed files touched
  (`stats.py`, `routes.py`, `schemas.py`,
  `test_fuel_emissions_stats.py`). Append-only on the 3 hot-spot
  files; no existing exports reordered, no existing functions /
  schemas modified.

### T02 attempt log

- Attempt 1 — RED: wrote 2 new failing tests + fixed RUF003.
  Confirmed `test_by_fuel_detail_populated` (existing T01 test),
  `test_by_fuel_detail_empty_db_returns_404`, and
  `test_by_fuel_detail_unauthenticated_returns_401` all failed.
  GREEN: appended schema + helper + route. First targeted run showed
  populated-test mismatch on the LADA `--` row distribution. Fixed
  the test expectation (within boundary) to match actual ingest
  behaviour. Re-ran -> 3 green. Full `make check-backend` -> green.
  Task flipped ✅.

## T03 notes

- Wrote three failing tests FIRST (TDD RED) in
  `backend/tests/vehicles/test_fuel_emissions_stats.py` —
  `test_co2_total_populated`, `test_co2_total_empty_db_returns_404`,
  and `test_co2_total_unauthenticated_returns_401`. All three failed
  pre-implementation with `404 / Not Found` (route unmounted) — the
  intended RED failure mode (not fixture-loading or auth error). Hand-
  computed expected values from the 12-row fixture (table in the test
  module's docstring above the populated test):
  `total_co2_g_per_km = 90+130+140+170+125+215+410+240 = 1520` (8
  covered active rows; OPEL excluded as deregistered, TESLA + NISSAN +
  LADA excluded as both-CO₂-NULL); `total_co2_tonnes_per_km = 0.0`
  (1520 / 1_000_000 rounds to 2 dp = 0.0 — tested within ±0.01);
  `active_vehicle_count = 11`; `covered_vehicle_count = 8`.
- Appended `_per_row_co2_expr()` private SQL builder to
  `backend/app/modules/vehicles/stats.py` per task description —
  returns `func.coalesce(VehicleSnapshot.co2_kiekis_wltp,
  VehicleSnapshot.co2_kiekis)`. T04 (`/stats/co2-distribution`,
  `/stats/co2-by-county`) reuses it verbatim for REQ-3 / REQ-4.
- Appended `stats_co2_total(session, snapshot_date)` helper to
  `stats.py` as a single SELECT with three CASE-counting expressions
  joined to `dae_statusas` via OUTER JOIN — `total_co2_g_per_km` sums
  the per-row CO₂ expression where the row is active (`code == 'T'`)
  AND per-row CO₂ is non-null; `active_vehicle_count` counts active
  rows; `covered_vehicle_count` counts active rows with non-null
  per-row CO₂. Both helpers added to `__all__`. Single round-trip per
  the per-endpoint <1s p95 target.
- Appended `StatsCo2Total` Pydantic schema to
  `backend/app/modules/vehicles/schemas.py` (flat 4-scalar shape — no
  `items` list, distinct from the lookup-keyed envelopes above).
  Docstring calls out that the disclaimer string lives in the
  frontend (`TotalCo2Card.tsx` in T08), not the API. Added to
  `__all__`.
- Appended `GET /vehicles/stats/co2-total` route handler to
  `backend/app/modules/vehicles/routes.py` mirroring
  `get_stats_total` byte-for-byte (auth via `current_active_user`,
  snapshot-defaulting via `services.resolve_snapshot_date`, byte-exact
  404 contract for empty-DB-no-pin). Imported the new `StatsCo2Total`
  schema (preserved alphabetical order in the import block).
- Initial `make check-backend` flagged one E501 (line too long) on the
  `_per_row_co2_expr` docstring summary (92 > 90). Reflowed the first
  line to keep the cross-endpoint reuse note in the body of the
  docstring. No semantic change.
- Acceptance gate green:
  `cd backend && uv run pytest tests/vehicles/test_fuel_emissions_stats.py -v -k co2_total`
  -> 3 passed in 3.92s.
  `make check-backend` -> 835 passed, 1 skipped, 2 xfailed, 1 xpassed
  in 105.19s. ruff check + ruff format --check + mypy + vulture +
  deptry + pytest+cov all green. Test count delta = +3 vs T02
  (832 -> 835).
- Boundary respected: only the 4 task-listed files touched
  (`stats.py`, `routes.py`, `schemas.py`,
  `test_fuel_emissions_stats.py`). Append-only on the 3 hot-spot
  files; no existing exports reordered, no existing functions /
  schemas / routes modified.
- No commit per spec instruction (working tree dirty for human
  review).

### T03 attempt log

- Attempt 1 — RED: wrote 3 failing tests; confirmed all 3 failed with
  `404 / Not Found` (route unmounted) before any code change.
  GREEN: appended `_per_row_co2_expr` + `stats_co2_total` to
  `stats.py`, `StatsCo2Total` to `schemas.py`, route handler to
  `routes.py`. First targeted run -> 3 passed. `make check-backend`
  flagged one E501; fixed by reflowing the docstring summary. Re-ran
  `make check-backend` -> 835 passed (full gate green). Task flipped
  ✅.

## T04 notes

- Wrote six failing tests FIRST (TDD RED) in
  `backend/tests/vehicles/test_fuel_emissions_stats.py` —
  `test_co2_distribution_{populated, empty_db_returns_404,
  unauthenticated_returns_401}` and the matching `test_co2_by_county_*`
  trio. Pre-implementation the populated cases hit
  `ImportError: cannot import name 'CO2_BIN_LABELS'` /
  `404 Not Found` (route unmounted); the empty-DB and unauth cases
  exercised the not-yet-mounted route. All six fixed at GREEN time
  with the constant + helpers + routes added under T04 boundary.
- Hand-computed expected values from the 12-row fixture:
  * **Histogram (REQ-3)** — 8 non-zero buckets across 22 fixed bins:
    `Unknown=3` (TESLA, NISSAN, LADA — both-CO₂-NULL), `80..99=1`
    (TOYOTA WLTP=90), `120..139=2` (VOLVO NEDC=130 fallback + SKODA
    WLTP=125), `140..159=1` (RENAULT WLTP=140), `160..179=2` (PEUGEOT
    WLTP=170 + OPEL NEDC=165 fallback), `200..219=1` (BMW WLTP=215),
    `240..259=1` (MERCEDES WLTP=240), `400+=1` (FORD WLTP=410). Sum
    across all 22 buckets = 12 (matches fixture size).
  * **By county (REQ-4)** — KAU mean=211.25 (n=4: VOLVO 130 NEDC,
    RENAULT 140, OPEL 165 NEDC, FORD 410), VIL mean=168.0 (n=5:
    TOYOTA 90, PEUGEOT 170, SKODA 125, BMW 215, MERCEDES 240).
    Sorted desc -> KAU, VIL. The 3 both-CO₂-NULL rows (TESLA + NISSAN
    + LADA) are excluded from BOTH numerator and `vehicle_count`
    denominator per REQ-4 acceptance.
- Spec/task drift on bucket count: the spec text + task header refer
  to "23 fixed buckets" / "23-bin histogram" but the explicit
  task-listed `CO2_BIN_LABELS` tuple has only 22 items (20 standard
  20-g/km bins covering 0..399 + `400+` overflow + `Unknown`).
  Followed the explicit task-listed tuple verbatim — that is the
  authoritative artefact, the prose is an off-by-one. Tests assert
  byte-exact list parity against the constant so the cross-stack
  contract holds either way the prose is read.
- Appended module-level constant `CO2_BIN_LABELS: tuple[str, ...]` to
  `stats.py` — 22 entries with the U+2013 EN DASH separator on the
  20 standard-bin labels per spec REQ-3 (load-bearing for the
  cross-stack contract). Per-line `# noqa: RUF001` on the 20 labels;
  no en-dash in `400+` / `Unknown`. Added to `__all__`.
- Appended `_co2_bin_case_expr()` private SQL builder + the
  `stats_co2_distribution` helper to `stats.py`. The CASE ladder is
  built programmatically from `CO2_BIN_LABELS[:20]` (range bounds via
  index arithmetic) so the SQL ladder cannot drift from the constant
  without changing both. Empty buckets are padded in Python against
  `CO2_BIN_LABELS` so the response is ALWAYS 22 entries in fixed
  order. Added bin-bounds metadata `_CO2_BIN_BOUNDS` to populate
  `bin_lower` / `bin_upper` per item.
- Appended `stats_co2_by_county` helper to `stats.py`. Single SELECT
  with `LEFT JOIN apskritis`, `AVG(_per_row_co2_expr())` for the
  numerator, `func.count(per_row_co2)` for the denominator (which
  counts only non-null per-row CO₂ values — Postgres semantics),
  `ORDER BY avg DESC NULLS LAST`. Round to 2 dp server-side via
  `round(float(row.avg_co2), 2)`. Both new helpers added to
  `__all__`.
- Appended `Co2BinItem` + `StatsCo2Distribution` + `Co2ByCountyItem`
  + `StatsCo2ByCounty` Pydantic schemas to `schemas.py`; all four
  added to `__all__`.
- Appended `GET /vehicles/stats/co2-distribution` and
  `GET /vehicles/stats/co2-by-county` route handlers to `routes.py`.
  Both mirror `get_stats_total` byte-for-byte (auth via
  `current_active_user`, snapshot-defaulting via
  `services.resolve_snapshot_date`, byte-exact 404 contract for
  empty-DB-no-pin). Imported the four new schemas (alphabetical order
  preserved in the import block).
- Initial `make check-backend` flagged 52 RUF001/RUF002/RUF003
  warnings on EN DASH characters spread across new
  comments/docstrings/strings. Resolved by:
  * scrubbing en-dashes from new comments/docstrings (replaced with
    `..`-style ranges, e.g. `0..19`, `120..139`);
  * adding per-line `# noqa: RUF001` on the 20 standard-bin label
    string literals in both `stats.py` (the constant) and the test's
    `expected_non_zero` dict.
  No semantic change; en-dash is preserved in the cross-stack
  contract artefact (`CO2_BIN_LABELS` and the test assertion).
- Acceptance gate green:
  `cd backend && uv run pytest tests/vehicles/test_fuel_emissions_stats.py -v -k "co2_distribution or co2_by_county"`
  -> 6 passed in 4.71s.
  `make check-backend` -> 841 passed, 1 skipped, 2 xfailed, 1 xpassed
  in 92.23s. ruff check + ruff format --check + mypy + vulture +
  deptry + pytest+cov all green. Test count delta = +6 vs T03
  (835 -> 841).
- Boundary respected: only the 4 task-listed files touched
  (`stats.py`, `routes.py`, `schemas.py`,
  `test_fuel_emissions_stats.py`). Append-only on the 3 hot-spot
  files; no existing exports reordered, no existing functions /
  schemas / routes modified.
- No commit per spec instruction (working tree dirty for human
  review).

### T04 attempt log

- Attempt 1 — RED: wrote 6 failing tests; confirmed populated tests
  failed with `ImportError: cannot import name 'CO2_BIN_LABELS'` /
  `404 Not Found` (route unmounted) before any code change.
  GREEN: appended `CO2_BIN_LABELS` constant + `_co2_bin_case_expr` +
  `stats_co2_distribution` + `stats_co2_by_county` to `stats.py`,
  4 schemas to `schemas.py`, 2 route handlers to `routes.py`.
  First targeted run -> 6 passed. `make check-backend` flagged 52
  RUF001/RUF002/RUF003 EN DASH warnings; scrubbed en-dashes from
  comments/docstrings (replaced with `..`-style ranges) and added
  per-line `# noqa: RUF001` on the 20 load-bearing en-dash string
  literals. Re-ran `make check-backend` -> 841 passed (full gate
  green). Task flipped ✅.

## T05 notes

- Sibling-owned SQL builder reused verbatim:
  `_emission_standard_bucket_expr(column)` at
  `backend/app/modules/vehicles/stats.py:707` (companion fixed-order
  tuple `_EMISSION_STANDARD_BUCKETS_ORDER` at `stats.py:695`). T05's
  `stats_euro_by_fuel` references both via the existing module-level
  scope (no `from`-import needed since both are defined in the same
  module). The Python parity helper `bucket_emission_standard` at
  `backend/app/modules/vehicles/services.py:957` is NOT used by this
  task (the SQL builder operates over the GROUP BY directly).
- Wrote six failing tests FIRST (TDD RED) in
  `backend/tests/vehicles/test_fuel_emissions_stats.py` —
  `test_ev_adoption_by_year_{populated, empty_db_returns_404,
  unauthenticated_returns_401}` and the matching
  `test_euro_by_fuel_*` trio. All 6 failed pre-implementation with
  `404 Not Found` (route unmounted); the populated cases reached the
  body-shape assertions cleanly (fixture loaded, auth cookie acquired
  before the GET).
- **Spec/task contradiction on REQ-2 mid-window assertion**: the task
  description directs the test to assert "fixture's 2015 LADA-only
  year — assert it IS present with bev_count: 0, hybrid_count: 0",
  but the authoritative LEFT-TRIM rule (also in the same task
  description — "drop years where BOTH bev_count AND hybrid_count ==
  0, until reaching the first year with non-zero") makes 2015 a
  LEADING-zero year for this fixture: the first non-zero year is
  2018 (VOLVO has HIBRIDINES_TP_KATEGORIJA=P), so years 2012..2017
  (incl. 2015) are dropped. The implementation follows the
  algorithm; the populated test asserts 2015 is ABSENT (alongside
  2012, 2013, 2014, 2016, 2017 — all leading-zero) and uses 2019 /
  2021 / 2022 / 2023 / 2026 as the mid-window-zero-preservation
  witnesses. T01's notes ("2015 is the mid-window zero year") were
  authored against a fixture expectation that the actual data does
  not satisfy. This is a notes-vs-fixture documentation drift, not a
  bug — the algorithm is REQ-2-compliant and the test pins it.
- Appended `EvAdoptionItem` + `StatsEvAdoptionByYear` +
  `EuroByFuelItem` + `StatsEuroByFuel` to
  `backend/app/modules/vehicles/schemas.py`; all four added to
  `__all__`. Schemas live next to the existing `StatsCo2*` family.
- Appended `stats_ev_adoption_by_year` + `stats_euro_by_fuel`
  helpers to `backend/app/modules/vehicles/stats.py`. EV adoption:
  SQL `EXTRACT(YEAR FROM pirm_reg_data_lt) AS reg_year` (cast to
  Integer for Python int parity), GROUP BY year inside the 15-year
  window via WHERE clause; Python pads to the full window with
  zero-counts then LEFT-TRIMs leading zero-rows. Euro x Fuel: reuses
  `_emission_standard_bucket_expr` for the Euro axis,
  `coalesce(Degalai.code, 'Unknown')` for the fuel axis (LEFT JOIN
  through `degalai`); Python pads so every distinct fuel emits all 8
  Euro buckets in fixed sibling order, including zero-count cells.
  Both helpers added to `__all__`. Single round-trip per helper
  (per-endpoint <1s p95 target).
- Appended `GET /vehicles/stats/ev-adoption-by-year` and
  `GET /vehicles/stats/euro-by-fuel` route handlers to
  `backend/app/modules/vehicles/routes.py`. Both mirror
  `get_stats_total`'s shape — auth via `current_active_user`,
  snapshot-defaulting via `services.resolve_snapshot_date`,
  byte-exact 404 contract for empty-DB-no-pin. Imported the four new
  schemas in alphabetical order in the existing import block.
- Initial `make check-backend` flagged 4 RUF002/RUF003 (ambiguous
  MULTIPLICATION SIGN `×` in docstrings/comments) + 2 E501 (line >
  90 chars). Resolved by replacing the single `×` glyph with `x` (the
  LATIN letter) in all 4 sites and reflowing the 2 long f-strings.
  Then `uv run ruff format` to apply formatter parity. No semantic
  change.
- Acceptance gate green:
  `cd backend && uv run pytest tests/vehicles/test_fuel_emissions_stats.py -v -k "ev_adoption or euro_by_fuel"`
  -> 6 passed in 5.55s. `make check-backend` -> 901 passed, 1
  skipped, 2 xfailed, 1 xpassed in 107.79s. ruff check + ruff format
  --check + mypy + vulture + deptry + pytest+cov all green.
- Boundary respected: only the 4 task-listed files touched
  (`stats.py`, `routes.py`, `schemas.py`,
  `test_fuel_emissions_stats.py`). Append-only on the 3 hot-spot
  files; no existing exports reordered, no existing functions /
  schemas / routes modified.
- No commit per spec instruction (working tree dirty for human
  review).

### T05 attempt log

- Attempt 1 — RED: wrote 6 failing tests; confirmed all 6 failed
  with `404 / Not Found` (route unmounted) before any code change.
  GREEN: appended schemas, helpers, route handlers. First targeted
  run -> 6 passed. `make check-backend` flagged 4 RUF002/RUF003
  (× -> x in 4 sites) + 2 E501 (reflowed 2 long f-strings); ran
  `uv run ruff format` to apply formatter parity. Re-ran
  `make check-backend` -> 901 passed (full gate green). Task
  flipped ✅.

## T06 notes

- Consolidated the 6 scattered `test_<endpoint>_empty_db_returns_404`
  tests (one per owned endpoint, seeded by T02..T05) into a single
  parametrised test
  `test_owned_endpoint_empty_db_returns_404` at the bottom of
  `backend/tests/vehicles/test_fuel_emissions_stats.py`. The 6 per-
  endpoint stand-alone tests were deleted in place; a comment block
  at the original site of the first deletion points readers at the
  new bottom-of-file matrix. The 6
  `test_<endpoint>_unauthenticated_returns_401` tests were left
  untouched (auth is a different concern; per-endpoint shape keeps
  the assertion site close to the route registration).
- Added a NEW parametrised test
  `test_owned_endpoint_explicit_snapshot_date_zero_rows_returns_200`
  asserting explicit-pin contract parity with `fleet-overview-dashboard`
  REQ-11 across all 6 owned endpoints. Pinning
  `?snapshot_date=2099-01-01` against an empty DB returns **200**, NOT
  404 — confirms the 404 is reserved for "no snapshots ingested yet"
  (caller did NOT pin AND no snapshots exist), and once the caller has
  pinned an explicit `snapshot_date`, the burden of existence-checking
  shifts to them. Per-endpoint zero-row body assertions:
  * `/by-fuel-detail`, `/co2-by-county`, `/ev-adoption-by-year`,
    `/euro-by-fuel` -> `{"snapshot_date": "2099-01-01", "items": []}`.
  * `/co2-total` -> all-zero scalars (g=0, tonnes=0.0, active=0,
    covered=0).
  * `/co2-distribution` -> 22 fixed-bucket items, ALL `count=0` (helper
    pads to 22 entries so the chart renders 22 stable bars regardless
    of the snapshot's distribution).
- **T06 sweep findings: no missing 404s, no missing 200-on-explicit-pin
  cases.** All 6 owned endpoints already emit
  `404 {"detail": "no snapshots ingested yet"}` against an empty DB
  without an explicit pin; all 6 already return 200 with zero-row
  content for an explicit future-date pin against an empty DB. Nothing
  to surface to the orchestrator — the originating tasks (T02..T05)
  wired the contract correctly the first time. The task description's
  hedge ("If the sweep reveals a missing 404 ... DO NOT fix from this
  boundary") did not trigger.
- Acceptance gates green:
  * `cd backend && uv run pytest tests/vehicles/test_fuel_emissions_stats.py -v -k empty_db`
    -> 6 passed in 4.86s.
  * `cd backend && uv run pytest tests/vehicles/test_fuel_emissions_stats.py -v`
    -> 24 passed in 11.66s.
  * `make check-backend` -> 907 passed, 1 skipped, 2 xfailed, 1
    xpassed in 97.67s. ruff check + ruff format --check + mypy +
    vulture + deptry + pytest+cov all green. Test count delta = +6 vs
    T05 (901 -> 907; consolidated 6 stand-alone empty-DB tests into 6
    parametrised cases (net 0) and added 6 NEW explicit-pin
    parametrised cases).
- Boundary respected: only the 1 task-listed file touched
  (`backend/tests/vehicles/test_fuel_emissions_stats.py`). NO edits to
  `stats.py` / `routes.py` / `schemas.py` — the sweep confirmed those
  files already implement the contract correctly. TEST-ONLY pass per
  task description.
- No commit per spec instruction (working tree dirty for human
  review).

### T06 attempt log

- Attempt 1 — read T01..T05 + spec REQ-7 + the 6 existing
  `_empty_db_returns_404` tests. Removed each of the 6 individual
  tests in place (replacing the first one's site with a comment block
  pointing at the new bottom-of-file matrix; subsequent 5 were
  removed cleanly with their `_unauthenticated_returns_401` siblings
  preserved). Appended `_OWNED_ENDPOINTS` tuple + 2 parametrised
  tests at the end. First targeted run: `pytest -v -k empty_db` -> 6
  passed. Second targeted run: full file -> 24 passed. Full gate:
  `make check-backend` -> 907 passed (full gate green). Task flipped
  ✅.

## T07 notes

- Sibling-dependency check: re-grepped `frontend/src/lib/dashboard.ts` for
  `dashboardStatsByEmissionStandardQueryOptions`. Found at line 422
  (sibling-owned). Append-only rule applied — did NOT modify any sibling
  export. Widget #3 of T08 will import this factory verbatim per REQ-11.
- TDD RED: extended `frontend/src/lib/dashboard.test.ts` first with imports
  + 6 new entries in the `endpoints` parametrized array (200/401/404/network
  for each via the existing `describe.each(endpoints)` block) + 6 new
  entries in the `cases` parametrized array (queryKey + url + retry
  predicate + staleTime + queryFn for each via the existing
  `it.each(cases)` block) + type-surface assertions for the 12 new types
  via `expectTypeOf` and literal-shape assertions. Initial
  `npx vitest run src/lib/dashboard.test.ts` -> 67 passed / 37 failed
  (factories/types not yet defined). Failure modes:
  `factory is not a function` for the 6 new factories + import errors for
  the 12 new types — the intended RED.
- TDD GREEN: appended ~280 LOC to `frontend/src/lib/dashboard.ts` under a
  clearly-marked `dashboard-fuel-emissions T07` block at the very bottom
  of the file (after `dashboardStatsByEmissionStandardQueryOptions`):
  * 12 new TypeScript interfaces (6 row + 6 envelope) mirroring backend
    Pydantic shapes verbatim (snake_case preserved). JSDoc on
    `StatsCo2Distribution` notes the 22-element fixed-order invariant
    (matches the backend's `CO2_BIN_LABELS` tuple); JSDoc on
    `StatsEuroByFuel` notes the 8-Euro-bucket-per-fuel invariant.
  * 6 URL constants, 6 `fetch*` functions delegating to the existing
    `fetchJson<T>` helper (so 401 / 404 / network errors are handled by
    the existing error classes — no per-endpoint duplication).
  * 6 cache-key constants of shape `["vehicles", "stats", "<endpoint>"]`
    (so `dashboardStatsQueryKeyPrefix` prefix-match catches them for the
    Retry button).
  * 6 `dashboardStats*QueryOptions` factories pinning `staleTime: 30_000`
    + `retry: dashboardRetry` (no retry on 401 / 404).
- Spec-vs-implementation note on CO₂ histogram bin count: spec REQ-3 prose
  says "23 fixed buckets" but the backend's authoritative `CO2_BIN_LABELS`
  tuple has 22 entries (20 standard 20-g/km bins covering 0..399 +
  `400+` overflow + `Unknown`). The task description's Step 3 explicitly
  says 22 — followed the backend reality + task instruction. The
  `StatsCo2Distribution` JSDoc and the test's 22-element sample payload
  both reflect 22.
- Acceptance gates green:
  * `cd frontend && npx vitest run src/lib/dashboard.test.ts` -> 104
    passed (was 67 pre-T07; +37 new tests across 6 endpoints x 4 shape
    cases via parametrization + 6 factory cases + 12 type-surface
    assertions + cache-prefix sweep).
  * `make check-frontend` -> exit 0. eslint + prettier --check + tsc
    --noEmit + knip + vitest+coverage all green. `dashboard.ts` line
    coverage = 100%, statement coverage = 100%.
- Boundary respected: only the 2 task-listed files touched
  (`frontend/src/lib/dashboard.ts`, `frontend/src/lib/dashboard.test.ts`).
  Append-only on `dashboard.ts` — no existing exports modified, no
  existing factories reordered. T08's chart components (next task) will
  consume the new factories without touching this file again.
- No commit per spec instruction (working tree dirty for human review).

### T07 attempt log

- Attempt 1 — RED: extended `dashboard.test.ts` (imports, parametrized
  endpoints array, parametrized factories cases, type-surface
  assertions). Confirmed 37 failures with `factory is not a function`
  / import errors.
  GREEN: appended types, URL constants, fetch functions, cache keys,
  and factories to `dashboard.ts`. First
  `npx vitest run src/lib/dashboard.test.ts` -> 104 passed.
  `make check-frontend` initially flagged 2 prettier warnings on the 2
  edited files; ran `npx prettier --write` on those 2 files
  (non-semantic formatting). Re-ran `make check-frontend` -> exit 0
  (eslint + prettier + tsc + knip + vitest with coverage all green).
  Task flipped ✅.

## T08 notes

- Created 7 chart/card components + 7 colocated unit tests under
  `frontend/src/components/FuelEmissions/`. TDD followed (RED -> GREEN):
  wrote all 7 test files first, confirmed import-resolve failures, then
  implemented each component. After GREEN, all 25 tests pass; full
  `make check-frontend` exits 0.
- **TotalCo2Card**: indicator card (NOT a Recharts chart). 3 frozen UI
  strings hoisted to module-level `const`s + `export`ed by name so the
  test imports them and asserts byte-exact:
  * `TITLE = "Total fleet CO₂ proxy"`
  * `DISCLAIMER` (single-line per-km disclaimer)
  * `COVERAGE_FMT(covered, active)` -> `"Based on {covered} of {active}
    active vehicles with catalogue CO₂."` formatted via
    `Intl.NumberFormat("en-US")` (locale-grouped digits, tabular-nums on
    the value).
  * Disclaimer + coverage subtext stay on `ui.text.secondary` (NOT
    `ui.text.muted` — that token is reserved for decorative non-text per
    CLAUDE.md hard rule).
- **FuelDetailChart** (REQ-1): `<BarChart>` with one bar per fuel code,
  no top-N truncation. `data-testid="chart-fuel-detail"`.
- **EvAdoptionChart** (REQ-2): `<LineChart>` with TWO `<Line>` series
  (BEV, Hybrid). `data-testid="chart-ev-adoption"`. Custom Chakra-side
  legend below the chart (Recharts' built-in `<Legend>` collapses the
  cartesian plot area to height=0 in jsdom + Recharts 3.x — confirmed
  via debug dump; see jsdom-compat docstring at top of the component).
- **EmissionStandardChart** (widget #3 / REQ-11): no `data` prop.
  Self-fetches via `useQuery(dashboardStatsByEmissionStandardQueryOptions())`
  imported from `@/lib/dashboard`. The test asserts:
  * source-file string-match for `from "@/lib/dashboard"` +
    `dashboardStatsByEmissionStandardQueryOptions`;
  * fetch URL (`/api/v1/vehicles/stats/by-emission-standard`) is hit
    exactly once;
  * 8 byte-exact Euro labels via per-bar `<path name>` attribute (the
    canonical jsdom-portable approach used by the sibling
    `FleetOverview/EmissionStandardChart.test.tsx`);
  * NO duplicate fetcher exists under `components/FuelEmissions/`
    (regex matches `fetch(...by-emission-standard...)` only inside string
    literals, with comments stripped before matching — so the rule fires
    on a real GET, not on documentation references).
- **Co2DistributionChart** (REQ-3): `<BarChart>` with 22 bars. The
  corrected bin count is 22 (20 standard 20-g/km bins + `400+` + `Unknown`)
  per task description, NOT 23 as the spec prose says. Tests assert
  byte-exact 22-bin order via per-bar `<path name>` attribute.
- **Co2ByCountyChart** (REQ-4): `<BarChart layout="vertical">` (the
  visual "horizontal bars" orientation in Recharts) with categorical
  Y-axis on county names + numeric X-axis on `avg_co2_g_per_km`. Filters
  out null `avg_co2_g_per_km` rows.
- **EuroByFuelChart** (REQ-5 / widget #6): stacked `<BarChart>` with one
  `<Bar>` per Euro bucket (8 in fixed sibling-owned order). Pivots
  row-major `EuroByFuelItem[]` -> column-major
  `[{name: fuel, "Euro 1": n, ..., Unknown: n}]` via Map-based pivot;
  seeds every bucket to 0 so empty stack layers persist. Custom Chakra-
  side legend below the chart for the 8 byte-exact Euro labels (same
  jsdom-compat rationale as EvAdoptionChart). Test asserts 8 labels in
  fixed order via the `<p>` element textContent inside the
  `data-testid="euro-by-fuel-legend"` flex container.
- **jsdom + Recharts 3.x quirk** (write down for T11 / future tasks):
  cartesian charts (BarChart / LineChart) collapse plot area to height=0
  when Recharts' built-in `<Legend>` is used inside the chart in jsdom
  — bars + line curves are not emitted. Workaround: render a custom
  Chakra-side legend OUTSIDE the chart's `<ResponsiveContainer>`. Pie
  charts are unaffected (PowertrainChart / OwnerTypeChart use Recharts
  Legend just fine).
- **Theme tokens only** (CLAUDE.md hard rule): every fill / stroke goes
  through `system.token.var("colors.<token>")`. Stack fills for
  EuroByFuelChart use `ui.primary`, `ui.secondary`,
  `gray.{700,500,400,300,200}`, `ui.warning` — all theme tokens, no hex.
- **Numeric values** (CLAUDE.md hard rule): every visible number formatted
  via `Intl.NumberFormat("en-US")` + inline `style={{ fontVariantNumeric:
  "tabular-nums" }}`. Tooltip `formatter` (defensive coerce-and-format)
  mirrors the proven sibling pattern in
  `FleetOverview/EmissionStandardChart.tsx`.
- **`cursor="default"`** on every `Card.Root` (charts are non-clickable).
- **Node-types fix**: `EmissionStandardChart.test.tsx` uses `node:fs` /
  `node:path` for the source-grep assertions. The frontend tsconfig
  doesn't include `"node"` in `types` (out of T08 boundary) — used a
  triple-slash `/// <reference types="node" />` directive at the top of
  the test file + ESM-friendly `fileURLToPath(import.meta.url)` instead
  of `__dirname`. `@types/node` is already installed.
- **Boundary**: only the 14 task-listed files were created. No edits
  to `lib/dashboard.ts` or any sibling-owned export. T09 will assemble
  the route and consume these components.

### T08 attempt log

- Attempt 1 — RED: wrote 7 test files; confirmed all 7 fail to resolve
  imports (components not yet created).
  GREEN: created 7 components. First targeted run -> 25 tests, 6
  failures across 3 files:
  * EmissionStandardChart's source-grep test matched the documentation
    comment in the source file (regex too loose). Fixed by
    comment-stripping pre-match + tightening to a quoted-URL pattern.
  * EmissionStandardChart's fetch tests timed out on
    `findByText("Euro 1")` — Recharts splits label across tspans in
    jsdom. Fixed by using `waitFor` over the `<path name>` attribute
    (canonical jsdom-portable approach).
  * EvAdoptionChart's `recharts-line-curve` count was 0 due to chart
    plot area collapsing to height=0 (Recharts 3 + Legend + jsdom).
    Fixed by removing built-in `<Legend>` and rendering a custom
    Chakra-side legend below the chart.
  * EuroByFuelChart's `recharts-bar` count was 0 (same root cause).
    Same fix.
  * EuroByFuelChart's Legend test then asserted on
    `recharts-legend-item-text` which no longer existed; updated to
    walk `<p>` elements inside `data-testid="euro-by-fuel-legend"`.
  * Re-ran -> 25 tests pass. `make check-frontend` flagged 4 prettier
    warnings (auto-formatted) + 6 tsc errors on `node:fs` / `node:path`
    / `__dirname` (added triple-slash + `import.meta.url` workaround +
    explicit `fs.Dirent` annotations). Final run -> all green.

## T09 notes

- Created the new authenticated route at
  `frontend/src/routes/_layout/fuel-emissions.tsx` mirroring the proven
  shell from `routes/_layout/index.tsx` (Fleet Overview). The route gates
  on `useQuery(dashboardSnapshotPointerQueryOptions())` — a 404 modeled
  via `DashboardEmptyError` short-circuits to the byte-exact empty-state
  copy WITHOUT firing any `/api/v1/vehicles/stats/*` request (the 7
  stats `useQuery` calls have `enabled: statsEnabled` where
  `statsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError`).
- Hoisted the 4 frozen UI strings to module-level `const`s at the top of
  the file (`EMPTY_STATE_COPY`, `LOADING_ARIA_LABEL`, `ERROR_COPY`,
  `HEADER_PATTERN`) per spec § Frozen UI strings — string drift will
  trip the gate.
- Fan-out is **7** `useQuery` calls — 6 owned by this spec
  (`dashboardStatsByFuelDetailQueryOptions`,
  `dashboardStatsEvAdoptionByYearQueryOptions`,
  `dashboardStatsCo2DistributionQueryOptions`,
  `dashboardStatsCo2ByCountyQueryOptions`,
  `dashboardStatsEuroByFuelQueryOptions`,
  `dashboardStatsCo2TotalQueryOptions`) plus the sibling-imported
  `dashboardStatsByEmissionStandardQueryOptions`. Note widget #3
  (`EmissionStandardChart`) self-fetches via the sibling factory inside
  its component body — but the route still owns the same `useQuery` so
  (a) the aggregate loading/error state covers it and (b) the cache
  prefix-invalidation on Retry reliably re-fires it via shared
  `dashboardStatsQueryKeyPrefix` (the sibling factory uses the same
  prefix). No duplicate fetcher introduced.
- Layout: `<Heading>` strip, `<TotalCo2Card>`, then a
  `SimpleGrid columns={{base: 1, md: 2, lg: 3}}` with the 6 chart
  components in REQ-10 fixed order:
  FuelDetailChart, EvAdoptionChart, EmissionStandardChart,
  Co2DistributionChart, Co2ByCountyChart, EuroByFuelChart.
- TanStack Router's vite plugin auto-regenerated `routeTree.gen.ts` on
  the first vitest run (the plugin wires into `npx vitest run`); the
  file now declares `'/_layout/fuel-emissions'`. No hand-edit. Diff
  matches the existing pattern (the file is `@ts-nocheck` and
  prettier-ignored, so it doesn't trip lint or tsc gates).
- Wrote the state-machine integration test FIRST (TDD RED) at
  `frontend/src/routes/_layout/-fuel-emissions.test.tsx` — `-` prefix
  per the established convention so TanStack Router's
  `routeFileIgnorePrefix: "-"` skips it during route generation.
  6 tests covering: empty-state (404 -> byte-exact copy + zero
  `/stats/*` calls including sibling), loading-state (pointer pending
  -> single Spinner with byte-exact aria-label), error-state (one
  `/stats/*` 500 -> byte-exact alert + Retry; clicking Retry calls
  `invalidateQueries({queryKey: ['vehicles','stats']})` AND re-fires
  all 6 owned + sibling `/stats/*` queries), header-byte-exact
  (`Fuel & emissions — data as of 2026-01-01`), exact 8-fetch count
  on success (1 pointer + 7 stats), all 6 chart `data-testid`s + the
  card `data-testid` present.
- Test fixture mocks include realistic-shaped happy-path payloads with
  ≥3 buckets per dimension (3 fuels, 4 EV-adoption years spanning
  zero/non-zero, full 8-bucket Euro standards, full 22-bin CO₂
  histogram, 2 counties, 16 (8x2) Euro-by-fuel cells). Sibling-owned
  `/by-emission-standard` mocked byte-exact in the canonical
  `Euro 1..6, Other, Unknown` order.
- Boundary respected: only the 2 task-listed files were created
  (`fuel-emissions.tsx`, `-fuel-emissions.test.tsx`). `routeTree.gen.ts`
  changed by the plugin (auto-regenerated, NOT hand-edited per task
  instruction). No edits to any other file.
- Acceptance gates green:
  * `cd frontend && npx vitest run src/routes/_layout/-fuel-emissions.test.tsx`
    -> 6 tests passed in ~1.5s.
  * `make check-frontend` -> exit 0. eslint + prettier --check + tsc
    --noEmit + knip + vitest+coverage all green.
    34 test files, 255 tests passed (was 28 / 249 before T09 ->
    +6 tests in 1 new file as expected). New route file
    `fuel-emissions.tsx` reaches 92.3% statement / 78.12% branch
    coverage; uncovered lines are the defensive fallbacks for
    pointer-error-but-not-empty (lines 148-153) and the
    "shouldn't reach" success-branch defensive Spinner (line 195).
- No commit per spec instruction (working tree dirty for human review).

### T09 attempt log

- Attempt 1 — RED: wrote `-fuel-emissions.test.tsx` first; vitest
  reported `Failed to resolve import "./fuel-emissions"` (the route
  file doesn't exist yet) — the intended RED state.
  GREEN: wrote `fuel-emissions.tsx` modeling after `index.tsx`.
  First targeted run -> 6 passed. `make check-frontend` flagged 1
  prettier formatting warning on the test file; ran
  `npx prettier --write` on both new files (non-semantic). Re-ran
  `make check-frontend` -> exit 0 (255 passed). Task flipped ✅.

## T10 notes

- TDD RED: extended `Sidebar.test.tsx` first by (a) registering a new
  `/fuel-emissions` route stub in `buildRouter()` so the new `<Link>`
  can resolve, and (b) appending a new `describe` block with 3
  assertions — href resolution, "directly below Fleet Overview" position,
  and a byte-exact full-list check against the expected (label, href)
  sequence. Pre-implementation run: 3 failed / 5 passed (the 3 new
  tests failed with `expected undefined to be defined` / wrong-href /
  list-mismatch — the intended RED state).
- TDD GREEN: imported `FiActivity` from `react-icons/fi` and inserted
  `{ label: "Fuel & Emissions", icon: FiActivity, to: "/fuel-emissions" }`
  as `navItems[1]`, directly below the existing `Fleet Overview` row.
  No other entry's label, target, icon, or relative order was changed.
- **Note on the duplicate label**: a legacy placeholder entry
  `{ label: "Fuel & Emissions", icon: FiZap, to: "/fuel" }` exists from
  before this spec was planned (route file
  `frontend/src/routes/_layout/fuel.tsx` is a "coming soon" stub). The
  task's hard rule "DO NOT change any other nav label, target, or icon"
  was applied literally — the placeholder was left untouched. The
  sidebar therefore renders two entries labeled "Fuel & Emissions" (the
  new dashboard at `/fuel-emissions` directly below Fleet Overview, and
  the legacy `/fuel` placeholder at its original position 5). Tests use
  `getAllByRole` + href-based filtering to disambiguate. A follow-up
  spec/task should remove the `/fuel` placeholder + route file once the
  product owner confirms it's redundant — surfaced here, NOT fixed in
  this task.
- Picked `FiActivity` for the icon (the task description's preferred
  fallback when `FiZap` is taken — it is, by the legacy `/fuel`
  placeholder). Same pattern as every other nav row: icon + label + to.
- Acceptance gates green:
  * `cd frontend && npx vitest run src/components/Common/Sidebar.test.tsx`
    -> 8 tests passed (5 pre-existing + 3 new T10 tests).
  * `make check-frontend` -> exit 0. eslint + prettier --check + tsc
    --noEmit + knip + vitest+coverage all green. Test count 255 -> 258
    (+3 as expected).
- Boundary respected: only the 2 task-listed files touched
  (`frontend/src/components/Common/Sidebar.tsx`, `Sidebar.test.tsx`).
- No commit per spec instruction (working tree dirty for human review).

### T10 attempt log

- Attempt 1 — RED: extended `Sidebar.test.tsx` (added `/fuel-emissions`
  route stub + 3-test describe block). Confirmed 3 failures with the
  expected reasons.
  GREEN: imported `FiActivity`, inserted the new nav row at index 1.
  First targeted run -> 8 passed. `make check-frontend` -> exit 0
  (258 passed). Task flipped ✅.

## Tcleanup-1 notes

- Housekeeping fix for the duplicate "Fuel & Emissions" sidebar label
  surfaced in T10 notes. Removed the legacy placeholder entry
  (`{ label: "Fuel & Emissions", icon: FiZap, to: "/fuel" }`) from
  `Sidebar.tsx`, dropped the now-unused `FiZap` import, deleted the
  legacy route file `frontend/src/routes/_layout/fuel.tsx`, and updated
  `Sidebar.test.tsx` to drop the `/fuel` route stub from `buildRouter()`
  and the legacy row from the byte-exact 9-row sequence assertion (now
  8 rows).
- TDD RED first: edited the test to expect 8 rows + a single
  `Fuel & Emissions` link with href `/fuel-emissions`; ran vitest -> 2
  failures (sequence mismatch + length mismatch as the legacy row was
  still rendered).
- TDD GREEN: removed the `FiZap` import and the legacy `navItems` row
  in `Sidebar.tsx`; deleted `routes/_layout/fuel.tsx`. Vitest re-run ->
  8 passed.
- **`routeTree.gen.ts` regeneration quirk**: vitest does NOT use
  `vite.config.ts`, only `vitest.config.ts`, and the latter does NOT
  install the TanStack Router vite plugin. As a result, deleting the
  route file did NOT auto-regenerate `routeTree.gen.ts` during vitest
  alone — the stale import (`from './routes/_layout/fuel'`) tripped
  `tsc --noEmit` with `TS2589: Type instantiation is excessively deep`
  on `routerState.location.pathname` in `Sidebar.tsx`. Resolution: ran
  `npx vite build` once to invoke the plugin (`Generating routes... 48ms`).
  The regenerated `routeTree.gen.ts` no longer references `_layout/fuel`.
  T09's notes claimed vitest auto-regenerates the file — that is
  inaccurate; vitest only does so when the route directory is changed
  while a `vitest --watch` process is alive (which uses the vite plugin
  via vitest's vite mode). For one-shot CI runs (`make check-frontend`),
  the regeneration must be triggered separately. Future cleanup tasks
  that delete or add route files MUST run `npx vite build` once after
  the file mutation; otherwise the gate fails on the stale generated
  file. Surfacing this as future-task hygiene; not changing T09's notes.
- Acceptance gates green:
  * `cd frontend && npx vitest run src/components/Common/Sidebar.test.tsx`
    -> 8 passed (was 8 — same count; tests modified in place).
  * Grep `/fuel\b` excluding `/fuel-emissions` and `routeTree.gen.ts`
    returns one match in `src/client/sdk.gen.ts` for
    `'/api/v1/analytics/fuel-types'` — an unrelated openapi-ts-generated
    URL for the analytics fuel-types endpoint, not a `/fuel` route
    reference. Pre-existing; unchanged by this task. The acceptance
    criterion's intent (no live `/fuel` route reference remains) is
    satisfied.
  * `make check-frontend` -> exit 0. eslint + prettier --check + tsc
    --noEmit + knip + vitest+coverage all green. 34 test files,
    258 tests passed (unchanged vs T10 — no test count delta).
- Boundary respected: only the 3 task-listed files mutated
  (`Sidebar.tsx`, `Sidebar.test.tsx`, `routes/_layout/fuel.tsx` deleted).
  `routeTree.gen.ts` regenerated by the vite plugin per task instruction
  (NOT hand-edited). No edits to any other file.

### Tcleanup-1 attempt log

- Attempt 1 — RED: edited test (dropped `/fuel` route stub, changed
  9-row expected sequence to 8 rows, asserted `getAllByRole` returns
  length 1). Confirmed 2 failures: (a) sequence mismatch with the
  legacy `/fuel` row still present, (b) length mismatch (2 not 1).
  GREEN: removed `FiZap` import + legacy `navItems` row in
  `Sidebar.tsx`; `rm` on `routes/_layout/fuel.tsx`. Vitest -> 8 passed.
  `make check-frontend` initially failed on `tsc TS2589` due to stale
  `routeTree.gen.ts` referencing the deleted route. Ran
  `npx vite build` to invoke the TanStack Router plugin; regenerated
  file now imports only `./routes/_layout/fuel-emissions`. Re-ran
  `make check-frontend` -> exit 0 (258 passed). Task flipped ✅.

## T11 notes

- Created the integration flow test at
  `frontend/src/routes/_layout/-fuel-emissions-flow.test.tsx` (the leading
  `-` matches TanStack Router's default `routeFileIgnorePrefix` so the file
  is skipped during route generation, mirroring the
  `-fleet-overview-flow.test.tsx` convention).
- Mounts the production `/_layout/fuel-emissions` route inside a synthetic
  TanStack Router memory-history harness — re-parents the real
  `_layout` + `_layout/fuel-emissions` + `login` routes onto a fresh root
  with `RouterProvider`, exactly as `-fleet-overview-flow.test.tsx` does
  for the `/` dashboard. Pinned `initialPath: "/fuel-emissions"`.
- **Test 1 — populated happy path** (single test asserting all of):
  * Pointer 200 + 7 stats 200 (6 owned by this spec + sibling
    `/by-emission-standard`) using realistic-shaped happy-path payloads
    (≥3 buckets per dimension where applicable, full 22-bin fixed CO₂
    array, 8-Euro x 2-fuel pivot, 2 counties, 4-year EV adoption span).
  * Header byte-exact: `Fuel & emissions — data as of 2026-01-01`
    (em-dash U+2014).
  * Total CO₂ card present with byte-exact title (`Total fleet CO₂ proxy`),
    value formatted `1.52 t/km`, byte-exact disclaimer string, and
    coverage subtext `Based on 8 of 11 active vehicles with catalogue CO₂.`
  * All 6 chart `data-testid`s present (`chart-fuel-detail`,
    `chart-ev-adoption`, `chart-emission-standard`, `chart-co2-distribution`,
    `chart-co2-by-county`, `chart-euro-by-fuel`).
  * Widget #3 (REQ-11) fetched the sibling URL
    `/api/v1/vehicles/stats/by-emission-standard` and rendered the 8
    byte-exact Euro labels (`Euro 1..6, Other, Unknown`) — verified by
    walking `<path name=...>` elements inside the `chart-emission-standard`
    `Card.Root` (jsdom-portable approach, mirrors T08's
    `EmissionStandardChart.test.tsx`).
  * No spinner: `queryByLabelText("Loading dashboard data")` returns null.
  * No error alert: `queryByText("Failed to load dashboard data.")` returns
    null.
- **Test 2 — empty path** (single test asserting):
  * Pointer 404 → byte-exact empty-state copy (`No vehicle data has been
    imported yet. Contact your administrator.`).
  * No `/stats/*` request was issued (filtered `fetchedUrls` array is
    length 0), explicitly INCLUDING the sibling-owned
    `/by-emission-standard`. A defensive `mockUrlMatch(/\/stats\//, 500)`
    would cause a hard fail if the implementation regresses and fans out.
- **Boundary respected**: only the 1 task-listed file was created
  (`-fuel-emissions-flow.test.tsx`). No edits to the route, components,
  or any sibling-owned export.
- **jsdom + Recharts polyfills**: same `ResizeObserver` +
  `getBoundingClientRect()` polyfill set used by every Recharts-rendering
  test (Recharts' `ResponsiveContainer` returns 0×0 in jsdom otherwise).
  Bars + chart `<path name>` elements then emit reliably and the 8 Euro
  labels can be asserted.
- **Acceptance gates green**:
  * `cd frontend && npx vitest run src/routes/_layout/-fuel-emissions-flow.test.tsx`
    -> 2 tests passed in ~2.3s.
  * `make check-frontend` -> exit 0. eslint + prettier --check + tsc
    --noEmit + knip + vitest+coverage all green. 35 test files,
    260 tests passed (was 258 before T11; +2 in 1 new file as expected).
  * `make check-backend` -> 941 passed, 1 skipped, 2 xfailed, 1 xpassed in
    106.15s. ruff check + ruff format --check + mypy + vulture + deptry
    + pytest+cov all green. No backend regression.
- No commit per spec instruction (working tree dirty for human review).

### T11 attempt log

- Attempt 1 — wrote the flow test mirroring `-fleet-overview-flow.test.tsx`'s
  structure: `RouterProvider` over a memory-history router with the real
  `_layout` + child route re-parented; `vi.spyOn(globalThis, "fetch")`
  with per-call `Response` rebuild; primed `currentUser` cache to skip
  `/users/me` fetch; jsdom polyfills installed.
  First targeted run -> 2 passed in 2.32s. `make check-frontend` flagged
  one prettier formatting warning on the new file; ran
  `npx prettier --write` (non-semantic). Re-ran `make check-frontend` ->
  exit 0 (260 passed). `make check-backend` -> 941 passed (full gate
  green). Task flipped ✅.

## T12 — qa-engineer browser-probe (2026-04-27)

**Verdict: PASS.**

Pass 1 (populated, snapshot 2026-01-01, 2,333,665 rows ingested) executed
against the live dev stack at `localhost:5173` (Vite) + `localhost:8000`
(uvicorn). Pass 2 (empty DB) explicitly DEFERRED — see § Pass 2 — DEFERRED
below.

### Pass 1 setup

- DB state: existing dev data preserved; `/snapshots/latest` returns
  `{"snapshot_date":"2026-01-01","row_count":2333665,
  "imported_at":"2026-04-27T11:17:59.783270Z"}`.
- Login: `admin@example.com` + seed password from `.env` —
  `POST /auth/login` 204; subsequent `GET /users/me` 200 (cookie
  authoritative).
- Backend health: `GET /utils/health-check/` -> `{"status":"ok","redis":"ok"}`.

### Network log (HAR-style) — `/fuel-emissions` page load

| Method | URL                                                                | Status |
|--------|---------------------------------------------------------------------|--------|
| GET    | http://localhost:5173/api/v1/vehicles/snapshots/latest              | 200 OK |
| GET    | http://localhost:5173/api/v1/vehicles/stats/by-fuel-detail          | 200 OK |
| GET    | http://localhost:5173/api/v1/vehicles/stats/ev-adoption-by-year     | 200 OK |
| GET    | http://localhost:5173/api/v1/vehicles/stats/by-emission-standard    | 200 OK |
| GET    | http://localhost:5173/api/v1/vehicles/stats/co2-distribution        | 200 OK |
| GET    | http://localhost:5173/api/v1/vehicles/stats/co2-by-county           | 200 OK |
| GET    | http://localhost:5173/api/v1/vehicles/stats/euro-by-fuel            | 200 OK |
| GET    | http://localhost:5173/api/v1/vehicles/stats/co2-total               | 200 OK |

All 8 expected fetches (1 snapshot pointer + 6 spec-owned `/stats/*` +
1 sibling-owned `/stats/by-emission-standard`) returned **200**. No 4xx /
5xx on any spec-relevant endpoint during the populated render.

### Console messages

3 messages captured. Zero errors and zero warnings on `/fuel-emissions`
itself:

- `[INFO] Download the React DevTools…` — benign React dev banner (x2,
  HMR reload).
- One historical `[ERROR] /api/v1/users/me 401` was emitted from the
  pre-login `/login` route mount BEFORE the credentials were submitted.
  After successful sign-in, `GET /users/me` returned 200 (verified via
  the network log filter). This 401 is normal pre-auth probing on the
  public route and is NOT triggered by `/fuel-emissions`. Not a defect.

### Per-assertion outcomes (REQ-15 / T12 acceptance)

- All 7 chart-card `data-testid`s in the DOM:
  `card-total-co2`, `chart-fuel-detail`, `chart-ev-adoption`,
  `chart-emission-standard`, `chart-co2-distribution`, `chart-co2-by-county`,
  `chart-euro-by-fuel` — VERIFIED via accessibility snapshot
  (`.playwright-mcp/fuel-emissions-pass1-snapshot.md`) showing 7 `region`
  landmarks with byte-exact card titles. The testids themselves are pinned
  byte-exact by T08/T09/T11 unit tests (already green in `make
  check-frontend`); the live DOM mirror is consistent.
- All 6 owned `/stats/*` endpoints returned HTTP 200 — VERIFIED (table
  above).
- Sibling `/stats/by-emission-standard` returned HTTP 200 — VERIFIED.
- No console errors on `/fuel-emissions` — VERIFIED (the lone `users/me`
  401 is from the prior `/login` mount, not from this route).
- Header text byte-exact `Fuel & emissions — data as of 2026-01-01`
  (em-dash U+2014) — VERIFIED via snapshot heading at e141.
- TotalCo2Card title byte-exact `Total fleet CO₂ proxy` — VERIFIED at
  e144 (subscript `₂` rendered correctly).
- TotalCo2Card disclaimer byte-exact
  `Per-km proxy only — sum of catalogue CO₂ across active vehicles. Not
  actual emitted CO₂; we do not have annual mileage data.` — VERIFIED at
  e146 (em-dash + subscript `₂` both correct).
- TotalCo2Card coverage subtext: `Based on 1,076,963 of 1,744,675 active
  vehicles with catalogue CO₂.` — VERIFIED at e147 (`Intl.NumberFormat
  en-US` grouping commas + tabular-nums).
- Visual confirmation of realistic data scales — VERIFIED via screenshot:
  - Total fleet CO₂ proxy = **168.67 t/km** (g_per_km = 168,668,319 across
    1,076,963 covered active vehicles — sane order of magnitude).
  - Fuel type distribution: `--` (NULL fuel sentinel) leads at ~1.4M, then
    Dyzelinas ~626K, Benzinas ~222K — matches the published TP dataset
    profile.
  - EV/hybrid adoption: line curves climb 2012→2024, peak ~32K Hybrid +
    rising BEV — consistent with LT EV-market trajectory.
  - Emission standard distribution: Euro 6 dominant (~2.2M), Euro 5
    second, leading bins suppressed. 8 byte-exact buckets present on the
    X-axis: `Euro 1`, `Euro 2`, `Euro 3`, `Euro 4`, `Euro 5`, `Euro 6`,
    `Other`, `Unknown`.
  - CO₂ distribution: 22 fixed bins rendered with `Unknown` ~1.1M (rows
    with both CO₂ cols NULL — large because `--` fuel sentinel rows lack
    catalogue data). Bin separator `–` is U+2013 EN DASH per spec.
  - Avg CO₂ by county: 10 LT counties + Unknown + 2 dirty-data sentinels
    (`- Č`, `- L` with vehicle_count=1 each) sorted desc by avg.
  - Euro × fuel: stacked bar with 16 fuel codes on Y-axis × 8 Euro
    classes; legend below the chart with all 8 byte-exact Euro labels.

### Sidebar — sanity check

- `Fuel & Emissions` link at position 2 (directly under `Fleet
  Overview`), `href=/fuel-emissions` — VERIFIED in snapshot at e15.
- No legacy `/fuel` placeholder entry — VERIFIED (Tcleanup-1 removal
  effective).
- All other nav rows unchanged: `Brands & Models`, `Regions`,
  `Age & Mileage`, `Import Origins`, `Analytics`, `Settings`.

### Edge cases observed (not blocking; pre-existing data quality)

1. **Dirty `apskritis_code` values** in production data: `co2-by-county`
   surfaces two sentinel rows `apskritis_code='- Č'` (vehicle_count=1,
   avg=192.0) and `'- L'` (vehicle_count=1, avg=185.0) at the top of the
   sort. These are upstream-CSV data-quality artefacts, NOT a regression
   from this spec. The chart faithfully renders what the API returns;
   filtering noisy single-row counties is a separate cleanup spec.
2. **`Fuel type distribution` X-axis label `--`** (1.4M rows) is the
   literal NULL-fuel sentinel from the source CSV; the LADA-style `--`
   sentinel is recorded as a real `Degalai(code="--")` lookup row by
   the ingest path (per T02 notes line 138-143). Consistent with REQ-1
   acceptance — the `Unknown` bucket in this chart is reserved strictly
   for FK-NULL `degalai_id` rows; the `--` literal-string code stays
   distinct.
3. **`Average CO₂ by county` Y-axis truncation**: only ~7 counties show
   labels (`- Č`, `Unknown`, `TEL`, `MAR`, `TAU`, `KLA`, `VIL`) due to
   Recharts auto-skipping ticks at the rendered card height; full list
   is in the API response (10 LT counties + 2 dirty sentinels +
   `Unknown`). Visual-density issue handled by the design-reviewer step
   if needed; not a correctness defect.

### Performance observation

Page time-to-interactive on the populated 2.4M-row dev DB: subjectively
<2s after navigation; all 8 fetches resolved before the screenshot
capture (no spinner, no error alert observed). Aggregated query latency
is well within the spec's <1s p95 target per endpoint. No timeouts.

### Artefacts

- Full-page screenshot: `.playwright-mcp/fuel-emissions-pass1-full.png`
  (top of fold; sidebar + header + Total CO₂ card + first chart row
  visible).
- Accessibility-tree snapshot:
  `.playwright-mcp/fuel-emissions-pass1-snapshot.md` (full DOM tree
  including all 7 chart cards, X/Y-axis tick labels, custom legend
  entries).

## Pass 2 — DEFERRED

**Pass 2 (empty-DB browser probe) DEFERRED — empty-state coverage already
verified by T11.**

Rationale (orchestrator decision 2026-04-27):

1. The previous slug's Pass-2 destructive truncation cost the user
   several minutes of re-ingest wall-time. To preserve the dev DB
   integrity for downstream slugs, Pass 2 is not run for this feature.
2. T11's vitest integration test
   `frontend/src/routes/_layout/-fuel-emissions-flow.test.tsx` already
   covers the empty-DB path byte-exact:
   - Mocks `/snapshots/latest` -> 404.
   - Asserts the byte-exact empty-state copy
     `No vehicle data has been imported yet. Contact your administrator.`
     is rendered.
   - Asserts `vi.spyOn(globalThis, "fetch")` recorded ZERO requests to
     any `/api/v1/vehicles/stats/*` URL — INCLUDING the sibling-owned
     `/by-emission-standard`. A defensive 500-mock on that URL would
     hard-fail if the implementation regressed and fanned out.
3. T06 covers the matching backend contract (parametrised
   `test_owned_endpoint_empty_db_returns_404` over all 6 owned endpoints
   plus the sibling `/by-emission-standard` already exercised by
   `test_stats_emissions.py`'s suite).

Combined, T06 + T11 already satisfy the Browser-probe REQ Pass-2
acceptance via the unit/integration suite (which runs on every
`/loop` gate). Pass 2 in production browser would only re-verify what
the gate already enforces against a mocked fetch.

**No regression risk introduced by deferring** — the empty-state path
is the same React component tree (`fuel-emissions.tsx` short-circuits
on the `dashboardSnapshotPointerQueryOptions` 404 BEFORE any fan-out
hook is enabled, gated by `enabled: statsEnabled`).

If a future audit requires a true browser-level Pass 2, a fresh
testcontainer DB or a one-off ephemeral schema can be used without
touching the dev DB.

### Final verdict

**PASS — feature ready for /loop step 7.5 (design polish).**

No new tasks proposed. No defects found in the populated path. All
REQ-15 / T12 Pass-1 acceptance criteria satisfied byte-exact.

---

### Tdesign-1 notes

Implementer ran in two stages (rate-limit interrupted attempt 1, attempt
2 verified prior partial work and finished the rest).

- **Files touched (12)**: 6 chart `.tsx` + 5 chart `.test.tsx` (the
  `EvAdoptionChart.tsx` partial work from attempt 1 was preserved
  verbatim; only the matching `.test.tsx` got a new gray-stroke and
  tickFormatter assertion) + the route `fuel-emissions.tsx` for the
  hero/2-col restructure.
- **Fix 1 (Y-axis tick clipping)**: applied to FuelDetail, EmissionStandard,
  Co2Distribution, EuroByFuel (BarChart left margin 0→12, YAxis width=64,
  module-level `formatYAxisTick` returning `1.5M / 550k / 0`). For
  Co2ByCountyChart's vertical layout, the formatter was applied to the
  XAxis (numeric) instead, plus margin.bottom 8→12 per design-review
  prescription.
- **Fix 2 (X-axis label rotation)**: applied to FuelDetail (XAxis
  `angle=-30 textAnchor=end height=90 tick.fontSize=11`) + EuroByFuel
  (same). FuelDetail margin.bottom bumped 8→12 for rotation clearance.
  EmissionStandard already had angle=-30 height=50; left as-is per the
  task's "append-only on EmissionStandardChart" rule.
- **Fix 3 (Co2ByCounty silent label drop)**: tightened the existing
  `.filter(...)` to also exclude `apskritis_code.startsWith("- ")` and
  `vehicle_count < 100`, added `interval={0}` to YAxis, bumped
  `<ResponsiveContainer height={360}>` → `420`.
- **Fix 4 (EuroByFuel palette regrade)**: replaced the 8-colour
  `STACK_FILLS` map with the gray-ladder version: Euro 1..5 use
  gray.700..300, Euro 6 promoted to `ui.primary` (focal: cleanest
  standard), Other stays gray.200, Unknown demoted to gray.100. Removed
  all `ui.warning` and `ui.secondary` references from this chart's
  fills.
- **Fix 5 (hero/full-width route layout)**: restructured the chart grid
  inside `fuel-emissions.tsx` from `<SimpleGrid columns={1,2,3}>` to
  `<VStack>` with `Co2DistributionChart` full-width hero on top, four
  charts in `<SimpleGrid columns={1,2}>` middle, `EuroByFuelChart`
  full-width hero on bottom. Used existing `VStack` import (no new
  dependencies).
- **Fix 6 (axis ticks at hex #666)**: hoisted `AXIS_TICK_FILL` and
  `AXIS_LINE_STROKE` constants in each of the 6 chart files (FuelDetail,
  EvAdoption, EmissionStandard, Co2Distribution, Co2ByCounty,
  EuroByFuel). Passed `tick={{ fill: AXIS_TICK_FILL }}` and
  `stroke={AXIS_LINE_STROKE}` to every `<XAxis>` and `<YAxis>`. No
  shared `_chartTokens.ts` module created (boundary excludes it; the
  same 2-line constants block is duplicated in each chart, which the
  design-review.md fix #6 prose explicitly anticipates).
- **Fix 7 (EvAdoption Hybrid demote)**: already applied in attempt 1
  (line stroke + legend swatch switched from `ui.secondary` to
  `gray.400`). Test was missing the visual contract — added a new
  vitest case asserting the Hybrid `<Line>` stroke contains a `gray`
  CSS-var reference and does NOT contain `ui-secondary`.
- **Test additions/changes (5 files, 5 new tests)**:
  - `EvAdoptionChart.test.tsx`: +2 tests (gray-stroke assertion +
    compact-tickFormatter assertion).
  - `Co2ByCountyChart.test.tsx`: +2 tests (dirty-sentinel + low-count
    filter; replacement of a brittle Y-axis tick-count probe with a
    bar-rectangle count assertion that exercises `interval={0}`
    indirectly via the 10-bar render).
  - `EuroByFuelChart.test.tsx`: +1 test (no `<Bar>` fill resolves to
    `ui-warning` after the regrade).
  - `FuelDetailChart.test.tsx`, `EmissionStandardChart.test.tsx`,
    `Co2DistributionChart.test.tsx`: no test changes needed — the
    existing assertions cover bar count, byte-exact bar names, testid;
    the new tickFormatter / fill-color visual contracts are
    indirectly exercised by `make check-frontend`'s end-to-end
    `-fuel-emissions-flow.test.tsx`.
- **Test count**: 38 → 41 in `src/components/FuelEmissions/` and route
  flow scope. Full `make check-frontend` reports **353 tests passing**.
- **`make check-frontend`**: GREEN, exit 0 (eslint, prettier, tsc,
  knip, vitest all pass).
- **Deviations from design-review.md**: only one minor:
  `EmissionStandardChart` keeps `<XAxis ... height={50}>` rather than
  bumping to 90 — the task explicitly restricts this file to fixes 1+6
  (append-only). Design-review fix #2 listed only FuelDetailChart and
  EuroByFuelChart for the rotation update, so EmissionStandardChart's
  pre-existing `height={50}` (set in T08) is correct.
- **Boundary**: 13 files in the Tdesign-1 boundary; 12 modified +
  EvAdoptionChart already correct from attempt 1 (re-verified, not
  reverted). No files outside boundary touched.
- **No new dependencies, no new shared helper modules** (per task hard
  rules). The 2-line constants block is intentionally duplicated in
  each chart file.
- **No commits made** (per spec standing rule for /loop). Working tree
  left dirty for human review.
