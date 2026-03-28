# Implementation notes — fleet-overview-dashboard

Working notes appended by implementer / reviewer / qa-engineer per task.
One section per task.

## T01 notes

**Attempt 1 — green.**

What I did:

- Created `backend/tests/modules/vehicles/fixtures/sample-stats.csv`
  (10 rows, valid against the canonical 69-column publisher header).
  Spread: 2 categories (M1, N1), 2 fuels (Dyzelinas, Benzinas), both
  owner types (Fizinis, Juridinis), 2 counties (VIL, KAU), 4 distinct
  `GAMYBOS_METAI` (2016, 2018, 2019, 2020, 2022 — actually 5 distinct,
  >= 4 required), 8 active (DAE_STATUSAS=T) + 2 deregistered (=N).
- Wrote `backend/tests/modules/vehicles/test_stats.py` with 4 failing
  tests (populated, empty-DB, auth, explicit non-existent date) BEFORE
  any source code. Tests reuse the auth-cookie / `_build_client` /
  `_login` pattern from `test_routes.py` verbatim.
- Implemented `StatsTotal` Pydantic schema in `schemas.py` (4 fields:
  `snapshot_date`, `total_active`, `total_deregistered`, `total`).
- Implemented `stats_total` helper in new
  `backend/app/modules/vehicles/stats.py` as a SINGLE SQLAlchemy
  `select` with two `func.count(case(...))` CASE-counting expressions
  + an unconditional `func.count()` for the total, joined LEFT OUTER
  to `dae_statusas`. One round-trip per call.
- Mounted `GET /vehicles/stats/total` in `routes.py` with optional
  `snapshot_date: date | None = None` query param + `current_active_user`
  dep. Empty-DB-404 fires only when `resolve_snapshot_date` returned
  `None` AND no explicit pin was supplied. Body string
  `"no snapshots ingested yet"` is byte-exact match to `/snapshots/latest`.

Path-correction acknowledgment:

- Per the orchestrator's path-correction note, the test fixtures
  landed under `backend/tests/modules/vehicles/fixtures/` (not
  `backend/tests/vehicles/fixtures/` as tasks.md says) — matches the
  modular-monolith layout already established by `test_routes.py`,
  `test_models.py`, etc.

Decisions worth remembering:

- Used a **LEFT OUTER JOIN** to `dae_statusas` (not INNER) so rows
  whose `dae_statusas_id IS NULL` still count toward the unconditional
  `total` even though they don't match the `T`/`N` literal CASE arms.
  REQ-1 acceptance reads `total = active + deregistered` for the
  fixture (which has no NULLs), but the spec also says "rows with
  NULL or other status codes still contribute" — i.e. the contract
  is "total >= active + deregistered". The test asserts equality only
  because the fixture has no NULLs. Worth flagging if T02 / T03
  reuses this helper against a fixture with NULL dae_statusas rows.
- The `date` import in `routes.py` cannot live under `TYPE_CHECKING`:
  FastAPI uses the type at runtime to coerce the `?snapshot_date=...`
  query param. Suppressed `TC003` with an inline `noqa`. (Auto-formatter
  reshaped it into a parenthesized form.)
- Used `func.count(case((cond, 1)))` (NOT `case(..., else_=0)` then
  `sum`) — the Postgres idiom for conditional counting. `count` of NULL
  returns 0, so `else_=None` (implicit) skips non-matching rows
  cleanly.

Verification:

- `cd backend && uv run pytest tests/modules/vehicles/test_stats.py -v`
  → 4 passed in 8.19s.
- `make check-backend` → exit 0 (ruff + ruff format + mypy + vulture +
  deptry + pytest, all green). Final tally:
  **667 passed, 1 skipped, 2 xfailed, 1 xpassed**. The 1 skipped /
  xfailed / xpassed match the pre-T01 baseline from data-ingestion-tp
  T13. New test count delta: **+4** (663 → 667).

Files touched:

- `backend/app/modules/vehicles/stats.py` (new — 89 LOC)
- `backend/app/modules/vehicles/routes.py` (extended — added route +
  imports + section header)
- `backend/app/modules/vehicles/schemas.py` (extended — added
  `StatsTotal` model + section docstring blurb)
- `backend/tests/modules/vehicles/test_stats.py` (new — 4 tests)
- `backend/tests/modules/vehicles/fixtures/sample-stats.csv` (new — 10
  rows spanning all 6 dimensions)

No boundary excursions. No commit per the orchestrator's no-auto-commit
directive.

## T02 notes

**Attempt 1 — green.**

What I did:

- Wrote 6 failing tests FIRST in
  `backend/tests/modules/vehicles/test_stats.py` (TDD RED): 3 populated +
  3 empty-DB-404, one pair per endpoint. All 6 reused the existing
  `_build_client` / `_login` / `_seed_user` helpers + the
  `sample-stats.csv` fixture from T01. Confirmed they failed with
  `404 Not Found {"detail":"Not Found"}` (FastAPI's default for
  unmatched routes) — i.e. the failure was the routes-don't-exist-yet
  reason we expected, NOT an import / fixture error.
