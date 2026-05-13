# Design: Regitra Auto-Ingest (Daily Upstream Pull)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

A thin automation layer on top of the existing `vehicles` ingest primitive
(`stream_ingest`) — no changes to the row-level pipeline or its 13-task
test suite. The new code lands inside the `vehicles` bounded context
(ADR-0003 / ADR-0017) as one new module file (`auto_ingest.py`), one new
Celery task in a new `tasks.py`, one new CLI subcommand on the existing
Typer app, and one new `_BEAT_SCHEDULE` entry next to the three
`ev_charging` entries (ADR-0008). A single Alembic revision adds two
nullable columns to `import_log`. The hot path is HEAD-only on no-change
days (single `httpx.AsyncClient` request, no DB write, single info log
line); on a change the service streams the ZIP to a timestamped cache
subdir, extracts defensively (10× size guard), invokes `stream_ingest`,
and then issues a narrow UPDATE against the freshly-created `import_log`
row to populate `upstream_last_modified` + `upstream_etag` so the next
day's HEAD compare has an anchor. Failures (HEAD / download / extract /
ingest) write a baseline `failed` row with the upstream columns populated
so the next day's HEAD still has a reference point. A 7-day retention
prune runs in `finally` regardless of run outcome. The closest prior art
is `ev-charging-infrastructure`, and the migration / service / CLI /
celery-task / final-gate task breakdown mirrors that spec.

## Architecture

```mermaid
flowchart LR
    BEAT[Celery beat<br/>04:00 UTC daily] --> TASK[girena.vehicles.<br/>regitra_auto_ingest task]
    CLI[python -m app.modules.vehicles.cli<br/>regitra-pull --force?] --> SVC
    TASK --> SVC[auto_ingest.<br/>auto_ingest_if_new]
    SVC -->|HEAD| URL[Regitra URL<br/>Atviri_TP_parko_duomenys.zip]
    SVC -->|compare against latest| LOG1[(import_log<br/>most-recent<br/>succeeded row)]
    SVC -->|match → no-op| EXIT1[exit 0<br/>no row written]
    SVC -->|mismatch / --force / first run| GET[streaming GET<br/>httpx.AsyncClient]
    GET --> DISK[cache subdir<br/>YYYY-MM-DDTHH-MM-SSZ/<br/>regitra.zip]
    DISK --> ZIP[zipfile.ZipFile<br/>10× size guard]
    ZIP --> CSV[Atviri_TP_parko_<br/>duomenys*.csv]
    CSV --> INGEST[services.stream_ingest<br/>existing primitive]
    INGEST --> LOG2[(import_log<br/>new succeeded/failed row)]
    SVC -->|post-update<br/>by source_file_path +<br/>started_at &gt;= pre-invoke ts| LOG2
    SVC -->|on any uncaught exception<br/>write baseline failed row| LOG2
    SVC -->|finally| PRUNE[prune cache subdirs<br/>older than 7 days]
```

## File plan

### Create — backend

- `backend/app/modules/vehicles/auto_ingest.py` — the new module:
  - `resolved_cache_dir(settings) -> Path` + `make_run_dir(settings) -> Path` helpers
  - `auto_ingest_if_new(session, *, settings, force=False) -> AutoIngestResult` orchestrator
  - `_head_request`, `_stream_download`, `_extract_zip`, `_update_upstream_columns`, `_write_failed_baseline`, `_prune_old_cache_dirs` private helpers
  - `AutoIngestResult` dataclass: `outcome: Literal["skipped","succeeded","failed"]`, `import_log_id: int | None`, `error_summary: str | None`
