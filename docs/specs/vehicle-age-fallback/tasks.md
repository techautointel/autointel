# Tasks: Vehicle Age Fallback Hierarchy

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commit policy**: auto-commit IS allowed for this spec's loop (per the
  user's morning override). One commit per completed task with message
  format `vehicle-age-fallback: T<NN> <short summary>`.
- **Gate**: `make check-backend` (ruff + ruff format --check + mypy +
  vulture + deptry + pytest) MUST be green before any task flips to ✅.
  No frontend work in this spec — `make check-frontend` is not a gate.

---

## T01 — Refactor `compute_derived_columns` to the 3-tier fallback (REQ-1, REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (modify — only the
    `compute_derived_columns` function body + signature + docstring +
    the single call site inside `_build_row_dict` that consumes the
    return tuple; do NOT touch any other helper)
  - `backend/tests/modules/vehicles/test_parsers.py` (modify — extend
    the `compute_derived_columns_*` test cluster with the full 8-bucket
    matrix; UPDATE existing tests to the 4-tuple return shape)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_parsers.py -v` — all green AND `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Write the failing tests in `test_parsers.py` BEFORE
    editing `services.py`. The 8-bucket matrix is parametrised over
    `(production_year present?, first_registration present?,
    first_lt_registration present?)` — every combination asserts the
    expected `vehicle_age_years` value AND the expected
    `vehicle_age_years_source` label per REQ-1 acceptance. Cover at
    least one snapshot date in 2026 (Jan + April mix) so the
    `snapshot_date.year - year(...)` arithmetic gets exercised cross-
    boundary. Update the existing happy-path / strict-less-than /
    age-zero tests to unpack the new 4-tuple `(age, source, years_lt,
    imported_used)`.
  - Refactor `compute_derived_columns` to return the 4-tuple via the
    Python if/elif ladder mirroring the design.md §"Source priority"
    list. Update the function docstring to spell out the contract
    AND the documented intent that the SQL backfill in T03 mirrors
    this ladder line-by-line.
  - Update `_build_row_dict` to unpack the 4-tuple and write the new
    `vehicle_age_years_source` value into the row dict under the key
    `vehicle_age_years_source`. Note: this key WILL be passed to
    `pg_insert(VehicleSnapshot).values(...)` — but the column does
    NOT yet exist in the ORM (T02 ships it) and does NOT yet exist
    in the DB (T03/T04 ship it). To keep the test gate green in
    isolation, T01 may need to gate the dict insertion behind a
    feature-flag style check OR the implementer should land T01
    + T02 in close succession — call this out explicitly. Preferred:
    keep T01 + T02 atomic via the implementer running both before
    flipping either to ✅; the planner-suggested alternative (commit
    T01's row-dict change WITHOUT the new key, then add the key in
    T02) is acceptable too if it keeps each commit atomic.
  - Do NOT touch the migration / ORM model in this task.
  - The breaking-signature change is DELIBERATE — note it in the
    function docstring as a partial supersession of
    `data-ingestion-tp` REQ-1 / REQ-3 / REQ-13's
    `compute_derived_columns` portion.

