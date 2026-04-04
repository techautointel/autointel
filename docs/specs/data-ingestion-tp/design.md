# Design: TP Vehicle-Registry CSV Ingestion

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

A new modular-monolith bounded context lands at `backend/app/modules/vehicles/` (per
ADR-0003) with the standard `models.py` / `schemas.py` / `services.py` / `routes.py`
shape plus `cli.py` (mirroring `app/modules/auth/cli.py`). The CLI streams the
publisher's quarterly CSV row-by-row using stdlib `csv.reader` (the proven pattern
from `backend/scripts/analyze_csv.py`), coerces each row through pure helper
functions in `services.py` (`parse_int`, `parse_float`, `parse_date`,
`compute_row_hash`, `compute_soft_identity_hash`), resolves 13 lookup-table FKs via a
small auto-discovering cache (`get_or_create_lookup`), batches 5,000 rows per
`INSERT ... ON CONFLICT DO NOTHING`, and finally fires the
`soft_identity_collision_count` UPDATE pass against the just-loaded snapshot. A
single Alembic revision creates all 14 tables + 8 indexes; it ships as a HUMAN-GATED
artifact (per CLAUDE.md autonomous-loop policy), so the implementer authors the
file but the orchestrator surfaces `alembic upgrade head` for explicit user
approval. Read endpoints (`/snapshots`, `/snapshots/latest`, `/lookups/{table}`)
reuse `app/core/pagination.py`'s `Page[T]` + `table_query` + `paginate_query`.
The shared `services.resolve_snapshot_date` helper carries the
"default-to-latest" contract documented in REQ-11 so downstream specs inherit it
instead of re-implementing.

## Architecture

```mermaid
flowchart LR
    CSV[Atviri_TP_parko_duomenys.csv] -->|streamed rows| CLI[cli.ingest]
    CLI -->|coerce + lookup-FK + hash| SVC[services]
    SVC -->|batched INSERT ... ON CONFLICT| DB[(Postgres: vehicle_snapshots)]
    SVC -->|auto-discover code| DBL[(Postgres: 13 lookup tables)]
    SVC -->|start / finish row| LOG[(Postgres: import_log)]
    SVC -->|post-stream UPDATE| CC[soft_identity_collision_count]

    Client[HTTP client] -->|GET /api/v1/vehicles/...| ROUTE[routes]
    ROUTE -->|Page[T] + resolve_snapshot_date| SVC
    SVC --> DB
```

## File plan

Files this feature will create or modify. Grouped by module.

### Create

- `backend/app/modules/vehicles/__init__.py` — package marker (empty).
- `backend/app/modules/vehicles/models.py` — SQLAlchemy 2.x typed-mapped ORM
  classes: 13 lookup tables (`Apskritis`, `Degalai`, `DeguluRezimas`,
  `KategorijaKlase`, `VairasDesineje`, `DaeStatusas`, `ValdTipas`,
  `PavaruDezesTipas`, `UzbaigtumoPakopa`, `HibridinesTpKategorija`,
  `ElektrineTp`, `SpecKodas`, `ValdGimDatInt`); the big `VehicleSnapshot`
  table (69 source + 3 derived + 3 identity + 2 metadata columns); and
  `ImportLog`.
- `backend/app/modules/vehicles/schemas.py` — Pydantic v2 response models
  (`SnapshotSummary`, `LatestSnapshotPointer`, `LookupRow`).
- `backend/app/modules/vehicles/services.py` — pure helpers + DB operations:
  - `parse_int`, `parse_float`, `parse_date` (forgiving: NULL on failure).
  - `compute_row_hash` — SHA-256 raw over 69 source columns.
  - `compute_soft_identity_hash` — SHA-256 raw over 9-tuple from REQ-13.
  - `compute_derived_columns` — `vehicle_age_years`, `years_on_lt_roads`,
    `imported_as_used`.
  - `get_or_create_lookup` — auto-discover lookup row by code.
  - `stream_ingest` — orchestrates CSV streaming + batching + import_log.
  - `apply_collision_count_pass` — REQ-13 SQL UPDATE.
  - `resolve_snapshot_date` — REQ-11 contract for default-to-latest.
  - `list_snapshots` / `get_latest_snapshot` / `list_lookup`.
- `backend/app/modules/vehicles/routes.py` — `APIRouter(prefix="/vehicles",
  tags=["vehicles"])` with `GET /snapshots`, `GET /snapshots/latest`,
  `GET /lookups/{table}`.
- `backend/app/modules/vehicles/cli.py` — Typer app exposing
  `ingest --csv <path> --snapshot-date YYYY-MM-DD` (and a placeholder for
  future commands), mirroring `app/modules/auth/cli.py`'s shape (root
  `@app.callback()`, `_run_async` thread-fallback, `_SESSION_FACTORY` test
  seam).
