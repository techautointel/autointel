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