## T02 — Add `vehicle_age_years_source` column to `VehicleSnapshot` ORM (REQ-2, REQ-5)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/models.py` (modify — add ONE column
    declaration + extend the class docstring)
  - `backend/tests/modules/vehicles/test_models.py` (modify — extend
    the `VehicleSnapshot` column-shape assertions with the new
    column)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_models.py -v` — all green; `cd backend && uv run python -c "from app.modules.vehicles.models import VehicleSnapshot; col = VehicleSnapshot.__table__.columns['vehicle_age_years_source']; assert col.nullable and col.type.python_type is str"` exits 0; `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Extend `test_models.py` BEFORE editing `models.py`.
    Assert: column exists on `VehicleSnapshot.__table__.columns`,
    type compiles to Postgres `TEXT` (use SQLAlchemy `Text` import +
    `isinstance(col.type, Text)` check), `nullable=True`, no
    `server_default` and no `default`.
  - Add the column declaration to `VehicleSnapshot`:
    `vehicle_age_years_source: Mapped[str | None] = mapped_column(Text, nullable=True)`.
    Place it adjacent to `vehicle_age_years` so future readers can
    see the pair declared together. Add the `Text` import at the
    module top if it is not already imported.
  - Update the `VehicleSnapshot` class docstring to capture REQ-5's
    contract verbatim: any current or future per-row read endpoint
    that surfaces `vehicle_age_years` MUST also surface
    `vehicle_age_years_source` in the same response. Reviewer checks
    this docstring against future per-row endpoint specs (e.g.
    QB-1 dynamic query builder).
  - Do NOT touch the migration in this task — model-only change.
    `Base.metadata.create_all` (used by the testcontainer fixture)
    will pick up the new column automatically so `test_parsers.py`
    + `test_models.py` keep working.

## T03 — Alembic migration: add column + backfill via single UPDATE (REQ-2, REQ-3, REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/alembic/versions/<rev>_vehicle_age_fallback_source_column.py`
    (create — generated via `alembic revision -m "vehicle age fallback
    source column"` with the body authored by the implementer; do NOT
    use `--autogenerate` because the backfill UPDATE is hand-written)
  - `backend/tests/modules/vehicles/test_age_fallback_migration.py`
    (create — fixture-driven backfill correctness test)
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_age_fallback_migration.py -v` — all green; `cd backend && uv run alembic check` exits 0 (no model-vs-head drift) AFTER the model in T02 ships; `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Author `test_age_fallback_migration.py` BEFORE the
    revision file. The test:
    1. Uses the `async_test_engine` testcontainer fixture (same
       harness as `test_cli_ingest.py` + `test_routes.py`).
    2. Inserts ~16 hand-crafted rows: one per (`gamybos_metai`,
       `pirm_reg_data`, `pirm_reg_data_lt`) presence combination
       (8 buckets) PLUS a few additional rows with realistic 2026
       date values to exercise the year-arithmetic. Use a snapshot
       date in 2026 so `snapshot_date.year - year(...)` produces
       nonzero ages.
    3. Sets `vehicle_age_years` and `vehicle_age_years_source`
       on each row to UNREALISTIC sentinel values (e.g. -999 /
       `'pre-migration-marker'`) so the assertions verify the
       UPDATE actually overwrote them — not that they happened to
       match the expected post-state by chance.
    4. Executes the backfill `UPDATE` SQL string (the test imports
       it from a module-level constant in the migration file, OR
       inlines it verbatim — choose the simpler option that keeps
       the test independent of `alembic.command`).
    5. Asserts per-row `(vehicle_age_years, vehicle_age_years_source)`
       matches the expected fallback for each bucket.
    6. Asserts `count(*) before == count(*) after` (REQ-6 acceptance:
       no data loss).
    7. Adds a DOWN-direction test: after applying UP, run the DOWN
       SQL UPDATE + DROP COLUMN and assert `vehicle_age_years` for
       rows where `gamybos_metai IS NULL` is now NULL again (REQ-2
       acceptance: schema in a shape the previous head expects).
  - Generate the revision skeleton via `cd backend && uv run alembic
    revision -m "vehicle age fallback source column"`. Hand-edit the
    body:
    - `upgrade()`: `op.add_column('vehicle_snapshots',
      sa.Column('vehicle_age_years_source', sa.Text(),
      nullable=True))` followed by an `op.execute(text(...))` running
      the UPDATE statement from `design.md` § "Backfill SQL".
    - `downgrade()`: `op.execute(text(...))` running the DOWN
      UPDATE statement, then `op.drop_column('vehicle_snapshots',
      'vehicle_age_years_source')`.
  - Move the UP and DOWN SQL strings to module-level constants in the
    revision file so the test file can import them by name (keeps the
    test's backfill SQL byte-identical to the migration's).
  - VERIFY the CASE-WHEN branch order in the UP SQL matches
    `compute_derived_columns`' if/elif ladder line-by-line. Reviewer
    flags this as a load-bearing equivalence check.
  - Surface — but do NOT auto-run — `cd backend && uv run alembic
    upgrade head` in the implementer's final output. T04 below is
    the explicit (and overnight-authorised) apply step.
  - Do NOT commit ingest-path changes in this task; T05 owns that.

