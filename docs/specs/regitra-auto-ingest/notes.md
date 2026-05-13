# Implementation notes — Regitra Auto-Ingest

Risks + per-task notes + final-gate findings. Owned by the implementer
and debugger threads. See `design.md` § "Risks & rollback" for the
canonical phrasing; this file copies the bullets so each task surfaces
the live state alongside them.

## Risks (seeded from design.md § Risks & rollback)

- **Risk 1 — `stream_ingest` lookup race**: REQ-5 lookup is
  `source_file_path` equal to the CSV path AND `started_at >= ts_pre_invoke`.
  Concurrent invocations could match the wrong row. Beat is daily / serial
  and CLI is operator-driven, so concurrent invocations are not expected.
  Worst case: a duplicate `failed` baseline row — one extra audit row, no
  data corruption. Documented in the auto-ingest service docstring (T03).
- **Risk 2 — Fixture size**: live ZIP is ~155 MB. Repo fixture is a
  ~1 KB ZIP containing a 2-3-row CSV with the full 69-column header
  (T03). The 10× size-guard fixture is a 200-byte ZIP that decompresses
  to >2 KB so the guard fires deterministically.
- **Risk 3 — `stream_ingest` ImportLog lookup contract**: `services.py`
  writes a `running` row on entry, transitions to `succeeded`/`failed`
  on commit, AND re-INSERTs a fresh `failed` baseline row on uncaught
  exception. Post-update lookup contract works on both branches.
  Auto-ingest UPDATE must touch ONLY the two new upstream columns —
  reviewer guard. **T03 pre-flight: re-read `services.py:2014-2128`
  before writing the post-update logic; if anything changed, append the
  finding here BEFORE writing.**
- **Risk 4 — Worker VM `/tmp` may be tmpfs / RAM-backed**: 155 MB ZIP
  + ~1 GB CSV ≈ 1.2 GB RAM if `/tmp` is tmpfs. **T03 implementer
  surfaces a `mount | grep '/tmp'` deployment-time follow-up here against
  the production GCE worker VM (ADR-0010); if tmpfs, override
  `REGITRA_AUTO_INGEST_CACHE_DIR=/var/tmp/regitra-auto-ingest/` (or a
  mounted Docker volume) via Secret Manager / environment — no code
  change.** Placeholder for the actual mount-type finding:
  - [ ] T03 — worker VM `/tmp` mount type verified: __FILL_IN__.
- **Risk 5 — HEAD ETag formatting variability**: strong vs weak ETags
  (`"abc"` vs `W/"abc"`). Compare uses byte-equality against the
  previous run's persisted value; CDN-format flip causes over-pull
  (every subsequent compare fail-mismatches), never under-pull. A
  future spec can normalize ETag formatting if it becomes a problem.
- **Risk 6 — Migration is schema-additive but `alembic upgrade head` is
  still HUMAN-GATED by default per CLAUDE.md**: the user's
  `feedback_apply_migrations` memory grant lets the implementer apply
  it directly inside T01. Reversible via `alembic downgrade -1` (drops
  both columns).

## Final-gate findings

Final-gate integration test landed at
`backend/tests/modules/vehicles/test_regitra_final_gate.py`. 5/5 cases
green in ~4.5s under `uv run pytest`. Cross-REQ flow exercised in a
single asyncio test function (`test_cross_req_full_flow_new_file_then_no_op_then_failure`)
that runs three sequential phases against the testcontainer Postgres
session (no live network — `httpx.AsyncClient` is monkey-patched
module-locally).

REQ-to-test mapping:

- **REQ-1** → `test_req1_import_log_has_new_upstream_columns` — queries
  `information_schema.columns` for `import_log.upstream_last_modified`
  + `import_log.upstream_etag`; asserts both are present, both are
  `is_nullable='YES'`, types are `timestamp with time zone` + a
  text-like type (`text`/`character varying`). Live test schema is the
  source of truth — same surface Alembic / production consult.
- **REQ-2 (no-op)** → cross-flow Phase 2 — second invocation with the
  SAME HEAD headers returns `outcome='skipped'`, `import_log_id is None`,
  row count unchanged from Phase 1 (1 → 1), the Phase 2 fake client
  saw exactly 1 HEAD call and 0 stream calls.