- `backend/app/modules/vehicles/tasks.py` — Celery task `regitra_auto_ingest` named `girena.vehicles.regitra_auto_ingest` (file may already exist for `parts.tasks.refresh_parts_demand_estimate` — verify in T05; if absent, create)
- `backend/alembic/versions/<rev>_import_log_upstream_columns.py` — single revision: 2 ALTER TABLE ADD COLUMN statements; both nullable; downgrade drops them in reverse order
- `backend/tests/modules/vehicles/fixtures/regitra_sample.zip` — tiny ZIP (~1 KB) containing a 2-3-row `Atviri_TP_parko_duomenys_sample.csv` (full 69-column header, 2-3 representative rows) — used by T03 / T06
- `backend/tests/modules/vehicles/fixtures/regitra_oversized.zip` — fixture with a member that decompresses to > 10× the on-disk ZIP size — used by T03's size-guard test
- `backend/tests/modules/vehicles/test_auto_ingest.py` — unit tests for `auto_ingest.py` (HEAD match no-op, mismatch path, --force, size-guard, failure → baseline row, idempotent re-ingest, retention prune, helpers)
- `backend/tests/modules/vehicles/test_regitra_cli.py` — `CliRunner` tests for the `regitra-pull` subcommand
- `backend/tests/modules/vehicles/test_regitra_tasks.py` — beat-schedule presence + task-callable + delegates-to-service smoke
- `backend/tests/modules/vehicles/test_regitra_final_gate.py` — cross-REQ E2E (no-change → new-file → failure flow against the fixture, with 401/DB-state sanity)
- `docs/specs/regitra-auto-ingest/notes.md` — risk register + per-task notes + final-gate findings

### Modify — backend

- `backend/app/modules/vehicles/models.py` — `ImportLog` gains two `Mapped[...]` attributes:
  - `upstream_last_modified: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)`
  - `upstream_etag: Mapped[str | None] = mapped_column(String, nullable=True)`
- `backend/app/modules/vehicles/cli.py` — register new `regitra-pull` subcommand next to `ingest` (line ~151); pass `--force` bool flag through to the service
- `backend/app/core/celery.py` — add `app.modules.vehicles` to `autodiscover_tasks` (verify — may already be present implicitly via `app.modules.parts`); install one new `_BEAT_SCHEDULE` entry `regitra_auto_ingest` with `crontab(hour="4", minute="0")` and task name `girena.vehicles.regitra_auto_ingest`
- `backend/app/core/config.py` — add two settings next to the `EV_*` block:
  - `REGITRA_TP_SOURCE_URL: str` default `"https://www.regitra.lt/wp-content/uploads/failai/Atviri_TP_parko_duomenys.zip"`
  - `REGITRA_AUTO_INGEST_CACHE_DIR: Path` default `/tmp/regitra-auto-ingest/` in production, `./data/regitra-cache/` otherwise (env-aware computed_field OR a model_validator that sets the default per `ENVIRONMENT`)
- `backend/tests/modules/vehicles/test_models.py` — extend the `ImportLog` column-shape assertions to cover the two new nullable columns
- `Makefile` — add two targets `regitra-pull` + `regitra-pull-force` next to existing CLI targets

### Out of scope

- No frontend changes (no `make generate-client`)
- No new external dependencies (`httpx`, `zipfile` stdlib, `pydantic-settings`, `typer`, `celery` already in `pyproject.toml`)
- No changes to `vehicle_snapshots`, the 13 lookup tables, hash functions, read API, or `stream_ingest`'s public signature

## Data model

Two new nullable columns on the existing `import_log` table — no new tables, no new indexes, no new constraints.

```python
# backend/app/modules/vehicles/models.py — ImportLog additions (sketch)
class ImportLog(Base):
    __tablename__ = "import_log"
    # ... existing 10 columns (id, snapshot_date, source_file_path,
    # row_count_*, started_at, finished_at, status, error_summary) ...

    upstream_last_modified: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    upstream_etag: Mapped[str | None] = mapped_column(String, nullable=True)
```

Historical rows: NULL in both columns (REQ-1 acceptance).

## API contract

No HTTP contract changes. This spec is backend-only, CLI + Celery-task surface only.