- Added 3 `*StatItem` row schemas + 3 envelope schemas to
  `schemas.py` (`CategoryStatItem`, `FuelStatItem`, `OwnerTypeStatItem`,
  `StatsByCategory`, `StatsByFuel`, `StatsByOwnerType`). All declare
  `model_config = ConfigDict(from_attributes=True)` to match the existing
  `StatsTotal` / `LookupRow` style. The owner-type row schema literally
  has no `description_en` field, so REQ-4's "OMIT description_en"
  contract is enforced at serialisation time, not just by helper logic.
- Added 3 helpers to `stats.py` (`stats_by_category`, `stats_by_fuel`,
  `stats_by_owner_type`) plus a private `_grouped_stats_with_lookup`
  generic that captures the shared `LEFT JOIN <lookup> ... GROUP BY ...
  ORDER BY count DESC` shape. Each public helper is a one-line delegate
  over the generic; the owner-type helper additionally strips
  `description_en` from each item (cheap — it's a tiny 2-row lookup
  already in the join).
- Mounted 3 routes on the existing `/vehicles` router. Each handler
  follows T01's pattern verbatim: optional `?snapshot_date=` query param
  → `resolve_snapshot_date` → empty-DB-404 with the byte-exact
  `"no snapshots ingested yet"` body → delegate to the helper → wrap
  in the envelope schema.

Decisions worth remembering:

- **Label collision**: I initially labeled the count column `"count"` and
  mypy correctly flagged `row.count` as the row's built-in `.count()`
  method (truthy-function warning + `int(...)` overload error). Fixed
  by labeling as `"row_count"` and accessing via `row.row_count` —
  the JSON output key remains `"count"` per the schema.
- **Type signature for the helpers**: chose `list[dict[str, Any]]`
  matching `services.get_latest_snapshot`'s precedent. Tried tightening
  to `list[dict[str, str | int | None]]` but mypy rejected the
  `**dict` unpacking into the Pydantic constructors (each field has a
  different type). `Any` is the path of least resistance and matches
  the module's existing convention.
- **Imported `_LookupBase` from models** (private name) for typing the
  generic helper's `lookup_model` parameter. Justified because:
  (a) all 13 lookup tables inherit from it and we want a single
  type-safe generic over them, (b) the import discipline rule in
  stats.py's docstring explicitly allows importing from `models`,
  (c) the alternative is `type[Any]` which loses all type information.
- **NULL-FK collapse in Python (not SQL)**: chose to handle the
  `code IS NULL → "Unknown"` rewrite in Python after the GROUP BY
  rather than in a SQL `COALESCE(code, 'Unknown')`. The Python rewrite
  is more readable and the GROUP BY produces at most 1 such row
  (NULL groups together in standard SQL), so there's no extra
  aggregation cost. Confirmed the fixture has no NULL FKs in any of
  the 3 dimensions, so the populated tests assert ABSENCE of an
  Unknown bucket — the collapse path is exercised by the design but
  not by the current tests. T03's broader fixture or an explicit
  NULL-FK test could exercise it later.
- **Tied counts** (REQ-3 fixture has Dyzelinas = Benzinas = 5): the
  spec says "sorted by count desc" but doesn't specify tie-breakers.
  Postgres' `ORDER BY count DESC` leaves tie ordering unspecified
  (engine-dependent). The test asserts on a `dict` keyed by code, NOT
  on list-position-1-vs-2, so tie ordering doesn't matter.

Verification:

- `cd backend && uv run pytest tests/modules/vehicles/test_stats.py -v`
  → 10 passed (T01's 4 + T02's 6) in 7.71s.
- `make check-backend` → exit 0. Final tally:
  **673 passed, 1 skipped, 2 xfailed, 1 xpassed** (baseline 667 → 673,
  delta +6 tests). Coverage on `stats.py` is 67% — the missing branches
  are the empty-DB-404 path inside the helper which the route layer
  short-circuits via `resolve_snapshot_date`. Total project coverage
  is 92%.

Files touched (all within Boundary):

- `backend/app/modules/vehicles/stats.py` (extended — added 3 public
  helpers + 1 private generic; ~140 LOC delta).
- `backend/app/modules/vehicles/routes.py` (extended — added 3 route
  handlers + imports; ~95 LOC delta).
- `backend/app/modules/vehicles/schemas.py` (extended — added 6 schemas
  + section docstring; ~95 LOC delta).
- `backend/tests/modules/vehicles/test_stats.py` (extended — added 6
  tests + 3 URL constants; ~165 LOC delta).

No boundary excursions. No fixture changes (reused T01's
`sample-stats.csv` verbatim).

## T03 notes

**Attempt 1 — green.**

What I did:

- Wrote 4 failing tests FIRST in
  `backend/tests/modules/vehicles/test_stats.py` (TDD RED): 2 populated
  + 2 empty-DB-404, one pair per endpoint (`/stats/by-county`,
  `/stats/by-age`). Confirmed RED with `{"detail":"Not Found"}` (the
  routes-don't-exist-yet failure mode), NOT an import / fixture error.
- Added 2 row schemas (`CountyStatItem`, `AgeStatItem`) + 2 envelope
  schemas (`StatsByCounty`, `StatsByAge`) to `schemas.py`. The age row
  schema has only `{age_bucket, count}` — no `description_en` (the
  bucket label IS the semantic identifier; there's no separate
  code/description axis the way the lookup-keyed dimensions have).
- Added 2 helpers to `stats.py`. `stats_by_county` is a one-line
  delegate over the existing `_grouped_stats_with_lookup` generic from
  T02 (LEFT JOIN through `apskritis`, NULL-FK collapse to `"Unknown"`).
  `stats_by_age` is its own pattern — `case((cond1, "<3 yrs"), ...,
  else_="unknown")` group key, post-filled in Python to the FIXED
  7-bucket order including zero-count entries.
- Mounted 2 routes on the existing `/vehicles` router; both reuse the
  T01/T02 empty-DB-404 pattern verbatim.

Decisions worth remembering:

- **Age-bucket fixed order + zero-count inclusion** (REQ-6 acceptance):
  asserted via byte-exact list comparison in the populated test. The
  helper post-fills missing buckets in Python rather than relying on
  Postgres to emit zero-count rows — the SQL `GROUP BY` only emits
  rows for buckets that actually contain data, so a Python pass over
  `_AGE_BUCKETS_ORDER` keyed dict is the simplest stable approach.
  Module-level `_AGE_BUCKETS_ORDER` tuple is the single source of
  truth; the SQL `CASE WHEN` arms must stay in sync (a defensive
  `if row.age_bucket in counts` guard surfaces drift as ignored rows
  rather than silent corruption).
- **Inclusive bucket boundaries**: spec REQ-6 specifies `3-5` =
  `vehicle_age_years 3..5` inclusive, etc. Implemented via a
  cascading `case((... < 3, ...), (... <= 5, ...), (... <= 10, ...),
  ...)`. The cascade ordering matters — once a row matches the first
  WHEN, later WHENs are skipped, so `<3 yrs` is checked before
  `3-5`'s upper bound, etc. NULL `vehicle_age_years` falls into
  `else_="unknown"` because SQL three-valued logic returns NULL
  (not True) for any comparison against NULL.
- **Apskritis `description_en` is None at fixture time**: the
  `apskritis` lookup rows are auto-created at ingest with all
  description fields NULL (per `services.get_or_create_lookup` /
  REQ-3). The populated test asserts `apskritis_description_en is
  None` — when a future spec backfills lookup descriptions, the
  test will need updating.
- **Test count delta**: 4 new tests (target was 4-6; spec acceptance
  is 4 minimum). Did not add separate auth / explicit-non-existent-
  date tests — those patterns are already covered by T01's matrix
  for `/stats/total` and the auth gate is a single shared dependency,
  so the marginal value of duplicating them per endpoint is low.
- **No fixture changes**: reused T01's `sample-stats.csv` verbatim.
  The fixture's GAMYBOS_METAI = {2016, 2018, 2019, 2020, 2022} with
  snapshot_date 2026-01-01 already spans 2 of the 7 age buckets
  (`3-5` for 2022 rows, `6-10` for everything else). The 5 zero-count
  buckets are exercised by the byte-exact list-comparison assertion
  in the populated test.

Verification:

- `cd backend && uv run pytest tests/modules/vehicles/test_stats.py -v`
  → 14 passed (T01's 4 + T02's 6 + T03's 4) in 9.75s.
- `make check-backend` → exit 0 (ruff + ruff format + mypy + vulture
  + deptry + pytest, all green). Final tally:
  **677 passed, 1 skipped, 2 xfailed, 1 xpassed** (baseline 673 → 677,
  delta +4 tests). Coverage on `stats.py` is 65% — the missing
  branches are the empty-DB-404 path inside the helpers (which the
  route layer short-circuits via `resolve_snapshot_date`) and the
  defensive `if row.age_bucket in counts` guard in `stats_by_age`.
  Total project coverage stable at 92%.

Files touched (all within Boundary):

- `backend/app/modules/vehicles/stats.py` (extended — added 2 public
  helpers + `_AGE_BUCKETS_ORDER` constant; ~95 LOC delta).
- `backend/app/modules/vehicles/routes.py` (extended — added 2 route
  handlers + imports; ~85 LOC delta).
- `backend/app/modules/vehicles/schemas.py` (extended — added 4 schemas
  + section docstring; ~75 LOC delta).
- `backend/tests/modules/vehicles/test_stats.py` (extended — added 4
  tests + 2 URL constants; ~135 LOC delta).

No boundary excursions. No fixture changes (reused T01's
`sample-stats.csv` verbatim). No new dependencies.

## T04 notes

- (empty)

## T05 notes

- (empty)

## T06 notes

- (empty)

## T07 notes

- (empty)

## T08 notes

- (empty)

## T09 notes

- (empty)
