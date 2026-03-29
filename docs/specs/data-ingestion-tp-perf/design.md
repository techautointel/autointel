# Design: TP Vehicle-Registry Ingest — Write-Path Performance

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Replace `data-ingestion-tp`'s row-by-row `INSERT ... ON CONFLICT` pipeline
inside `app.modules.vehicles.services.stream_ingest` with a three-phase
COPY-into-staging pipeline. The new function ships at the same import
path; the original is renamed to `stream_ingest_legacy` and kept in tree
to back the load-bearing REQ-EQ parallel-load equivalence test and the
one-line REQ-ROLLBACK recipe. **Schema, hashes, derived columns, read
API, migrations, and lookup-FK auto-discovery are FROZEN — this is a
pure write-path refactor.**

The three locked mitigations from spec §"Three mitigations":

1. **M1 — staging via async psycopg `COPY`.** An `UNLOGGED ON COMMIT
   DROP` typed-match staging table (one-to-one column shape with
   `vehicle_snapshots`, including `bytea` for the two SHA-256 hash
   columns) is created at the start of the run. Rows stream from the
   CSV into staging via `psycopg.AsyncConnection.cursor().copy(...)`
   in binary format; lookup-FK codes are resolved per row in Python
   using the existing `get_or_create_lookup` cache.
2. **M2 — collision-count via SQL `GROUP BY` on staging.** After COPY,
   one `UPDATE temp_vehicle_staging SET soft_identity_collision_count
   = sub.cnt FROM (SELECT … GROUP BY soft_identity_hash) sub …`
   correlates and writes the per-hash count. The `INSERT INTO
   vehicle_snapshots SELECT … FROM staging ON CONFLICT DO NOTHING`
   then lands rows with the column already correct. The legacy
   `apply_collision_count_pass` is preserved as the REQ-VERIFY-OPT
   verifier ONLY — no longer called by production ingest.
3. **M3 — index drop+recreate around the staging→target INSERT.** All
   8 secondary indexes (declared on `VehicleSnapshot.__table_args__`)
   are dropped before the INSERT and recreated in a `finally` block
   afterwards. The PK index `(snapshot_date, row_hash)` is NOT dropped
   (required for `ON CONFLICT`). A single `INDEX_DDL` constant in
   `services.py` is the single source of truth for both the drop and
   recreate steps so they cannot drift.

### Critical technical decision: psycopg vs asyncpg interop

The production engine in `app.core.db` uses the **`postgresql+asyncpg`**
driver (`asyncpg`), while the spec mandates `psycopg.copy()` (the
psycopg3 async API). `psycopg[binary]>=3.1.13` IS in `pyproject.toml`
deps, but no production code currently imports `psycopg` and no module
uses `AsyncConnection.get_raw_connection()`. The spec's escape-hatch
note says "mirror `app.modules.auth` if it accesses the raw psycopg
connection; otherwise standardize on the documented SQLAlchemy
`AsyncConnection.get_raw_connection()` path" — **`app.modules.auth`
uses only high-level fastapi-users + `SQLAlchemyUserDatabase` APIs and
never reaches the raw driver**, so this design takes the
"otherwise" branch.

Because `session.connection().get_raw_connection()` on an asyncpg-backed
session returns an `asyncpg.Connection` (NOT a `psycopg.AsyncConnection`),
the psycopg COPY API cannot be used through the production engine
session. The implementation strategy is therefore:

- **Open a dedicated `psycopg.AsyncConnection` for the COPY phase**, using
  the same Postgres DSN as the SQLAlchemy engine but with the `psycopg`
  scheme. The COPY runs inside that psycopg connection's transaction;
  the GROUP BY UPDATE and the staging→target INSERT also run on that
  same psycopg connection so they share the same transaction (REQ-COPY
  acceptance: "COPY runs inside the same transaction as the GROUP BY
  UPDATE and the final INSERT"). The SQLAlchemy `AsyncSession` is used
  ONLY for: (a) `get_or_create_lookup` upserts BEFORE the COPY phase,
  (b) `import_log` row-write at start and finalize, and (c) the optional
  `--verify` re-run of `apply_collision_count_pass` AFTER the psycopg
  txn commits and indexes are recreated.
- **Lookup-FK upserts run on the SQLAlchemy session BEFORE COPY starts,**
  cached in a per-run dict. This means lookup rows are committed
  (or at least visible) before the COPY transaction begins. The
  staging→target INSERT references already-committed lookup IDs, so
  the cross-connection visibility is correct as long as the lookup
  upserts commit before the psycopg transaction begins. (Alternative:
  use a `READ COMMITTED` isolation; design picks "commit first" for
  simplicity — failures during COPY leave behind harmless lookup rows
  with no `vehicle_snapshots` references, which is the same forensic
  failure mode the legacy loader has today.)
- **T01 prototype gates this entire decision.** If the prototype shows
  binary COPY of `bytea` works and same-transaction guarantees hold,
  ship as designed. If it fails, the implementer escalates with
  evidence; fallback options (in order) are: text-format COPY with
  `\x...` hex literals for `bytea`; switching the production engine
  to `psycopg` (a much bigger change requiring an ADR, NOT in scope);
  or sync-driver COPY in a thread pool.

The user-facing contract is unchanged: `stream_ingest(session,
csv_path=..., snapshot_date=...)` with the same `ImportLogResult`
return shape and the same CLI command. The SQLAlchemy `AsyncSession`
parameter remains the public API; the psycopg connection is opened
internally inside `stream_ingest` from the same DSN.

### COPY format: binary preferred, text-hex fallback

Per REQ-COPY, **binary** is the preferred wire format (zero hex-encode
overhead for the two 32-byte `bytea` SHA-256 hash columns). psycopg's
async API supports `copy.write_row(tuple_of_values)` with the
`COPY ... WITH (FORMAT BINARY)` directive, which handles `bytes`
values directly. If T01-prototype reveals binary issues (e.g. type
oid resolution surprises with our typed-match shape), fallback is text
format with `\x...`-prefixed hex strings for `bytea` and standard text
encoding for everything else; the typed-match staging shape stays
identical either way.

## Architecture

```mermaid
flowchart LR
    A["CLI: ingest --csv X --snapshot-date Y --verify?"] --> B["stream_ingest(session, csv, date)"]
    B --> C["INSERT import_log status=running"]
    C --> D["Open psycopg.AsyncConnection"]
    D --> E["CREATE UNLOGGED temp_vehicle_staging<br/>(typed-match, ON COMMIT DROP)"]
    E --> F["For each CSV row:<br/>resolve lookup FKs (cached)<br/>compute hashes + derived cols<br/>copy.write_row(...)"]
    F --> G["UPDATE staging SET<br/>soft_identity_collision_count = GROUP BY count"]
    G --> H["DROP 8 secondary indexes"]
    H --> I["INSERT INTO vehicle_snapshots<br/>SELECT * FROM staging<br/>ON CONFLICT DO NOTHING"]
    I --> J["RECREATE 8 indexes (finally block)"]
    J --> K["COMMIT psycopg txn<br/>(staging auto-drops)"]
    K --> L["UPDATE import_log status=succeeded"]
    L --> M{"--verify?"}
    M -->|yes| N["apply_collision_count_pass<br/>assert rows-affected == 0"]
    M -->|no| O["return ImportLogResult"]
    N --> O
    O --> P[("vehicle_snapshots<br/>+ import_log")]
```

## File plan

All changes confined to the `vehicles` bounded-context per spec
§"Constraints — Module shape". No new modules, no migrations, no
ADRs.

### Create

- `backend/tests/vehicles/test_perf_prototype.py` — T01 prototype harness
  exercising psycopg async COPY + bytea round-trip. Deleted at the end
  of T01 (or kept as a regression test; final-task TBD by implementer).
- `backend/scripts/poc_copy.py` — T01 prototype script (~50 lines).
  Same lifecycle as above.
- `backend/tests/vehicles/test_stream_ingest_perf.py` — covers REQ-COPY,
  REQ-INDEX, REQ-EQ, REQ-IDEM, REQ-VERIFY-OPT, REQ-PROGRESS,
  REQ-API-COMPAT smoke. Multiple test functions per REQ.
- `backend/tests/vehicles/test_stream_ingest_perf_mem.py` — REQ-MEM
  in-process check via `resource.getrusage`. Skippable on CI.
- `docs/specs/data-ingestion-tp-perf/notes.md` — implementer notebook;
  will hold T12 benchmark output + REQ-ROLLBACK recipe verification +
  any escalations from T01 / T12.

### Modify

- `backend/app/modules/vehicles/services.py` — the load-bearing change:
  - **rename** `stream_ingest` → `stream_ingest_legacy` (REQ-LEGACY)
  - **add** new `stream_ingest` implementing the COPY pipeline
    (REQ-COPY, REQ-INDEX, REQ-PROGRESS, REQ-IDEM)
  - **add** `INDEX_DDL` constant — single source of truth for the 8
    secondary indexes' `CREATE INDEX` statements (REQ-INDEX)
  - **add** private helpers as needed:
    `_create_staging_table(...)`, `_copy_rows_to_staging(...)`,
    `_apply_collision_count_to_staging(...)`,
    `_insert_staging_into_target(...)`, `_drop_indexes(...)`,
    `_recreate_indexes(...)`, `_log_progress(...)`
  - **preserve** `apply_collision_count_pass` unchanged (REQ-VERIFY-OPT
    helper, no longer called by production)
  - **preserve** all pure helpers (`compute_*`, `parse_*`,
    `get_or_create_lookup`, `_build_row_dict`, `LOOKUP_FIELD_MAP`,
    `_INT_COLUMNS`, `_FLOAT_COLUMNS`, `_DATE_COLUMNS`,
    `_STRING_COLUMNS`)
- `backend/app/modules/vehicles/cli.py` — add `--verify` flag
  (REQ-VERIFY-OPT). Pass through to `stream_ingest` with `verify=True`
  kwarg. No other changes; the new `stream_ingest` function name keeps
  the import line untouched.
- `backend/tests/vehicles/test_cli.py` — extend existing CLI tests for
  the `--verify` flag presence (NOT a behavioral test of the verify
  mechanic — that lives in `test_stream_ingest_perf.py`).
- `docs/specs/data-ingestion-tp-perf/notes.md` — created above; updated
  per task throughout.
- `docs/specs/data-ingestion-tp-perf/tasks.md` — task status flips to
  ✅ as work completes.

### NOT modified (frozen)

- `backend/app/modules/vehicles/models.py` — schema is frozen.
- `backend/alembic/versions/*` — no new migration. The existing
  `vehicle_snapshots` schema (incl. all 8 indexes) is the schema of
  record.
- `backend/app/modules/vehicles/routes.py`, `schemas.py` — read API
  is frozen.
- `backend/app/modules/auth/*` — referenced ONLY for the negative
  finding ("auth does not access raw psycopg") that drove the design
  decision above.

## Data model

**No model changes.** The staging table `temp_vehicle_staging` is
created via raw SQL (NOT via SQLAlchemy ORM) so it never enters
`Base.metadata`. Its column shape is a typed match of
`vehicle_snapshots`:

| Source | DDL column type |
|---|---|
| 22 strings | `text` |
| 24 BigInts (`_INT_COLUMNS`) | `bigint` |
| 6 Floats (`_FLOAT_COLUMNS`) | `double precision` |
| 4 Dates (`_DATE_COLUMNS`) | `date` |
| 13 lookup FKs | `integer` |
| `vehicle_age_years`, `years_on_lt_roads` | `integer` |
| `imported_as_used` | `boolean` |
| `soft_identity_hash`, `row_hash` | `bytea` |
| `is_anonymized` | `boolean` |
| `soft_identity_collision_count` | `integer` (NULL until GROUP BY phase) |
| `snapshot_date` | `date` |

`UNLOGGED` (no WAL) + `ON COMMIT DROP` (auto-cleanup, no orphan tables
on crash). No PK, no indexes — pure throughput.

## API contract

**Unchanged.** REQ-API-COMPAT smoke test asserts response shapes from
`GET /api/v1/vehicles/snapshots`, `/snapshots/latest`,
`/lookups/{table}` are byte-identical between legacy and new
loaders.

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/snapshots` | (paginated query) | `Page[SnapshotSummary]` | open |
| GET | `/api/v1/vehicles/snapshots/latest` | — | `LatestSnapshotPointer \| 404` | open |
| GET | `/api/v1/vehicles/lookups/{table}` | (paginated query) | `Page[LookupRow] \| 404` | open |

CLI gains one new flag:

| Flag | Default | Effect |
|---|---|---|
| `--verify` | off | After ingest commits + indexes recreate, runs `apply_collision_count_pass` and asserts 0 rows affected. On non-zero, raises `RuntimeError`, marks `import_log` as `failed`, exits non-zero. |

OpenAPI delta: none. Frontend client regen unnecessary (no API changes).

## Test strategy

### Unit tests

- The pure helpers (`compute_*`, `parse_*`, `_build_row_dict`) are
  already covered by `data-ingestion-tp` T03/T04. **No new unit tests
  needed** — REQ-EQ + REQ-API-COMPAT cover end-to-end behavioural
  equivalence at higher granularity.

### Integration tests (testcontainer-backed Postgres 16)

Run via `cd backend && uv run pytest backend/tests/vehicles/`.

- **T01 prototype** (`test_perf_prototype.py`) — opens an async session,
  reaches a psycopg connection, runs binary COPY of one row with a
  bytea column into a temp table inside a SQLAlchemy-visible
  transaction, asserts the row round-trips. **GATE for T02+.**
- **REQ-COPY happy path** — ingests a 50-row fixture; asserts row
  count, sample row contents (incl. bytea hash columns), all 13
  lookup tables populated.
- **REQ-COPY collision-count** — fixture with deterministic collision
  groups (e.g. 3 rows sharing one `soft_identity_hash`, 2 rows sharing
  another); asserts post-ingest counts match.
- **REQ-COPY staging cleanup** — asserts `temp_vehicle_staging` does
  NOT exist after the ingest commits (ON COMMIT DROP semantics).
- **REQ-INDEX** — pre-creates `vehicle_snapshots` with all 8 indexes
  populated for a different `snapshot_date`; runs the new ingest;
  asserts (a) all 8 indexes are present in `pg_indexes` after
  completion, (b) PK was never dropped, (c) the indexes contain the
  newly-loaded rows (smoke: an indexed query returns expected rows).
- **REQ-EQ parallel-load equivalence (CRITICAL)** — runs
  `stream_ingest_legacy` against fixture at `2026-01-01`; runs
  `stream_ingest` against the same fixture at `2026-04-01`; joins on
  `row_hash`; asserts every column is byte-equal across the two
  snapshots. Asserts lookup tables have identical `code` sets.
  Asserts `import_log.row_count_loaded` matches actual
  `vehicle_snapshots` row counts for both dates. **This is the
  load-bearing correctness canary; runs early (T08), not late.**
- **REQ-IDEM** — runs `stream_ingest` twice on same `(date, csv)`;
  asserts second run is a no-op (`row_count_loaded=0`,
  `row_count_skipped=row_count_in`, no exception, exit 0,
  `vehicle_snapshots` row count unchanged).
- **REQ-VERIFY-OPT happy path** — runs ingest with `verify=True`; the
  verifier asserts 0 rows affected (because the new pipeline already
  set the column correctly).
- **REQ-VERIFY-OPT failure path** — synthesizes a corrupt state
  (manually wrong `soft_identity_collision_count` on a row), then
  runs the legacy verifier directly; asserts it returns the expected
  non-zero count + asserts the wrapper raises `RuntimeError` and
  marks `import_log` as `failed`.
- **REQ-PROGRESS** — feeds a 150,001-row fixture (3 progress
  thresholds), captures `vehicles.ingest` logger output via `caplog`,
  asserts ≥3 progress lines + one phase-end line per phase.
- **REQ-API-COMPAT smoke** — runs new ingest end-to-end, hits
  `/snapshots`, `/snapshots/latest`, `/lookups/{table}` for all 13
  tables, validates against the `data-ingestion-tp` Pydantic schemas.
- **REQ-MEM** — small fixture; in-process `resource.getrusage` check
  (the full benchmark covers this for real). Skippable on CI; MUST
  run on dev macOS.

### Benchmark / manual validation (T12)

- `/usr/bin/time -l cd backend && uv run python -m
  app.modules.vehicles.cli ingest --csv ...` against the 917 MB Jan
  2026 CSV. Wall-time + peak RSS pasted into `notes.md`.
  - **≤900s** → REQ-PERF met, ship.
  - **>900s and ≤1800s** → mandatory escalation per REQ-PERF policy
    (implementer MUST NOT autonomously decide; surface to orchestrator
    with phase-level breakdown).
  - **>1800s** → mandatory rework.

### REQ-ROLLBACK manual smoke

Documented in `notes.md`: change CLI's import line from `from
app.modules.vehicles.services import stream_ingest` (or wrap inline)
to alias `stream_ingest_legacy as stream_ingest`; re-run fixture
ingest end-to-end; assert success. Verified once during the loop.

### Frontend / E2E

**N/A.** Backend-only refactor; no frontend or browser-driven changes.

## Risks & rollback

- **Risk: psycopg/SQLAlchemy/asyncpg interop** (HIGHEST).
  - **Mitigation**: T01 prototype gates everything. If RED, escalate
    with evidence — DO NOT proceed to T02+.
  - **Fallback**: text-format COPY with hex-encoded `bytea`; or a
    dedicated psycopg connection opened inside `stream_ingest` from
    the SQLAlchemy DSN (this design's primary plan).

- **Risk: REQ-EQ divergence — silent behavioural drift between
  legacy and new loaders**.
  - **Mitigation**: REQ-EQ runs at T08 (NOT T13), so any drift
    surfaces before downstream tasks accumulate.
  - **Mitigation**: hashes / derived columns / lookup FKs / parsing
    logic all use the existing pure helpers (`compute_row_hash`,
    `compute_soft_identity_hash`, `compute_derived_columns`,
    `parse_*`, `get_or_create_lookup`) — no rewriting.

- **Risk: idempotency regression on second run**.
  - **Mitigation**: explicit T-numbered REQ-IDEM test; relies on the
    same `ON CONFLICT (snapshot_date, row_hash) DO NOTHING` clause
    in the staging→target INSERT.

- **Risk: index-drop / index-recreate divergence (drift between
  drop list and recreate list)**.
  - **Mitigation**: single `INDEX_DDL` constant in `services.py`;
    `_drop_indexes` and `_recreate_indexes` BOTH read from it.
    REQ-INDEX test asserts the exact 8-index set is restored.

- **Risk: failure mid-pipeline leaves table without indexes**.
  - **Mitigation**: index recreation runs in a `finally` block
    around the staging→target INSERT. If COPY itself fails before
    indexes are dropped, no recreation needed (no-op).

- **Risk: cross-connection FK visibility (lookup IDs upserted on
  SQLAlchemy session, referenced from psycopg COPY)**.
  - **Mitigation**: design commits lookup-FK upserts BEFORE opening
    the psycopg COPY transaction. Failure modes documented; same
    forensic profile as legacy loader's lookup auto-creation today.

- **Risk: memory ceiling (256 MB) breached by per-row Python state**.
  - **Mitigation**: COPY streams row-by-row; the `lookup_cache` dict
    is bounded (~hundreds of distinct codes); the GROUP BY runs
    server-side so Python never holds the hash counts. Spec
    estimates ~110 MB baseline. T12 + REQ-MEM test verify.

- **Risk: REQ-PERF ceiling (15 min) missed; gap-band silent
  acceptance**.
  - **Mitigation**: T12's task description carries the locked
    3-tier escalation policy verbatim. Implementer MUST NOT
    autonomously decide in the gap band.

- **Rollback story (REQ-ROLLBACK)**: legacy loader stays in tree
  as `stream_ingest_legacy`. One-line CLI edit aliases legacy back
  in. No schema changes, no migration rollback, no data backfill.
  Manually verified once during this spec's implementation; recipe
  documented in `notes.md`.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/data-ingestion-tp/spec.md` — predecessor; ships the
  schema + hash composition + read API + legacy loader this spec
  optimizes. ALL of `data-ingestion-tp`'s tasks (T01..T13) must be
  ✅ before this spec begins.

## Decisions recorded

No new ADRs needed — all architectural choices stay within the
existing stack (`postgresql+asyncpg` for the engine; `psycopg[binary]`
already a declared dep; modular-monolith module shape unchanged;
gate is `make check-backend` per ADR-0006).

If T01 prototype fails AND the chosen fallback requires changing the
production engine driver, an ADR IS required and the implementer
MUST escalate before proceeding.
