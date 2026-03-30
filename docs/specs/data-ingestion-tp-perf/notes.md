# Notes — TP Vehicle-Registry Ingest: Write-Path Performance

> Implementer notebook for the `data-ingestion-tp-perf` spec.
> One section per task. The T01 outcome is load-bearing for the
> rest of the spec — all subsequent tasks gate on it.

---

## T01 notes

### T01 OK — psycopg async binary COPY of bytea works against the testcontainer

**Verdict: GREEN. T02..T13 unblocked.**

The locked design.md §"Critical technical decision" — opening a dedicated
`psycopg.AsyncConnection` from the same DSN as the SQLAlchemy `+asyncpg`
engine, running the COPY phase inside that psycopg connection's
transaction, and orchestrating SQLAlchemy-side work (lookup-FK upserts,
`import_log` writes, the optional verifier) on the regular session —
works exactly as designed. Both two side-channel connections coexist on
the same testcontainer Postgres without interference, and the
`bytea` payload round-trips byte-identically through psycopg's binary
COPY API. `ON COMMIT DROP` semantics on the temp table fire on commit
as expected, and the temp table is only visible inside the psycopg
connection's transaction (the SQLAlchemy session sees its own
`pg_temp` namespace).

#### DSN-extraction pattern that worked

```python
def _psycopg_dsn_from_sqlalchemy_url(url: str) -> str:
    for prefix in (
        "postgresql+asyncpg://",
        "postgresql+psycopg://",
        "postgresql+psycopg2://",
    ):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix) :]
    return url
```

The SQLAlchemy testcontainer URL is `postgresql+asyncpg://...`; psycopg's
`AsyncConnection.connect()` rejects any driver suffix in the scheme.
Stripping back to bare `postgresql://...` (preserving userinfo, host,
port, dbname, querystring) is enough — no special handling required.

#### Working psycopg async COPY incantation

```python
import psycopg

async with await psycopg.AsyncConnection.connect(psycopg_dsn) as conn:
    # autocommit defaults to False — DO NOT flip it on; ON COMMIT DROP
    # only fires inside a real transaction.
    async with conn.cursor() as cur:
        await cur.execute(
            "CREATE TEMP TABLE staging (id integer, payload bytea) "
            "ON COMMIT DROP"
        )
        async with cur.copy(
            "COPY staging (id, payload) FROM STDIN WITH (FORMAT BINARY)"
        ) as copy:
            copy.set_types(["int4", "bytea"])     # REQUIRED for binary
            await copy.write_row((1, b"\x00\x01"))  # tuple per row
    await conn.commit()  # ON COMMIT DROP fires here
```

#### Surprise / load-bearing finding: `copy.set_types()` is REQUIRED for binary COPY

A naive `await copy.write_row((1, payload))` without a prior
`copy.set_types([...])` call against a binary COPY raises:

```
psycopg.errors.ProtocolViolation: insufficient data left in message
CONTEXT:  COPY <table>, line 1, column id
```

In binary mode psycopg's adapter must know each column's Postgres type
to emit the correct length-prefixed wire bytes; without explicit OIDs
it falls back to a generic encoder that produces malformed binary
frames. Text COPY does not have this requirement (the server parses
text representations directly). For T05 the production loader MUST
call `copy.set_types([...])` with the staging table's column types
before streaming rows, in the same column order as the
`COPY ... (col1, col2, ...)` clause. Type names accepted:
`"int4"`, `"int8"`, `"float8"`, `"text"`, `"date"`, `"bool"`,
`"bytea"` — these match the staging table's typed-match column shape
in design.md §"Data model".

#### bytea round-trips byte-identically in binary COPY format

A 32-byte `bytes(range(32))` payload goes through `copy.write_row(...)`
→ libpq → Postgres → SELECT → psycopg → Python `bytes` and the
returned value compares equal to the original. Length is preserved
(`len(returned) == 32`). This validates the production plan to send
the SHA-256 `row_hash` and `soft_identity_hash` columns as raw
`bytes` through binary COPY without any hex-encode trip.

