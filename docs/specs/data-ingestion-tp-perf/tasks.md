# Tasks: TP Vehicle-Registry Ingest — Write-Path Performance

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered.
> Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task
  (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commit message format** (one commit per ✅ task):
  `data-ingestion-tp-perf: T<NN> <short summary>`. Default: NO
  auto-commit unless the orchestrator explicitly opts in for this
  spec's loop.
- **Gate**: every task that flips to ✅ MUST have a green
  `make check-backend` run.

---

## T01 — Prototype: psycopg async COPY + SQLAlchemy session interop

- **Status**: ✅ done
- **Boundary**: `backend/scripts/poc_copy.py`,
  `backend/tests/vehicles/test_perf_prototype.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_perf_prototype.py -v` — all green AND
  `make check-backend` green.
- **Description**:
  - **TDD**: write the test FIRST. The test:
    1. Opens an `AsyncSession` against the testcontainer.
    2. Inserts a sentinel row via SQLAlchemy `execute()` to confirm
       SQLAlchemy works.
    3. Opens a fresh `psycopg.AsyncConnection` from the same DSN
       (the SQLAlchemy engine driver is asyncpg; psycopg is a
       separate driver — design.md §"Critical technical decision"
       documents this fork). Use the `psycopg[binary]` dep already
       in `pyproject.toml`.
    4. Inside the psycopg connection's transaction, creates a tiny
       UNLOGGED temp table with at least one `bytea` column.
    5. Streams ONE row via `cur.copy("COPY ... FROM STDIN WITH
       (FORMAT BINARY)") as copy: await copy.write_row(...)`.
    6. SELECTs the row back; asserts the bytea round-trips
       byte-identically.
    7. Commits, asserts the table is gone (ON COMMIT DROP).
  - Production code touched: NONE. The prototype is throwaway.
  - **Hard gate**: if RED, the implementer MUST escalate with
    concrete evidence (psycopg error message, asyncpg/psycopg
    interaction trace) BEFORE attempting T02. Document the failure
    in `notes.md` under `## T01 escalation`.
  - On green: paste a one-paragraph "T01 OK" note into `notes.md`
    summarizing the verified contract (binary COPY works on bytea
    + ON COMMIT DROP fires + same-txn semantics hold).
  - The prototype harness (`scripts/poc_copy.py`) MAY be deleted at
    end of T01, OR retained as documentation if the implementer
    finds value. The TEST file SHOULD remain as a regression check.
  - **Concerns the orchestrator must surface BEFORE running T02+**:
    if T01 RED, do NOT launch T02. Surface to user.

## T02 — Rename `stream_ingest` → `stream_ingest_legacy`

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/services.py`,
  `backend/app/modules/vehicles/cli.py`,
  `backend/tests/vehicles/**/*.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/ -v
  --deselect backend/tests/vehicles/test_perf_prototype.py` — all
  existing tests green AND `make check-backend` green.
- **Description**:
  - **TDD-shaped**: this is a rename + import-update task; the
    "failing test first" form is "every existing test that imports
    `stream_ingest` now imports `stream_ingest_legacy` and continues
    to pass".
  - Rename the function `stream_ingest` to `stream_ingest_legacy`
    in `services.py`.
  - Update its docstring with one paragraph: "preserved for the
    REQ-EQ parallel-load equivalence test in
    `data-ingestion-tp-perf` and as the REQ-ROLLBACK escape hatch;
    eventual removal is a separate post-validation cleanup task,
    NOT in this spec's scope."
  - Update `__all__` to include both names (legacy AND a placeholder
    for the new `stream_ingest` to be added in T03).
  - Update `cli.py` to import `stream_ingest_legacy` for now —
    behaviour preserved exactly.
  - Update existing tests in `backend/tests/vehicles/` that import
    `stream_ingest` to import `stream_ingest_legacy`.
  - NO new behaviour, NO new tests.

## T03 — `stream_ingest` (new) skeleton + signature + CLI wiring

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/services.py`,
  `backend/app/modules/vehicles/cli.py`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_stream_ingest_skeleton_raises
  -v` — green (RED→GREEN cycle: the skeleton raises a
  `NotImplementedError`, the test catches it).
- **Description**:
  - **TDD**: write `test_stream_ingest_skeleton_raises` first
    asserting `pytest.raises(NotImplementedError)` when the new
    function is called.
  - Add `stream_ingest(session, *, csv_path, snapshot_date,
    verify=False) -> ImportLogResult` to `services.py` as a stub
    raising `NotImplementedError("data-ingestion-tp-perf T04+")`.
    Same signature as legacy plus the new `verify` kwarg
    (REQ-VERIFY-OPT).
  - Update `cli.py`: import `stream_ingest` (the new name); add
    `--verify` Typer flag with `default=False`; pass through to
    `stream_ingest(..., verify=verify)`. Existing `--csv` and
    `--snapshot-date` flags untouched.
  - Update `__all__` in `services.py` to include `stream_ingest`
    AND `stream_ingest_legacy`.
  - This task gives T04..T11 a stable target to fill in.

## T04 — Staging-table creation helper + `INDEX_DDL` constant

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/services.py`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_create_staging_table
  backend/tests/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant
  -v` — green AND `make check-backend` green.
- **Description**:
  - **TDD**: write two tests first.
    1. `test_create_staging_table`: in a session, call
       `_create_staging_table(conn, snapshot_date=date(2026,4,1))`;
       SELECT against `information_schema.columns` to assert the
       table exists with the typed-match column shape (per
       design.md "Data model" table); assert `relpersistence='u'`
       in `pg_class` (UNLOGGED); assert `ON COMMIT DROP` semantics
       (run BEGIN → CREATE → COMMIT → assert table absent).
    2. `test_index_ddl_constant`: assert `INDEX_DDL` in
       `services.py` is a `tuple[tuple[str, str], ...]` with
       exactly 8 entries; the names match the 8 secondary indexes
       declared in `models.py` (`__table_args__`); each entry is
       `(index_name, "CREATE INDEX ... ON vehicle_snapshots ...")`.
  - Implement `_create_staging_table(conn_or_session, *,
    snapshot_date)` issuing the typed-match `CREATE UNLOGGED TABLE
    temp_vehicle_staging (...) ON COMMIT DROP`. Column DDL mirrors
    the design.md §"Data model" table 1:1.
  - Implement `INDEX_DDL: tuple[tuple[str, str], ...]` constant
    listing the 8 secondary indexes' names + recreate DDL,
    matching `vehicles/models.py`'s `__table_args__` exactly.
    Names must match `pg_indexes.indexname` from the existing
    schema.
  - The signature accepts whichever connection style the
    T01-validated approach dictated (session or psycopg conn).
  - Helper is private (underscore-prefixed). Not added to
    `__all__`.

## T05 — psycopg async binary COPY into staging

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/services.py`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_copy_rows_to_staging
  -v` — green AND `make check-backend` green.
- **Description**:
  - **TDD**: write `test_copy_rows_to_staging` first.
    1. Pre-creates lookup rows for the codes a fixture references
       (or relies on `get_or_create_lookup` upserts running before
       COPY).
    2. Builds a 5-row in-memory fixture with deterministic
       hashes + a known mix of NULL fields, the "Nuasmeninta"
       anonymized row, and a non-empty bytea hash.
    3. Calls `_copy_rows_to_staging(...)` (exact signature
       implementer-decided, but MUST take an iterable of CSV
       row dicts + `snapshot_date` + the lookup cache).
    4. SELECTs from `temp_vehicle_staging`; asserts row count = 5,
       asserts at least one bytea hash column round-trips
       byte-identical to `compute_row_hash(input_row)`.
    5. Asserts NULL fields are NULL (not zero-length string).
    6. Asserts `is_anonymized=True` for the Nuasmeninta row.
  - Implement `_copy_rows_to_staging(psycopg_conn,
    rows_iterable, *, snapshot_date, lookup_cache)`:
    - Re-uses `_build_row_dict(...)` per row for typed coercion.
    - Streams via `async with cur.copy(...) as copy: await
      copy.write_row(tuple(row_dict[col] for col in COLUMN_ORDER))`
      where `COLUMN_ORDER` is the staging-table column order.
    - Binary format preferred per REQ-COPY; if T01 escalated to
      text-hex fallback, implement that instead — document the
      choice in `notes.md`.
    - The lookup-FK upserts run on the SQLAlchemy session BEFORE
      this helper opens the psycopg COPY (per design.md
      §"Critical technical decision").
    - Returns the row count copied.
  - Memory: bounded by per-row state only (no batch list).

## T06 — Collision-count via SQL `GROUP BY` on staging

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/services.py`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_apply_collision_count_to_staging
  -v` — green AND `make check-backend` green.
- **Description**:
  - **TDD**: write `test_apply_collision_count_to_staging` first.
    Fixture has 3 rows sharing one `soft_identity_hash` (group A),
    2 sharing another (group B), 1 unique (group C); pre-COPYs
    those into staging via T05's helper; calls
    `_apply_collision_count_to_staging(conn)`; SELECTs back;
    asserts each row's `soft_identity_collision_count` matches
    expected (`3, 3, 3, 2, 2, 1`).
  - Implement `_apply_collision_count_to_staging(psycopg_conn)`
    issuing the spec-locked SQL:
    ```sql
    UPDATE temp_vehicle_staging
    SET soft_identity_collision_count = sub.cnt
    FROM (SELECT soft_identity_hash, count(*) AS cnt
          FROM temp_vehicle_staging GROUP BY 1) sub
    WHERE temp_vehicle_staging.soft_identity_hash = sub.soft_identity_hash;
    ```
  - Returns the rowcount.
  - The function operates inside the psycopg connection's
    transaction (same txn as the COPY phase per REQ-COPY).

## T07 — Index drop + INSERT from staging + index recreate

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/services.py`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T06
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_index_drop_insert_recreate
  -v` — green AND `make check-backend` green.
- **Description**:
  - **TDD**: write `test_index_drop_insert_recreate` first.
    1. Pre-populates `vehicle_snapshots` with rows from a
       different `snapshot_date` so the table is non-empty.
    2. Pre-populates `temp_vehicle_staging` (via T04 + T05).
    3. Calls `_drop_indexes(conn)`.
    4. Asserts NONE of the 8 secondary indexes exist (via
       `pg_indexes`); asserts the PK `pk_vehicle_snapshots` IS
       still present.
    5. Calls `_insert_staging_into_target(conn)`.
    6. Asserts `vehicle_snapshots` row count grew by the
       staging-row count (NO ON CONFLICT collision since
       different `snapshot_date`).
    7. Calls `_recreate_indexes(conn)`.
    8. Asserts ALL 8 secondary indexes are present again (via
       `pg_indexes`); asserts an indexed query returns expected
       rows.
  - Implement `_drop_indexes(conn)`: issue `DROP INDEX IF EXISTS
    <name>` for each name in `INDEX_DDL`.
  - Implement `_insert_staging_into_target(conn)`: issue
    `INSERT INTO vehicle_snapshots (col, ...) SELECT col, ...
    FROM temp_vehicle_staging ON CONFLICT (snapshot_date, row_hash)
    DO NOTHING`. Returns rowcount inserted (excludes ON CONFLICT
    skips — that's the `row_count_loaded` value).
  - Implement `_recreate_indexes(conn)`: issue each `CREATE INDEX
    ...` from `INDEX_DDL`. Plain `CREATE INDEX` is acceptable on
    an empty table per REQ-INDEX; the wrapper in T08+ will use
    `CREATE INDEX CONCURRENTLY` when the table has rows from
    other snapshots — for this task, plain `CREATE INDEX` is
    fine since the test fixture is small.
  - All three helpers are private and use the psycopg connection
    from the COPY phase (same transaction).

## T08 — `stream_ingest` orchestrator (assemble T04-T07 into the new function)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/services.py`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T07
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_stream_ingest_happy_path
  backend/tests/vehicles/test_stream_ingest_perf.py::test_stream_ingest_idempotency
  backend/tests/vehicles/test_stream_ingest_perf.py::test_stream_ingest_equivalence
  -v` — green AND `make check-backend` green.
- **Description**:
  - **TDD-first, three tests, REQ-EQ is the load-bearing canary**:
    1. `test_stream_ingest_happy_path` — ingests a small fixture;
       asserts `import_log.status='succeeded'`,
       `row_count_loaded > 0`, `vehicle_snapshots` has rows for the
       snapshot, `temp_vehicle_staging` no longer exists, all 8
       indexes present.
    2. `test_stream_ingest_idempotency` (REQ-IDEM) — runs twice on
       same `(date, csv)`; asserts second run has
       `row_count_loaded=0`, `row_count_skipped=row_count_in`, no
       exception, `vehicle_snapshots` row count unchanged.
    3. `test_stream_ingest_equivalence` (REQ-EQ — CRITICAL) —
       runs `stream_ingest_legacy` at `2026-01-01` and
       `stream_ingest` at `2026-04-01` against the SAME fixture;
       joins on `row_hash`; asserts every column is byte-equal
       (use `dict()` row comparisons; iterate the 69 source + 3
       derived + 3 identity + 1 metadata cols);
       asserts both `import_log` rows have matching counts;
       asserts lookup tables have identical `code` sets.
  - Implement `stream_ingest(session, *, csv_path, snapshot_date,
    verify=False) -> ImportLogResult`:
    1. INSERT `import_log` row with `status='running'` via the
       SQLAlchemy session and flush (same as legacy).
    2. Pre-pass: stream through CSV ONCE to populate the lookup
       cache via `get_or_create_lookup` on the SQLAlchemy session.
       Commit so the lookup rows are visible to the psycopg
       transaction. (Or: stream once and accumulate, then run the
       upserts before opening the psycopg conn. Implementer's
       call — both achieve the design.md commit-first contract.)
    3. Open a fresh `psycopg.AsyncConnection` from the engine's
       DSN (translate `postgresql+asyncpg://` → `postgresql://`
       for psycopg consumption).
    4. BEGIN psycopg txn → `_create_staging_table` → stream CSV
       again, pre-resolved lookup IDs from cache, call
       `_copy_rows_to_staging` per chunk → `_apply_collision_count_to_staging`
       → `_drop_indexes` → `_insert_staging_into_target` (record
       returned rowcount as `row_count_loaded`) → `_recreate_indexes`
       (in `try/finally` so a failure between drop and recreate
       still recreates) → COMMIT.
    5. Re-attach SQLAlchemy session; UPDATE `import_log` with
       final counts + `status='succeeded'` + `finished_at`.
    6. If `verify=True`: call `apply_collision_count_pass(session,
       snapshot_date)` (the legacy verifier); if its rowcount > 0,
       raise `RuntimeError(f"verify failed: {n} rows changed")`,
       mark `import_log` as `failed` with the error summary.
    7. On any uncaught exception: same forensic-row-write pattern
       as the legacy loader — rollback, write a fresh `failed`
       `import_log` row with the error summary, re-raise.
  - **Memory bounded**: the CSV is streamed twice (once for
    lookup-FK pre-pass, once for COPY). The second pass uses the
    pre-resolved lookup cache so no DB round-trips per row.
    Per-row state is bounded.
  - **REQ-EQ** is the load-bearing test of this entire spec; if it
    RED, escalate to orchestrator before patching.

