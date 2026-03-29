# Spec: TP Vehicle-Registry Ingest — Write-Path Performance

> **Slug:** `data-ingestion-tp-perf`  **Priority:** P0  **Source:** `docs/features.md` § DL-1 (perf follow-up to `data-ingestion-tp`)

## Background

`data-ingestion-tp` shipped a behaviorally-correct CLI that lands the publisher's
~2.4M-row / ~917 MB quarterly TP CSV into `vehicle_snapshots`. The T12 benchmark
(see `docs/specs/data-ingestion-tp/notes.md` § "T12 notes") clocked the full
Jan 2026 snapshot at ~2 hours — **12× over** that spec's 10-min REQ-3 budget.
Root-causes identified by T12:

1. Row-by-row `INSERT ... VALUES (...)` (even batched at 5k) is the dominant
   wall-time cost. Per-row WAL + index maintenance over 8 indexes dominates.
2. The Phase-2 `soft_identity_collision_count` UPDATE pass — a single SQL
   statement on the indexed live table — alone consumed 52+ minutes.
3. Indexes are maintained in lockstep during streaming, multiplying the cost
   of every `INSERT`.

**This spec is a pure write-path optimization, not a redesign.** Schema, hashes,
read API, and migrations are FROZEN; behavioral compatibility with the
`data-ingestion-tp` loader is the load-bearing invariant. The new realistic
budget is **≤15 minutes** (relaxed from 10 min after T12 evidence; see REQ-PERF).

### Frozen invariants (DO NOT modify)

1. **Schema.** Zero changes to `vehicle_snapshots` columns, types, indexes
   (set + definitions), PK `(snapshot_date, row_hash)`, the 13 lookup tables,
   or `import_log`. No new columns, no dropped columns, no type changes.
2. **Hashes.** `compute_soft_identity_hash` and `compute_row_hash` produce
   byte-identical output to the legacy loader for every input row.
3. **Derived columns.** `compute_derived_columns` (`vehicle_age_years`,
   `years_on_lt_roads`, `imported_as_used`) is unchanged.
4. **Read API.** `GET /api/v1/vehicles/snapshots`,
   `/api/v1/vehicles/snapshots/latest`, `/api/v1/vehicles/lookups/{table}` —
   request/response shapes, defaulting rules, sort/filter whitelists all
   unchanged.
5. **Migrations.** No new Alembic revision is created in this spec. The
   existing migration is the schema of record.
6. **Idempotency.** Re-running `(snapshot_date, csv_path)` remains a no-op via
   `ON CONFLICT (snapshot_date, row_hash) DO NOTHING`.
7. **`Nuasmeninta` + dirty-data semantics.** Verbatim pass-through and
   per-column NULL-on-parse-failure (REQ-6 / REQ-7 of `data-ingestion-tp`)
   are preserved exactly.

### Three mitigations to ship

These are **pre-resolved** (do not re-litigate at planner time):

- **M1 — `COPY` via temp staging table.** Stream rows into an `UNLOGGED`
  `ON COMMIT DROP` staging table using `psycopg.copy()` (async API), then
  `INSERT INTO vehicle_snapshots SELECT … FROM staging ON CONFLICT
  (snapshot_date, row_hash) DO NOTHING`. Estimated 10-50× speedup for the
  streaming phase.
- **M2 — Compute `soft_identity_collision_count` during the staging phase.**
  Run a single `GROUP BY soft_identity_hash` on the staging table after COPY
  but before the INSERT into the target. Rows land in `vehicle_snapshots`
  with `soft_identity_collision_count` already correct. **The Phase-2
  UPDATE on the live table is eliminated.**
- **M3 — Index-after-load.** Drop the secondary indexes on
  `vehicle_snapshots` before the INSERT-from-staging, recreate them after.
  Use `CREATE INDEX CONCURRENTLY` for recreation when the table is non-empty
  (so reads stay live during recreation); plain `CREATE INDEX` is acceptable
  on a first-time empty-table ingest. The PK index `(snapshot_date,
  row_hash)` is NOT dropped (required for `ON CONFLICT`).

### Memory ceiling

Peak RSS during full ingest MUST stay below **256 MB** (T12 baseline was
~110 MB). Worst-case in-memory state from M2 is bounded:
~2.4M unique `soft_identity_hash` × (32-byte key + 8-byte counter) ≈ 96 MB
plus dict overhead — well under 256 MB. The `dict[hash, count]` is optional
since M2 can also be done as a SQL `GROUP BY` on staging; either approach
must respect the ceiling.

### Legacy loader retention

