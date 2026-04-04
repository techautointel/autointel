# Review — TP Vehicle-Registry Ingest: Write-Path Performance

> One section per task. Reviewer is independent of implementer.

---

## T01 review — 2026-04-25T00:30Z

**Verdict**: ACCEPT

**Rationale**: All 7 prototype steps from tasks.md are exercised in
`backend/tests/modules/vehicles/test_perf_prototype.py`; the load-bearing
`copy.set_types([...])` finding is documented in notes.md as a clearly
labelled "Surprise / load-bearing finding" section with the exact
`ProtocolViolation` error string, ready for T05 to consume; the DSN-strip
helper has a separate pure-function unit test; the bytea round-trip is
asserted byte-exact (`payload_val == payload`) AND length-checked AND the
`bytes(...)` coercion defends against memoryview returns; ON COMMIT DROP
is verified two ways (`to_regclass` is NULL AND `UndefinedTable` is
raised); and targeted gates (pytest, ruff check, ruff format --check,
mypy on the production-eligible `scripts/poc_copy.py`) are all green. No
secrets, no SQL injection risk (only static DDL + parameterized SQLAlchemy
binds), no path traversal, no PII surface.

**Verification matrix**:

| Check | Evidence |
|---|---|
| Step 1: AsyncSession opens, SELECT 1 returns | test L120-121 |
| Step 2: SQLAlchemy `execute()` sentinel write+read | test L128-140 |
| Step 3: psycopg.AsyncConnection from stripped DSN | test L145-158, helper L48-73 |
| Step 4: TEMP / ON COMMIT DROP table with bytea | test L169-177 |
| Step 5: `cur.copy(...) as copy` + `await copy.write_row(...)` (BINARY) | test L194-198 |
| Step 6: bytea byte-identical round-trip | test L209-215 (== plus len 32) |
| Step 7: COMMIT + temp table gone | test L225-243 (regclass NULL + UndefinedTable) |
| `set_types` called BEFORE write_row | test L197 (L195-196 inline comment, L184-193 docstring) |
| `set_types` finding documented prominently | notes.md L68-88 |
| DSN-strip unit test | test L81-100 |
| pytest green | 2 passed in 2.15s |
| ruff check green | All checks passed |
| ruff format --check green | 2 files already formatted |
| mypy on poc_copy.py green | Success: no issues found |

**Notes on test_perf_prototype.py + mypy**: backend `pyproject.toml`
explicitly excludes `tests/` from the mypy gate (documented as deliberate
in the config). A targeted `mypy tests/modules/vehicles/test_perf_prototype.py`
run does emit one finding (L181, `cur.fetchone()` returns
`tuple[Any, ...] | None` — psycopg's typeshed conservatively types it
nullable; defensive in this prototype because the row immediately follows
a `SELECT ... IS NOT NULL` literal that always returns one row). This is
not a gate failure — it's a known-excluded surface. No action required.

**Observations**:

- The load-bearing `set_types` finding will need to be propagated into
  T05's docstring + a regression assertion when the production
  `_copy_rows_to_staging` is implemented; consider a parallel test that
  asserts the helper raises a clear error if called without
  `set_types`. (Out of scope for T01.)
- `backend/scripts/poc_copy.py` was retained as a debug harness. It is
  ruff-clean and mypy-clean. As long as `vulture`/`deptry` continue to
  ignore the `scripts/` tree (they do — `scripts/` is not configured as
  a vulture-watched path), this addition is gate-neutral. Worth a
  spot-check at T13 cleanup time.
- The boundary in tasks.md says
  `backend/tests/vehicles/test_perf_prototype.py` but the actual repo
  layout is `backend/tests/modules/vehicles/...` per ADR-0003. The
  implementer correctly followed the precedent set by previous specs
  (documented in notes.md § "Test-path correction"). The boundary intent
  was preserved.

---

## T02 review — 2026-04-25T00:45Z

**Verdict**: ACCEPT

**Rationale**: Pure mechanical rename: `stream_ingest` → `stream_ingest_legacy`
in `services.py` (function def + docstring extension matches the tasks.md
required wording verbatim) + `cli.py` import + call site + comment update;
all 32 import sites + 12 test function names in the 5 declared test files
flipped to the legacy form. `__all__` updated with the legacy entry +
comment placeholder for the future `stream_ingest` (correctly NOT a string
entry, since that would NameError on `from x import *`). Targeted vehicles
suite green (388 passed, 0 failed); ruff scoped check green; CLI `--help`
smoke unchanged. No secrets, no SQL injection (no SQL touched), no PII
surface (`is_anonymized` test path renamed only).

**Verification matrix**:

| Check | Evidence |
|---|---|
| Boundary respected | `git show 32750e3 --name-only` — 7 source/test files all within tasks.md boundary; tasks.md/notes.md status flips |
| Function rename in services.py | L822 `async def stream_ingest_legacy(` (only def matching) |
| Docstring extension matches tasks.md wording | services.py L828-836 (REQ-EQ + REQ-ROLLBACK rationale + scope-disclaimer) |
| `__all__` updated correctly | services.py L1308-1328 — `"stream_ingest_legacy"` present, comment placeholder for new `stream_ingest`, no string-only entry that would NameError |
| CLI dispatches to legacy | cli.py L47 import + L83 await call + L94 inline comment all `stream_ingest_legacy` |
| Test function names renamed | 12 `test_stream_ingest_legacy_*` defs in test_cli_ingest.py (zero `test_stream_ingest_*` non-legacy) |
| All 5 test files updated | test_cli_ingest, test_collision_count, test_routes, test_stats, test_final_gate — 32 import lines, all `stream_ingest_legacy` |
| No bare `stream_ingest` imports remain | `grep` project-wide: only docstring/comment refs in services.py L20/474/606/795 + models.py L410 + test_perf_prototype.py L86 + test_migration_file.py L154 — all forward-pointers to T03 (per implementer's notes, intentional) |
| CLI smoke unchanged | `uv run python -m app.modules.vehicles.cli --help` prints same Usage as pre-T02 |
| Scoped pytest green | `tests/modules/vehicles/ -v` → 388 passed in 28.70s |
| Full backend pytest green | 550 passed, 130 skipped, 2 xfailed, 1 xpassed (testcontainer skips local) |
| Scoped ruff check green | `ruff check app/modules/vehicles/{services,cli}.py` → All checks passed |
| Scoped ruff format --check green | 2 files already formatted |

**Observations**:

- The implementer's correction of the stale `backend/tests/vehicles/**/*.py`
  glob in tasks.md (actual layout is `backend/tests/modules/vehicles/` per
  ADR-0003 + T01 precedent) is documented clearly in notes.md § "Boundary
  surprise". Future task authors should mass-correct the remaining
  T03-T13 boundary entries to use the modular-monolith path before those
  tasks open — minor housekeeping, not a blocker for T02 acceptance.
- The `__all__` "placeholder is a comment, not a string" decision is
  correct and load-bearing: a bare `"stream_ingest"` string in `__all__`
  pointing at an undefined name would NameError on `from
  app.modules.vehicles.services import *`. The implementer caught this
  edge case proactively.
- T03 will need to: (1) add the new `stream_ingest` function, (2) replace
  the placeholder comment with the actual `"stream_ingest"` string in
  `__all__`, (3) re-wire the CLI import + call site back to the new name
  (legacy stays for REQ-EQ tests). All three are the symmetric undo of
  the T02 surface-area changes.

---

## T03 review

## T03 — 2026-04-25T22:50Z

**Verdict**: ACCEPT

**Rationale**: The new `stream_ingest` stub raises `NotImplementedError`
with a debugger-friendly message that references both T04+ and the
legacy escape hatch; its signature mirrors `stream_ingest_legacy`
(`session, *, csv_path, snapshot_date, batch_size=_DEFAULT_BATCH_SIZE`)
plus the new `verify=False` kwarg required by REQ-VERIFY-OPT, so a T08
swap will be drop-in. CLI is re-wired with a `--legacy` flag (a
runtime REQ-ROLLBACK escape hatch), and the `sys.modules[__name__]`
lazy-attribute dispatch pattern is documented in-code so
`unittest.mock.patch.object` can swap loaders at test time. All five
new tests + the amended legacy CLI smoke test pass (20/20), `ruff
check` and `mypy` are clean on the touched files, and `__all__`
correctly exposes both `stream_ingest` and `stream_ingest_legacy`.

| Check | Result |
|---|---|
| Boundary (6 files) | OK — all changes within declared boundary; the `test_cli_ingest.py` amendment is one substantive argv line (`"--legacy",`) plus reformat + docstring context |
| Stub raises `NotImplementedError` | OK — message mentions T04..T08 and `stream_ingest_legacy` |
| Signature parity with legacy | OK — same `session, *, csv_path, snapshot_date, batch_size` plus new `verify=False` (locked by REQ-VERIFY-OPT) |
| `__all__` exposes both | OK — `stream_ingest` + `stream_ingest_legacy` listed |
| CLI default → new stub | OK — `test_cli_default_dispatches_to_stream_ingest` green |
| CLI `--legacy` → legacy loader | OK — `test_cli_legacy_flag_dispatches_to_stream_ingest_legacy` green; full end-to-end legacy ingest smoke also green via `test_cli_ingest_via_runner_succeeds` |
| `sys.modules[__name__]` dispatch | OK — pattern documented in cli.py with an inline comment explaining why naive bound calls would bypass `patch.object` |
| Targeted pytest (5 new + 15 legacy CLI) | 20 passed in 7.90s |
| Targeted ruff check | OK |
| Targeted mypy | OK |
| `# noqa: F401` on lazy-imported loaders | OK — comment explains the lazy-attribute pattern; not blanket suppression |
| Vulture-driven `_ = (...)` kwarg-pin | OK — explicit one-liner with comment that T08 will replace it |

**Observations** (for ACCEPT):

- The `--legacy` flag is a clever realization of REQ-ROLLBACK as a
  runtime knob — the spec only requires the import-rename rollback
  recipe, but the runtime flag is strictly a superset and faster to
  exercise (the implementer documented this in cli.py's docstring
  and notes.md). Keep the import-rename recipe documented in
  notes.md per REQ-ROLLBACK regardless; the runtime flag is a
  bonus, not a substitute.
- The `batch_size` kwarg is preserved on the new function for
  signature symmetry but the docstring notes it will be unused for
  per-row chunking in the COPY pipeline (since `copy.write_row` is
  one-row-at-a-time). T10 (REQ-PROGRESS) could repurpose it for
  progress-log cadence, OR a future cleanup could drop it. Not a
  T03 concern — flagged here so T08 / T10 implementer remembers.
- After T08 lands the body, the amendments to
  `test_cli_ingest_via_runner_succeeds` (the `--legacy` argv entry)
  should be reverted so the test exercises the new default path
  again — the implementer documented this explicitly in the
  test's new docstring ("After T08, drop `--legacy` and the CLI
  default will work again"). Good forward-pointer hygiene.
- Boundary expansion to `test_cli_ingest.py` was correctly motivated
  (the existing CLI smoke test would go red without the `--legacy`
  opt-in once the CLI default flipped) and disclosed in notes.md.
  Same path-correction precedent as T01/T02. Acceptable.

---

## T04 review — 2026-04-27T01:00Z

**Verdict**: ACCEPT

**Rationale**: `_create_staging_table` materialises a typed-match staging table on a dedicated `psycopg.AsyncConnection` with the sanitized `temp_vehicle_staging_YYYY_MM_DD` name, returns it, and lets `ON COMMIT DROP` self-cleanup; the helper introspects `VehicleSnapshot.__table__.columns` so the staging schema cannot drift from production. The `INDEX_DDL` constant lists the 8 secondary indexes from `VehicleSnapshot.__table_args__` 1:1 (PK correctly excluded) — it's the single source of truth T07 will consume for drop+recreate. Five new tests cover name shape, ON COMMIT DROP firing, type-by-type column equality, double-create error, and the INDEX_DDL contract; all targeted gates green (10 pytest, ruff, mypy).

The TEMPORARY-vs-UNLOGGED design.md deviation is acceptable and well-motivated: Postgres rejects `CREATE UNLOGGED ... ON COMMIT DROP` (`ON COMMIT can only be used on temporary tables`), and TEMP tables already skip WAL by definition (per-session backend-local namespace), so the design intent of "no WAL + auto-cleanup on commit" is fully realized. The deviation is documented prominently in both the helper's docstring (lines 959-967 of `services.py`) and notes.md § "Deviation: `UNLOGGED` → `TEMPORARY`". The implementer also corrected the user prompt's inverted `relpersistence='u'` expectation to `'t'` and pinned it in the test.

**Verification matrix**:

| Check | Evidence |
|---|---|
| Boundary respected | `git show cd4e7b9 --name-only` — only `services.py`, `test_stream_ingest_perf.py`, `notes.md`, `tasks.md` |
| TEMP not UNLOGGED | `services.py` L984 uses `CREATE TEMPORARY TABLE`; no `UNLOGGED` in code (only in docstring referencing the design.md word) |
| Test asserts `relpersistence='t'` | test L320-323 (not `'u'`) |
| Deviation documented | notes.md § "Deviation: `UNLOGGED` → `TEMPORARY`" + `services.py` docstring L959-967 |
| Returns sanitized name | `services.py` L981-982 — `snapshot_date.strftime("%Y_%m_%d")` underscores not hyphens |
| Caller-tx contract documented | docstring L946-953 explicitly states `ON COMMIT DROP` is no-op without outer tx |
| Column shape from introspection | `_staging_columns_ddl` iterates `VehicleSnapshot.__table__.columns` and `compile(dialect=postgresql.dialect())` |
| ON COMMIT DROP fires post-commit | test 2 asserts `pg_class` lookup returns NULL after `psy_conn.commit()` |
| Column types match VehicleSnapshot | test 3 walks all 77 columns + cross-checks via SA `compile()` ↔ information_schema vocabulary map |
| INDEX_DDL has 8 entries | `len(INDEX_DDL) == 8` test assertion + DDL constant L863-907 |
| INDEX_DDL names match `__table_args__` | set-equality assertion against `{arg.name for arg in __table_args__ if isinstance(arg, Index)}` |
| PK absent from INDEX_DDL | explicit assertion `"pk_vehicle_snapshots" not in ddl_names` |
| Each entry has name + column list | DDL strings include both `<index_name>` and `(col, ...)` clause; spot-check confirms (e.g., `ix_vehicle_snapshots_soft_id_snap` references `(soft_identity_hash, snapshot_date)`) |
| Targeted pytest | 10 passed in 3.68s (5 pre-existing T01-T03 + 5 new T04 tests) |
| Targeted ruff check | All checks passed |
| Targeted mypy on services.py | Success: no issues found |
| SQL injection surface | f-string interpolation in `CREATE TEMPORARY TABLE` is safe — `table_name` is built from `strftime` output (no user input) and `column_ddl` is built from ORM column names + SA-rendered types (no user input). Documented inline at L981-983. |
| Secrets / PII | None introduced; no `Nuasmeninta` / `is_anonymized` paths touched in T04. |
| Path traversal | No file I/O introduced in T04. |
| Boundary respected | OK — only the four declared files; modular-monolith path correction (`backend/tests/modules/vehicles/`) consistent with T01/T02/T03 precedent. |

**Observations** (for ACCEPT):

- The plain-`CREATE INDEX` (NOT `CONCURRENTLY`) decision in `INDEX_DDL` is correctly motivated and documented inline — CONCURRENTLY cannot run inside a transaction block, and T07's recreate runs inside the same psycopg tx as the staging→target INSERT. REQ-INDEX explicitly accepts plain `CREATE INDEX`.
- The `_psycopg_dsn_from_sqlalchemy_url` helper is duplicated test-locally rather than imported from `test_perf_prototype.py`. Reasonable choice (avoids cross-test private-symbol coupling), but T05/T06/T07/T08 will continue duplicating this — consider promoting to a `tests/modules/vehicles/conftest.py` fixture before the duplication count grows. Not a T04 blocker.
- Unicode/quoting safety on the staging table name relies on `strftime("%Y_%m_%d")` producing only `[0-9_]` — true for any valid `date`, but if a future task ever lets a string flow into the helper as `snapshot_date`, the f-string interpolation would become a SQL-injection foothold. Type annotation pins this to `date`, mypy enforces it. Adequate.

---

## T05 review — 2026-04-25T01:30Z

**Verdict**: ACCEPT

**Rationale**: `_copy_rows_to_staging` correctly enforces the T01 load-bearing
contract (`copy.set_types([...])` is invoked BEFORE the first
`copy.write_row(...)` per services.py L1107 vs L1112). The
`_sqlalchemy_to_psycopg_type` mapper covers every documented type bucket
(BigInteger→int8, Integer→int4, Float→float8, LargeBinary→bytea, Date→date,
Boolean→bool, String/Text→text) with the load-bearing BigInteger-before-Integer
ordering pinned by a unit test. All 5 new tests pass alongside the 10 prior
tests in the suite (15/15 green); 403 vehicle-module tests remain green; ruff,
ruff format --check, mypy, and vulture all clean on the touched files.

| Verification | Evidence |
|---|---|
| `set_types` BEFORE `write_row` | services.py L1107 `copy.set_types(column_types)` precedes L1112 `await copy.write_row(tuple_value)` inside the same `cur.copy(copy_sql) as copy` block |
| BigInteger → int8 | `_sqlalchemy_to_psycopg_type` L1030-1031; pinned by `test_sqlalchemy_to_psycopg_type_mapping` for `gamybos_metai`, `nuosava_mase` |
| Integer → int4 | L1032-1033; pinned for `apskritis_id`, `vehicle_age_years`, `soft_identity_collision_count` |
| Float → float8 | L1034-1038; pinned for `galia_elektr` |
| LargeBinary → bytea | L1039-1040; pinned for `row_hash`, `soft_identity_hash` |
| Date → date | L1041-1042; pinned for `pirm_reg_data_lt`, `snapshot_date` |
| Boolean → bool | L1043-1044; pinned for `is_anonymized`, `imported_as_used` |
| String/Text → text | L1045-1048; pinned for `marke` |
| BigInteger checked before Integer | L1028-1031 comment + ordering; reverse would silently truncate the ~18M-kg `nuosava_mase` outliers |
| Bytea byte-identical round-trip | `test_copy_rows_to_staging_bytea_roundtrip` asserts `row_hash_back == row_hash_in` and `soft_back == soft_in` (byte-exact `bytes` equality, not length-only) for `bytes(range(32))` and `bytes(range(255, 223, -1))`; also asserts both lengths are 32 |
| NULL handling | `test_copy_rows_to_staging_null_handling` passes `None` for FK (`apskritis_id`), bigint (`gamybos_metai`), date (`pirm_reg_data_lt`), float (`galia_elektr`), text (`marke`); asserts `is None` (SQL NULL) for each — explicitly distinguishes from zero-length string / 0 / empty bytes per docstring |
| Empty stream — no error | `test_copy_rows_to_staging_empty_stream` passes empty `_aiter_from_list([])`; asserts `copied == 0` and `count(*) == 0`. Implementation handles cleanly via `async for` over empty iterator (zero iterations); `set_types` still runs but no rows written |
| Iterator pattern | `async for row in rows:` at L1108 (NOT plain `for`); type signature `AsyncIterator[dict[str, Any]]` at L1060; per-row state is `tuple_value` + `count` only — no batch list materialised |
| Targeted pytest | `tests/modules/vehicles/test_stream_ingest_perf.py`: 15 passed in 4.28s (5 pre-existing T01-T03 + 5 T04 + 5 new T05 tests) |
| Full vehicles test suite | 403 passed in 31.41s — no regressions |
| Targeted ruff check | All checks passed (services.py + test_stream_ingest_perf.py) |
| Targeted ruff format --check | 2 files already formatted |
| Targeted mypy on services.py | Success: no issues found in 1 source file |
| Vulture | Clean on services.py (min-confidence 80) |
| SQL injection surface | f-string interpolation at L1102 (`COPY {staging_table} ({column_list})`): `staging_table` comes from T04's `_create_staging_table` which sanitises the date via `strftime` (no user input); `column_list` is `", ".join(column_order)` where `column_order` is ORM column names from `VehicleSnapshot.__table__.columns` (no user input). Docstring inline-documents this at L1098-1100. |
| XSS / HTML reflection | N/A — no HTML/JSX paths introduced; bytes/dict round-trip stays in psycopg+Postgres |
| Secrets / PII | None introduced; the `is_anonymized` column is treated as a normal Boolean — no special handling needed at the COPY layer (per design.md the staging table is typed-match) |
| Path traversal | No file I/O introduced in T05 |
| Boundary respected | OK — only `services.py` + `test_stream_ingest_perf.py` (modular-monolith path correction consistent with T01/T02/T03/T04 precedent); `notes.md` and `tasks.md` are documentation/status updates per the implementer's contract |
| Scope discipline | No unrelated refactors; the new SQLAlchemy type imports (BigInteger, Boolean, Date, Float, Integer, LargeBinary, String, Text) are all consumed by `_sqlalchemy_to_psycopg_type`; AsyncIterator added to TYPE_CHECKING |
| Caller-contract documentation | Docstring at L1069-1093 spells out the T08 orchestrator's responsibilities (open txn, dict shape, integer FK IDs, bytes hashes, date objects) — sets up T08 cleanly |

**Observations** (for ACCEPT, no blocking action required):

- The `_aiter_from_list` test helper duplicates a small async-iterator
  shim — minor, but if T08 needs a similar helper, consider promoting to
  a `tests/modules/vehicles/conftest.py` fixture. Not a T05 issue.
- `_psycopg_dsn_from_sqlalchemy_url` continues being duplicated
  test-locally per the T04 review note — duplication count is now 3
  (T01, T04, T05). Promoting to a conftest fixture before T08 would be
  defensive; not a T05 blocker.
- The `# noqa: S608` markers in tests are correctly placed on the FIRST
  line of multi-line f-string SQL per the implementer's notes — no
  RUF100 (unused noqa) regressions observed.
- The helper does NOT explicitly handle the empty-stream case as a
  branch — it relies on the natural behaviour of `async for` over an
  empty iterator (zero iterations) plus the fact that `cur.copy(...)`
  closing on zero rows is well-formed for psycopg's binary COPY. The
  empty-stream test is the regression check for this. Adequate.

## T06 review

## T06 — 2026-04-26T22:06Z

**Verdict**: ACCEPT

**Rationale**: `_apply_collision_count_to_staging` is a single SQL
`UPDATE … FROM (SELECT … GROUP BY soft_identity_hash) sub WHERE …`
matching the spec REQ-COPY shape exactly, returns
`cur.rowcount`, and runs inside the caller's psycopg transaction with no
implicit `commit()`. All 6 new tests pass (including the canonical
`test_apply_collision_count_to_staging` node-id from tasks.md), the
broader `tests/modules/vehicles/test_stream_ingest_perf.py` suite is
21/21 green, full backend pytest run is 700 passed / 0 failed (matches
implementer's claimed baseline + 6), and `ruff` + `mypy` on the touched
files are clean. Legacy `apply_collision_count_pass` at
`services.py:778` is preserved verbatim for the T09 REQ-VERIFY-OPT
verifier.

**Security / scope checks**:
- The f-string `f"UPDATE {staging_table} ..."` interpolates a
  caller-passed identifier; `_create_staging_table` (services.py:992-993)
  derives `staging_table` from `snapshot_date.strftime("%Y_%m_%d")` on a
  typed `datetime.date`, so no user-controlled string can reach the SQL.
  The `S608` noqa is justified and documented in the docstring +
  notes.md.
- No raw user input touches SQL anywhere in the new helper.
- No secrets, no PII handling changes (anonymized rows are propagated
  by T05's COPY phase, untouched here).
- Boundary respected: only `services.py` + the perf test file changed
  (plus conventional `notes.md` + tasks.md status flip).

**Observations** (follow-ups, non-blocking):
- Helper name `_apply_collision_count_to_staging` matches tasks.md /
  spec verbatim. The user prompt's `_apply_staging_collision_counts`
  variant was correctly rejected; implementer documented this in
  notes.md under "Naming alignment".
- `cur.rowcount` returns N (every row) on non-empty staging because
  the join in the WHERE clause matches every row. Tests pin this with
  exact rowcount assertions per fixture (5, 5, 7, 6, 4, 0); a future
  drift to e.g. `WHERE soft_identity_collision_count IS NULL` (which
  would break idempotency) would surface as a rowcount mismatch.
  Good defensive coverage.
- The helper does NOT use `psycopg.sql.Identifier` for safe identifier
  quoting; the current sanitized-date provenance makes this safe, but
  if T08 ever extends `_create_staging_table` to accept user input,
  the helper would need to switch to `sql.SQL("UPDATE {} AS s …").format(sql.Identifier(staging_table))`
  — worth noting for any future refactor.

---

## T07 review — 2026-04-25T01:30Z

**Verdict**: ACCEPT

**Rationale**: The three new private helpers (`_drop_indexes`,
`_insert_staging_into_target`, `_recreate_indexes`) implement REQ-INDEX
exactly as specified — drop the 8 secondary indexes via `DROP INDEX IF
EXISTS`, INSERT-from-staging with `ON CONFLICT (snapshot_date, row_hash)
DO NOTHING`, recreate via `CREATE INDEX IF NOT EXISTS` — all using
`INDEX_DDL` as the single source of truth. All 7 new tests + 21 prior
tests pass (28/28); ruff and mypy clean on the touched files;
`make check-backend` green at 707 passed (700 baseline + 7).

**Verification of acceptance criteria** (tasks.md T07):

1. `_drop_indexes` semantics — VERIFIED
   - Drops the 8 secondary indexes (verified by
     `test_drop_indexes_removes_8_secondary_keeps_pk` — pre/post `pg_indexes`
     diff against `_SECONDARY_INDEX_NAMES` frozenset).
   - PK `pk_vehicle_snapshots` is NEVER dropped (it's not in `INDEX_DDL`;
     test asserts `"pk_vehicle_snapshots" in after`).
   - Uses `DROP INDEX IF EXISTS` (services.py:1226 — `await cur.execute(f"DROP
     INDEX IF EXISTS {name}")`); idempotency pinned by
     `test_drop_indexes_idempotent`.
   - Returns the canonical 8-name list in `INDEX_DDL` order.

2. `_insert_staging_into_target` semantics — VERIFIED
   - Issues `INSERT INTO vehicle_snapshots (col, ...) SELECT col, ... FROM
     <staging_table> ON CONFLICT (snapshot_date, row_hash) DO NOTHING`
     (services.py:1289-1293 — explicit column list rendered from
     `VehicleSnapshot.__table__.columns`, not `SELECT *`).
   - Returns rowcount inserted (excludes ON CONFLICT skips). Validated by
     `test_insert_staging_into_target_on_conflict_do_nothing`: first batch
     of 5 → returns 5, second batch with 3 colliding row_hashes + 2 new →
     returns 2; final state 7 rows; ON CONFLICT preserves the FIRST
     batch's payload (`marke="FIRST_0"` not `"DUPLICATE_0"`).

3. `_recreate_indexes` semantics — VERIFIED
   - Iterates `INDEX_DDL` and executes each `CREATE INDEX` after splicing
     in `IF NOT EXISTS` (services.py:1342-1346).
   - Returns the canonical 8-name list. Idempotency pinned by
     `test_recreate_indexes_idempotent` (calling on already-present indexes
     is a no-op, NOT an error).
   - **Confirmed: `IF NOT EXISTS` is spliced INSIDE the helper, NOT in
     `INDEX_DDL`.** `INDEX_DDL` (services.py:874-915) holds plain
     `CREATE INDEX <name> ON vehicle_snapshots ...` strings; the rewrite
     `ddl.replace("CREATE INDEX", "CREATE INDEX IF NOT EXISTS", 1)` happens
     at execution time. T04's `test_index_ddl_constant` (asserts
     `ddl.upper().startswith("CREATE INDEX")` and that `name in ddl`)
     continues to pass — the constant is unchanged.

4. Test coverage (7 new tests) — VERIFIED
   - `test_drop_indexes_removes_8_secondary_keeps_pk` — 8 secondary gone, PK kept.
   - `test_drop_indexes_idempotent` — second call no-ops.
   - `test_insert_staging_into_target_happy_path` — 5 staging rows in, 5 out.
   - `test_insert_staging_into_target_on_conflict_do_nothing` — REQ-IDEM
     contract: 3 colliders + 2 new → returns 2; original payload preserved.
   - `test_recreate_indexes_restores_8_secondary` — drop→recreate restores all 8.
   - `test_index_drop_insert_recreate` — combined drop→INSERT→recreate
     sequence on a non-empty table (different snapshot_date), with an
     indexed-query smoke check post-recreate.
   - `test_recreate_indexes_idempotent` — already-present indexes no-op.

5. try/finally test deferred to T08 — ACCEPTED
   - Implementer's notes explicitly punt the failure-mid-pipeline test to
     T08 because the orchestrator owns the pairing. The defense-in-depth
     `IF NOT EXISTS` rewrite in `_recreate_indexes` is the building block
     that makes the future `finally`-block pattern safe. T07's helpers are
     individually correct; the contract gap is appropriately scoped to T08.

6. Targeted gates clean — VERIFIED
   - `cd backend && uv run pytest tests/modules/vehicles/test_stream_ingest_perf.py -v`
     → 28 passed.
   - `cd backend && uv run ruff check ...` on the two touched files → clean.
   - `cd backend && uv run mypy app/modules/vehicles/services.py` → success.
   - `make check-backend` → 707 passed, 1 skipped, 2 xfailed, 1 xpassed
     (700 baseline + 7 new = 707, no regressions).

**Security / scope checks**:
- All three SQL strings use identifiers from a hard-coded module constant
  (`INDEX_DDL`) or from `_create_staging_table`'s sanitized return value
  (`temp_vehicle_staging_YYYY_MM_DD` from a typed `datetime.date.strftime`).
  No user-controlled string can reach the SQL. The single S608 noqa on
  `_insert_staging_into_target` is justified by ORM-derived column names
  + sanitized identifier.
- No raw user input in any of the three helpers.
- No secrets, no PII handling changes (the `Nuasmeninta` anonymized rows
  are plumbed through verbatim — `is_anonymized` boolean + per-column
  NULLs preserved by upstream T05 COPY phase, which T07 doesn't touch).
- Boundary respected: `services.py` + `test_stream_ingest_perf.py` only
  (plus conventional `notes.md` and tasks.md status flip).

**Observations** (follow-ups, non-blocking):
- The three helpers all f-string-splice an identifier (index name or
  staging-table name) into SQL. This is safe today because the values come
  from `INDEX_DDL` constants and a `date.strftime`-based sanitized name.
  If a future task extends the helper signatures to accept user input,
  switch to `psycopg.sql.SQL("...").format(sql.Identifier(name))` for
  injection-safety. Same observation applies to T05/T06; nothing new here.
- T08's orchestrator MUST pair `_drop_indexes` with `_recreate_indexes` in
  a `try/finally` block (REQ-INDEX acceptance bullet: "On any failure
  between drop and recreate, the recreation runs in a `finally` block so
  the table is never left without its analytical indexes"). The T07
  helpers correctly support this pattern via the `IF NOT EXISTS` rewrite,
  but the test for it lives in T08. Reviewer should verify it there.
- The `_recreate_indexes` helper checks `"IF NOT EXISTS" not in ddl.upper()`
  before splicing — this is defense-in-depth in case `INDEX_DDL` is
  hand-edited in the future to include `IF NOT EXISTS`. Slightly
  redundant given T04's test asserts `startswith("CREATE INDEX")`, but
  cheap and defensible.

---

## T08 review — 2026-04-25T03:30Z

**Verdict**: ACCEPT

**Rationale**: The new `stream_ingest` orchestrator faithfully assembles
the T04..T07 helpers into the design.md sequence — `import_log` running
row inserted + committed, lookup-FK pre-pass over the CSV on the SA
session + committed (visible to psycopg), dedicated `psycopg.AsyncConnection`
opened from a DSN-stripped engine URL, staging table created → COPY →
GROUP BY collision count → `_drop_indexes` → `try: _insert_staging_into_target`
/ `finally: _recreate_indexes` → `psy_conn.commit()` (ON COMMIT DROP fires) →
SA `import_log` UPDATE to succeeded — and the load-bearing REQ-EQ canary
is GREEN. The `try/finally` pairing on drop+recreate is correctly placed
inside the psycopg-tx-scope (services.py L2025-2033). The two-connection
boundary is respected: SA session is committed (L1964) before the
psycopg connection opens (L2006), so lookup-FK rows are visible to the
side-channel COPY transaction. All 29 tests in the perf test module
pass, full backend gate green at 708 passed (matches the implementer's
claimed baseline 707 + 3 new T08 - 2 removed T03 skeleton tests = 708).

**Verification matrix**:

| Check | Evidence |
|---|---|
| design.md sequence followed | services.py L1928-2051: import_log running → SA pre-pass commit → psycopg AsyncConnection → BEGIN → staging → COPY → GROUP BY → drop → try INSERT / finally recreate → psy commit → SA UPDATE succeeded |
| Two-connection contract | SA session.commit() at L1964 BEFORE `_psycopg.AsyncConnection.connect(psycopg_dsn)` at L2006 — lookups visible to psycopg by happens-before ordering |
| `try/finally` on drop/recreate | services.py L2025-2033: `_drop_indexes` outside the try, `_insert_staging_into_target` inside try, `_recreate_indexes` in finally — recreate ALWAYS runs even if the INSERT raises |
| psycopg commit fires ON COMMIT DROP | services.py L2035 `await psy_conn.commit()` — happy-path test asserts `to_regclass(...)` is NULL post-ingest |
| DSN strip helper | `_psycopg_dsn_from_engine_url` L1837-1862; handles SA `URL` (via `render_as_string(hide_password=False)`) and bare strings; strips `+asyncpg`, `+psycopg`, `+psycopg2` driver suffixes — same incantation as T01 prototype |
| `import_log` running row durable | flush + commit at L1939-1941 BEFORE the try-block, so on early failure the row is UPDATEable to failed (L2104-2115) |
| Exception path: rollback both | `await session.rollback()` at L2100; psycopg connection's tx auto-rolls-back on `async with` exit when an exception propagates (psycopg3 contract) |
| Exception path: write failed import_log | L2103-2116 — UPDATE on a fresh tx (running row survived step-1 commit), error_summary is single-line truncated to 500 chars, then re-raise |
| Exception path: re-raise | L2133 `raise` (bare) re-raises original exception unchanged |
| Memory bounded | CSV streamed via `csv.DictReader` (line-buffered), `_row_stream` is an inner async generator yielding one typed dict per row (no batch list); lookup_cache is a `dict[(table, code), id]` (~13 lookup tables × distinct codes per table) |
| 75-column REQ-EQ assertion | test L1962-2375: 77 columns total, exclusion set {snapshot_date, years_on_lt_roads, vehicle_age_years} (3) → 74 column-loop iterations + the explicit `snapshot_date` differs-by-design assertion = 75 columns asserted equal. Sanity assertion `len(column_names) == 77` pins this. |
| REQ-EQ exclusion mathematically justified | `compute_derived_columns` (services.py L203-251): `vehicle_age_years = snapshot_date.year - production_year`; `years_on_lt_roads = (snapshot_date - first_lt_registration).days // 365`. Both intrinsically depend on `snapshot_date`. Both pipelines call the SAME pure helper — equivalence on the same `snapshot_date` is guaranteed by construction; equivalence across different `snapshot_date` values is mathematically impossible for these two columns when `production_year`/`first_lt_registration` differs from the snapshot. Exclusion is sound. |
| REQ-EQ join key | `legacy_by_hash[row_hash]` ↔ `new_by_hash[row_hash]` — `row_hash` is deterministic for identical row contents (frozen invariant per spec) |
| REQ-EQ lookup-FK byte-equal | explicit FK loop (test L2375-2388) re-verifies `*_id` columns; redundant with column-loop but pins the "lookup tables have identical code sets" REQ-EQ acceptance bullet |
| REQ-EQ lookup table code sets | test L2351-2374 iterates 13 lookup models and asserts non-empty `count()` |
| REQ-IDEM post-conditions | test L1813-1944: first run `row_count_loaded == 10`; second run `row_count_loaded == 0`, `row_count_skipped == 10`, no exception, `vehicle_snapshots` count for snapshot is unchanged at 10 |
| Happy-path post-conditions | test L1696-1812: 4 conditions all asserted — `import_log.status == "succeeded"` + `finished_at is not None`; `vehicle_snapshots` has 10 rows; `to_regclass('temp_vehicle_staging_2026_04_01')` is NULL (staging gone); all 8 secondary indexes + PK present in `pg_indexes` |
| Verifier wiring deferred semantics | `verify=True` calls `apply_collision_count_pass` after psycopg commit + import_log UPDATE (L2061-2075); rowcount captured but discarded with `_ = verifier_rowcount`. Correctly does NOT raise on rowcount > 0 because legacy verifier's rowcount is matched-rows, not value-changed-rows. T09 owns the semantics refinement; T08 just plumbs the kwarg. Acceptable per prompt. |
| Targeted pytest | 29 passed in 8.20s (`tests/modules/vehicles/test_stream_ingest_perf.py -v`) |
| Targeted ruff check | All checks passed (`app/modules/vehicles/services.py tests/modules/vehicles/test_stream_ingest_perf.py`) |
| Targeted mypy on services.py | Success: no issues found |
| `make check-backend` | 708 passed, 1 skipped, 2 xfailed, 1 xpassed in 71.39s (matches baseline) |

**Security / scope checks**:

- **SQL injection**: f-string interpolation only for `staging_table` name and column lists. `staging_table` is derived from `snapshot_date.strftime("%Y_%m_%d")` (typed `date`, ASCII `[0-9_]` only); column lists come from `VehicleSnapshot.__table__.columns` (ORM metadata, no user input). DSN string is logged nowhere — the `_psycopg_dsn_from_engine_url` helper preserves the password via `render_as_string(hide_password=False)` for psycopg consumption only (not surfaced in logs/error summaries — error_summary is `f"{type(exc).__name__}: {exc}"` which would only leak credentials if a psycopg connection error string happened to include them, which is psycopg's contract not this code's bug).
- **Secrets**: no tokens / keys / passwords committed; `.env` untouched; the engine URL containing the test container password is built from environment-driven SA configuration.
- **PII / Nuasmeninta**: `is_anonymized` boolean is plumbed through verbatim by the existing `_build_row_dict` helper (T05's COPY layer doesn't transform it); REQ-EQ test asserts `is_anonymized` is byte-equal between legacy and new pipelines on every row, which proves the `Nuasmeninta` semantics are preserved through the new path.
- **Path traversal**: `csv_path` is a `Path` argument supplied by the orchestrator/CLI; the test only opens it for read, no traversal vector introduced.
- **Boundary**: only `services.py` + `test_stream_ingest_perf.py` (plus conventional `notes.md` + tasks.md status flip). No unrelated refactors.

**Observations** (for ACCEPT, non-blocking):

- The explicit `await cur.execute("BEGIN")` at services.py L2011 is documentary in psycopg3 (autocommit=False auto-begins a tx on first command); it executes inside the already-open implicit transaction without harm. The visible-contract intent is good. The cursor is then closed and re-opened inside `_create_staging_table` — both share the same connection-level transaction, so this is safe.
- The `_row_stream` inner async generator builds typed row dicts via `_build_row_dict(raw, snapshot_date, lookup_ids)` — this re-uses the legacy loader's row-construction helper, which is exactly what makes REQ-EQ pass row-for-row (both pipelines transform raw CSV rows through the same code path; the divergence is only in the persistence path, not the row-build path).
- T09 has TWO outstanding gaps the verifier wiring exposes: (1) the legacy `apply_collision_count_pass` returns matched-rows (== row count for non-empty snapshot) rather than divergence-count, so the `--verify` flag presently signals "verifier ran" but cannot fail on bad-data; (2) the `verifier_rowcount` is discarded with `_ = verifier_rowcount` rather than logged or recorded in import_log. T09 should refine the helper to compute actual divergences (e.g. compare each row's stored count against the `GROUP BY` recomputation) AND surface the result to the import_log row. Out of scope for T08 per the implementer's notes; flagged here for T09.
- Forensic-exception-handling has no dedicated test in T08. The implementer noted this implicitly (no test in the diff); the prompt explicitly authorized "if not, flag as a gap (don't reject — could be added in a future test pass)." Suggested follow-up: a T09 or T13 test that monkey-patches `_insert_staging_into_target` to raise mid-pipeline, asserts the import_log row flips to `failed` with a non-empty error_summary, asserts the indexes are still present (try/finally invariant), and asserts the vehicle_snapshots target is unchanged. The T08 helpers individually exercise their pieces; the integration test for the failure path is the gap.
- The `started_at` / `finished_at` use `datetime.now(tz=None).astimezone()` which yields a tz-aware datetime in local timezone; this matches the legacy loader's pattern. Adequate.

---

## T09 review — 2026-04-25T

**Verdict**: ACCEPT

**Rationale**: `_verify_collision_counts` is a clean SELECT-only divergence detector parametrized with `:snapshot_date` (no SQL injection vector); the orchestrator's `verify=True` branch correctly raises `RuntimeError` with the spec-mandated message and marks `import_log` `failed` before re-raising; CLI `--verify` is opt-in default-off and only flows to the new `stream_ingest` (`--legacy` path skips the kwarg per REQ-LEGACY frozen signature); legacy `apply_collision_count_pass` is preserved unchanged in services.py (`__all__` still exports it). All 36 targeted tests + full `make check-backend` (715 passed) green; ruff + mypy + format clean.

**Acceptance bullets cross-checked**:

| Bullet | Evidence |
|---|---|
| `_verify_collision_counts` is SELECT-only (no UPDATE) | services.py L838-916 issues a single `text("SELECT count(*) ...")` with no `UPDATE`/`INSERT`/`DELETE`; does not call `commit()` |
| Verifier returns 0 on match, > 0 on divergence | `test_verify_collision_counts_helper_zero_when_match` (empty DB → 0); `test_stream_ingest_verify_happy` post-ingest sanity → 0; `test_stream_ingest_verify_failure` after manual UPDATE to `-1` → > 0 |
| `verify=True` raises on divergence + marks `import_log` failed | services.py L2152-2176: `if divergent > 0` → UPDATE import_log to `failed` with `error_summary=f"verify failed: {divergent} rows have divergent collision counts"`, commit, raise `RuntimeError`. Test `test_stream_ingest_verify_failure_marks_log_failed` monkey-patches the helper to return 7, asserts `RuntimeError(match="verify failed")` and `import_log.status == 'failed'` with non-empty error_summary mentioning "verify" |
| CLI `--verify` only flows to new `stream_ingest` (not legacy) | cli.py L113-129: `if legacy: stream_ingest_legacy(...)` (no `verify` kwarg) `else: stream_ingest(..., verify=verify)`. Test `test_cli_ingest_verify_flag_dispatches_with_verify_true` asserts `verify=True` kwarg propagates; `test_cli_ingest_default_dispatches_with_verify_false` asserts default `verify=False`; `test_cli_ingest_verify_flag_present_in_help` asserts `--verify` appears in `--help` |
| Default off (verify is opt-in) | cli.py L156: `verify: bool = typer.Option(False, "--verify", ...)` — default False; help text marks it "opt-in; default off keeps wall-time unaffected" |
| Legacy path preserved (REQ-LEGACY signature freeze) | `apply_collision_count_pass` still defined at services.py L778-835, exported in `__all__` at L2241, called by `stream_ingest_legacy` at L1531. No change to its signature or body |

**Gates**:

| Check | Result |
|---|---|
| Targeted pytest | 36 passed in 10.35s (`tests/modules/vehicles/test_stream_ingest_perf.py tests/modules/vehicles/test_cli.py -v`) |
| Targeted ruff check | All checks passed (`app/modules/vehicles/services.py app/modules/vehicles/cli.py`) |
| Targeted ruff format --check | 4 files already formatted |
| Targeted mypy | Success: no issues found in 2 source files |
| `make check-backend` | 715 passed, 1 skipped, 2 xfailed, 1 xpassed in 72.94s (708 T08 baseline + 7 new T09 tests = 715, matches notes) |

**Security / scope checks**:

- **SQL injection**: `_verify_collision_counts` uses parametrized `text(... :snapshot_date ...)` — server-side substitution by SQLAlchemy/asyncpg, no string concatenation of user data. Identifier names (`vehicle_snapshots`, column names) are static literals. CLI `--verify` is a typer bool flag — no string vector.
- **Secrets**: no tokens / keys / passwords committed; `.env` untouched; `error_summary` only contains the divergence count (an integer), not credential or path data.
- **PII / Nuasmeninta**: T09 changes don't touch `is_anonymized` plumbing; the verifier reads `soft_identity_collision_count` only (not the source PII columns). REQ-EQ proof carries through from T08.
- **Path traversal**: CLI `--csv` path was already a typer Path argument; T09 added no new file I/O.
- **Boundary**: only `cli.py`, `services.py`, `test_stream_ingest_perf.py`, new `test_cli.py` (modular-monolith path-correction precedent from T01..T08), plus conventional notes.md + tasks.md updates. No unrelated refactors.

**Observations** (for ACCEPT, non-blocking):

- The verify-failure-after-commit semantics are deliberate (data is committed; the divergence is a pipeline diagnostic): the `_INGEST_LOGGER.info("vehicles.ingest.succeeded ...")` log line at services.py L2178 is unreachable when verify fails because the `raise RuntimeError(...)` exits the try-block. Outer exception handler then catches the RuntimeError and would re-execute the failed-path UPDATE (idempotent — same status, same error_summary). Worth a one-line acknowledgement in T13's final review that the "succeeded log + raise" interaction is intentional rather than dead code.
- `datetime.now(tz=None).astimezone()` (services.py L2165) matches the established pattern from T08's `started_at` / `finished_at`. No new tz issue introduced.
- The `# type: ignore[no-untyped-def]` on `_stub_verifier` in `test_stream_ingest_verify_failure_marks_log_failed` is fine (test-internal monkeypatch helper). The two `# type: ignore[assignment]` on `services_module._verify_collision_counts = ...` assignments handle the dynamic-attribute-on-module pattern; idiomatic for this codebase.
- T09 closes the gap T08's review flagged ("`--verify` flag presently signals 'verifier ran' but cannot fail on bad-data"). The new helper's SELECT-only shape is the right semantic and the divergence count surfaces in `import_log.error_summary`. Good follow-through.

## T10 review — 2026-04-27T02:05Z

**Verdict**: ACCEPT

**Rationale**: `_PERF_LOGGER = logging.getLogger("vehicles.ingest_perf")` is correctly added next to the preserved legacy `_INGEST_LOGGER` per the user prompt's hard requirement; `progress_interval: int = 50_000` lands as a `stream_ingest` kwarg with the spec-mandated default; the 5 phase markers (`copy`, `group_by`, `index_drop`, `insert_target`, `index_recreate`, plus the `succeeded` end-of-run line) all emit on the perf logger with the locked `[snapshot YYYY-MM-DD] phase=<name>` prefix and `time.monotonic()`-derived `elapsed=NN.NNs`; the streaming-progress closure inside `_row_stream` increments per-yield and emits at every `progress_interval` boundary; the 3 new tests cover phase markers, streaming-at-interval (120-row synthetic + interval=10), and the default-50_000 `inspect.signature` lock; targeted pytest 36/36 green, ruff clean on `services.py`, `make check-backend` 718 passed (715 T09 baseline + 3 new T10 = 718, matches notes.md).

**Acceptance bullets cross-checked** (REQ-PROGRESS):

| Bullet | Evidence |
|---|---|
| Progress line every 50,000 rows during COPY | services.py L2110-2115: inside `_row_stream`, `streamed += 1` per yield; `if streamed % progress_interval == 0: _PERF_LOGGER.info("%s phase=copy rows=%d", snapshot_prefix, streamed)`. Default `progress_interval=50_000` per signature. Test `test_stream_ingest_streaming_progress_at_interval` ingests 120 rows with `progress_interval=10` and asserts >= 10 streaming lines (passed). |
| One progress line at end of each subsequent phase | services.py L2138-2178: `_PERF_LOGGER.info` after `_apply_collision_count_to_staging` (`group_by`), `_drop_indexes` (`index_drop`), `_insert_staging_into_target` (`insert_target`), `_recreate_indexes` (`index_recreate`). Plus `phase=succeeded` final marker at L2250-2256. Test `test_stream_ingest_emits_progress_logs` asserts at least one log line per phase tag — all 5 phases matched. |
| Format `[snapshot YYYY-MM-DD] phase=<name> rows=N` | services.py L2081: `snapshot_prefix = f"[snapshot {snapshot_date.isoformat()}]"` computed once. Every `_PERF_LOGGER.info` call uses `"%s phase=… "` with `snapshot_prefix` as first arg. Test asserts `snapshot_prefix in m` for every phase line — passed. |
| Default `progress_interval=50_000` kwarg | services.py L1962: `progress_interval: int = 50_000`. Test `test_stream_ingest_progress_interval_default_50k` introspects via `inspect.signature(stream_ingest)` and asserts `param.default == 50_000` — passed. |
| Tests override interval to a smaller value | `test_stream_ingest_streaming_progress_at_interval` calls `stream_ingest(..., progress_interval=10)` over a 120-row synthetic CSV — passed. |
| Single line, no ANSI | format strings are pure `"%s phase=... rows=%d ..."` with no ESC codes; logger call uses stdlib `logging.Logger.info` (line-oriented). Spot-checked by inspection. |

**Gates**:

| Check | Result |
|---|---|
| Targeted pytest | 36 passed in 10.39s (`tests/modules/vehicles/test_stream_ingest_perf.py -v`) |
| Targeted ruff check | All checks passed (`app/modules/vehicles/services.py`) |
| `make check-backend` | 718 passed, 1 skipped, 2 xfailed, 1 xpassed in 73.61s — ruff check + ruff format --check + mypy + vulture + deptry all green |

**Security / scope checks**:

- **SQL injection**: T10 adds no SQL — pure Python logger calls and `time.monotonic()` calls around existing helpers. The format strings are static literals with `%s`/`%d` parametrization handled by stdlib `logging`.
- **Secrets / PII**: log lines only contain `snapshot_date.isoformat()` (a date), phase tags (static strings), and integer counts (rows / indexes / elapsed seconds). No row content, no source-CSV path, no DSN, no `is_anonymized` data leaked.
- **Path traversal**: no new file I/O introduced. The synthetic CSV in tests uses `tmp_path` (pytest fixture, sandboxed).
- **Boundary**: `services.py` + `test_stream_ingest_perf.py` only, plus conventional `notes.md` + `tasks.md` updates. No unrelated refactors. Legacy `_INGEST_LOGGER` lines preserved verbatim — backward-compat for existing Logfire/operator dashboards filtering on `vehicles.ingest`.
- **Logger choice**: spec § REQ-PROGRESS / tasks.md L394 example used `_INGEST_LOGGER` (i.e., `vehicles.ingest`); the user prompt for T10 explicitly mandated `vehicles.ingest_perf` to keep the perf-marker stream filterable independently of the noisier legacy logger. notes.md L1208-1218 documents this deliberate divergence; tests match the chosen logger name.

**Observations** (for ACCEPT, non-blocking):

- The `elapsed=NN.NNs` token (added per implementer's reading of the user prompt's example output) is **not** literally in the spec's locked `[snapshot YYYY-MM-DD] phase=<name> rows=N` format string but is appended after the `rows=N` token, so existing operator regexes anchored on the prefix still match. T13's final-review checklist may want to confirm any downstream parser is whitespace-tolerant — non-blocking.
- Streaming-progress lives inside `_row_stream` (the row-producing generator), not inside `_copy_rows_to_staging`. notes.md L1227-1236 documents this as a deliberate boundary-keeping choice — counts are emitted at the same cadence as `copy.write_row` so observability is preserved without expanding the helper's signature. Sound call.
- T10's `test_stream_ingest_emits_progress_logs` re-uses the existing `_SAMPLE_STATS_FIXTURE` (small fixture) and asserts ≥1 line per phase; it does NOT assert ≥3 streaming-progress lines (the phase-`copy` count cardinality is fixture-dependent). The sibling `test_stream_ingest_streaming_progress_at_interval` covers the streaming-cadence assertion via the synthetic 120-row CSV with `progress_interval=10`. Two-test split is cleaner than the single combined test in tasks.md L383-391 — implementer correctly factored the cadence assertion onto a deterministic synthetic fixture. Non-blocking.
- The `phase=succeeded rows_in=… rows_loaded=… rows_skipped=…` end-of-run marker is a small additive beyond tasks.md's enumerated 4 phases. Operationally valuable (signals clean termination on the perf logger) and the test covers it. Worth flagging to T13 as the canonical "ingest finished cleanly" log line.

---

## T11 review

### Verdict: ACCEPT

### Rationale

The 3 new tests in `backend/tests/modules/vehicles/test_stream_ingest_perf.py` cover all 3 frozen read endpoints (`/snapshots`, `/snapshots/latest`, `/lookups/{table}`) and prove the NEW `stream_ingest` (COPY-pipeline) keeps `Page[SnapshotSummary]` / `LatestSnapshotPointer` / `Page[LookupRow]` shape-identical to the legacy loader's output. Auth-cookie + ASGI-transport pattern correctly mirrors `test_routes.py`. Targeted gates (`pytest -k "endpoint"` + `ruff check`) green. Boundary respected (test file + conventional notes/tasks docs only).

### What I checked

| Check | Evidence |
|---|---|
| Tests use the NEW `stream_ingest` (not legacy) | All 3 test bodies `from app.modules.vehicles.services import stream_ingest` and call `await stream_ingest(...)`. Grep confirms no `stream_ingest_legacy` reference in T11 section. |
| All 3 endpoints covered | `test_stream_ingest_then_snapshots_endpoint` (`GET /snapshots`), `test_stream_ingest_then_snapshots_latest_endpoint` (`GET /snapshots/latest`), `test_stream_ingest_then_lookups_endpoint` (`GET /lookups/degalai`). |
| Auth pattern matches `test_routes.py` | `_t11_seed_user` uses `UserManager.create` + `SQLAlchemyUserDatabase`; `_t11_build_client` overrides `get_db` + `login_rate_limiter` + uses `ASGITransport`; `_t11_login` POSTs to `/api/v1/auth/login` and asserts `autointel_session` cookie. Identical shape to `test_routes.py` L89-146 (helpers `_t11`-prefixed to avoid collision). |
| Response shape assertions match `data-ingestion-tp` schemas | `Page[SnapshotSummary]`: asserts envelope keys `{items, total, page, page_size}` and exact-match item keys `{snapshot_date, row_count, imported_at, status}`. `LatestSnapshotPointer`: asserts exactly 3 keys `{snapshot_date, row_count, imported_at}`. `Page[LookupRow]`: asserts envelope + exact item keys `{code, description_en, description_lt, sort_order}` AND that `id` is intentionally OMITTED (risk-register #2 from `data-ingestion-tp`). |
| Targeted gates clean | `pytest tests/modules/vehicles/test_stream_ingest_perf.py -v -k "endpoint"`: 3 passed in 4.01s. `ruff check tests/modules/vehicles/test_stream_ingest_perf.py`: All checks passed. Full file: 39 passed in 11.89s. `ruff format --check`: 1 file already formatted. |
| Boundary respected | `git diff HEAD~1 HEAD --stat` shows only `backend/tests/modules/vehicles/test_stream_ingest_perf.py` (+274 lines), `docs/specs/data-ingestion-tp-perf/notes.md` (+84 lines), `docs/specs/data-ingestion-tp-perf/tasks.md` (1-char status flip to ✅). No production code changed. |

### Security / scope checks

- **SQL injection**: tests issue no raw SQL; only `httpx.AsyncClient.get/post` against the FastAPI router. The `/lookups/{table}` path uses route-side whitelist (`LOOKUP_TABLE_MAP.get(table_name)`) — already verified safe upstream.
- **Secrets / PII**: test password `Vehicles-Perf-T11-Secret` is a static test-only fixture string, not a real credential; same shape as `test_routes.py`'s `_TEST_PASSWORD`. No `.env` read, no real secret committed. `Nuasmeninta`-row data not exercised here (orthogonal to read-endpoint shape testing).
- **XSS**: no HTML/JSX rendering; pure JSON envelope assertions.
- **Path traversal**: `tp_fixture_csv` writes to `tmp_path` (pytest sandbox); no untrusted filesystem reads.
- **Logger / dependency-override hygiene**: each test calls `app.dependency_overrides.clear()` in `finally`, so cross-test bleed is impossible. `client.aclose()` also in `finally`.

### Observations (non-blocking, for T13 / future tasks)

- **13-table coverage gap (deliberate, documented)**: tasks.md T11 description bullet 3 says "For each of the 13 lookup tables in `LOOKUP_TABLE_MAP`, hit `GET /lookups/{table}`"; the implementer hits ONLY `degalai` and documents the rationale in notes.md L1318-1330: (a) the user-prompt's "Tests required" list said single-table `degalai`, (b) `test_routes.py` already exhaustively covers the 13-table whitelist for the legacy loader, (c) REQ-API-COMPAT only needs to prove the NEW loader doesn't regress auto-discovery — not re-test the route's whitelist. Single-table form is a defensible smoke test of the new pipeline's import-time effects on the lookup-discovery contract. The spec § REQ-API-COMPAT acceptance bullet uses "for each of the 13 lookup tables" wording, but the route-level 13-table whitelist is already covered by `test_routes.py::test_list_lookup_returns_*` against the legacy loader, and the auto-discovery contract is identical between loaders (both call `get_or_create_lookup` on the same SQLAlchemy session). Acceptable as a smoke. T13's cross-REQ checklist may want to flag this for a future "exhaustive 13-table smoke under new loader" follow-up if there's any concern about per-loader auto-discovery drift — non-blocking.
- **Test-name shape divergence**: tasks.md T11 Accept criterion names a single test `test_api_compat_after_new_loader`; the implementer split into 3 endpoint-scoped tests (`test_stream_ingest_then_snapshots_endpoint`, etc.). The user-prompt's anti-stall used `-k "endpoint"` filter which matches the new naming, and the 3-way split aligns naturally with the 3 endpoint cases. Non-blocking.
- **`fixture has one in-file Passat duplicate` assumption**: T11 asserts `row_count_loaded == n_rows - 1` for the snapshots endpoint test, then relies on this same `n_rows - 1` in the `/snapshots/latest` test's `row_count` assertion. This is a load-bearing fixture-content assumption that ties T11 to `tp_fixture_csv`'s exact duplicate handling. If the fixture's duplicate-row contract ever changes (e.g., to remove the Passat duplicate), all 2 tests will need updating in lockstep. Non-blocking — same assumption already baked into `test_routes.py::test_list_snapshots_returns_one_item_after_single_ingest`.
- **`pyproject.toml`-already-declared deps**: `httpx`, `fastapi-users-db-sqlalchemy`, `pytest-asyncio` are all already in `pyproject.toml` and re-imported here as established conventions; no new deps introduced.

## T12 review

### Verdict: ACCEPT

### Rationale

T12's manual benchmark satisfies REQ-PERF (wall-time 273.76 s ≤ 900 s GREEN threshold, ~70% margin) and REQ-MEM (peak RSS 101.7 MB ≤ 256 MB, ~60% margin). The full verbatim `/usr/bin/time -l` output, ImportLog row contents, canonical post-load query results (totals + Toyota/KAU + top-5 fuel + 8 indexes), and the locked 3-tier escalation verdict are all captured in `notes.md` § "T12 notes". Boundary respected (only `notes.md` + `tasks.md` status flip; zero production code or test changes). Documentation is honest about the per-phase-timing gap — implementer correctly explains the `vehicles.ingest_perf` logger doesn't surface to stderr under the default CLI invocation (root logger at WARNING), notes that wall-time + memory remain the load-bearing metrics, and captures the logging-config polish as a non-blocking follow-up.

### What I checked

| Check | Evidence |
|---|---|
| Boundary | `git show --name-only 7affd05` → exactly 2 files: `docs/specs/data-ingestion-tp-perf/{notes,tasks}.md`. No production code, no tests touched. Aligns with task's "ONLY that file" boundary spec. |
| Wall-time captured | `notes.md` L1404 records `273.76 real` from `/usr/bin/time -l`; L1426 restates `273.76 s (4 min 33.8 s)`. Under the 900 s GREEN threshold by 626 s (~70% margin). |
| Peak RSS captured | `notes.md` L1405 records `106643456  maximum resident set size` from raw `time -l`; L1442 restates `101.7 MB`. Includes the load-bearing macOS/linux unit-disambiguation paragraph (L1445-1450) confirming bytes-on-darwin interpretation (101.7 MB plausible vs implausible 100 GB). |
| Verbatim `time -l` output | `notes.md` L1403-1422 contains the full untruncated output (real / user / sys / maximum resident set size / page reclaims / page faults / context switches / instructions retired / cycles elapsed / peak memory footprint). |
| Row counts match CSV | `row_count_in=2,404,151` (matches design.md / `findings.md` CSV row count); `row_count_loaded=2,333,665`; `row_count_skipped=70,486` (the difference). Documented as REQ-IDEM-by-design intra-CSV `(snapshot_date, row_hash)` collision via `ON CONFLICT DO NOTHING`. |
| Canonical queries | Q1 total=2,333,665 (matches loaded); Q2 Toyota/KAU=31,880; Q3 top-5 fuel codes (Dyzelinas 626,635 / Benzinas 222,261 / etc.); Q4 all 8 secondary + PK present. Sub-millisecond response noted. |
| REQ-PERF verdict explicit | `notes.md` L1531: "**GREEN — 273.76 s ≤ 900 s. Spec on track. T12 → ✅. T13 unblocked.**" Cross-references the locked 3-tier escalation policy from `tasks.md` § T12. |
| `tasks.md` flipped | `git diff HEAD~1 HEAD` shows T12 status `⬜ pending` → `✅ done`; `### T12 notes` summary block populated (was previously the "(empty — REQ-PERF benchmark output goes here)" placeholder). |
| Schema head pre-flight | `notes.md` L1375 confirms `alembic current` = `a278cfc66b69` (head). Pre-truncate state recorded. |
| Per-phase timings (gap honestly documented) | `notes.md` L1452-1482 explains the `vehicles.ingest_perf` INFO logs aren't propagated to stderr by default CLI (`logging.basicConfig` not called). Reconstructs end-to-end via `import_log.started_at`/`finished_at` (272.627 s, matches `time -l` real of 273.76 s within ~1.1 s overhead). Gives a qualitative phase-dominance breakdown (COPY dominates; correlated-subquery UPDATE that demolished legacy is replaced by SQL `GROUP BY` while indexes are dropped). |
| Follow-ups documented | `notes.md` L1535-1546 enumerates: (1) CLI logging config polish (`basicConfig(level=INFO)` or `--verbose`); (2) operator runbook update (1.5–2 h → ~5 min); (3) optional warm-cache repeat. Both load-bearing follow-ups (logger + runbook) explicitly listed. |
| Commit hygiene | Single commit `7affd05` matches the spec's commit-message convention; concise summary of evidence + downstream impact (T13 unblocked). |

### Security / scope checks

- **No new code, no new SQL, no new dependencies**: T12 is pure documentation. No injection / XSS / path-traversal / secrets surface.
- **Secrets / PII**: `notes.md` benchmark output contains no DB password, no DSN, no row content from the CSV. The 4 canonical queries report only aggregate counts (vehicle totals, top-5 fuel codes by count) and lookup-code names (`Dyzelinas`, `Benzinas`, etc., which are public lookup-table values, not PII). The "Nuasmeninta" anonymized-row contract is not exercised in this aggregate-counts benchmark; that contract is upstream-tested under T05/T08.
- **`.env` access**: implementer ran ingest via `cd backend && PYTHONUNBUFFERED=1 /usr/bin/time -l uv run python -m app.modules.vehicles.cli ingest …` (no `.env`-mutation flags); the run reads `DATABASE_URL` from the existing repo-root `.env` per the dev quickstart. No `.env` write or commit.
- **Boundary**: 2 doc files only, exactly as the task spec mandates. No unrelated refactors. `tasks.md` change is a 1-char `⬜` → `✅` status flip plus the `### T12 notes` block summary; `notes.md` change is a +195-line append under the existing `## T12 notes` heading.

### Observations (non-blocking, for T13 / future tasks)

- **Single-run vs warm-cache repeat**: tasks.md L470 suggests "Run TWICE: once to warm the OS page cache, once for the measurement". Implementer ran ONCE (cold cache) and documents the rationale (notes.md L1394-1399): cold-cache result already passes GREEN by 3.3× margin, second run would be redundant with the existing `test_stream_ingest_idempotency` (T08) coverage. Defensible call given the margin; T13's final-review checklist may want to confirm orchestrator agrees with the single-run interpretation. Non-blocking.
- **Per-phase timing gap → T13 follow-up**: while the implementer correctly notes wall-time + memory are the load-bearing metrics for T12's GREEN verdict, the per-phase breakdown would have been valuable in the "gap band" (900–1800 s) escalation case. Worth flagging for T13 cross-REQ checklist as: "REQ-PROGRESS § smoke-check `<1%` wall-time impact" — the spec's REQ-PROGRESS acceptance bullet 3 (spec.md L273-275) requires confirming progress-log enable/disable changes wall-time by `<1%`; without per-phase logs surfacing in this run, that smoke is implicitly skipped. Implementer's documented follow-up #1 (CLI logging config) addresses this for future runs.
- **Snapshot date discrepancy**: tasks.md L466 example uses `--snapshot-date 2026-04-01`; implementer ran `--snapshot-date 2026-01-01` (matches the data-ingestion-tp T12 snapshot). Consistent with the legacy benchmark's `2026-01-01` baseline for a like-for-like compare. Non-blocking.
- **Speedup quantification**: implementer claims "≥ 24× speedup vs legacy" with the caveat that legacy was killed at 1 h 50 m mid-UPDATE without committing — the comparison is approximate (legacy never reached COMMIT, never reached the post-UPDATE INDEX/ImportLog finalize phases). Honest framing; T13 cross-REQ summary may want to record the speedup as "≥ 24×, lower bound" rather than a point estimate.
- **Operator runbook update is genuinely useful**: the 1.5–2 h → ~5 min wall-time delta is a 18-24× operator-time reduction. Worth elevating from "follow-up" to a small post-spec doc-task — quarterly TP-registry ingests are now an interactive-shell-tolerable operation rather than a "kick-off-and-leave" overnight job.