- `backend/alembic/versions/<revision>_vehicles_ingestion.py` — single
  Alembic revision creating 14 tables + 8 indexes. HUMAN-GATED.
- `backend/tests/modules/vehicles/__init__.py` — package marker.
- `backend/tests/modules/vehicles/conftest.py` — fixture-CSV factory used by
  multiple integration tests; emits a small synthetic CSV covering the
  edge-case matrix (normal M1, `Nuasmeninta`, 18M-kg outlier, all-dates
  missing, L-class motorcycle, three-row collision group, year-`6074`).
- `backend/tests/modules/vehicles/test_models.py` — column-shape unit tests
  + `Base.metadata.create_all` smoke test against testcontainer.
- `backend/tests/modules/vehicles/test_parsers.py` — unit tests for
  `parse_int` / `parse_float` / `parse_date` / `compute_derived_columns`.
- `backend/tests/modules/vehicles/test_soft_identity.py` — exhaustive unit
  tests for `compute_soft_identity_hash` (REQ-13).
- `backend/tests/modules/vehicles/test_row_hash.py` — unit tests for
  `compute_row_hash` (REQ-3 stable across re-runs, NULL-vs-empty
  distinguishable).
- `backend/tests/modules/vehicles/test_cli_ingest.py` — integration tests
  hitting the testcontainer Postgres: streaming load, lookup auto-discover,
  idempotency (REQ-4), `import_log` lifecycle (REQ-5), `Nuasmeninta`
  pass-through (REQ-7), bad-data tolerance (REQ-6).
- `backend/tests/modules/vehicles/test_collision_count.py` — integration
  test for `apply_collision_count_pass` (REQ-13 second-pass).
- `backend/tests/modules/vehicles/test_routes.py` — integration tests for
  `GET /snapshots`, `/snapshots/latest`, `/lookups/{table}` (REQ-8, REQ-9,
  REQ-11).
- `docs/specs/data-ingestion-tp/notes.md` — risk-register + benchmark
  results + final-gate findings (created in T01, appended throughout).

### Modify

- `backend/alembic/env.py` — add
  `from app.modules.vehicles import models as _vehicles_models  # noqa: F401`
  so the new tables register on `Base.metadata` for autogenerate.
- `backend/app/api/main.py` — `from app.modules.vehicles.routes import router
  as vehicles_router` + `api_router.include_router(vehicles_router)`.

## Data model

### `vehicle_snapshots` (the big table)

- 69 source columns (verbatim names from `docs/findings.md` + the 3 typo
  corrections from spec § "Pre-resolved decisions" #3 — data-file names are
  authoritative). Source-column types inferred from
  `docs/data-analysis/tp-parko-report.md`:
  - 24 `BigInteger` (`NUOSAVA_MASE`, `MAKS_MASE`, `DARBINIS_TURIS`,
    `GALIA`, `SUKIU_SK`, `CO2_KIEKIS`, `CO2_KIEKIS_WLTP`, `RIDA`, ...).
  - 6 `Float` (`GALIA_ELEKTR`, `CO2_SUMAZEJIMAS_NEDC`, `CO2_SUMAZEJIMAS_WLTP`,
    `ELEKTR_ENERG_SANAUD_WLTP_E`, `ELEKTRINE_RIDA_WLTP_E`,
    `GALIOS_MASES_SANT`).
  - 4 `Date` (`PIRM_REG_DATA`, `PIRM_REG_DATA_LT`, `GALIOJIMO_LAIK`,
    `PASKUTINES_REG_DATA`).
  - 13 lookup-FK `Integer` columns (`*_id` → `<lookup>.id`), nullable, indexed
    where REQ-2 demands.
  - Remaining strings (`Text` or `String(N)` per max observed length).
- Snapshot identity: `snapshot_date Date NOT NULL`, `row_hash bytea(32) NOT NULL`.
  PK = `(snapshot_date, row_hash)`.
- Derived columns (all nullable): `vehicle_age_years Integer`,
  `years_on_lt_roads Integer`, `imported_as_used Boolean`.
- Identity columns (REQ-13): `soft_identity_hash bytea(32) NOT NULL`,
  `is_anonymized Boolean NOT NULL`, `soft_identity_collision_count Integer
  NULL` (populated by the second pass).
- Indexes (REQ-2, 8 total — one is the PK, the rest are explicit):
  - `(snapshot_date)` — implicit via PK leading column, but ship as explicit
    index for unambiguous count(*) plans.
  - `(snapshot_date, kategorija_klase_id)`
  - `(snapshot_date, apskritis_id)`
  - `(snapshot_date, degalai_id)`
  - `(snapshot_date, vald_tipas_id)`
  - `(gamybos_metai)`
  - `(pirm_reg_data_lt)`
  - `(soft_identity_hash, snapshot_date)` — REQ-2 + REQ-13 second-pass.