## T09 — REQ-VERIFY-OPT integration (CLI flag + verifier wrapper)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/cli.py`,
  `backend/app/modules/vehicles/services.py`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`,
  `backend/tests/vehicles/test_cli.py`
- **Depends**: T08
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_stream_ingest_verify_happy
  backend/tests/vehicles/test_stream_ingest_perf.py::test_stream_ingest_verify_failure
  backend/tests/vehicles/test_cli.py -v` — green AND
  `make check-backend` green.
- **Description**:
  - **TDD**: two tests + one CLI smoke.
    1. `test_stream_ingest_verify_happy` — runs ingest with
       `verify=True`; asserts no exception; asserts the verifier
       was invoked AFTER index recreation (assert via captured
       order or by asserting all 8 indexes exist when verifier
       runs); asserts `import_log.status='succeeded'`.
    2. `test_stream_ingest_verify_failure` — runs ingest, then
       manually corrupts a row's `soft_identity_collision_count`
       in `vehicle_snapshots`; calls a fresh ingest? — actually
       the simpler test: ingest normally (which sets correct
       counts), then UPDATE `vehicle_snapshots` to set a wrong
       count on one row, then call `apply_collision_count_pass`
       directly and assert it returns >0; then verify the
       wrapper logic: call a helper `_run_verify(session,
       snapshot_date)` that raises `RuntimeError` and marks
       `import_log` as `failed`.
    3. `test_cli_verify_flag_present` — invokes the CLI with
       `--help`; asserts `--verify` appears in the help output.
  - Implement the verifier wrapper inside `stream_ingest` per T08
    description.
  - Wire the CLI's `--verify` flag (already added in T03) through
    to the kwarg.