- **REQ-2 (new-file) + REQ-4 + REQ-5** → cross-flow Phase 1 — empty DB
  + mocked HEAD (`Last-Modified: Mon, 12 May 2026 04:00:00 GMT`,
  `ETag: "final-gate-phase1-etag"`) + streamed tiny fixture ZIP →
  `outcome='succeeded'`, one `import_log` row with `status='succeeded'`,
  both upstream columns populated (UTC datetime + verbatim ETag), CSV
  extracted to the timestamped run-dir and `source_file_path` ends in
  `.csv`. After the cross-flow test the table has 1 succeeded row +
  1 failed row (Phase 3); after the standalone `force` test the table
  has 1 seeded row + 1 succeeded row.
- **REQ-3** → `test_req3_force_bypasses_head_in_final_gate` — pre-seed
  a row whose upstream cols WOULD have matched; with `force=True`, the
  fake client sees 0 HEAD calls and ≥1 stream call; outcome is
  `succeeded`.
- **REQ-7** → cross-flow Phase 3 — mid-stream `httpx.ReadError` raised
  from `aiter_bytes`. Outcome `failed`; one new row with `status='failed'`,
  `error_summary` is single-line (no `\n`), ≤4096 bytes, upstream cols
  populated because HEAD made it back. The Phase 1 row is verified
  byte-identical (`status='succeeded'`, `upstream_etag` unchanged) —
  proves the post-update lookup contract scopes correctly per REQ-5
  implementer note.
- **REQ-9** → `test_req9_regitra_pull_cli_registered_with_force_option`
  — Typer-app introspection via `typer.main.get_command` shows both
  `ingest` and `regitra-pull` in the Click command registry; the
  `regitra-pull` command exposes a `force` param defaulting to `False`.
- **REQ-10** → `test_req10_beat_schedule_has_regitra_entry_at_04_00_utc`
  — `celery_app.conf.beat_schedule['regitra_auto_ingest']` exists,
  `task='girena.vehicles.regitra_auto_ingest'`, schedule is a
  `crontab` with `hour={4}` + `minute={0}` (single values, not
  wildcards); the task name is registered on `celery_app.tasks`
  after `loader.import_default_modules()` + explicit
  `app.modules.vehicles.tasks` import; the wrapper's source contains
  `auto_ingest_if_new` (no duplicated logic).

Acceptance bullets:

- (a) **Migration applied + new columns present**: confirmed live via
  the REQ-1 `information_schema.columns` query inside the testcontainer
  Postgres. Both `upstream_last_modified` (`TIMESTAMPTZ`, nullable) and
  `upstream_etag` (`VARCHAR`/`TEXT`, nullable) exist on `import_log`.
- (b) **HEAD-match no-op writes no row**: confirmed in Phase 2 of the
  cross-flow test. Row count unchanged (`phase1_count == phase2_count`)
  and the fake client observed 0 stream calls.
- (c) **HEAD-mismatch path writes one succeeded row with upstream cols
  populated**: confirmed in Phase 1 — `await _count_import_logs(session)`
  goes from 0 → 1, the row's `upstream_last_modified` parses to the
  exact UTC datetime from the mocked header, `upstream_etag` matches
  byte-for-byte, `source_file_path` points at an existing `.csv` inside
  the timestamped run-dir.
- (d) **Failure path writes one failed baseline row**: confirmed in
  Phase 3 — total count goes 1 → 2, latest row is `status='failed'`
  with single-line ≤4 KB `error_summary` and both upstream cols
  populated.
- (e) **Retention prune deletes only old ISO-8601-named dirs**: not
  re-exercised here (covered in detail by T03's
  `test_auto_ingest_retention_prunes_older_than_7_days`); the final-gate
  test deliberately keeps the prune surface untouched so the cross-flow
  assertions stay focused on the multi-phase REQ-2/5/7 narrative. The
  T03 case asserts young (1d) + foreign-name dirs survive while
  ISO-named 8d-old + 40d-old dirs are pruned, plus the REQ-8
  third-bullet prune-failure-tolerance case.
- (f) **Beat schedule contains the new entry at 04:00 UTC**: confirmed
  by `test_req10_beat_schedule_has_regitra_entry_at_04_00_utc`. The
  schedule is a real `celery.schedules.crontab` instance with
  `hour={4}` and `minute={0}` (single-value form, not wildcard); the
  `task=` string resolves to a registered task on `celery_app.tasks`
  after autodiscovery materializes the vehicles tasks module.
- (g) **Worker-VM `/tmp` mount-type deployment follow-up (Risk 4)**:
  carried over from T03 notes — when the production GCE worker VM
  comes up, run `mount | grep '/tmp'`; if tmpfs, override
  `REGITRA_AUTO_INGEST_CACHE_DIR=/var/tmp/regitra-auto-ingest/` via
  Secret Manager / environment so the ~155 MB ZIP + ~1 GB CSV land
  on disk-backed storage. No code change in this spec; remains a
  deployment-time todo. Risk 4 placeholder in this notes file still
  needs the operator to fill in the actual mount-type finding.