## T04 — Apply migration + sanity-check backfill against the live 2.33M-row dev DB

- **Status**: ✅ done (2026-04-27 — orchestrator auto-applied per session authorization; `alembic upgrade a278cfc66b69 → 4f0a9c75db47`; wall-time 3m 11s; backfill distribution: pirm_reg_data 2,086,485 / gamybos_metai 124,812 / pirm_reg_data_lt 113,179 / NULL 9,189; age-bucket shift: 2,208,853 unknown → 9,189 unknown — see notes.md § "T04 backfill sanity check")
- **Boundary**:
  - `docs/specs/vehicle-age-fallback/notes.md` (create — append the
    sanity-query results, the wall-time, and any anomalies)
- **Depends**: T03
- **Accept**: `cd backend && uv run alembic current` shows the new
  revision as HEAD; `notes.md` has a "## Backfill sanity check —
  2026-04-25 dev DB" section with: wall-time of the UPDATE,
  before / after row counts, the source-distribution table from the
  GROUP BY query below, and a one-line PASS / FAIL verdict against
  the expected ~125k/~2M/~100k/~10k bucket distribution.
- **Description**:
  - This is a **HUMAN-GATED** step per CLAUDE.md autonomous-loop
    policy that has been **lifted for this overnight scope** by the
    user's morning approval. The orchestrator MAY auto-run the
    upgrade. If the kill-switch is set or the user revokes the
    authorisation mid-loop, the orchestrator stops and surfaces
    `cd backend && uv run alembic upgrade head` for human approval
    instead.
  - Run `cd backend && uv run alembic upgrade head`. Capture the UP
    statement's wall-time (the migration prints it via Alembic's
    default logging) and append to `notes.md`.
  - Run sanity queries against the dev DB (use `docker compose exec
    db psql -U autointel -d autointel`):
    1. `SELECT count(*) FROM vehicle_snapshots WHERE
        vehicle_age_years IS NULL` — expect ~10k (down from ~2.2M).
    2. `SELECT vehicle_age_years_source, count(*) FROM
        vehicle_snapshots GROUP BY 1 ORDER BY 2 DESC` — expect:
        `pirm_reg_data` ~2.0M, `gamybos_metai` ~125k,
        `pirm_reg_data_lt` ~100k, `NULL` ~10k.
    3. `SELECT count(*) FROM vehicle_snapshots WHERE
        snapshot_date = '2026-01-01'` — expect ~2.33M (REQ-3
        acceptance: no data loss).
  - Document each query's output verbatim in `notes.md` under a
    fenced code block. If the distribution differs significantly
    from the expected magnitudes (e.g. `gamybos_metai` shows >500k
    or `NULL` shows >50k), STOP — append a "## Anomaly" section to
    `notes.md` and pause the loop for human review (do NOT proceed
    to T05).
  - DO NOT modify any code in this task — it is a forensic /
    verification step only. The single touchable file is
    `notes.md`.