### 13 lookup tables (uniform shape)

```sql
CREATE TABLE <lookup_name> (
    id              SERIAL PRIMARY KEY,
    code            TEXT NOT NULL UNIQUE,    -- literal CSV string
    description_en  TEXT NULL,
    description_lt  TEXT NULL,
    sort_order      INTEGER NULL
);
```

Names: `apskritis`, `degalai`, `degalu_rezimas`, `kategorija_klase`,
`vairas_desineje`, `dae_statusas`, `vald_tipas`, `pavaru_dezes_tipas`,
`uzbaigtumo_pakopa`, `hibridines_tp_kategorija`, `elektrine_tp`, `spec_kodas`,
`vald_gim_dat_int`.

### `import_log`

```sql
CREATE TABLE import_log (
    id                 SERIAL PRIMARY KEY,
    snapshot_date      DATE NOT NULL,
    source_file_path   TEXT NOT NULL,
    row_count_in       INTEGER NOT NULL DEFAULT 0,
    row_count_loaded   INTEGER NOT NULL DEFAULT 0,
    row_count_skipped  INTEGER NOT NULL DEFAULT 0,
    started_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at        TIMESTAMPTZ NULL,
    status             TEXT NOT NULL,           -- enum: 'running' | 'succeeded' | 'failed'
    error_summary      TEXT NULL
);
```

(Status is a Postgres enum or a string-with-CHECK — the implementer chooses;
SQLAlchemy `Enum` with `native_enum=True` is the default in this codebase per
the auth `Base`.)

### Pydantic schemas

```python
class SnapshotSummary(BaseModel):
    snapshot_date: date
    row_count: int
    imported_at: datetime | None
    status: Literal["running", "succeeded", "failed"]

class LatestSnapshotPointer(BaseModel):
    snapshot_date: date
    row_count: int
    imported_at: datetime

class LookupRow(BaseModel):
    code: str
    description_en: str | None
    description_lt: str | None
    sort_order: int | None
```

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/snapshots` | `?page&page_size&sort` (sort whitelist: `snapshot_date`, `row_count`) | `Page[SnapshotSummary]` | open (per existing module convention; gated later by `auth-foundation` if dashboards adopt it) |
| GET | `/api/v1/vehicles/snapshots/latest` | — | `LatestSnapshotPointer` (404 when none) | open |
| GET | `/api/v1/vehicles/lookups/{table}` | `?page&page_size&sort` (sort whitelist: `code`, `sort_order`); `{table}` whitelist enforced | `Page[LookupRow]` (404 on bad table) | open |

OpenAPI delta is auto-generated; frontend client regenerated via `make
generate-client` (no frontend work in this spec, but the regenerated client is
consumed by downstream dashboard specs).

## CLI contract

```sh
cd backend && uv run python -m app.modules.vehicles.cli ingest \
    --csv ../src/data/Atviri_TP_parko_duomenys.csv \
    --snapshot-date 2026-01-01
