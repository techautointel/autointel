# Tasks: TP Vehicle-Registry CSV Ingestion

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commit policy**: implementers MUST NOT commit. The orchestrator handles
  commits manually after this spec lands (no-auto-commit preference active in
  this session). Pass this constraint into every implementer prompt.
- **Gate**: `make check-backend` (ruff + ruff format --check + mypy + vulture
  + deptry + pytest) MUST be green before any task flips to ✅. No frontend
  work in this spec — `make check-frontend` is not a gate here.

---

## T01 — Lookup-table ORM models + risk register

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/__init__.py` (create — empty package marker)
  - `backend/app/modules/vehicles/models.py` (create — only the 13 lookup tables in this task; the big `VehicleSnapshot` + `ImportLog` land in T02)
  - `backend/tests/modules/vehicles/__init__.py` (create — empty)
  - `backend/tests/modules/vehicles/test_models.py` (create — lookup-only tests for now; extended in T02)
  - `docs/specs/data-ingestion-tp/notes.md` (create — risk register seeded; appended throughout)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_models.py -v` — all green AND `notes.md` exists with the 6 risk-register bullets from `design.md` § "Risks & rollback".
- **Description**:
  - Write `test_models.py` FIRST (TDD). Assert each of the 13 lookup-table classes (`Apskritis`, `Degalai`, `DeguluRezimas`, `KategorijaKlase`, `VairasDesineje`, `DaeStatusas`, `ValdTipas`, `PavaruDezesTipas`, `UzbaigtumoPakopa`, `HibridinesTpKategorija`, `ElektrineTp`, `SpecKodas`, `ValdGimDatInt`) declares the uniform shape: `id: int PK`, `code: str` (NOT NULL, UNIQUE), `description_en: str | None`, `description_lt: str | None`, `sort_order: int | None`. Use `Base.metadata` introspection (`<Model>.__table__.columns`).
  - Implement `models.py` with one SQLAlchemy 2.x `Mapped[...]` class per lookup. All bind to `Base` from `app.core.db`. Table names exactly as listed in REQ-1.
  - Seed `notes.md` with the risk register from `design.md`. This is the working notebook for T12's benchmark + T13's final-gate findings.
  - Do NOT create the big `VehicleSnapshot` table here (that's T02); do NOT touch `alembic/env.py` yet (that's T02 once the full models module compiles).
  - Do NOT commit; the orchestrator will handle commits manually after the spec lands.

## T02 — `vehicle_snapshots` ORM model + `ImportLog`

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/models.py` (modify — add `VehicleSnapshot` + `ImportLog`)
  - `backend/tests/modules/vehicles/test_models.py` (modify — extend with column-shape assertions for the new tables)
  - `backend/alembic/env.py` (modify — add `from app.modules.vehicles import models as _vehicles_models  # noqa: F401`)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_models.py -v` — all green; AND `python -c "from app.core.db import Base; from app.modules.vehicles import models as _; assert 'vehicle_snapshots' in Base.metadata.tables and 'import_log' in Base.metadata.tables"` exits 0.