## T05 — Pipe `vehicle_age_years_source` through both ingest paths (REQ-4)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (modify — confirm
    `_build_row_dict` writes the new column AND verify the perf
    path's `column_order`/`column_types` lists derived from
    `VehicleSnapshot.__table__.columns` automatically include the new
    column. If any explicit column-list reference omits it, fix it
    here. NO touching `compute_derived_columns` again.)
  - `backend/tests/modules/vehicles/test_cli_ingest.py` (modify —
    extend the existing legacy-path ingest assertion to cover the
    new column on at least 3 fixture rows, one per source tier)
  - `backend/tests/modules/vehicles/test_ingest_perf.py` (modify if
    that file exists from data-ingestion-tp-perf; otherwise the
    perf-path coverage piggybacks on the existing test_cli_ingest
    integration since both ingest entry-points share
    `_build_row_dict`)
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/ -v -k "ingest or cli"` — all green; `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Extend the ingest test fixture CSV (the
    `tp_fixture_csv` factory in
    `backend/tests/modules/vehicles/conftest.py`) with — or assert
    against — at least 3 rows that map to all 3 source tiers:
    1. one row with `GAMYBOS_METAI` populated (any value);
    2. one row with `GAMYBOS_METAI` empty but `PIRM_REG_DATA`
       populated;
    3. one row with `GAMYBOS_METAI` and `PIRM_REG_DATA` empty but
       `PIRM_REG_DATA_LT` populated.
    The fixture factory may already cover (1); add (2) and (3) if
    not present. Touching `conftest.py` is in-scope for T05's
    boundary by extension via the import path.
  - Add a new test `test_ingest_writes_vehicle_age_years_source` that
    runs the legacy ingest path against the fixture CSV and asserts
    the resulting `vehicle_snapshots` rows expose the right
    `vehicle_age_years_source` value for each tier. If a perf-path
    integration test exists, mirror the assertion there.
  - Verify (read-only inspection) that the perf-path
    `column_order` list is derived from
    `VehicleSnapshot.__table__.columns` (already in
    `services.py:2076` per planning-time review) — this means the
    new column is auto-picked-up by the COPY pipeline with no
    code change. The implementer's deliverable is to confirm this
    claim and, if false, fix it.
  - Verify that `row_hash` composition is NOT touched (REQ-4
    idempotency contract): `_ROW_HASH_FIELDS` must remain the 69
    publisher source columns; the new derived column is NOT in the
    hash. Add a comment to `_ROW_HASH_FIELDS` reaffirming this.
  - Re-ingest a fixture snapshot a second time and assert
    `row_count_loaded == 0` and `row_count_skipped == row_count_in`
    (REQ-4 acceptance).
  - Update `notes.md` with a one-line PASS verdict on the perf-path
    auto-pickup claim.

## T06 — Cross-REQ verification + final gate (REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/modules/vehicles/test_stats.py` (modify — add a
    single regression test asserting that a row with ONLY
    `PIRM_REG_DATA_LT` populated lands in a known age bucket via
    `/stats/by-age`, NOT in `unknown`)
  - `docs/specs/vehicle-age-fallback/notes.md` (modify — append the
    before/after age-bucket distribution comparison + the final
    PASS verdict against all 6 REQs)
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/ -v` — ALL green; `cd backend && make check-backend` green; `notes.md` has a "## Final verification — vehicle-age-fallback" section with: (a) a 6-row table mapping each REQ to its passing test name, (b) the before/after `/stats/by-age` distribution as a one-table comparison, (c) a single-line "PASS" verdict.
- **Description**:
  - **TDD-first** for the new regression test. In `test_stats.py`,
    add a fixture CSV row with `GAMYBOS_METAI` empty,
    `PIRM_REG_DATA` empty, `PIRM_REG_DATA_LT="2018-05-01"` and
    snapshot date `2026-01-01`. Ingest the fixture; call
    `GET /api/v1/vehicles/stats/by-age`; assert the row is counted
    in the `6-10` bucket (age 8 from 2026 - 2018), NOT in the
    `unknown` bucket. This is the cross-REQ regression test
    proving the fallback flows through the dashboard.
  - Re-run `cd backend && uv run pytest tests/modules/vehicles/`
    — every test must be green. If any pre-existing test fails, the
    failure is a real regression (the spec § REQ-6 acceptance
    explicitly notes the existing `/stats/by-age` integration test
    fixture has `GAMYBOS_METAI` populated on every row, so its
    assertions don't shift). Investigate and fix; do NOT silence
    the failure.
  - Run `cd backend && make check-backend`. Must be green.
  - Run a one-off dev-DB query (no fixture, hits the live 2.33M-row
    snapshot) to capture the post-migration `/stats/by-age` bucket
    distribution: `cd backend && uv run python -c "import asyncio,
    httpx, asyncio.run(...) ..."` OR via curl against a dev server.
    Document the result in `notes.md` alongside the pre-migration
    distribution captured in T04.
  - Append the final verification table to `notes.md` mapping each
    of REQ-1 .. REQ-6 to the test that exercises it. Conclude with
    a PASS verdict.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- See `notes.md` § "T01 notes" — single-attempt PASS; helper widened to
  4-tuple, 8-bucket parametrised matrix added to `test_parsers.py`,
  `_build_row_dict` discards the new source value pending T02.

