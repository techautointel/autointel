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

- (empty — to be filled by implementer after first attempt)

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