- **Description**:
  - Extend `test_models.py` FIRST (TDD). Assert: `vehicle_snapshots` has all 69 source columns (use the `docs/findings.md` order — including the 3 typo-tolerated names `INDIVIDUAL_PATVIRTINIMO_NR`, `DARBINIS_TURIS`, `GALIOJIMO_LAIK` per spec § "Pre-resolved decisions" #3); types match the report bucketing (24 BigInt, 6 Float, 4 Date, 13 lookup-FK Integer, rest Text/String); `snapshot_date` Date NOT NULL; `row_hash` LargeBinary(32) NOT NULL; the 3 derived columns (`vehicle_age_years`, `years_on_lt_roads`, `imported_as_used`) all nullable; the 3 identity columns from REQ-13 with the right NOT NULL flags. PK is `(snapshot_date, row_hash)`. Assert `ImportLog` has all 9 columns from `design.md` § "import_log".
  - Implement `VehicleSnapshot` and `ImportLog` in `models.py` using SQLAlchemy 2.x `Mapped[...]` + `mapped_column` + `LargeBinary(32)` for hash columns + `Enum(..., native_enum=True)` for the `status` field on `ImportLog`. Use the column names exactly as `docs/findings.md` (lowercased per Postgres convention).
  - Add the env.py import line so future `alembic revision --autogenerate` will see the tables.
  - Run `Base.metadata.create_all` in a test (against the `async_test_engine` fixture) as a smoke check.
  - Do NOT add explicit indexes yet (those land with the migration in T07); the test only asserts column shape + PK.
  - Do NOT commit.

## T03 — Type-coercion + derived-column helpers (pure functions)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (create — only the pure helpers in this task)
  - `backend/tests/modules/vehicles/test_parsers.py` (create)
- **Depends**: T01 (the package must exist; T02 unblocks parallel tracks but is not strictly required for pure helpers)
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_parsers.py -v` — all green.
- **Description**:
  - Write `test_parsers.py` FIRST (TDD). Cover for each of `parse_int`, `parse_float`, `parse_date`:
    - Empty string → `None`.
    - The literal `--` → `None`.
    - The literal `Nuasmeninta` → `None` (the parser is type-only; `Nuasmeninta` is a string and these are typed parsers).
    - Whitespace-padded valid value → parsed correctly.
    - Malformed valid-looking value → `None` (the 18M-kg `MAKS_MASE` row, the year-`6074` `MODELIO_METAI` row).
    - Valid value → correct typed return.
    - REQ-6: parse failure emits a debug log line containing the column name + raw value (use `caplog`).
  - Cover for `compute_derived_columns(snapshot_date, gamybos_metai, pirm_reg_data, pirm_reg_data_lt)`:
    - All-null source → `(None, None, None)`.
    - Happy path: snapshot 2026-01-01 + `GAMYBOS_METAI=2018` → `vehicle_age_years=8`.
    - `PIRM_REG_DATA=2016-05-01`, `PIRM_REG_DATA_LT=2024-11-18` → `imported_as_used=True`.
    - `PIRM_REG_DATA = PIRM_REG_DATA_LT` → `imported_as_used=False`.
  - Implement helpers in `services.py`. NEVER raise on bad input — always log + return `None`. Logger key is `vehicles.parse_failure`.
  - Do NOT touch the DB or models in this task. Pure-function only.
  - Do NOT commit.

## T04 — `compute_soft_identity_hash` + `compute_row_hash` (REQ-13, REQ-3)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (modify — add the two hash helpers)
  - `backend/tests/modules/vehicles/test_soft_identity.py` (create)
  - `backend/tests/modules/vehicles/test_row_hash.py` (create)
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_soft_identity.py tests/modules/vehicles/test_row_hash.py -v` — all green.
- **Description**:
  - Write `test_soft_identity.py` FIRST (TDD). The hash composition is load-bearing for every cross-snapshot query — be brutal:
    - Two rows with identical 9-tuples → identical bytes (32-byte SHA-256 raw).
    - Differing in any ONE of the 9 fields (`MARKE`, `KOMERCINIS_PAV`, `TIPAS`, `VARIANTAS`, `VERSIJA`, `GAMYBOS_METAI`, `PIRM_REG_DATA`, `KILMES_SALIS`, `ES_TIPO_PATVIRTINIMO_NR`) → different bytes. Parametrize across all 9 fields.
    - Empty-string vs NULL distinction: `GAMYBOS_METAI = ""` vs `GAMYBOS_METAI = None` → DIFFERENT bytes (the `\x01` NULL sentinel makes them distinguishable per REQ-13).
    - `GAMYBOS_METAI = 2018` (int) and `GAMYBOS_METAI = "2018"` (str) → SAME bytes (the int rendering is decimal-stringified).
    - `PIRM_REG_DATA = date(2026, 1, 1)` and `PIRM_REG_DATA = "2026-01-01"` → SAME bytes.
    - Return type is `bytes` of length 32 (NOT a hex string).
    - Determinism across processes: a `subprocess.run([sys.executable, "-c", "...print(hash)"])` produces the same hex digest as the in-process call.
    - Anonymized rows where MARKE = "Nuasmeninta" + other immutable fields = "Nuasmeninta" → ALL share the same hash (this is the documented "anonymized rows collide" property).
  - Write `test_row_hash.py` (TDD). Cover REQ-3:
    - Same 69-tuple → same 32-byte hash.
    - Differing in any one column → different hash.
    - NULL-vs-empty distinguishable in `row_hash` too (uses the same `\x01` sentinel).
    - Re-running on the same input is deterministic.
  - Implement `compute_soft_identity_hash(row: Mapping[str, Any]) -> bytes` and `compute_row_hash(row: Mapping[str, Any]) -> bytes` in `services.py`. Both use SHA-256 raw bytes. Both use `\x00` between fields, `\x01` for NULL/empty. The 9-field order MUST match REQ-13 exactly. The 69-field order MUST match `docs/findings.md` exactly.
  - `is_anonymized` is NOT computed here — it's a one-liner derived at insert time (`MARKE == "Nuasmeninta"`). Document this in the docstring.
  - Do NOT commit.

## T05 — CLI `ingest` — streaming loader + lookup auto-discover

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/cli.py` (create)
  - `backend/app/modules/vehicles/services.py` (modify — add `get_or_create_lookup`, `stream_ingest`, `apply_collision_count_pass` stub returning 0)
  - `backend/tests/modules/vehicles/conftest.py` (create — fixture-CSV factory)
  - `backend/tests/modules/vehicles/test_cli_ingest.py` (create)
- **Depends**: T02, T03, T04
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_cli_ingest.py -v` — all green; AND `cd backend && uv run python -m app.modules.vehicles.cli --help` shows the `ingest` subcommand with `--csv` and `--snapshot-date` options.
- **Description**:
  - Write `conftest.py` FIRST. It exposes a `tp_fixture_csv(tmp_path)` factory yielding a small CSV (~50 rows) covering: 1 normal M1 row, 1 `Nuasmeninta` row, 1 bad-data outlier row (un-parseable `MAKS_MASE`, year-`6074` `MODELIO_METAI`), 1 row with all dates missing, 1 L-class motorcycle row, AND ≥3 rows sharing one `soft_identity_hash` for the collision test (T06). Hand-craft the column values; do NOT slurp the real 917 MB file.
  - Write `test_cli_ingest.py` (TDD). Cover REQ-3, REQ-4, REQ-5, REQ-6, REQ-7:
    - Happy path: invoke the Typer CLI via `CliRunner` against the testcontainer Postgres (use `_SESSION_FACTORY` test seam, mirroring `app/modules/auth/cli.py`). Assert `vehicle_snapshots` has 50 rows after the run; `import_log` has 1 row with `status='succeeded'`, `row_count_loaded=50`, `row_count_skipped=0`.
    - Idempotency (REQ-4): re-invoke the CLI on the same fixture. Assert second run reports `row_count_skipped == row_count_in` and `row_count_loaded == 0`. Exit code 0.
    - `import_log` lifecycle (REQ-5): a `running` row appears mid-ingest, then transitions to `succeeded`. Forced exception path: monkeypatch `stream_ingest` to raise mid-stream; assert the row's `status` lands at `'failed'` with `error_summary` populated.
    - REQ-6: the bad-data row is loaded with `NULL` in the offending typed column, NOT raw garbage; row IS counted in `row_count_loaded`.
    - REQ-7: `Nuasmeninta` row's `MARKE` is the literal string `'Nuasmeninta'`; `is_anonymized = True` on that row.
    - Lookup auto-discover: each of the 13 lookup tables has rows after the run (codes from the fixture CSV); two runs do NOT duplicate lookup rows.
  - Implement:
    - `cli.py` mirroring `app/modules/auth/cli.py` shape (`@app.callback()`, `_run_async`, `_SESSION_FACTORY` test seam, Typer `app`).
    - `get_or_create_lookup(session, model, code) -> int` in `services.py` — uses `INSERT ... ON CONFLICT (code) DO NOTHING` followed by SELECT; caches `code -> id` in a per-CLI-run dict.
    - `stream_ingest(session, csv_path, snapshot_date) -> ImportLogResult` — streams via `csv.reader`, batches 5,000 rows per `INSERT ... ON CONFLICT (snapshot_date, row_hash) DO NOTHING`, writes start/finish `import_log` rows, calls `compute_row_hash` + `compute_soft_identity_hash` + `compute_derived_columns` per row.
    - `apply_collision_count_pass(session, snapshot_date) -> None` — STUB only in this task (returns 0). Real impl in T06.
  - The CLI calls `apply_collision_count_pass` after the stream completes but before the `import_log` `status` flip — so T06's accept criteria can swap the stub for the real impl without modifying the CLI.
  - Do NOT commit.

## T06 — `apply_collision_count_pass` — REQ-13 second pass

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (modify — replace the T05 stub with the real impl)
  - `backend/tests/modules/vehicles/test_collision_count.py` (create)
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_collision_count.py tests/modules/vehicles/test_cli_ingest.py -v` — all green.
- **Description**:
  - Write `test_collision_count.py` FIRST (TDD). Use the `tp_fixture_csv` factory from T05 — the fixture already contains ≥3 rows sharing a single `soft_identity_hash`. After the CLI run completes, query `vehicle_snapshots` and assert:
    - The 3 collision rows all have `soft_identity_collision_count = 3`.
    - Non-collision rows (the normal M1, the L-class motorcycle, etc.) have `soft_identity_collision_count = 1`.
    - `Nuasmeninta` rows: if the fixture has multiple anonymized rows, they SHOULD share a hash and the count reflects that.
  - Pre-flight: assert the `(soft_identity_hash, snapshot_date)` index exists in the test schema BEFORE the UPDATE runs (query `pg_indexes`). The test container builds the schema via `Base.metadata.create_all` so the implementer must add an explicit `Index(..., "soft_identity_hash", "snapshot_date")` declaration to `models.py` (the migration in T07 already plans for it; this brings the ORM in sync).
  - Implement the real `apply_collision_count_pass(session, snapshot_date)` using the exact SQL from REQ-13 (parameterized via SQLAlchemy `text(...)` or `update(...).from_subquery(...)`). The function runs inside the caller's session — does NOT commit (the CLI's outer transaction owns commit).
  - Update `models.py` to declare the `(soft_identity_hash, snapshot_date)` index via `Index(...)` so `Base.metadata.create_all` builds it for tests.
  - Do NOT commit.

## T07 — HUMAN-GATED Alembic migration (file authored, NOT applied)

- **Status**: ✅ done
- **Boundary**:
  - `backend/alembic/versions/<revision_id>_vehicles_ingestion.py` (create — single revision)
  - `backend/tests/modules/vehicles/test_migration_file.py` (create — file-content asserts; does NOT run alembic)
- **Depends**: T06
- **Accept**:
  - `cd backend && uv run alembic check` exits 0 (no autogenerate diff vs metadata).
  - `cd backend && uv run pytest tests/modules/vehicles/test_migration_file.py -v` green — file contains `op.create_table('vehicle_snapshots', ...)` + 13 `op.create_table('<lookup>', ...)` + `op.create_table('import_log', ...)` + 8 `op.create_index(...)` calls (the 7 from REQ-2 + the `(soft_identity_hash, snapshot_date)`).
  - The orchestrator surfaces (does NOT auto-run) `cd backend && uv run alembic upgrade head` for human approval. T08 below is the explicit human gate.
- **Description**:
  - Author the migration via `cd backend && uv run alembic revision --autogenerate -m "vehicles ingestion: 14 tables + 8 indexes"`. Inspect the generated file; tighten any autogenerate quirks (column ordering, `nullable` flags, `server_default` expressions on `import_log`).
  - Write a downgrade that drops the 14 tables in reverse-FK order (lookups last because `vehicle_snapshots` FKs them).
  - Write `test_migration_file.py` with regex-based assertions on the migration file's text content (NOT running alembic). One `assert "create_table('<name>'" in content` per table; one `assert "create_index(" in content` per index. This catches accidental drift if a future autogenerate run rewrites the file.
  - Surface the `alembic upgrade head` command in the implementer's final output as an explicit HUMAN-GATED step. DO NOT run it.
  - Do NOT commit.

## T08 — HUMAN-GATED: apply Alembic migration

- **Status**: ✅ done (2026-04-26 — orchestrator auto-applied per user's `/loop ... allow autocommit without human gate` override; `alembic upgrade head` ran `7b7f2ebe1c9a → a278cfc66b69` against local dev DB; subsequent `alembic check` exit 0, no drift)
- **Boundary**: — (no files; this is a pure human gate, overridden for this loop run)
- **Depends**: T07
- **Accept**: User runs `cd backend && uv run alembic upgrade head` against the dev DB and confirms via `cd backend && uv run alembic current` that the new revision is HEAD. User flips this task to ✅ manually.
- **Description**:
  - The orchestrator pauses here. The user inspects the migration file from T07, runs `alembic upgrade head`, verifies the schema in the dev DB (`docker compose exec db psql -U autointel -d autointel -c "\d vehicle_snapshots"` should show all 77 columns), and flips the task to ✅.
  - No implementer is invoked. No code is written.
  - Why this gate: per CLAUDE.md autonomous-loop policy, alembic upgrades / downgrades are destructive and must NOT auto-run.

## T09 — Read API: `GET /api/v1/vehicles/snapshots` (REQ-8)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/schemas.py` (create — `SnapshotSummary`, `LatestSnapshotPointer`, `LookupRow`)
  - `backend/app/modules/vehicles/services.py` (modify — add `list_snapshots`, `get_latest_snapshot`, `resolve_snapshot_date`)
  - `backend/app/modules/vehicles/routes.py` (create — `APIRouter(prefix="/vehicles", tags=["vehicles"])` with the snapshots route)
  - `backend/app/api/main.py` (modify — register the router)
  - `backend/tests/modules/vehicles/test_routes.py` (create — only the `/snapshots` tests in this task; extended in T10 + T11)
- **Depends**: T06 (NOT T08 — the testcontainer schema comes from `Base.metadata.create_all`, not Alembic)
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_routes.py -v -k snapshots` — all green; `make check-backend` green.
- **Description**:
  - Write `test_routes.py` FIRST (TDD). Spin up 2 fixture snapshots via `stream_ingest` (re-use the T05 fixture-CSV factory but call the service directly to bypass the CLI). Assert:
    - `GET /api/v1/vehicles/snapshots` returns `Page[SnapshotSummary]` shape: `items`, `total`, `page`, `page_size`.
    - `total == 2`; each item has `snapshot_date`, `row_count`, `imported_at`, `status`.
    - `?sort=-snapshot_date` returns the latest snapshot first.
    - `?sort=invalid_column` → 422 with `detail` naming the offending column (per `app/core/pagination.py` semantics).
    - `?page_size=200` → 422 (max is 100).
  - Implement `services.list_snapshots(session, query: TableQuery) -> Page[SnapshotSummary]` joining `vehicle_snapshots` (count by snapshot_date) with `import_log`. Use `paginate_query`.
  - Implement `services.resolve_snapshot_date(session, explicit: date | None) -> date` — REQ-11 contract: when `explicit is None`, return the max `snapshot_date` from `import_log` where `status='succeeded'`; otherwise return `explicit` verbatim. DOCSTRING: this is the canonical "default-to-latest" helper for downstream specs.
  - Wire the router into `app/api/main.py`. Tag the router `"vehicles"`.
  - Do NOT commit.

## T10 — Read API: `GET /api/v1/vehicles/snapshots/latest` (REQ-11)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/routes.py` (modify — add `/snapshots/latest`)
  - `backend/app/modules/vehicles/services.py` (modify — `get_latest_snapshot` if not already shipped in T09)
  - `backend/tests/modules/vehicles/test_routes.py` (modify — add the `/snapshots/latest` cases)
- **Depends**: T09
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_routes.py -v -k latest` — all green.
- **Description**:
  - Extend `test_routes.py` (TDD):
    - With 2 fixture snapshots loaded, `GET /api/v1/vehicles/snapshots/latest` returns the snapshot with the maximum `snapshot_date` whose `import_log.status='succeeded'`. Body shape matches `LatestSnapshotPointer` from `design.md`.
    - With NO snapshots loaded, `GET /api/v1/vehicles/snapshots/latest` returns 404 with body `{"detail": "no snapshots ingested yet"}`.
    - With one `succeeded` and one `failed` snapshot loaded, the endpoint returns the `succeeded` one (the `failed` snapshot is skipped per REQ-11 acceptance).
  - Implement the route + `get_latest_snapshot` service. Use `resolve_snapshot_date(session, None)` internally (or wrap it).
  - Do NOT commit.

## T11 — Read API: `GET /api/v1/vehicles/lookups/{table}` (REQ-9)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/routes.py` (modify — add `/lookups/{table}`)
  - `backend/app/modules/vehicles/services.py` (modify — `list_lookup`)
  - `backend/tests/modules/vehicles/test_routes.py` (modify — lookup-route cases)
- **Depends**: T09
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_routes.py -v -k lookup` — all green.
- **Description**:
  - Extend `test_routes.py` (TDD):
    - `GET /api/v1/vehicles/lookups/degalai` returns `Page[LookupRow]` with the auto-discovered fuel-type codes from the fixture (e.g. `Dyzelinas`, `Benzinas`, `--`).
    - `GET /api/v1/vehicles/lookups/kategorija_klase` returns the vehicle-category lookup.
    - `?sort=code` returns alphabetical order; `?sort=-sort_order` sorts descending by `sort_order` (NULLs last).
    - `?sort=description_en` → 422 (not in the sort whitelist).
    - `GET /api/v1/vehicles/lookups/not_a_table` → 404.
    - Tests assert ONLY on `code` (NOT on `id`) — lookup-row IDs are non-deterministic per the risk register.
  - Implement `list_lookup(session, table_name: str, query: TableQuery) -> Page[LookupRow]` with a hard-coded `dict[str, type[Base]]` mapping the 13 whitelisted table names to their ORM classes.
  - The route raises `HTTPException(404)` for an unknown table name BEFORE running the query (so a malicious caller can't probe for arbitrary table names).
  - Do NOT commit.

## T12 — Performance benchmark (full 917 MB snapshot)

- **Status**: ✅ done (2026-04-26 — benchmark RAN against the real 2.4M-row Jan snapshot; budget BUSTED at 11× overrun [1h 50m vs 10-min target]; killed before COMMIT after capturing root-cause + 3 mitigation paths in `notes.md` § "T12 notes". Loader is functionally correct (2.25M rows inserted in the open tx before kill); the gap is a write-path perf issue documented for follow-up spec `data-ingestion-tp-perf` to ship `COPY`-based load + during-streaming collision-count + index-after-load.)
- **Boundary**:
  - `docs/specs/data-ingestion-tp/notes.md` (modify — append benchmark results)
  - `backend/scripts/benchmark_ingest.py` (create — optional helper script; one-shot, NOT part of the test suite)
- **Depends**: T08, T11
- **Accept**: `notes.md` has a "## Benchmark — full Jan 2026 snapshot" section with: wall-time, peak RSS, rows-per-second, lookup-row counts per table, whether the run is inside or outside the 10-min budget, AND if outside, the chosen mitigation (raise batch size / defer index creation / etc.).
- **Description**:
  - Run `cd backend && uv run python -m app.modules.vehicles.cli ingest --csv ../src/data/Atviri_TP_parko_duomenys.csv --snapshot-date 2026-01-01` against the dev DB (which has the migration applied per T08).
  - Wrap the run in `/usr/bin/time -v` (or the BSD equivalent on macOS — `gtime -v` if available, otherwise `time` + `ps`-sampling) to capture peak RSS.
  - Record results in `notes.md`. If wall-time > 10 minutes, do NOT silently relax the budget; document the mitigation chosen:
    - Option A: raise batch size to 10,000 / 25,000 (larger transactions, more memory).
    - Option B: defer non-critical index creation until after the load (re-create indexes via `CREATE INDEX CONCURRENTLY` post-ingest).
    - Option C: switch from `INSERT ... VALUES` to `COPY ... FROM STDIN` (asyncpg supports raw COPY).
  - The benchmark is a one-shot manual run — NOT a CI test (would be too slow and require the real CSV which lives outside `backend/`).
  - Do NOT commit.

## T13 — Final-gate review (cross-REQ integration test)

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/tests/modules/vehicles/test_final_gate.py` (create — single E2E test exercising every REQ via observable behaviour)
  - `docs/specs/data-ingestion-tp/notes.md` (modify — append final-gate findings + cross-REQ summary)
- **Depends**: T12
- **Accept**:
  - `cd backend && uv run pytest tests/modules/vehicles -v` — every test in the module green (T01–T11 tests + T13's final gate).
  - `make check-backend` — green.
  - `notes.md` has a "## Final-gate findings" section confirming: (a) all 14 tables present in `Base.metadata`; (b) all 8 indexes present (assert via `pg_indexes` query in the test); (c) the four canonical worked-example queries from spec § "Worked-example query patterns" run on the loaded fixture data and return sensible counts; (d) `soft_identity_hash` + `soft_identity_collision_count` behave correctly across two snapshots loaded simultaneously (e.g. a Jan + Apr fixture pair).
- **Description**:
  - Write `test_final_gate.py` (TDD where possible — most of this is integration). Load TWO snapshots (Jan + Apr) via `stream_ingest`, then:
    - REQ-1: assert all 14 tables exist (`pg_tables` query).
    - REQ-2: assert all 8 indexes exist by name (`pg_indexes` query).
    - REQ-3 / REQ-4: re-ingest one snapshot; assert idempotency.
    - REQ-5: assert `import_log` has 3 rows total (2 succeeded + 1 idempotent re-run).
    - REQ-6 + REQ-7: assert bad-data rows + `Nuasmeninta` rows landed correctly (re-uses the T05 fixture).
    - REQ-8 / REQ-9 / REQ-11: hit each route once and assert shape.
    - REQ-13: run the worked-example query #4 ("present in Jan, missing from Apr") against the two-snapshot fixture and assert the count is the deliberately-engineered Δ from the fixture-CSV factory.
  - Append findings to `notes.md` — this is the spec's executable contract per the settings-foundation T07 / table-foundation T07 pattern.
  - Confirm `make check-backend` is green from a clean `git status` (only files inside the spec's Boundary set should be modified).
  - Do NOT commit.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- (empty — HUMAN-GATED; user fills this with the alembic upgrade output)

### T09 notes

- (empty)

### T10 notes

- (empty)

### T11 notes

- (empty)

### T12 notes

- (empty — benchmark numbers go here)

### T13 notes

- (empty — final-gate findings go here)