#### `ON COMMIT DROP` fires on commit (verified two ways)

After `await conn.commit()`:

1. `SELECT to_regclass('pg_temp._t01_copy_probe')` returns `NULL`.
2. `SELECT 1 FROM _t01_copy_probe` raises
   `psycopg.errors.UndefinedTable`.

`autocommit=False` (psycopg's default) is non-negotiable for this to
work — in autocommit mode every statement is its own implicit
transaction, which means the explicit `await conn.commit()` is a no-op
and the `ON COMMIT DROP` never fires. The test asserts
`psy_conn.autocommit is False` defensively to lock this in.

#### Same-txn semantics hold

The temp table is created INSIDE the psycopg connection's transaction
and lives in that connection's `pg_temp` namespace. It is invisible to
the SQLAlchemy session (which has its own `pg_temp`). After the
psycopg `COMMIT`, the table is gone. The SQLAlchemy session's prior
INSERT into a sentinel real table is unaffected by the side-channel
psycopg connection — the test re-reads the sentinel row after the
psycopg `async with` block exits and the value is unchanged.

#### Files

- `backend/tests/modules/vehicles/test_perf_prototype.py` — RETAINED as
  a regression check for the T05 binary-COPY contract. Two tests:
  `test_dsn_strip_translates_asyncpg_to_plain_postgresql` (pure helper)
  and `test_psycopg_async_binary_copy_bytea_roundtrip` (end-to-end
  testcontainer probe).
- `backend/scripts/poc_copy.py` — RETAINED as interactive harness for
  hands-on debugging against non-test databases (dev testcontainer,
  Cloud SQL replica, etc.) during T02..T13.

#### Test-path correction

The planner's tasks.md lists the boundary as
`backend/tests/vehicles/test_perf_prototype.py`. The repo's actual test
layout is `backend/tests/modules/vehicles/...` (per modular-monolith
ADR-0003). Test was created at the correct path
`backend/tests/modules/vehicles/test_perf_prototype.py`; this is the
same path-correction precedent the fleet-overview-dashboard
implementers used. No spec amendment needed — the boundary intent
(the `vehicles` test package) is preserved.

#### Gate

`make check-backend` green: ruff check + ruff format --check + mypy +
vulture + deptry + pytest. 679 passed, 1 skipped, 2 xfailed, 1 xpassed.

---

## T02 notes

### T02 OK — `stream_ingest` renamed to `stream_ingest_legacy`

**Verdict: GREEN, first attempt.** Pure mechanical rename; no behaviour
changes. The CLI continues to dispatch through the legacy loader. T03
will introduce the new `stream_ingest` symbol and re-wire the CLI to
dispatch to the new function.

#### Files touched

- `backend/app/modules/vehicles/services.py` — function definition
  renamed; docstring extended with the REQ-EQ / REQ-ROLLBACK rationale
  paragraph; `__all__` updated (legacy entry only — adding a bare
  `"stream_ingest"` to `__all__` now would cause `from x import *` to
  raise NameError, so the placeholder is a comment that T03 replaces).
- `backend/app/modules/vehicles/cli.py` — `stream_ingest` import call
  flipped to `stream_ingest_legacy`; module docstring + helper docstring
  updated to reflect the T02 → T03 transition.
- `backend/tests/modules/vehicles/test_cli_ingest.py` (39 occurrences)
- `backend/tests/modules/vehicles/test_collision_count.py` (18)
- `backend/tests/modules/vehicles/test_routes.py` (25)
- `backend/tests/modules/vehicles/test_stats.py` (13)
- `backend/tests/modules/vehicles/test_final_gate.py` (6)

Test function names like `test_stream_ingest_happy_path_loads_all_rows`
flipped to `test_stream_ingest_legacy_happy_path_loads_all_rows` — they
now describe legacy-loader behaviour. `ruff format` re-wrapped the few
call sites that crossed the 90-col limit.

#### Docstring/comment references LEFT unchanged

- `services.py` lines 20, 474, 606, 795 (docstring/comment refs to
  `stream_ingest` as the orchestrator concept).
- `models.py` line 410 (out of boundary; `ImportLog` lifecycle prose).
- `test_migration_file.py` line 154 (`stream_ingest` REQ-4 idempotency
  reference).
- `test_perf_prototype.py` line 86 ("the production loader uses this
  pattern in `stream_ingest`").

These all refer conceptually to the post-T03 production loader, which
will own the same docstring contracts. Renaming them now would create
forward-pointer bugs that T03 would have to revert.

#### Test-path correction (continued from T01)

tasks.md declares the T02 boundary as `backend/tests/vehicles/**/*.py`
but the modular-monolith layout (per ADR-0003) puts the tests at
`backend/tests/modules/vehicles/`. Same correction the T01 implementer
made; no spec amendment needed.

#### Gate

`make check-backend` green: 679 passed, 1 skipped, 2 xfailed, 1 xpassed
(unchanged from the T01 baseline — no regressions).

---

## T03 notes

### T03 OK — `stream_ingest` skeleton + CLI wiring

**Verdict: GREEN, first attempt.** Stub function added, CLI re-wired to
dispatch through it by default, `--legacy` flag added as REQ-ROLLBACK
runtime escape hatch.

#### Files touched

- `backend/app/modules/vehicles/services.py` — added the new
  `stream_ingest` async function with the full signature
  (`session, *, csv_path, snapshot_date, batch_size, verify=False`).
  Body is a single `raise NotImplementedError(...)` whose message
  references T04..T08 + the legacy escape hatch. `__all__` now lists
  both `stream_ingest` and `stream_ingest_legacy` (replacing the
  T02 placeholder comment).
- `backend/app/modules/vehicles/cli.py` — added a `--legacy` Typer
  flag that switches the dispatcher between the new `stream_ingest`
  (default) and the legacy loader. The dispatch resolves the loader
  via `sys.modules[__name__]` attribute lookup so `patch.object` from
  the test suite swaps the function correctly. Imports are
  `# noqa: F401`-tagged for the same reason — ruff sees them as
  unused at the module top-level because they're only consumed via
  module attribute access.
- `backend/tests/modules/vehicles/test_stream_ingest_perf.py` — NEW
  file, 5 tests:
  1. `test_stream_ingest_skeleton_raises` (the T03 accept check) —
     calling the stub raises `NotImplementedError` with a useful
     message.
  2. `test_stream_ingest_skeleton_accepts_verify_kwarg` — kwarg shape
     is locked even though the verify behaviour lands in T08.
  3. `test_cli_default_dispatches_to_stream_ingest` — CLI without
     `--legacy` calls the new stub (and exits non-zero because it
     raises).
  4. `test_cli_legacy_flag_dispatches_to_stream_ingest_legacy` — CLI
     with `--legacy` calls the legacy loader (and exits 0).
  5. `test_services_all_exposes_stream_ingest_and_legacy` — both names
     are in `services.__all__`.
- `backend/tests/modules/vehicles/test_cli_ingest.py` — one-line
  amendment to `test_cli_ingest_via_runner_succeeds` (the existing
  end-to-end CLI test): added `--legacy` to the argv list. Without
  this, the CLI default now hits the new stub which raises
  `NotImplementedError` and the test fails. The test is explicitly
  exercising the legacy loader path through the CLI; `--legacy` is
  the correct opt-in. After T08 the `--legacy` qualifier can be
  dropped and the CLI default will work again.

#### Boundary expansion (path-correction precedent, continued)

The planner's tasks.md declares the T03 boundary as
`backend/tests/vehicles/test_stream_ingest_perf.py` (singular new
test file). I touched `test_cli_ingest.py` as well — same path
correction the T01/T02 implementers documented (the modular-monolith
layout puts tests at `backend/tests/modules/vehicles/...`), and the
specific test that needed amending exercises the CLI's legacy path,
which the T03 CLI changes affect by definition. Without the
`--legacy` opt-in the existing test would fail and `make
check-backend` would be red. The amendment is one line (added the
`--legacy` argv entry); no other tests touched.

#### Surprises / decisions worth remembering

- **Module-attribute dispatch in CLI.** `unittest.mock.patch.object`
  on the CLI module replaces the function name in the module's
  `__dict__`, but a plain `stream_ingest(...)` call inside
  `_ingest_async` would have already bound to the original via the
  `from ... import` line. To make `patch.object(cli_module,
  "stream_ingest", ...)` actually work, the dispatcher resolves the
  loader through `sys.modules[__name__].stream_ingest` at call time.
  Documented here so T08 (which replaces `stream_ingest` with a
  real body) doesn't accidentally regress this behaviour.
- **Vulture flagged the `verify` kwarg.** Since the body raises
  before consuming the kwarg, vulture sees `verify` as unused at
  100 % confidence. Solved by binding all kwargs to `_` in a
  one-liner `_ = (session, csv_path, snapshot_date, batch_size,
  verify)` immediately before the `raise`. T08 will replace this
  with the actual consumption.
- **Ruff flagged the new imports as unused.** Because the dispatcher
  reaches the loaders via `sys.modules[__name__]` attribute lookup,
  the import line is the only textual reference ruff sees.
  `# noqa: F401` on the import block (with a comment explaining the
  lazy-lookup pattern) keeps the gate green.

#### Gate

`make check-backend` green: ruff check + ruff format --check + mypy
+ vulture + deptry + pytest.
**684 passed, 1 skipped, 2 xfailed, 1 xpassed** (679 baseline + 5
new tests = 684).

---

## T04 notes

### T04 OK — `_create_staging_table` helper + `INDEX_DDL` constant

**Verdict: GREEN, first attempt.** RED → GREEN cycle observed (the
five new tests `ImportError`-ed against the missing
`_create_staging_table` / `INDEX_DDL` symbols, then went green after
the helper + constant landed).

#### Files touched

- `backend/app/modules/vehicles/services.py` — added:
  - `INDEX_DDL: tuple[tuple[str, str], ...]` — 8 entries, one per
    secondary index on `VehicleSnapshot.__table_args__`. PK
    `pk_vehicle_snapshots` is INTENTIONALLY excluded (REQ-INDEX:
    PK must stay live across the index drop/recreate window so the
    staging→target INSERT's `ON CONFLICT (snapshot_date, row_hash)
    DO NOTHING` clause keeps working).
  - `_staging_columns_ddl()` — pure helper introspecting
    `VehicleSnapshot.__table__.columns` to produce the column-list
    DDL (`<name> <SQL type>` joined with commas, in declared
    order). Keeps the staging schema 1:1 with production with no
    risk of drift on a future model edit.
  - `_create_staging_table(psy_conn, snapshot_date)` — async,
    returns the sanitized table name
    `temp_vehicle_staging_YYYY_MM_DD`. Caller MUST be inside a
    psycopg transaction or `ON COMMIT DROP` is a no-op.
  - Two new imports: `from sqlalchemy.dialects import postgresql`
    (column-type compilation) and `import psycopg` under
    TYPE_CHECKING (helper accepts but never imports the runtime
    class).
- `backend/tests/modules/vehicles/test_stream_ingest_perf.py` — 5 new
  tests:
  1. `test_create_staging_table_happy_path` — name-shape contract +
     `pg_class.relpersistence` + 77-column count.
  2. `test_create_staging_table_on_commit_drop_fires` — staging
     table is gone after commit.
  3. `test_create_staging_table_column_types_match_vehicle_snapshot`
     — bytea / int / date / boolean / float / text mapping for all
     77 columns, cross-checked against the SQLAlchemy `compile()`
     output via an `information_schema → SQLAlchemy` vocabulary
     map.
  4. `test_create_staging_table_double_create_errors` — duplicate
     create raises `psycopg.errors.DuplicateTable` (helper is NOT
     `IF NOT EXISTS`-clever; that's a feature, not a bug — duplicate
     create signals a caller-side orchestration bug).
  5. `test_index_ddl_constant` — 8 entries, names match
     `__table_args__` 1:1, no PK, every DDL starts with
     `CREATE INDEX` and references `vehicle_snapshots`.

  Module-local copy of `_psycopg_dsn_from_sqlalchemy_url` (test-private)
  so the new tests don't cross-import a private symbol from
  `test_perf_prototype.py`. Same strip pattern, same three SQLAlchemy
  schemes (`+asyncpg`, `+psycopg`, `+psycopg2`).

#### Deviation: `UNLOGGED` → `TEMPORARY`

design.md §"Data model" describes the staging table as
`UNLOGGED ON COMMIT DROP`. Postgres rejects that combination —
`ERROR: ON COMMIT can only be used on temporary tables` (verified
locally via `docker exec autointel-db-1 psql ...`). The
implementation uses `CREATE TEMPORARY TABLE`, which is already not
WAL-logged (TEMP tables live in a session-local backend namespace
and skip WAL by definition). The user prompt's
`assert relpersistence='u'` was inverted: TEMPORARY tables read
`relpersistence='t'`, NOT `'u'`. The production design intent — "no
WAL, auto-cleanup on commit" — is fully realized by
`TEMPORARY ON COMMIT DROP`. Tests assert `relpersistence='t'`. This
matches the T01 prototype's working incantation
(`CREATE TEMP TABLE ... ON COMMIT DROP`).

T05+ helpers and the T08 orchestrator inherit this — they read the
sanitized name from the helper's return value and operate on the
same psycopg transaction.

#### Surprises / decisions worth remembering

- **The two-bytea SHA-256 columns survive the introspection round-trip.**
  `LargeBinary(32).compile(dialect=postgresql.dialect())` renders as
  `BYTEA` (NOT `BYTEA(32)` — Postgres doesn't have a length-restricted
  bytea type) and `information_schema.columns` reports it back as
  `bytea`. No type-mapping shenanigans needed for the staging→target
  INSERT in T07.
- **No FK constraints in staging.** The 13 lookup-FK columns stay
  `integer NULL` — the staging table is detached from the lookup
  tables. The lookup-FK upsert (running on the SQLAlchemy session
  BEFORE the COPY transaction begins) resolves codes to integer IDs
  in Python, so the staging holds already-resolved IDs. T05 will
  rely on this; the staging-side FK absence keeps the COPY path
  simple and the staging→target INSERT cast-free.
- **Sanitized name uses `_` not `-` in the date.** Postgres
  identifiers reject hyphens unless quoted. T05/T07 will splice the
  returned name into f-string SQL, so the `YYYY_MM_DD` shape avoids
  a quoting trap. The function returns the bare identifier — caller
  uses it verbatim.
- **`CREATE TABLE IF NOT EXISTS` deliberately omitted.** A duplicate
  create within the same psycopg transaction means the orchestrator
  invoked the helper twice — that's a bug worth surfacing loudly
  (`DuplicateTable` error). The test pins this contract so a future
  task doesn't accidentally silence the duplication.
- **Plain `CREATE INDEX` (NOT `CREATE INDEX CONCURRENTLY`) in
  `INDEX_DDL`.** The recreate phase runs inside the same
  transaction as the staging→target INSERT (per design.md "M3");
  CONCURRENTLY cannot run inside a transaction block. REQ-INDEX
  acknowledges plain `CREATE INDEX` is acceptable here because the
  brief exclusive-lock window is bounded by the recreate's runtime
  on a small, just-loaded slice.

#### Boundary

Stayed inside the declared T04 boundary
(`backend/app/modules/vehicles/services.py` and
`backend/tests/modules/vehicles/test_stream_ingest_perf.py` per the
modular-monolith path correction documented in T01/T02/T03 notes).
No other files touched; no migrations, no dependency changes.

#### Gate

`make check-backend` green: ruff check + ruff format --check + mypy
+ vulture + deptry + pytest.
**689 passed, 1 skipped, 2 xfailed, 1 xpassed** (684 baseline + 5
new tests = 689).