| Surface | Invocation | Behavior |
|---|---|---|
| CLI | `python -m app.modules.vehicles.cli regitra-pull` | HEAD-compare; download + ingest on mismatch |
| CLI | `python -m app.modules.vehicles.cli regitra-pull --force` | Skip HEAD; always download + ingest |
| Celery beat | `girena.vehicles.regitra_auto_ingest` @ 04:00 UTC daily | Same as CLI without `--force` |
| Make | `make regitra-pull` | Wraps the CLI without `--force` |
| Make | `make regitra-pull-force` | Wraps the CLI with `--force` |

Exit codes: `0` on no-op skip and on successful ingest; non-zero on REQ-7 failure (uncaught exception). OpenAPI delta: none. Frontend client regeneration: not needed.

## Test strategy

- **Unit (pytest, mocked `httpx`)**:
  - HEAD-match no-op: latest `import_log` row carries `upstream_last_modified` + `upstream_etag` that match the mocked HEAD response → service returns `outcome="skipped"`, no DB write, no download.
  - HEAD-mismatch / first-run: mocked HEAD differs (or no prior succeeded row) → service downloads + extracts + invokes `stream_ingest` against `regitra_sample.csv` → one new `import_log` row exists with both upstream columns populated.
  - `--force` short-circuit: no HEAD call issued; goes straight to download + ingest.
  - One-of-two upstream-cols-present: conservative mismatch path.
  - 10× size guard: `regitra_oversized.zip` triggers an `AbortExtractionError`, baseline failed row written with `error_summary` truncated to ≤4096 bytes.
  - HEAD failure baseline: mocked HEAD raises → failed row written with `source_file_path` = URL, both upstream cols NULL.
  - Idempotent re-ingest: pre-load the fixture once; re-ingest the same fixture → `row_count_loaded==0`, `row_count_skipped==row_count_in`, exit 0, upstream cols still updated.
  - Retention prune: pre-create 4 cache subdirs (2 older than 7 days, 1 younger, 1 foreign-name) → only the 2 old ISO-8601-named ones removed; foreign + young ones intact.
  - `resolved_cache_dir` / `make_run_dir`: env-aware defaults verified via `monkeypatch.setattr(settings, "ENVIRONMENT", ...)`.
- **Integration (pytest + testcontainer Postgres)**:
  - `test_regitra_final_gate.py` exercises: pre-seed a successful `import_log` row → HEAD-match no-op → mock HEAD changes → mismatch path produces a new row with upstream cols populated → simulated failure produces a baseline failed row. Single test function asserts all three branches end-to-end.
- **CLI**:
  - `CliRunner.invoke(app, ["regitra-pull"])` exits 0 on a mocked no-op skip; exits 0 on a mocked success; exits non-zero on a forced exception. `--force` flag round-trips through to the service kwarg (assert via spy / monkeypatch).
- **Celery tasks**:
  - `celery_app.conf.beat_schedule["regitra_auto_ingest"]["task"] == "girena.vehicles.regitra_auto_ingest"`; schedule equals `crontab(hour="4", minute="0")`.
  - `celery_app.tasks["girena.vehicles.regitra_auto_ingest"]` resolves to a real callable.
  - Task body delegates to `auto_ingest_if_new` (assert via `inspect.getsource` substring check, mirroring ev-charging T08).
- **Migration**: covered by the existing `alembic check` step in the gate; `test_models.py` column-shape assertion is the contract pin.

## Risks & rollback