The existing implementation is **renamed**, not deleted:
`stream_ingest` → `stream_ingest_legacy`. The new pipeline ships as
`stream_ingest`. The legacy function backs the parallel-load equivalence
test (REQ-EQ) and is the one-line rollback path (REQ-ROLLBACK). Removal is
deferred to a separate post-validation cleanup task.

## Summary

A backend-only, write-path-only refactor of the `data-ingestion-tp` CLI ingest
that replaces row-by-row `INSERT` with a `COPY`-into-staging pipeline,
computes `soft_identity_collision_count` during staging (eliminating the live
Phase-2 UPDATE), and drops/recreates secondary indexes around the bulk load.
Target: **≤15 min wall-time** for the 2.4M-row Jan 2026 snapshot at
**≤256 MB peak RSS**, with byte-identical output to the legacy loader.
No schema, no read API, no hash, no migration changes.

## Requirements (EARS-lite)

### Pipeline architecture

- **REQ-COPY**: WHEN `stream_ingest` runs, THE SYSTEM SHALL load rows via a
  staging-table `COPY` pipeline rather than per-row batched `INSERT`.
  - **Acceptance**:
    - Inside a single transaction, the loader creates an `UNLOGGED` temp
      table `temp_vehicle_staging` with `ON COMMIT DROP` whose **column
      shape is a typed match of `vehicle_snapshots`**: lookup-FK columns
      as `int`, hash columns (`row_hash`, `soft_identity_hash`) as
      `bytea`, dates as `date`, derived columns as `int`/`bool`,
      `is_anonymized` as `bool`, `soft_identity_collision_count` as
      `int`. (Locked: typed-match avoids cast overhead at the
      staging→target INSERT step. Resolved 2026-04-26.)
    - Lookup-FK codes are resolved per row in Python using the existing
      `get_or_create_lookup` cache (no behavior change to lookup
      auto-discovery).
    - Rows are written to staging via `psycopg.copy()` (async API) in chunks
      (default 10,000 rows per `copy.write_row(...)` flush). The COPY
      uses **binary format** for `bytea` hash columns to avoid hex-encode
      overhead; text COPY format with hex-encoded bytea is an acceptable
      fallback if binary proves problematic in our async stack, but
      binary is the preferred path. (Locked 2026-04-26 — surface in
      `design.md` as a planner-time technical decision; the user-facing
      contract is that the staging table is typed-match.)
    - **psycopg/SQLAlchemy interop (locked 2026-04-26):** the loader
      reaches the underlying psycopg `AsyncConnection` via the
      SQLAlchemy async-session escape hatch
      (`session.connection()` → `get_raw_connection()` or the
      equivalent already in use elsewhere in this codebase — mirror
      whatever `app.modules.auth` uses if it accesses the raw psycopg
      connection; otherwise standardize on the documented SQLAlchemy
      `AsyncConnection.get_raw_connection()` path). The COPY is driven
      as `async with conn.cursor() as cur: async with cur.copy(<sql>)
      as copy: await copy.write_row(...)`. The COPY runs **inside the
      same transaction** as the GROUP BY UPDATE and the final INSERT.
    - After COPY, the loader runs:
      ```sql
      UPDATE temp_vehicle_staging
      SET soft_identity_collision_count = sub.cnt
      FROM (SELECT soft_identity_hash, count(*) AS cnt
            FROM temp_vehicle_staging GROUP BY 1) sub
      WHERE temp_vehicle_staging.soft_identity_hash = sub.soft_identity_hash;
      ```
    - The loader then runs `INSERT INTO vehicle_snapshots SELECT … FROM
      temp_vehicle_staging ON CONFLICT (snapshot_date, row_hash) DO NOTHING`.
    - The transaction commits; staging is dropped automatically.
    - The legacy `apply_collision_count_pass` function on the live
      `vehicle_snapshots` is NOT called by production ingest.

- **REQ-INDEX**: WHEN `stream_ingest` performs the INSERT-from-staging into
  `vehicle_snapshots`, THE SYSTEM SHALL drop the table's secondary indexes
  beforehand and recreate them after.
  - **Acceptance**:
    - **All 8 secondary indexes** are dropped before the
      staging→target INSERT and recreated after: the 7 dashboard
      indexes plus the `(soft_identity_hash, snapshot_date)` composite
      added in `data-ingestion-tp` T06. (Locked 2026-04-26: maximum
      bulk-load throughput; the table is not queried mid-ingest, so
      no index needs to remain online during the load. The composite
      is required by `apply_collision_count_pass` for REQ-VERIFY-OPT,
      but verification runs *after* index recreation, so timing
      works.)
    - The set of indexes to drop+recreate is sourced from a single
      `INDEX_DDL` constant in `services.py` so drop and recreate stay in
      sync (drift-proof). All 8 entries are listed there.
    - The PK index `(snapshot_date, row_hash)` is NOT dropped (required for
      `ON CONFLICT`).
    - Recreation uses `CREATE INDEX CONCURRENTLY` when the live table
      already contains rows from a different `snapshot_date`; plain
      `CREATE INDEX` is acceptable when the table is empty before this run.
    - On any failure between drop and recreate, the recreation runs in a
      `finally` block so the table is never left without its analytical
      indexes.