Gate state at T06 close:

- `make check-backend` outcome: **scoped-green except the carry-forward
  `test_stream_ingest_perf.py::test_index_ddl_constant`** (1 failed,
  1810 passed, 1 skipped, 2 xfailed, 1 xpassed in ~7m 49s). This is
  the same pre-existing failure carried forward through T01–T05 and
  the entire `ev-charging-infrastructure` feature. No T06-introduced
  regressions. ruff / ruff format / mypy / vulture / deptry all clean.
- Final-gate test sample row counts after a Phase-1 new-file ingest of
  the tiny fixture: 1 `import_log` row at `status='succeeded'`,
  `row_count_in`/`row_count_loaded`/`row_count_skipped` populated by
  the real `stream_ingest` against the 3-row CSV (the final-gate
  assertion focuses on the upstream-cols post-update + the source_file_path
  shape, not the exact row counts — those are covered exhaustively in
  the `data-ingestion-tp` + `data-ingestion-tp-perf` suites).

ADR-candidate flags (none — the implementation falls inside existing
ADRs):

- ADR-0008 (Celery + Redis): the new beat entry is additive, no
  scheduler / broker / backend changes; doesn't need a fresh ADR.
- ADR-0017 (modular monolith): `auto_ingest.py` + `tasks.py` sit
  inside the `vehicles` bounded context next to the existing CLI; no
  cross-context coupling.
- ADR-0011 (observability): stdlib `logging.getLogger("vehicles.auto_ingest")`
  is the only observability surface, per spec Pre-resolved decision §9.

Notable for reviewer:

- The final-gate test deliberately uses a **fresh `Settings` instance**
  (via `_make_settings_with_cache` → `importlib.reload`) rather than
  importing the module-level singleton, because the cache-dir env-var
  must be flipped per-test. The `auto_ingest_if_new` orchestrator
  reads `settings.REGITRA_TP_SOURCE_URL` + `settings.REGITRA_AUTO_INGEST_CACHE_DIR`
  off the passed-in settings argument, not the module singleton, so
  the per-test override propagates correctly.
- Phase 3 simulates a **mid-stream** failure (via `raise_on_iter` on
  `_FakeStreamResponse.aiter_bytes`) rather than a network-level
  `httpx.ConnectError` on HEAD, because the spec calls out
  REQ-7-with-HEAD-response-already-back as a distinct branch (upstream
  cols must be populated because the HEAD response made it back). The
  HEAD-network-failure branch is covered by T03's
  `test_auto_ingest_head_failure_writes_baseline_row`.
- The two new ImportLog columns surface as `timestamp with time zone`
  + `character varying` in `information_schema.columns` on Postgres 16
  / testcontainers. The model declares `String` (no length cap) for
  the etag column; the live schema rendering it as `character varying`
  is the expected SQLAlchemy → Postgres mapping for an uncapped
  `String`. Reviewer can verify the migration produced a TEXT column
  (vs. a constrained `varchar(N)`) by reading the revision file
  `940575df7b19` directly.

---

## Per-task notes

### T01 notes

- Attempt 1 (2026-05-13).
- TDD-first: appended 4 new tests to `tests/modules/vehicles/test_models.py`
  for the two new nullable columns (`upstream_last_modified` TIMESTAMPTZ
  + `upstream_etag` String). Extended the column-set + types-and-nullability
  assertions to include both columns and asserted `server_default is None`
  + `default is None` so historical rows stay NULL per REQ-1.
- Extended `ImportLog` in `models.py` with the two `Mapped[...]`
  attributes placed AFTER `error_summary` so the migration column order
  is deterministic.
- Generated revision via `alembic revision --autogenerate` against the
  current head `8f1a3c2e9b4d` (ev_charging). Inspected the output and
  tightened to two explicit `op.add_column` calls + reverse
  `op.drop_column` in the downgrade. No index, no constraint, no default.
- Applied `alembic upgrade head` against the dev DB per the user's
  `feedback_apply_migrations` grant. `alembic current` shows the new
  revision `940575df7b19` as the new head, chained on top of
  `8f1a3c2e9b4d` (ev_charging).