```

Behaviour:

- Inserts an `import_log(status='running')` row before the first INSERT batch.
- Streams rows, batches 5,000 per `INSERT ... ON CONFLICT (snapshot_date,
  row_hash) DO NOTHING RETURNING ...` so the loader can count loaded vs
  skipped per batch.
- Auto-creates lookup-table rows on the fly (per-snapshot lookup cache lives
  in memory; cache is `dict[str, int]` per lookup; flush at end of batch).
- After the stream completes, runs the REQ-13 collision-count UPDATE inside
  the same transaction.
- Updates the `import_log` row to `status='succeeded'` (or `'failed'` on
  exception) with final counters before exit.
- Exit code 0 on success or idempotent re-run.

## Test strategy

- **Unit (pytest, no DB)**:
  - `parse_int` / `parse_float` / `parse_date` — empty, `--`, `Nuasmeninta`,
    valid, malformed (the 18M-kg case, year-`6074`), whitespace-padded.
  - `compute_row_hash` — same input → same bytes; differing in any one
    column → different bytes; NULL vs empty distinguishable.
  - `compute_soft_identity_hash` — full 9-field permutation matrix; anonymized
    rows collide; non-anonymized identical-9-tuple rows collide; differing
    in any one of the nine fields → distinct.
  - `compute_derived_columns` — all-dates-missing → all NULL; happy path;
    `imported_as_used` when `PIRM_REG_DATA < PIRM_REG_DATA_LT`.
- **Model unit (testcontainer schema-only)**:
  - `test_models.py` runs `Base.metadata.create_all` and asserts every
    expected table + column + index exists.
- **Integration (testcontainer Postgres)**:
  - `test_cli_ingest.py` — full CLI path against a 50-row hand-crafted
    fixture covering the edge-case matrix (REQ-10 acceptance bullet).
  - `test_collision_count.py` — fixture with three identical-9-tuple rows;
    asserts `count = 3` on each.
  - `test_routes.py` — load 2 snapshots, hit each endpoint, assert shape
    + pagination + 404 paths.
- **Performance benchmark (manual T12 task, NOT in CI)**:
  - Run the CLI against the real 917 MB Jan snapshot. Record wall-time +
    peak RSS in `notes.md`. Assert < 10 min; document mitigation if not.
- **No frontend, no e2e** — this is a backend-only schema/CLI/API spec.

## Risks & rollback

- **Risk**: `soft_identity_hash` composition is load-bearing for cross-snapshot
  queries. A single-character bug in field-order or null-handling produces
  hashes that don't match across snapshots → breaks every Q4-style query.
  - **Mitigation**: `test_soft_identity.py` has the most thorough test
    coverage of any unit-test file in this spec (T04). Each of the 9 fields
    has at least 2 dedicated test cases (changed-vs-baseline + null-vs-empty
    where applicable).
- **Risk**: Lookup-table auto-discovery introduces non-determinism (different
  test runs may insert lookup rows in different orders → different IDs).
  - **Mitigation**: tests assert ONLY on lookup-row `code`, never on `id`.
    Helper signature `get_or_create_lookup(session, model, code) -> int`
    encapsulates the upsert.
- **Risk**: Forgiving type coercion masks publisher data errors silently.
  - **Mitigation**: REQ-6 mandates a debug-level log line per parse-failure.
    `parse_*` helpers accept a `column_name` arg + a logger and emit
    `vehicles.parse_failure` with `column` + raw value. Tests assert the
    log line is emitted.
- **Risk**: Collision-count UPDATE pass scales as O(N²) without an index.
  - **Mitigation**: T07's Alembic migration creates the
    `(soft_identity_hash, snapshot_date)` index BEFORE the migration
    completes. T06's integration test asserts the index exists via
    `pg_indexes` before running the UPDATE on the fixture.
- **Risk**: Streaming + batching memory. A 917 MB CSV streamed without
  batching will OOM; the small fixtures in T05's integration tests won't
  catch it.
- **Mitigation**: T12 runs the full benchmark and records peak RSS in
  `notes.md`. CLI uses `csv.reader` (line-buffered) and a fixed-size batch
  list that's `clear()`ed every 5,000 rows.
- **Risk**: HUMAN-GATED migration + no auto-commit ⇒ T08 cannot proceed
  without explicit user action. T09–T12 require the schema to exist in the
  testcontainer (which gets it via `Base.metadata.create_all`, NOT via
  Alembic) so the integration tests CAN run before T08 — but the production
  /staging deployment cannot.
  - **Mitigation**: T08 is an explicit human-gate task with no implementer
    work; the orchestrator surfaces it but does not auto-run.
- **Risk**: Testcontainer overhead (each integration test spins up a fresh
  Postgres container) → slow `make check-backend`.
  - **Mitigation**: per the existing `conftest.py`, the testcontainer is
    session-scoped and the engine is function-scoped; per-test schema
    re-creation is fast. Reuse `async_db_session` aggressively.
- **Rollback**: `git revert <range>` is safe for code; the Alembic
  migration ships a working `downgrade()` that drops the 14 tables in
  reverse-FK order so the DB can be unwound. `delete from vehicle_snapshots
  where snapshot_date = :date` is the per-snapshot rollback inside an
  applied schema.

## Dependencies

Upstream specs that must be done first:

- `docs/specs/sqlalchemy-setup/spec.md` — provides `Base`, async engine,
  `async_db_session` fixture (already shipped).
- `docs/specs/table-foundation/spec.md` — provides `Page[T]`, `TableQuery`,
  `paginate_query` (already shipped at `app/core/pagination.py`).
- `docs/specs/auth-foundation/spec.md` — provides the `cli.py` shape that
  T05's CLI mirrors (already shipped).

This spec is the upstream dependency for every Level-1+ dashboard spec
(DB-1 Fleet Overview, DB-3 Regional Distribution, DB-4 Fuel & Emissions),
the `delta-tracker` spec, and any future cross-snapshot analytics work.

## Decisions recorded

- No new ADR triggered by this spec (decisions are feature-local — see
  spec.md § "Pre-resolved decisions"). If a future `delta-tracker` spec
  adopts the same `soft_identity_hash` model THAT is the moment to
  promote the model to an ADR.