- **REQ-VERIFY-OPT**: WHEN the operator passes `--verify` to the ingest CLI,
  THE SYSTEM SHALL re-run the legacy `apply_collision_count_pass` against
  the live `vehicle_snapshots` and assert it produces zero row updates.
  - **Acceptance**:
    - `apply_collision_count_pass` is preserved in `services.py` as a
      verification helper (no longer called by production ingest).
    - With `--verify`, after `stream_ingest` commits **and after index
      recreation completes**, the helper runs and its return value
      (rows-affected count) is asserted equal to 0.
    - Without `--verify` (default), the helper is not called and ingest
      wall-time is not affected.
    - A failed verification raises `RuntimeError` with the affected count
      and the corresponding `import_log` row is marked `failed`.

### Behavioral compatibility

- **REQ-EQ**: WHEN the same fixture CSV is ingested via `stream_ingest_legacy`
  and `stream_ingest` (against different `snapshot_date` values to coexist
  in one DB), THE SYSTEM SHALL produce row-for-row equivalent
  `vehicle_snapshots` content.
  - **Acceptance**:
    - Legacy loader runs against fixture at `snapshot_date='2026-01-01'`;
      new loader runs against the same fixture at `snapshot_date='2026-04-01'`.
    - For every row, joining on `row_hash`: every one of the 69 source
      columns is byte-equal, every one of the 3 derived columns is equal,
      `soft_identity_hash` is byte-equal, `is_anonymized` is equal,
      `soft_identity_collision_count` is equal.
    - The lookup tables (`apskritis`, `degalai`, …) contain identical
      `code` sets after both runs (no spurious new rows from either path).
    - Test asserts row counts in `vehicle_snapshots` for each
      `snapshot_date` match `import_log.row_count_loaded` for that run.

- **REQ-IDEM**: WHEN `stream_ingest` is run twice for the same
  `(snapshot_date, csv_path)`, THE SYSTEM SHALL be a no-op on the second
  run.
  - **Acceptance**:
    - Second run reports `row_count_loaded == 0` and
      `row_count_skipped == row_count_in` in `import_log` (matches
      `data-ingestion-tp` REQ-4 contract).
    - No exception, exit code 0.
    - `vehicle_snapshots` row count for that `snapshot_date` is unchanged
      after the second run.

- **REQ-API-COMPAT**: WHEN the read endpoints are exercised after ingest by
  `stream_ingest`, THE SYSTEM SHALL return responses identical in shape to
  those exercised after ingest by `stream_ingest_legacy`.
  - **Acceptance**:
    - Smoke integration test ingests a fixture via the new loader and hits
      `GET /api/v1/vehicles/snapshots`, `/snapshots/latest`, and
      `/lookups/{table}` for each of the 13 lookup tables.
    - Each response validates against the same Pydantic schemas used by
      `data-ingestion-tp`'s REQ-10 tests (no new fields, no missing fields).
    - `/snapshots/latest` returns the snapshot ingested by the new loader
      with the correct `row_count` and `imported_at`.

### Performance + memory

- **REQ-PERF**: WHEN `stream_ingest` is run against the production-scale Jan
  2026 CSV (~2.4M rows / ~917 MB), THE SYSTEM SHALL complete in **≤15
  minutes** wall-time.
  - **Acceptance**:
    - The benchmark is executed using `/usr/bin/time -l` against a local
      Postgres equivalent to T12's environment; raw output is appended to
      `docs/specs/data-ingestion-tp-perf/notes.md`.
    - Wall-time measured end-to-end (CLI invocation → process exit, including
      index recreate) is `≤ 900s`.
    - **Escalation policy (locked 2026-04-26):**
      1. **wall-time `≤ 900s` (≤15 min):** REQ-PERF is met; ship.
      2. **wall-time `> 900s` and `≤ 1800s` (15–30 min, the "gap band"):**
         the implementer **MUST escalate to the orchestrator** with the
         raw `/usr/bin/time -l` output, the per-phase progress-log
         breakdown, and a one-paragraph summary of what dominates the
         remaining wall-time. The implementer **MUST NOT** silently
         accept the gap, and **MUST NOT** autonomously decide to push
         for further optimization. The orchestrator (with the user)
         decides between (a) accept the gap as good-enough and ship,
         (b) commission one more optimization round (e.g., parallel
         COPY workers, larger batch sizes, server-side parallelism),
         or (c) raise the budget officially via a spec amendment.
      3. **wall-time `> 1800s` (>30 min):** mandatory rework. The task
         is rejected and the implementer reopens the design before any
         further attempt.