- **`alembic check` caveat**: still reports 3 `remove_index` drift items
  for `ix_vehicle_snapshots_snap_keb_pavadinimas`,
  `ix_vehicle_snapshots_snap_pirm_reg_data_lt`,
  `ix_vehicle_snapshots_snap_status_marke`. All three were created by
  the older `d5d40605c2cd_ai_generic_tools_indexes.py` migration that
  ships them via raw `CREATE INDEX CONCURRENTLY` (so the ORM model
  doesn't declare them and autogen sees DB indexes the model lacks).
  This is **pre-existing drift** confirmed before my T01 changes
  (re-ran `alembic check` with the model unchanged and the migration
  file removed — same 3 entries). Outside T01's Boundary; surfaced
  here for the parent agent / a future cleanup spec. The Accept bullet
  for `alembic check exits 0` cannot be satisfied without touching
  files outside the Boundary; `make check-backend` (the actual loop
  gate) does NOT run `alembic check` so the gate is unaffected.
- **Pre-existing `make check-backend` failure** (NOT introduced by T01):
  `tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`
  fails because `INDEX_DDL` in `app/modules/vehicles/services.py` lists 8
  entries but `VehicleSnapshot.__table_args__` declares 10 indexes (the
  two extras are `ix_vehicle_snapshots_snap_marke` and
  `ix_vehicle_snapshots_snap_marke_model`, added by the
  `dashboard-brand-model` perf pass per the comment in models.py
  ~line 468). Verified pre-existing by re-running the same test with
  every T01 change stashed away — same failure. Outside T01's Boundary
  (both the test file and `services.py` are not in my Boundary). Surfaced
  here for the parent agent: T01 work itself is green
  (`pytest tests/modules/vehicles/test_models.py` = 112 passed, 1
  skipped), but `make check-backend` cannot flip green from this state
  without fixing files outside Boundary. Suggest a separate one-line
  fix-task or include the INDEX_DDL extension under a hygiene PR.
- **Carry-forward decision (orchestrator standing policy)**: the
  pre-existing `test_index_ddl_constant` failure is the same one carried
  forward identically through the entire 18-task
  `ev-charging-infrastructure` feature (documented in
  `docs/specs/ev-charging-infrastructure/notes.md`). Per the orchestrator's
  standing decision, T01 flips ✅ on **scoped-green** (113/113 in T01's
  scope: 112 passed + 1 skipped in `test_models.py` plus the
  Boundary-internal `alembic upgrade head` apply) and the pre-existing
  failure is carried forward to a future hygiene task. **No Boundary
  extension, no fix to `INDEX_DDL` as part of T01.**

### T02 notes

- Attempt 1 (2026-05-13).
- TDD-first: wrote `tests/modules/vehicles/test_auto_ingest.py` with 7
  failing tests (4 config-default cases, 1 env-override round-trip, 1
  `resolved_cache_dir` idempotency, 1 `make_run_dir` ISO-8601 shape).
  Confirmed RED at `ModuleNotFoundError` / `AttributeError` before any
  code change.
- Implemented two `Settings` fields in `app/core/config.py`:
  - `REGITRA_TP_SOURCE_URL: str = "<spec literal URL>"` (plain default).
  - `REGITRA_AUTO_INGEST_CACHE_DIR: Path | None = None` paired with a new
    `_apply_regitra_cache_dir_default` `model_validator(mode="after")`
    that fills in the env-keyed default (`/tmp/regitra-auto-ingest` in
    production, `./data/regitra-cache` in local + staging) WHEN the
    field is still the `None` sentinel after pydantic-settings has read
    env. Mechanism choice: **validator (mode="after")** over
    `computed_field` because pydantic-settings populates fields from env
    BEFORE `mode="after"` runs, so an explicit `REGITRA_AUTO_INGEST_CACHE_DIR`
    env override naturally wins (the validator sees a non-None value and
    leaves it alone); `computed_field` would have forced a parallel
    overlay field and complicated the override path. Reviewer note from
    tasks.md T02 explicitly accepts either choice as long as the env
    override wins.
- Implemented `app/modules/vehicles/auto_ingest.py` with the module
  docstring plus the two helpers:
  - `resolved_cache_dir(settings)`: `Path(settings.REGITRA_AUTO_INGEST_CACHE_DIR)`
    + `mkdir(parents=True, exist_ok=True)`; idempotent.
  - `make_run_dir(settings)`: `datetime.now(tz=UTC).strftime("%Y-%m-%dT%H-%M-%SZ")`
    appended under `resolved_cache_dir`; `mkdir(parents=True, exist_ok=True)`.
  Stdlib-only imports: `datetime` (UTC + datetime) + `pathlib.Path`. The
  orchestrator (`auto_ingest_if_new`) is explicitly **out of scope for
  T02** — lands in T03.
- Cwd choice for non-production default: `./data/regitra-cache` is
  literally `pathlib.Path("./data/regitra-cache")` (relative path object,
  resolved against the process cwd at filesystem-access time). This
  matches the spec language "resolved relative to the repo root or cwd —
  implementer picks". Resolving relative to cwd is the lower-blast-radius
  option: it matches how the manual `ingest` CLI accepts user-supplied
  paths, and tests always set an explicit absolute path so cwd-dependence
  is invisible to them. Operators running `make regitra-pull` from the
  repo root land at `<repo>/data/regitra-cache/` — same place a `make
  backend-dev` run would write to.
- **Test-isolation pattern**: production / staging `Settings()` runs hit
  the `SecretManagerProvider` path which requires `GCP_PROJECT_ID`. The
  three production-and-explicit-override tests use a `_build_settings_with_env_provider`
  helper that mocks `app.core.secrets.get_secret_provider` with a
  spy-wrapped `EnvSecretProvider`, mirroring the same pattern the
  existing `tests/core/test_settings_integration.py` uses for its
  multi-env coverage.
- Carry-forward gate state: `make check-backend` still has the
  pre-existing `tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`
  failure (documented under T01 notes — outside T02 boundary; same
  carry-forward decision applies). Scoped tests
  (`pytest tests/modules/vehicles/test_auto_ingest.py -v -k "config or cache_dir or run_dir"`)
  are 7/7 green; ruff, ruff format --check, mypy all pass on the touched
  files; coverage on the new `auto_ingest.py` module is 100%
  (16/16 lines).

### T03 notes

- Attempt 2 (2026-05-13). Attempt 1 died with an internal API error before
  producing output; this attempt is a clean retry per orchestrator guidance.
- TDD-first: appended 8 failing tests to `tests/modules/vehicles/test_auto_ingest.py`
  (HEAD-match no-op / HEAD-mismatch download+ingest / partial-upstream-cols /
  --force bypass / 10x size guard / HEAD-failure baseline / 7-day retention
  prune / prune-failure WARNING tolerance). Confirmed RED at `AttributeError`
  before any code change in the orchestrator.
- Built two fixtures under `tests/modules/vehicles/fixtures/regitra/`:
  `tiny-atviri-tp-sample.zip` (818 bytes; 3 rows VW Passat + Toyota + Yamaha
  with the full 69-column header); `oversized-tp-sample.zip` (205 bytes,
  decompresses to 20 KB = 97.5x ratio — trips the 10x guard deterministically).
- **Risk 3 pre-flight (re-read `services.py:2014-2128` AND the new
  COPY-pipeline `stream_ingest` at services.py:2486-2836)**: the legacy
  loader writes the running row inside the same SA session and re-INSERTs
  a `failed` baseline row on uncaught exception in a fresh tx (lines
  2104-2128). The NEW COPY-pipeline loader at line 2554 inserts the
  `running` row AND commits it (line 2566) so the row is durable across
  exceptions, then UPDATEs to `succeeded`/`failed` on commit (lines
  2796-2825). Both paths leave a row in `import_log` whose
  `source_file_path = str(csv_path)` AND `started_at >= ts_pre_invoke`,
  so the REQ-5 implementer-note lookup contract is feasible on BOTH
  branches. Auto-ingest's UPDATE touches ONLY `upstream_last_modified` +
  `upstream_etag` — verified via the explicit `.values(...)` in
  `_post_update_upstream_columns`.
- **Cleanup-timestamp source choice**: use the parsed ISO-8601 dir name
  (`datetime.strptime(child.name, "%Y-%m-%dT%H-%M-%SZ").replace(tzinfo=UTC)`),
  NOT mtime. Rationale: the dir name encodes the run's start time
  precisely; mtime is mutated by every later write into the dir (e.g.
  extracting the CSV after creating the dir) so mtime-pruning would
  effectively retain debris longer than the spec intends. The retention
  test exercises this by `os.utime(...)`-ing the dirs to a fake mtime
  AND naming them with old-enough ISO-8601 names — the name-based prune
  is what fires.
- **httpx mocking gotcha (caught in attempt 2 mid-run)**: my first
  implementation used `async def _stream_download(url, target, *,
  client_factory=httpx.AsyncClient)` — the default kwarg was bound at
  module-import time and captured the real `httpx.AsyncClient` BEFORE
  test monkeypatches reached. As a result, the streaming-download path
  bypassed the patch and tried a real network call to Regitra (one
  3-minute test run did successfully download the live 155 MB ZIP and
  ingest it!). Fix: drop the default kwarg, reference `httpx.AsyncClient`
  directly inside the function body so `monkeypatch.setattr(auto_ingest.httpx,
  "AsyncClient", factory)` reaches both the HEAD and the stream paths.
  Reviewer hint: keep an eye on any future helper that takes
  `client_factory=httpx.AsyncClient` as a default — same trap.
- **Chunk size**: 1 MiB (`_DOWNLOAD_CHUNK_BYTES = 1_048_576`) per the
  spec's "default chunk size suggestion: ~1 MB" REQ-4 acceptance bullet.
- **10x guard placement**: PRE-extract. Sum `ZipInfo.file_size` for every
  member via `zipfile.ZipFile.infolist()`, compare cumulative to
  `10 * on_disk_size`, raise `ExtractionSizeGuardError` BEFORE any
  `.extract(...)` call. The ZIP file itself is kept on disk for forensics
  (REQ-7 acceptance: "the cache subdir for the failed run is NOT deleted").
- **Risk 4 worker-VM `/tmp` mount-type check** (deployment-time follow-up,
  NOT a code change in this spec): in production, log into the GCE worker
  VM and run `mount | grep '/tmp'`. If `/tmp` is tmpfs / RAM-backed, set
  `REGITRA_AUTO_INGEST_CACHE_DIR=/var/tmp/regitra-auto-ingest/` via
  Secret Manager / environment so the ~155 MB ZIP + ~1 GB CSV land on
  disk-backed storage. The default in production
  (`/tmp/regitra-auto-ingest`) stays unchanged. Documented in `notes.md`
  Risk 4 placeholder; no override applied until the actual production
  worker VM is up.
- **Scoped tests green**: 15/15 pass under
  `pytest tests/modules/vehicles/test_auto_ingest.py -v` in ~6 s with a
  fresh testcontainers Postgres. Coverage on the new orchestrator
  (`auto_ingest.py`) is 87% (159/182 lines) — the 13% unreached are the
  defensive branches (`mid-flight stream_ingest exception with
  post_update missing row` + `prune_unexpected_error pragma: no cover`).
- **Carry-forward gate state**: `make check-backend` is green except the
  same pre-existing `tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`
  failure (carried forward through T01 / T02 and the entire
  `ev-charging-infrastructure` feature). 1 failed, 1791 passed, 1 skipped,
  2 xfailed, 1 xpassed — no T03-introduced regressions.
- **Flaky-environment notes (do NOT roll into a follow-up unless
  recurrent)**: an early test run on a separate disk filled the local
  filesystem to 99% (894 MB free of 460 GB; left-over Docker build cache
  + 2 orphaned testcontainer postgres images). The testcontainer Postgres
  hit `psycopg.errors.IoError: could not fsync file "pg_wal/xlogtemp.102":
  Input/output error` and went into recovery mode, cascading failures
  across the suite. Fix: `docker builder prune -af` freed 33 GB. Also,
  orphaned ryuk containers from previous test sessions blocked port 8080
  → testcontainers reported "Port mapping for container <id> and port 8080
  is not available" and `pytest.skip`-ed the async test fixtures.
  Mitigation: `docker ps --format '{{.Names}}' | grep ryuk | xargs docker
  rm -f` before each test session. Both environmental, not code.

### T04 notes

- Attempt 1 (2026-05-13).
- TDD-first: wrote `tests/modules/vehicles/test_regitra_cli.py` with 6
  failing tests (default-dispatches-with-force-false /
  --force-dispatches-with-force-true / exception-exits-nonzero /
  uses-session-factory-seam / present-in-help / force-flag-in-help).
  Confirmed RED: 6/6 failed because `regitra-pull` did not exist on the
  Typer app (`No such command 'regitra-pull'`).
- Mirrored the `ingest` subcommand shape in `app/modules/vehicles/cli.py`:
  - New `@app.command("regitra-pull")` with a single `force: bool` Option.
  - Helper `_regitra_pull_async(*, force)` opens an `async with
    _SESSION_FACTORY() as session:` and calls `auto_ingest_if_new(session,
    settings=settings, force=force)` — same test-seam pattern as
    `_ingest_async`. The service is resolved via `sys.modules[__name__]`
    attribute lookup so `patch.object(cli_module, "auto_ingest_if_new", ...)`
    in tests reaches the real callable.
  - On `outcome="failed"` the helper raises `RuntimeError` so
    `_run_async` propagates a non-zero exit code via the existing thread /
    error-box plumbing (REQ-9 acceptance bullet 3). Verified by the
    `test_cli_regitra_pull_exception_exits_nonzero` case.
- Added two Makefile targets next to `migration` (the existing local-CLI
  block; `migrate-prod` and `seed-admin-prod` are GCP-side remote ops, not
  the right neighbours for a local CLI shim): `regitra-pull` (no flag) +
  `regitra-pull-force` (with `--force`). Both shell out to `cd backend &&
  uv run python -m app.modules.vehicles.cli regitra-pull [--force]`.
  Added the two target names to the top-level `.PHONY` line.
- **Settings injection choice**: the CLI body imports `settings` from
  `app.core.config` at module import time (aliased as `_runtime_settings`)
  rather than constructing a fresh `Settings()` inside the command body.
  Rationale: the same module-level singleton the auto-ingest service
  expects when invoked from Celery (T05); using the singleton keeps env
  precedence + secret-resolution consistent across CLI + Celery paths.
- **No parts-demand dispatch hook**: the existing `ingest` command
  dispatches `refresh_parts_demand_estimate.delay(...)` after a successful
  ingest (ai-1-parts-demand-foundation REQ-6). The `regitra-pull` command
  does NOT — tasks.md T04 description explicitly notes "Do NOT dispatch
  the parts-demand refresh task". The parts-demand task is `ingest`-CLI-
  specific. If the daily auto-ingest needs to refresh parts-demand too,
  that's a follow-up spec (or it lands in T05's Celery task body so the
  hook only fires once per beat tick).