- **Risk 1 — `stream_ingest` lookup race**: REQ-5 implementer note requires looking up the just-created `import_log` row by `source_file_path` equal to the CSV path AND `started_at >= ts_pre_invoke`. If two `stream_ingest` invocations ever ran concurrently the lookup could match the wrong row. The Celery beat schedule runs serially (one invocation per day) and the CLI is operator-driven, so concurrent invocations are not expected; the `source_file_path` equality plus the pre-invoke `started_at` lower bound is strict enough in practice. **Mitigation**: document the constraint in the auto-ingest service docstring; if the operator runs the CLI while the beat task is mid-flight, the worst case is a duplicate `failed` baseline row (one extra audit row, no data corruption).
- **Risk 2 — fixture size**: the live ZIP is ~155 MB; a fixture that mirrors it would bloat the repo. The test fixture is a ~1 KB ZIP containing a 2-3-row CSV with the full 69-column header. The 10× size-guard test uses a deliberately-crafted ZIP whose decompressed contents exceed 10× the on-disk size (small absolute values: a 200-byte ZIP that decompresses to 5 KB hits the guard).
- **Risk 3 — `stream_ingest` ImportLog lookup contract**: the existing function writes the `import_log` row via the same `session` it receives and re-INSERTs a `failed` row on exception in a fresh transaction. The post-update lookup contract in REQ-5 ("`source_file_path` equality + `started_at >=` pre-invoke timestamp") is feasible BOTH on success (single committed row) AND on failure (separate failed-baseline row also committed). Verified during planning by reading `services.py:2018-2128`. The auto-ingest service must NOT touch any field on the matched row except the two new upstream columns. **Mitigation**: capture `ts_pre_invoke = datetime.now(tz=UTC)` immediately before calling `stream_ingest`; on return (or on exception caught from the call), `SELECT id FROM import_log WHERE source_file_path = :path AND started_at >= :ts ORDER BY started_at DESC LIMIT 1` and UPDATE only the two new columns.
- **Risk 4 — Worker VM `/tmp` may be tmpfs / RAM-backed**: 155 MB ZIP + ~1 GB extracted CSV = ~1.2 GB RAM if `/tmp` is tmpfs on the worker VM. **Mitigation**: T03 implementer surfaces a check (`mount | grep '/tmp'`) in `notes.md` against the production worker VM (ADR-0010 GCE VM); if tmpfs, override `REGITRA_AUTO_INGEST_CACHE_DIR=/var/tmp/regitra-auto-ingest/` (or a mounted Docker volume) via Secret Manager / environment without code change. The default is unchanged in this spec.
- **Risk 5 — HEAD ETag formatting variability**: strong vs weak ETags (`"abc"` vs `W/"abc"`). The compare uses byte-equality against the value persisted in the previous run; if Regitra switches CDN and the formatting changes, every subsequent day's compare will fail-mismatch (over-pull, not under-pull). **Mitigation**: documented in `notes.md`; conservative default. A future spec can normalize ETag formatting if it becomes a problem.
- **Risk 6 — Migration is technically schema-additive but `alembic upgrade head` is still HUMAN-GATED by default**: per CLAUDE.md autonomous-loop policy, schema changes are surfaced for operator approval. The user's `feedback_apply_migrations` memory grant lets the implementer apply the migration directly inside T01 — same convention as ev-charging T01. Migration is reversible via `alembic downgrade -1` (drops the two columns).

**Rollback**: `git revert <commit>` + `alembic downgrade -1` rolls the schema back cleanly. No cross-spec coupling. The CLI subcommand, the Celery beat entry, and the auto_ingest module disappear with the revert; the existing manual `ingest` CLI is unaffected because the new feature does NOT modify `stream_ingest` or its signature.

## Dependencies

Upstream specs that must be done first:
- `docs/specs/data-ingestion-tp/spec.md` (provides `stream_ingest` and the `ImportLog` table baseline) — ✅ shipped
- `docs/specs/data-ingestion-tp-perf/spec.md` (provides the COPY-pipeline `stream_ingest` this spec dispatches into) — ✅ shipped

## Decisions recorded

None — this spec is a thin automation layer that does not warrant a new ADR. The relevant existing ADRs (cited above): ADR-0003 (modular monolith), ADR-0008 (Celery beat), ADR-0011 (Logfire + Sentry observability), ADR-0017 (module shape).