- **REQ-MEM**: WHEN `stream_ingest` runs, THE SYSTEM SHALL hold peak RSS
  below 256 MB.
  - **Acceptance**:
    - `/usr/bin/time -l` `maximum resident set size` from the REQ-PERF run
      is `≤ 256 MB` (`268_435_456` bytes), recorded in `notes.md`.
    - A pre-flight test ingests a fixture CSV and asserts
      `resource.getrusage(RUSAGE_SELF).ru_maxrss` (after unit-normalizing
      darwin/linux) is `≤ 256 MB`. Test is skippable on CI environments
      where `getrusage` is unreliable, but MUST run on developer macOS.

### Operability

- **REQ-PROGRESS**: WHEN `stream_ingest` is running, THE SYSTEM SHALL emit
  human-readable progress at coarse intervals.
  - **Acceptance**:
    - A progress line is logged every 50,000 rows during the COPY-to-staging
      phase and once at end of each subsequent phase (`collision-count
      group-by`, `index drop`, `INSERT into target`, `index recreate`).
    - Format: `[snapshot YYYY-MM-DD] phase=<name> rows=N` (single line, no
      ANSI). Goes to the standard logger; default verbosity prints it.
    - The progress lines do not materially affect wall-time (smoke check:
      enabling/disabling them changes total wall-time by `< 1%` on the
      production-scale benchmark).

- **REQ-LEGACY**: WHEN this spec lands, THE SYSTEM SHALL retain the
  `data-ingestion-tp` loader as a named callable rather than delete it.
  - **Acceptance**:
    - The function previously named `stream_ingest` in
      `backend/app/modules/vehicles/services.py` is renamed
      `stream_ingest_legacy` and remains importable.
    - The new `COPY`-pipeline implementation ships as `stream_ingest` at
      the same import path so `cli.py` requires no signature change.
    - `stream_ingest_legacy` is exercised only by REQ-EQ's parallel-load
      test and is annotated with a docstring referencing this spec for its
      eventual removal.

- **REQ-ROLLBACK**: WHEN a regression is discovered post-deploy in
  `stream_ingest`, THE SYSTEM SHALL be rollback-able by a one-line edit.
  - **Acceptance**:
    - `notes.md` documents the rollback recipe: change
      `from app.modules.vehicles.services import stream_ingest` (or
      equivalent in `cli.py`) to alias the legacy function. No schema
      change, no migration, no data backfill required.
    - Rollback recipe is verified manually once during the spec's
      implementation (a smoke test that aliases legacy and re-runs the
      fixture ingest end-to-end).

## Non-goals

- Schema changes, new columns, new indexes, or modifications to existing
  index definitions. Schema is frozen.
- Read API changes (request shape, response shape, defaulting, sort/filter
  whitelists). API is frozen.
- Hash function changes (`compute_row_hash`, `compute_soft_identity_hash`).
  Frozen — changing them would invalidate existing `vehicle_snapshots` data.
- Alembic migration changes. None are written in this spec.
- Read-side caching (Redis for query results / dashboard stats). Out of
  scope; deferred to a future spec.
- Distributed / parallel-worker ingest (e.g., multiple Celery workers
  splitting the CSV). Overkill for a 2.4M-row quarterly cadence; defer.
- Frontend changes. None.
- Description backfill for lookup tables. Already deferred by
  `data-ingestion-tp`.

## Out-of-scope-but-recommended

- **Prototype task FIRST (`T01-prototype`).** Before committing to the
  full task list, the planner is **strongly recommended** to ship a
  ~50-line prototype that exercises the locked psycopg/SQLAlchemy
  interop path: open an async session, reach the underlying
  `AsyncConnection` via the documented escape hatch, run a tiny
  `COPY` (binary format, with at least one `bytea` column) into a
  throwaway temp table inside the same transaction as a SQLAlchemy
  `execute()`, then commit. If this prototype works as expected, the
  rest of the spec proceeds against the locked contract. If it fails
  (e.g., the async escape hatch is awkward, binary COPY of `bytea`
  misbehaves, or transaction-sharing is problematic), the
  implementer escalates to the orchestrator with concrete evidence
  before any further work — do not guess around the issue. This is a
  cheap insurance task; ship it.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16. The async
  `psycopg.copy()` API is the bulk-loading primitive.