- Scoped tests green: 6/6 pass under
  `pytest tests/modules/vehicles/test_regitra_cli.py -v` in ~3.4s.
- Manual --help verification (Accept criterion): `python -m
  app.modules.vehicles.cli --help` shows both `ingest` and `regitra-pull`
  in the Commands list; `python -m app.modules.vehicles.cli regitra-pull
  --help` shows the `--force` flag with its help text.
- Carry-forward gate state: `make check-backend` is green except the same
  pre-existing `tests/modules/vehicles/test_stream_ingest_perf.py::
  test_index_ddl_constant` failure carried forward since T01 (1 failed,
  1797 passed, 1 skipped, 2 xfailed, 1 xpassed). No T04-introduced
  regressions; ruff / ruff format / mypy / vulture / deptry all clean.
- Coverage delta: `auto_ingest.py` stayed at 87% (no service-code changes
  in T04); `cli.py` rose to 93% (new `_regitra_pull_async` + `regitra_pull`
  body are covered by the 4 dispatch tests; the 4 uncovered lines are
  the production `_runtime_settings` import alias + the synchronous
  fallback path inside `_run_async` which the existing `ingest` tests
  exercise).

### T05 notes

- Attempt 1 (2026-05-13).
- TDD-first: wrote `tests/modules/vehicles/test_regitra_tasks.py` with 8
  failing tests (autodiscover-imports-vehicles-tasks /
  task-registered-under-canonical-name / beat-entry-present /
  beat-entry-task-name / beat-entry-is-crontab-4-00-UTC /
  task-reference-resolves-to-real-callable / body-grep-for-auto_ingest_if_new /
  celery.py-source-grep-for-vehicles-in-autodiscover-list). Confirmed RED
  (8/8 failures, ModuleNotFoundError + assertion misses).