### T02 notes

- See `notes.md` § "T02 notes" — single-attempt PASS; column added to
  `VehicleSnapshot`, `_build_row_dict` writes the new value, model
  docstring captures REQ-5's per-row read-shape contract,
  `test_models.py` extended with a dedicated column-shape assertion,
  perf-test mapping fixed to preserve the `text` vs `varchar`
  distinction.

### T03 notes

- See `notes.md` § "T03 notes" — single-attempt PASS; revision
  `4f0a9c75db47_vehicle_age_fallback_source_column.py` adds the
  `vehicle_age_years_source` Text NULL column and runs the 3-tier
  CASE-WHEN UPDATE for backfill (UP) plus the strict-semantic restore
  + DROP COLUMN (DOWN); UP/DOWN SQL exposed as module-level constants
  so the migration test imports byte-identical SQL; 7 new tests added
  in `tests/modules/vehicles/test_age_fallback_migration.py` covering
  the 10-row truth table, sentinel overwrite, DOWN restore, and the
  CASE-WHEN ordering equivalence; `make check-backend` green
  (737 passed, +7 over 730 baseline); `alembic check` exits non-zero
  with "Target database is not up to date" (expected — T04 ships the
  apply step).

### T04 notes

- (empty)

### T05 notes

- See `notes.md` § "T05 notes" — single-attempt PASS; perf-path
  auto-pickup VERIFIED (no production code change beyond a single
  reaffirming comment on `_ROW_HASH_FIELDS`); fixture extended with 2
  new rows (INFINITI tier-2, JAGUAR tier-3) covering the full 4-tier
  source matrix (existing VW Passat + OPEL rows cover tiers 1 + 4); 2
  new integration tests added (`test_stream_ingest_legacy_populates_
  vehicle_age_years_source` in `test_cli_ingest.py` and
  `test_stream_ingest_populates_vehicle_age_years_source` in
  `test_stream_ingest_perf.py`); cross-pipeline equivalence
  auto-covered by the existing `test_stream_ingest_equivalence` loop
  over `VehicleSnapshot.__table__.columns`; idempotency preserved
  (existing `test_stream_ingest_*_idempoten*` tests still green with
  the larger fixture); `make check-backend` GREEN — 739 passed, +2
  over the 737 baseline.

### T06 notes

- See `notes.md` § "T06 final-gate review — vehicle-age-fallback
  (2026-04-25)" — single-attempt PASS; added cross-REQ regression
  test `test_stats_by_age_includes_fallback_derived_ages` in
  `test_stats.py` (1-row inline tmp_path CSV with `PIRM_REG_DATA_LT`
  only, asserts the row lands in `6-10` bucket via tier-3 fallback,
  NOT `unknown`). Did not extend `sample-stats.csv` because the
  existing byte-exact 7-bucket assertion is load-bearing. Per-REQ
  matrix mapped each of REQ-1..REQ-6 to its passing test;
  `make check-backend` exit 0 with 740 passed (+1 over the 739 T05
  baseline); live dev DB age-bucket distribution captured (unknown
  collapsed from 94.7% → 0.4%). Spec verdict: **SPEC COMPLETE**.