- **Module shape**: All changes confined to
  `backend/app/modules/vehicles/services.py`, `backend/app/modules/vehicles/cli.py`,
  and `backend/tests/vehicles/`. No new modules.
- **Boundary**: Backend-only. Frontend, ADRs, and other modules untouched.
- **Performance**: REQ-PERF (`≤15 min`) + REQ-MEM (`≤256 MB`).
- **Idempotency**: REQ-IDEM preserves the `data-ingestion-tp` REQ-4
  contract.
- **Behavioral compat**: REQ-EQ (parallel-load row-equality) is the
  load-bearing test of the refactor.
- **Migration safety**: zero migrations introduced; the existing
  HUMAN-GATED migration policy is unchanged.
- **Gate**: `make check-backend` (ruff + ruff format --check + mypy +
  vulture + deptry + pytest) MUST be green before any task in `tasks.md`
  flips to ✅ (per CLAUDE.md autonomous-loop policy).

## Open questions

All resolved 2026-04-26. (Index drop scope, staging-table column shape,
psycopg/SQLAlchemy async interop path, and REQ-PERF escalation
threshold are now locked into REQ-INDEX, REQ-COPY, and REQ-PERF
respectively. See change log.)

## References

- `docs/specs/data-ingestion-tp/spec.md` — predecessor (frozen schema +
  contract this spec preserves)
- `docs/specs/data-ingestion-tp/notes.md` § "T12 notes" — benchmark
  evidence + root-cause analysis that motivates this spec
- `backend/app/modules/vehicles/services.py` — current `stream_ingest`
  (becomes `stream_ingest_legacy`); `apply_collision_count_pass`
  (preserved as REQ-VERIFY-OPT helper); `INDEX_DDL` candidate location
- `backend/app/modules/vehicles/cli.py` — CLI entrypoint that gains the
  `--verify` flag (REQ-VERIFY-OPT)
- `docs/scope.md` — contract scope (frozen)
- `docs/findings.md` — frozen 69-column schema
- `docs/decisions/0001-*.md`, `0003-*.md`, `0005-*.md` — stack +
  module-shape ADRs

## Change log

- 2026-04-25 — initial draft. 11 REQs (REQ-COPY, REQ-INDEX,
  REQ-VERIFY-OPT, REQ-EQ, REQ-IDEM, REQ-API-COMPAT, REQ-PERF, REQ-MEM,
  REQ-PROGRESS, REQ-LEGACY, REQ-ROLLBACK). 4 open questions (index
  drop scope; staging shape; `psycopg.copy()` async interop;
  REQ-PERF escalation threshold). Background documents 7 frozen
  invariants and the 3 pre-resolved mitigations from T12.
- 2026-04-26 — refine: folded all 4 open questions into the locked
  contract per orchestrator resolutions. (1) REQ-INDEX now mandates
  drop+recreate of all 8 secondary indexes (7 dashboard + the
  `(soft_identity_hash, snapshot_date)` composite from
  `data-ingestion-tp` T06); REQ-VERIFY-OPT verification runs after
  index recreation so the legacy verifier still has its index. (2)
  REQ-COPY locks the staging-table column shape to a typed match of
  `vehicle_snapshots` (no all-`text` cast variant) and notes binary
  COPY format as the preferred wire format for `bytea` hashes (text
  hex-encoded acceptable as fallback) — flagged as a planner-time
  technical decision in design.md. (3) REQ-COPY locks the
  psycopg/SQLAlchemy async-session escape-hatch path
  (`session.connection().get_raw_connection()` style; mirror
  `app.modules.auth` if it already does this) with the
  `async with cur.copy(...) as copy` invocation pattern, and the
  COPY runs in the same transaction as the GROUP BY UPDATE and the
  INSERT. (4) REQ-PERF gains a numbered escalation policy: ≤15 min
  ships; 15–30 min triggers a mandatory escalation to the
  orchestrator (NOT an autonomous implementer decision); >30 min is
  mandatory rework. New "Out-of-scope-but-recommended" section
  surfaces a `T01-prototype` task strongly recommended for the
  planner — a ~50-line interop check before locking the full task
  list. REQ count unchanged at 11. Open questions section now empty.