- Created `app/modules/vehicles/tasks.py`. The module did NOT exist
  (verified via Glob; the parts-demand task lives at
  `app/modules/parts/tasks.py` instead). Single `@celery_app.task(
  name="girena.vehicles.regitra_auto_ingest")` wrapper named
  `regitra_auto_ingest`; body uses `asyncio.run(_run_auto_ingest())`
  which opens `async with async_session() as session` and dispatches
  `auto_ingest_if_new(session, settings=settings)`. Returns a dict
  with the `AutoIngestResult` fields so the result backend records
  outcome / row id / error summary per run. No in-task retry (REQ-7 /
  Pre-resolved decision §8) — surface raised exceptions to Celery so
  the next day's beat is the retry surface.
- Updated `app/core/celery.py` in two places:
  1. Appended `regitra_auto_ingest` entry to `_BEAT_SCHEDULE` with
     `task="girena.vehicles.regitra_auto_ingest"` and
     `schedule=crontab(hour="4", minute="0")`. Inline comment cites
     REQ-10 + spec Pre-resolved decision §7 and notes the 04:00 UTC
     cadence sits between the three ev-charging cadences (02:00 prune /
     05-min status / 6-hour catalog) so beat overlap stays minimal.
  2. Appended `"app.modules.vehicles"` to the
     `celery_app.autodiscover_tasks([...])` list (it was NOT there —
     the previous list ended at `app.modules.ev_charging`). This
     change is what makes `from app.modules.vehicles import tasks`
     resolve at worker / beat boot.
