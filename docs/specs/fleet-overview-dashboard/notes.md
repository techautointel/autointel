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

- (empty)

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