## T10 — REQ-PROGRESS logging (every 50K rows + per-phase markers)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/services.py`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T08
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_progress_logging
  -v` — green AND `make check-backend` green.
- **Description**:
  - **TDD**: write `test_progress_logging` first. Use a fixture
    of e.g. 150 rows with `progress_interval=50` (test-only
    override of the 50_000 default); capture
    `vehicles.ingest` logger output via `caplog.set_level(INFO,
    logger="vehicles.ingest")`; assert ≥3 progress lines
    matching the format `[snapshot YYYY-MM-DD] phase=copy
    rows=N`; assert one phase-end line per phase
    (`group_by`, `index_drop`, `insert_target`,
    `index_recreate`).
  - Implement the progress lines in `stream_ingest`:
    - During COPY: every `progress_interval` rows (default
      50,000), emit `_INGEST_LOGGER.info("[snapshot %s]
      phase=copy rows=%d", snapshot_date, count)`.
    - At end of each subsequent phase: emit
      `phase=group_by rows=%d`, `phase=index_drop`,
      `phase=insert_target rows=%d`, `phase=index_recreate`.
  - The default `progress_interval=50_000` is a kwarg on
    `stream_ingest`. Tests override to a smaller value.
  - Smoke check (manual, NOT in this task's automated accept):
    enable/disable progress logs in T12 benchmark and confirm
    wall-time differs by < 1%.

## T11 — REQ-API-COMPAT smoke test

- **Status**: ✅ done
- **Boundary**: `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T08
- **Accept**: `cd backend && uv run pytest
  backend/tests/vehicles/test_stream_ingest_perf.py::test_api_compat_after_new_loader
  -v` — green AND `make check-backend` green.
- **Description**:
  - **TDD-shaped**: pure assertion test — new loader produces
    responses identical in shape to legacy loader's responses.
  - Ingest a 50-row fixture via the new `stream_ingest`.
  - Hit `GET /api/v1/vehicles/snapshots` (paginated default);
    assert response validates against the existing
    `Page[SnapshotSummary]` schema; assert `row_count` matches
    actual table count for the snapshot.
  - Hit `GET /api/v1/vehicles/snapshots/latest`; assert the
    response matches `LatestSnapshotPointer` schema; assert
    `snapshot_date` is the one we just ingested; assert
    `imported_at` is non-null.
  - For each of the 13 lookup tables in `LOOKUP_TABLE_MAP`, hit
    `GET /api/v1/vehicles/lookups/{table}`; assert response
    validates against `Page[LookupRow]`; assert at least the
    codes referenced by the fixture are present.
  - Use the existing test client / app fixture from
    `data-ingestion-tp`'s test harness — DO NOT rebuild app
    wiring.

## T12 — REQ-PERF + REQ-MEM benchmark on full 917 MB Jan snapshot

- **Status**: ✅ done
- **Boundary**: `docs/specs/data-ingestion-tp-perf/notes.md` (and
  ONLY that file — this is a manual benchmark task, no code
  changes)
- **Depends**: T11
- **Accept**: `notes.md` § "T12 benchmark" contains:
  - The full `/usr/bin/time -l` output (verbatim, not truncated).
  - The wall-time in seconds (computed from `real` time).
  - The peak RSS in MB (from `maximum resident set size` divided
    by 1024 on darwin or used directly on linux — implementer
    documents the unit).
  - A one-paragraph summary of which phase dominated wall-time.
  - The escalation decision per REQ-PERF's locked 3-tier policy:
    - **wall-time ≤ 900s**: stamp "REQ-PERF MET" and proceed to
      T13.
    - **wall-time > 900s and ≤ 1800s**: STOP. **Implementer MUST
      escalate to the orchestrator** with the raw output + the
      per-phase breakdown + a one-paragraph diagnosis. Do NOT
      autonomously decide to optimize further or accept the gap.
      Record the escalation in `notes.md` and pause the loop.
    - **wall-time > 1800s**: mandatory rework. Reject the task,
      reopen design before any further attempt.
  - REQ-MEM check: peak RSS ≤ 256 MB (= 268,435,456 bytes).
- **Description**:
  - This is a manual / wall-clock task. Run on developer macOS
    (the same environment T12 of `data-ingestion-tp` ran in).
  - Command:
    ```sh
    /usr/bin/time -l env $(cat .env | xargs) cd backend && uv run \
        python -m app.modules.vehicles.cli ingest \
        --csv ../src/data/Atviri_TP_parko_duomenys.csv \
        --snapshot-date 2026-04-01
    ```
    (or equivalent that captures stderr from `/usr/bin/time -l`).
  - Run TWICE: once to warm the OS page cache, once for the
    measurement. Document both wall-times.
  - **No code is changed in this task.** If the benchmark misses
    REQ-PERF, the implementer escalates per the locked policy
    above — they MUST NOT silently re-open code.
  - Surface to orchestrator: this task is human-time-expensive
    (could be 15-60 min wall-time even on the new pipeline).

## T13 — Final-gate review: cross-REQ summary + REQ-ROLLBACK smoke

- **Status**: ✅ done
- **Boundary**: `docs/specs/data-ingestion-tp-perf/notes.md`,
  `backend/tests/vehicles/test_stream_ingest_perf.py`
- **Depends**: T01..T12
- **Accept**: `notes.md` § "T13 final review" contains an entry
  for each of the 11 REQs with a green checkmark + a one-line
  pointer to the test or task that proves it; AND
  `cd backend && uv run pytest backend/tests/vehicles/ -v` is
  green; AND `make check-backend` is green.
- **Description**:
  - **TDD-shaped**: this is a verification task. The acceptance
    is the cross-REQ checklist below being green.
  - Walk through every REQ:
    - REQ-COPY → tests in T05 + T06 (`test_copy_rows_to_staging`,
      `test_apply_collision_count_to_staging`).
    - REQ-INDEX → test in T07 (`test_index_drop_insert_recreate`).
    - REQ-VERIFY-OPT → tests in T09 (verify happy + failure).
    - REQ-EQ → test in T08 (`test_stream_ingest_equivalence`).
    - REQ-IDEM → test in T08 (`test_stream_ingest_idempotency`).
    - REQ-API-COMPAT → test in T11 (`test_api_compat_after_new_loader`).
    - REQ-PERF → benchmark output in `notes.md` § "T12 benchmark".
    - REQ-MEM → benchmark RSS in `notes.md` + REQ-MEM in-process
      test if it ran.
    - REQ-PROGRESS → test in T10 (`test_progress_logging`).
    - REQ-LEGACY → confirm `stream_ingest_legacy` is importable +
      exercised by REQ-EQ test.
    - REQ-ROLLBACK → manual smoke: temporarily edit `cli.py` to
      alias `stream_ingest_legacy as stream_ingest`; run a
      fixture ingest end-to-end; revert the edit. Document the
      one-line edit in `notes.md` § "T13 rollback recipe".
  - Confirm `make check-backend` green on `main`-equivalent state.
  - Append a one-paragraph "T13 review summary" to `notes.md`
    declaring the spec done.

---

## Implementation notes

Appended by implementer/debugger. One section per task. The
implementer MUST log the T01 outcome verbatim (psycopg/asyncpg
verdict) since it locks the rest of the design.

### T01 notes

- GREEN on first attempt. psycopg async binary COPY of `bytea`
  works end-to-end against the testcontainer Postgres alongside a
  SQLAlchemy `+asyncpg` session, with `ON COMMIT DROP` semantics
  intact. Full evidence in `notes.md` § "T01 OK".
- **Load-bearing finding for T05**: binary COPY requires
  `copy.set_types([...])` BEFORE `copy.write_row(...)`. Without it,
  `psycopg.errors.ProtocolViolation: insufficient data left in
  message` is raised. The production loader MUST set OIDs
  (`int4` / `int8` / `float8` / `text` / `date` / `bool` / `bytea`)
  in the same order as the COPY column list.
- Test path: `backend/tests/modules/vehicles/test_perf_prototype.py`
  (modular-monolith layout per ADR-0003). The prototype script
  `backend/scripts/poc_copy.py` was retained as an interactive
  debugging harness. Both files RETAINED as documentation /
  regression coverage.

### T02 notes

- GREEN on first attempt. Pure mechanical rename: function definition
  in ``services.py`` flipped to ``stream_ingest_legacy``; ``__all__``
  updated (legacy entry only, with a placeholder comment for the new
  ``stream_ingest`` to be added in T03 — adding the bare name now would
  give ``from x import *`` a NameError, so the placeholder is a comment
  rather than a string entry); ``cli.py`` import + call site + docstring
  updated to dispatch through the legacy function; existing tests in
  ``backend/tests/modules/vehicles/`` (5 test files: ``test_cli_ingest``,
  ``test_collision_count``, ``test_routes``, ``test_stats``,
  ``test_final_gate``) had their ``stream_ingest`` import + call sites
  renamed wholesale. Test function names like
  ``test_stream_ingest_happy_path_loads_all_rows`` flipped to
  ``test_stream_ingest_legacy_happy_path_loads_all_rows`` — they
  describe legacy-loader behaviour going forward.
- Boundary surprise: tasks.md declares boundary
  ``backend/tests/vehicles/**/*.py`` but the actual modular-monolith
  layout (per ADR-0003) puts the tests at
  ``backend/tests/modules/vehicles/``. Treated as a stale-glob typo;
  edited the real file paths. T01 notes already use the
  ``backend/tests/modules/vehicles/`` form so this is the canonical
  location.
- Docstring/comment references to ``stream_ingest`` LEFT unchanged in
  ``services.py`` (lines 20, 474, 606, 795), ``models.py`` (line 410),
  ``test_migration_file.py`` (line 154), ``test_perf_prototype.py``
  (line 86) — these refer conceptually to the post-T03 production
  loader (which will own the same docstring contracts), so renaming
  them now would create a forward-pointer bug to be reverted in T03.
- ``ruff format`` wrapped the longer ``stream_ingest_legacy(...)`` call
  sites that crossed the 90-col line limit; no semantic change.
- Final check: ``make check-backend`` → 679 passed, 1 skipped,
  2 xfailed, 1 xpassed (matches baseline exactly — no regressions).

### T03 notes

- (empty)

### T04 notes

- GREEN, first attempt. RED → GREEN cycle: 5 new tests imported
  `_create_staging_table` / `INDEX_DDL`, got `ImportError`, then went
  green after the helper + constant landed. Full evidence in
  ``notes.md`` § "T04 OK".
- **Deviation**: design.md says ``UNLOGGED ON COMMIT DROP`` but
  Postgres rejects that combo (``ON COMMIT can only be used on
  temporary tables``). Implementation uses
  ``CREATE TEMPORARY TABLE``, which is already not WAL-logged —
  same shape the T01 prototype validated. ``relpersistence='t'``,
  not ``'u'`` (the user prompt's expected assertion was inverted;
  notes.md documents the correction).
- **Load-bearing finding for T07**: the 8-entry ``INDEX_DDL`` uses
  plain ``CREATE INDEX`` (NOT ``CONCURRENTLY``) because the recreate
  runs inside the same psycopg transaction as the staging→target
  INSERT. CONCURRENTLY can't run inside a transaction block.
- ``make check-backend`` green: 689 passed (684 baseline + 5 new
  tests). No regressions.

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty)

### T09 notes

- (empty)

### T10 notes

- (empty)

### T11 notes

- (empty)

### T12 notes

- GREEN. Full 917 MB / 2.4M-row Jan snapshot loaded by the new
  ``stream_ingest`` pipeline in **273.76 s (4 min 34 s)** — well under
  the 900 s GREEN threshold. **Peak RSS 101.7 MB**, ~60 % under the
  256 MB REQ-MEM budget. ImportLog: ``status=succeeded``,
  ``row_count_in=2,404,151``, ``row_count_loaded=2,333,665``,
  ``row_count_skipped=70,486`` (intra-CSV duplicate ``(snapshot_date,
  row_hash)`` pairs — REQ-IDEM by design). Speedup vs legacy: ≥ 24×
  (legacy was killed at 1 h 50 m mid-UPDATE without committing).
- All 8 secondary indexes + PK present post-load. Canonical queries
  return in milliseconds. Full evidence in ``notes.md`` § "T12 notes".
- Per-phase ``vehicles.ingest_perf`` logs do not surface in the default
  CLI invocation because root logger is at WARNING; the logs ARE
  emitted (verified by ``test_progress_logging`` in T10) but not
  propagated to stderr. Documented as a non-blocking follow-up:
  add ``logging.basicConfig(level=INFO)`` or a ``--verbose`` flag to
  ``cli.py``'s ``ingest`` command. Out of T12's no-code-changes
  boundary.

### T13 notes

- GREEN, first attempt. Cross-REQ checklist: all 11 REQs ✓ (full table
  in `notes.md` § "T13 final-gate review"). `make check-backend` exit 0
  with **721 passed, 1 skipped, 2 xfailed, 1 xpassed** (matches the T11
  baseline — T13 added zero tests, zero production code).
- Verified `stream_ingest` AND `stream_ingest_legacy` both importable
  from `app.modules.vehicles.services`; both in `__all__`. REQ-LEGACY ✓.
- Ran 3 canonical aggregate queries against the 2,333,665-row
  production-scale dataset T12 loaded; results sanity-check against
  Lithuanian fleet realities (M1 passenger cars = 78 % of fleet;
  VIL > KAU > KLA county order matches population rank). Documented in
  `notes.md` § "Canonical query smoke".
- REQ-ROLLBACK recipe: two paths documented in `notes.md` — preferred
  is the `--legacy` CLI flag (T03, zero code change); fallback is a
  one-line `cli.py` import rename. Both bypass migrations / data
  backfill entirely.