- **`autodiscover_tasks` was NOT already wired for vehicles** — answer
  to the T05 invocation question: "Whether `vehicles` needed adding to
  `autodiscover_tasks` or was already there". Added in this task.
- Settings injection choice: the Celery task body imports `settings`
  from `app.core.config` at module-import time (same as the CLI and
  ev-charging tasks). Keeps env precedence + secret-resolution
  consistent across CLI + Celery paths.
- Scoped tests green: 8/8 pass under
  `pytest tests/modules/vehicles/test_regitra_tasks.py -v` in ~0.3s.
- Carry-forward gate state: `make check-backend` is green except the
  same pre-existing `tests/modules/vehicles/test_stream_ingest_perf.py::
  test_index_ddl_constant` failure carried forward since T01 (1 failed,
  1805 passed, 1 skipped, 2 xfailed, 1 xpassed in ~7.5 min). No
  T05-introduced regressions; ruff / ruff format / mypy / vulture /
  deptry all clean (one initial I001 import-block sort fixed by
  removing the extra blank line between `import inspect` and the
  module-level constant block).
- Coverage delta: new `vehicles/tasks.py` is 13 statements at 69%
  coverage (the executed lines are the import block + decorator + task
  body; the unreached lines are the `_run_auto_ingest` async helper +
  the `asyncio.run` call which would need a Celery worker / event-loop
  fixture to drive end-to-end — out of scope for source-grep + beat-
  schedule tests). `core/celery.py` is unchanged in coverage (additive
  beat entry + autodiscover string).
- Lean-mode T05: reviewer SKIPPED per the orchestrator's standing
  decision (T01 / T02 / T04 / T05 mechanical / wiring tasks are
  scoped-green-and-commit; T03 / T06 keep reviewer). Gate-green +
  per-task commit is the canonical check.

### T06 notes

- Attempt 1 (2026-05-13).
- TDD-first: wrote `tests/modules/vehicles/test_regitra_final_gate.py`
  with 5 cases (REQ-1 column shape / cross-REQ Phase 1+2+3 flow / REQ-3
  force bypass / REQ-9 CLI registration / REQ-10 beat schedule + task
  registration). All 5 green on first run after the lint cleanup pass
  (one `RUF059` unused-tuple-unpack + one ruff-format whitespace adjust).
- Mocking strategy: kept local copies of `_FakeAsyncClient` /
  `_FakeStreamResponse` / `_client_factory` so the final-gate file is
  audit-self-contained for the reviewer. The only NEW capability over
  the `test_auto_ingest.py` helpers is the `raise_on_iter` kwarg on
  `_FakeStreamResponse.aiter_bytes` — used by Phase 3 to simulate a
  mid-stream `httpx.ReadError` after the HEAD response has already
  landed.
- Cross-flow test asserts the **Phase 1 row is untouched** after the
  Phase 3 failure write (status/upstream_etag/upstream_last_modified
  re-fetched + checked) — pins the REQ-5 implementer-note scope guard
  ("UPDATE is solely on the two new upstream columns") in observable
  behaviour, not just code-level inspection.
- REQ-9 assertion uses `typer.main.get_command` to introspect the
  underlying Click command registry rather than `cli_module.app.registered_commands`
  — the Typer→Click translation is what actually runs at CLI dispatch
  time, so this surface is the one operators see at runtime. Confirms
  both `ingest` and `regitra-pull` are addressable as real subcommands
  + that `--force` exists as a boolean param with default `False`.
- REQ-10 assertion force-imports `app.modules.vehicles.tasks` after
  `celery_app.loader.import_default_modules()` (belt-and-braces against
  test-isolation drift where the autodiscover hook hasn't fired yet).
- Notes appendage spans (a) → (g) plus an ADR-candidate sweep (no new
  ADRs needed) and a reviewer-attention block flagging the per-test
  fresh `Settings` instance, the Phase-3 mid-stream failure simulation
  choice, and the `character varying` vs `text` rendering of the new
  etag column on Postgres 16.
- Gate carry-forward: same single failure (`test_index_ddl_constant`)
  as T01–T05 + the entire `ev-charging-infrastructure` feature. Per
  the orchestrator's standing carry-forward decision, T06 reports
  scoped-green and leaves the pre-existing failure for a future
  hygiene task.
- Reviewer KEPT for this task per the lean-mode reviewer policy in
  tasks.md (load-bearing integration coverage). T06 stays 🔄
  in-progress after commit so the reviewer can run before flipping to
  ✅.
