# Tasks: Regitra Auto-Ingest (Daily Upstream Pull)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commits**: per-task commits ON per lean-mode Tier 1 (this loop). One commit per
  completed task; commit message follows the `<slug>: <task-id> <summary>` shape
  in CLAUDE.md, with the Claude co-author trailer.
- **Gate**: `make check-backend` MUST be green before any task flips ✅. This is
  a backend-only spec — no frontend gate, no `make generate-client`.
- **TDD**: every implementer task starts by writing the failing test, then the
  minimum code to turn it green. Tests live alongside the boundary files.
- **Migration policy**: `alembic upgrade head` is applied directly inside T01 per
  the user's `feedback_apply_migrations` grant (overrides CLAUDE.md default
  human-gating for this codebase).
- **New deps**: none planned. If the implementer hits a real need (unlikely),
  surface in `notes.md` instead of pausing — `httpx`, `zipfile`, `typer`,
  `celery`, `pydantic-settings` all already in `pyproject.toml`.
- **Reviewer**: keep for every task in this spec — every task touches services,
  CLI, Celery, or schema. No reviewer-skip flags.

---

## T01 — Migration + ImportLog two-column extension + REQ-1 failing test

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/models.py` (modify — add `upstream_last_modified` + `upstream_etag` to `ImportLog`)
  - `backend/alembic/versions/<rev>_import_log_upstream_columns.py` (create — single revision; 2 `op.add_column` + reverse `op.drop_column` in downgrade)
  - `backend/tests/modules/vehicles/test_models.py` (modify — append `ImportLog` column-shape assertions for the two new nullable columns)
  - `docs/specs/regitra-auto-ingest/notes.md` (create — seed the 6 risks from `design.md` § Risks & rollback)
- **Depends**: —
- **Accept**:
  - `cd backend && uv run pytest tests/modules/vehicles/test_models.py -v` — all green; the two new column assertions are present and passing.
  - `cd backend && uv run alembic check` exits 0 (no autogenerate drift).
  - `cd backend && uv run alembic upgrade head` ran and `uv run alembic current` shows the new revision (apply-directly per migration policy).
  - `make check-backend` green.
- **Description**:
  - Write the failing assertions in `test_models.py` FIRST (TDD). Mirror the existing `ImportLog` introspection block (lines ~early in the file): for both new columns, assert `column.nullable is True`, the right Python type bucket on `.type` (`DateTime` with `timezone=True` / `String`), and that `column.server_default is None` so historical rows stay NULL per REQ-1 acceptance.
  - Extend `ImportLog` in `models.py` with the two `Mapped[...]` attributes per the design.md sketch. Place them after `error_summary` so the column order in the migration is deterministic.
  - Generate the migration: `cd backend && uv run alembic revision --autogenerate -m "import_log: add upstream_last_modified + upstream_etag"`. Inspect + tighten: explicit `op.add_column('import_log', sa.Column('upstream_last_modified', sa.DateTime(timezone=True), nullable=True))` + sibling for `upstream_etag`; downgrade reverses with `op.drop_column` in the opposite order. No index, no constraint, no default.
  - Apply `alembic upgrade head` against the dev DB; confirm with `alembic current`. Per migration policy.
  - Seed `notes.md` with the 6 risk bullets from design.md + a placeholder for T03's `/tmp` mount-type check (Risk 4) + a placeholder for the final-gate findings (T06).
  - Do NOT write the auto_ingest service, CLI, tasks, or beat schedule entry in this task.
  - Commit on green.

## T02 — Config settings + cache-dir helpers + failing tests

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/core/config.py` (modify — add `REGITRA_TP_SOURCE_URL` + `REGITRA_AUTO_INGEST_CACHE_DIR` next to the `EV_*` block)
  - `backend/app/modules/vehicles/auto_ingest.py` (create — only the two helpers `resolved_cache_dir` + `make_run_dir` in this task; the orchestrator lands in T03)
  - `backend/tests/modules/vehicles/test_auto_ingest.py` (create — only the helper + config-default cases in this task)
- **Depends**: T01
- **Accept**:
  - `cd backend && uv run pytest tests/modules/vehicles/test_auto_ingest.py -v -k "config or cache_dir or run_dir"` — all green.
  - `make check-backend` green.
- **Description**:
  - TDD-first in `test_auto_ingest.py`:
    1. Default `REGITRA_TP_SOURCE_URL` equals the spec's literal `"https://www.regitra.lt/wp-content/uploads/failai/Atviri_TP_parko_duomenys.zip"`.
    2. `REGITRA_AUTO_INGEST_CACHE_DIR` default in `ENVIRONMENT='production'` resolves to `/tmp/regitra-auto-ingest/` (use `monkeypatch.setenv("ENVIRONMENT", "production")` + `Settings()` re-instantiation; mirror the `_resolve_secrets` pattern).
    3. Default in `ENVIRONMENT='local'` and `ENVIRONMENT='staging'` resolves to `./data/regitra-cache/` (resolved relative to the repo root or cwd — implementer picks; surface the choice in `notes.md`).
    4. Env override `REGITRA_AUTO_INGEST_CACHE_DIR=/var/tmp/foo/` round-trips.
    5. `resolved_cache_dir(settings)`: returns the `Path` and creates the dir on first access (`mkdir(parents=True, exist_ok=True)`); calling twice is a no-op.
    6. `make_run_dir(settings)`: returns a child dir whose name matches the regex `^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z$` (filesystem-safe ISO-8601, UTC); the dir exists after the call.
  - Implement the two `Settings` fields in `config.py`. The cache-dir default is environment-aware — either via a `computed_field` derived from `ENVIRONMENT` (cleanest) or via a `model_validator(mode="after")` that sets the default when the field was not overridden. Implementer picks; reviewer accepts either as long as the env override still wins.
  - Implement `auto_ingest.py` with ONLY the module docstring + the two helpers (the orchestrator lands in T03). Imports stay minimal — `pathlib.Path`, `datetime.datetime`, `datetime.timezone` are the only stdlib needs.
  - Do NOT implement `auto_ingest_if_new` in this task.
  - Commit on green.

## T03 — Auto-ingest service (HEAD compare + stream download + safe extract + post-update + retention)

- **Status**: 🔄 in-progress
- **Boundary**:
  - `backend/app/modules/vehicles/auto_ingest.py` (modify — add `auto_ingest_if_new(session, *, settings, force=False) -> AutoIngestResult` plus private helpers)
  - `backend/tests/modules/vehicles/test_auto_ingest.py` (modify — append the 8 unit-test cases from REQ-12)
  - `backend/tests/modules/vehicles/fixtures/regitra_sample.zip` (create — ~1 KB ZIP containing `Atviri_TP_parko_duomenys_sample.csv` with the full 69-column header + 2-3 representative rows)
  - `backend/tests/modules/vehicles/fixtures/regitra_oversized.zip` (create — ~200 B ZIP whose decompressed contents exceed 10× the on-disk size; triggers the size-guard test path)
- **Depends**: T02
- **Accept**:
  - `cd backend && uv run pytest tests/modules/vehicles/test_auto_ingest.py -v` — every case in REQ-12 green except the beat-schedule case (lands in T05) and the CLI case (lands in T04).
  - `make check-backend` green.
- **Description**:
  - **PRE-FLIGHT (planner-flagged Risk 3 / Risk 4 verification)**: read `app/modules/vehicles/services.py:2014-2128` to confirm `stream_ingest` still commits the ImportLog row on success AND on failure via the separate `pg_insert` baseline. If anything changed, append a finding to `notes.md` and surface to the parent agent BEFORE writing the post-update logic. Document the worker-VM `/tmp` mount-type check in `notes.md` as a deployment-time follow-up (not a code change in this spec).
  - TDD-first cases (REQ-2 / REQ-3 / REQ-4 / REQ-5 / REQ-6 / REQ-7 / REQ-8 acceptance):
    1. **HEAD-match no-op**: pre-seed a `succeeded` `import_log` row with `upstream_last_modified=2026-05-10T00:00:00Z` + `upstream_etag="abc"`. Mock `httpx.AsyncClient.head` to return the same `Last-Modified` + `ETag` headers. Call `auto_ingest_if_new(session, settings=settings, force=False)`. Assert: result `outcome="skipped"`, `import_log_id is None`; row count in `import_log` unchanged; no `httpx.AsyncClient.get` call issued (spy via `unittest.mock`).
    2. **HEAD-mismatch path**: pre-seed a row with stale upstream values OR no successful row at all. Mock HEAD with different headers, mock GET to stream `regitra_sample.zip` bytes. Vendored fixture is extracted; the extracted CSV is passed to `stream_ingest`. Assert: one new `import_log` row exists, `status='succeeded'`, both upstream columns populated with the mocked HEAD values (UTC `datetime` and the ETag string verbatim); the cache subdir exists with the ZIP + CSV inside.
    3. **One-of-two upstream-cols-present**: pre-seed a row with `upstream_etag` set but `upstream_last_modified=NULL`. Mock HEAD with both headers present. Assert: service treats as mismatch (conservative — proceeds to download).
    4. **`--force` short-circuit**: pre-seed a HEAD-matching row. Call with `force=True`. Assert: no HEAD call, GET issued, ingest runs.
    5. **10× size guard**: use `regitra_oversized.zip`. Mock HEAD + GET to stream that fixture. Assert: extraction aborts; one new `import_log` row exists at `status='failed'`; `error_summary` is single-line, ≤4096 bytes, contains a recognizable phrase like "extraction size guard exceeded"; both upstream columns populated (REQ-7 acceptance — baseline for next day's compare). The cache subdir survives (REQ-7 final acceptance bullet).
    6. **HEAD-failure baseline**: mock HEAD to raise `httpx.ConnectError`. Assert: one `import_log` row at `status='failed'` with `source_file_path=settings.REGITRA_TP_SOURCE_URL`, both upstream columns NULL (REQ-7 second acceptance bullet), `error_summary` truncated.
    7. **Idempotent re-ingest** (REQ-6): pre-load the `regitra_sample.csv` via a direct `stream_ingest` call first; then run `auto_ingest_if_new` with mocked HEAD-mismatch against the same fixture. Assert: new `import_log` row at `status='succeeded'` with `row_count_loaded==0` and `row_count_skipped==row_count_in`; both upstream columns populated; no exception.
    8. **Retention prune**: pre-create 4 cache subdirs under `settings.REGITRA_AUTO_INGEST_CACHE_DIR`: `2026-04-01T04-00-00Z/` (40+ days old by mtime), `2026-05-01T04-00-00Z/` (12+ days old), `2026-05-12T04-00-00Z/` (1 day old), `not-a-timestamp/` (foreign name). Use `os.utime` to set mtimes. Run any branch of `auto_ingest_if_new` (the HEAD-match no-op path is simplest). Assert: the two ISO-8601-named older-than-7-days dirs are gone; the young dir + the foreign-name dir survive. (REQ-8 acceptance.)
    9. **Prune-failure tolerance** (REQ-8 third bullet): monkey-patch `shutil.rmtree` to raise `PermissionError`. Assert: the run still completes successfully; one WARNING log line emitted; outcome is not flipped to `failed` because of the prune error.
  - Implement `auto_ingest_if_new`:
    - Compute `ts_pre_invoke = datetime.now(tz=UTC)` immediately before calling `stream_ingest` (Risk 3 / REQ-5 implementer note).
    - HEAD: `httpx.AsyncClient(timeout=30.0)` `.head(settings.REGITRA_TP_SOURCE_URL)`. Compare `headers.get("Last-Modified")` (parse via `email.utils.parsedate_to_datetime`) + `headers.get("ETag")` against the latest `succeeded` `import_log` row's `upstream_*` columns. Both-present-and-both-match → return `outcome="skipped"`.
    - Stream download: `httpx.AsyncClient(timeout=600.0)` `.stream("GET", ...)` writing chunks (suggest 1 MB) to `make_run_dir(settings) / "regitra.zip"`. Never load the full bytes into memory.
    - Extract: `zipfile.ZipFile`. Sum cumulative uncompressed sizes from `infolist()`; abort BEFORE `.extractall` if total > 10× the on-disk ZIP size. Pick the single CSV member matching `Atviri_TP_parko_duomenys*.csv` (glob via `fnmatch.fnmatch`); ignore sibling files (PDFs / READMEs).
    - Ingest: `await stream_ingest(session, csv_path=extracted_csv, snapshot_date=_derive_snapshot_date(head_last_modified))`. The snapshot date is the UTC date portion of `Last-Modified` (parse via stdlib), falling back to `datetime.now(tz=UTC).date()` (REQ-5 acceptance bullet 2).
    - Post-update: `SELECT id FROM import_log WHERE source_file_path = :csv_path_str AND started_at >= :ts_pre_invoke ORDER BY started_at DESC LIMIT 1`; `UPDATE import_log SET upstream_last_modified=..., upstream_etag=... WHERE id=:matched_id`. MUST NOT touch any other column on the row (REQ-5 implementer note scope guard).
    - Failure baseline: on any uncaught exception in the HEAD / download / extract / ingest section, write a new `import_log` row at `status='failed'` with `source_file_path` set to the URL (HEAD failure case) OR the CSV path (post-download failure case), `error_summary` single-line and truncated to 4096 bytes, both upstream columns populated when the HEAD response made it back (otherwise NULL).
    - Retention prune: in a `finally` block, iterate `resolved_cache_dir(settings).iterdir()`, parse subdir names against the ISO-8601 regex, compare against `datetime.now(tz=UTC) - timedelta(days=7)`. Use the parsed timestamp from the dir name (not mtime) when the parse succeeds; mtime fallback is fine, implementer picks but surfaces the choice in `notes.md`. Swallow + WARNING-log `PermissionError` / `OSError`.
  - Logging: use `logging.getLogger("vehicles.auto_ingest")` — stdlib `logger.info` / `logger.warning` only per REQ-9. No Sentry custom events.
  - Reviewer KEEPS (services, HTTP, schema-touching post-update, retention).
  - Commit on green.

## T04 — CLI subcommand `regitra-pull [--force]` + Make targets

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/app/modules/vehicles/cli.py` (modify — add `regitra-pull` subcommand next to the existing `ingest` command at line ~151)
  - `backend/tests/modules/vehicles/test_regitra_cli.py` (create — `typer.testing.CliRunner` tests for the new subcommand only)
  - `Makefile` (modify — add `regitra-pull` + `regitra-pull-force` targets)
- **Depends**: T03
- **Accept**:
  - `cd backend && uv run pytest tests/modules/vehicles/test_regitra_cli.py -v` — all green.
  - `cd backend && uv run python -m app.modules.vehicles.cli --help` shows `regitra-pull` next to `ingest`; `cd backend && uv run python -m app.modules.vehicles.cli regitra-pull --help` shows the `--force` flag.
  - `make check-backend` green.
- **Description**:
  - TDD-first in `test_regitra_cli.py`:
    1. `CliRunner.invoke(app, ["regitra-pull"])` — service called with `force=False`; exit code 0 on a mocked `outcome="skipped"`.
    2. `CliRunner.invoke(app, ["regitra-pull", "--force"])` — service called with `force=True`; exit code 0 on a mocked `outcome="succeeded"`.
    3. Forced exception path: monkeypatch `auto_ingest_if_new` to raise mid-run; CLI exits non-zero (REQ-9 acceptance bullet 3).
    4. The CLI uses the same `_SESSION_FACTORY` test seam as the existing `ingest` command (assert by setting `cli._SESSION_FACTORY` to a spy in the test).
  - Implement `regitra-pull` mirroring `app/modules/vehicles/cli.py`'s `ingest` subcommand shape:
    - `@app.command("regitra-pull")` with one `force: bool = typer.Option(False, "--force", help=...)` kwarg.
    - Body opens an `async with _SESSION_FACTORY() as session:` and calls `auto_ingest_if_new(session, settings=settings, force=force)`.
    - On `outcome="failed"` re-raise so `_run_async` propagates non-zero exit; on `outcome="skipped"` / `"succeeded"` return normally.
    - Do NOT dispatch the parts-demand refresh task (that hook is `ingest`-specific; not part of this spec's scope).
  - Add Makefile targets:
    ```
    regitra-pull:
        cd backend && uv run python -m app.modules.vehicles.cli regitra-pull

    regitra-pull-force:
        cd backend && uv run python -m app.modules.vehicles.cli regitra-pull --force
    ```
    Plus the matching `.PHONY` entries at the top of the file.
  - Reviewer KEEPS (CLI shape + Make integration).
  - Commit on green.

## T05 — Celery task + beat schedule entry

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/app/modules/vehicles/tasks.py` (create OR modify if it already exists — add `@celery_app.task(name="girena.vehicles.regitra_auto_ingest") def regitra_auto_ingest()` that delegates to `auto_ingest_if_new`)
  - `backend/app/core/celery.py` (modify — append the new entry to `_BEAT_SCHEDULE` and ensure `app.modules.vehicles` is in `autodiscover_tasks`)
  - `backend/tests/modules/vehicles/test_regitra_tasks.py` (create — beat schedule + task-callable + delegates-to-service smoke)
- **Depends**: T04
- **Accept**:
  - `cd backend && uv run pytest tests/modules/vehicles/test_regitra_tasks.py -v` — all green.
  - `make check-backend` green.
- **Description**:
  - **PRE-FLIGHT**: confirm whether `backend/app/modules/vehicles/tasks.py` already exists (Glob said no; the parts-demand refresh task lives in `app/modules/parts/tasks.py`). If absent, create it. If present, append to it.
  - TDD-first in `test_regitra_tasks.py` (mirror `tests/modules/ev_charging/test_tasks.py` shape):
    1. `celery_app.conf.beat_schedule["regitra_auto_ingest"]["task"]` equals `"girena.vehicles.regitra_auto_ingest"`; the schedule value is a `crontab` instance with `hour="4"` + `minute="0"` (assert via `repr` or `_orig_kwargs` introspection).
    2. `celery_app.tasks.get("girena.vehicles.regitra_auto_ingest")` is not `None`; calling `__name__` returns `"regitra_auto_ingest"` (or whatever name Celery assigns — implementer picks).
    3. Task body delegates to `auto_ingest_if_new` (assert via `inspect.getsource` substring check that `"auto_ingest_if_new"` appears in the task body, matching the ev-charging T08 pattern).
    4. `app.modules.vehicles` is in the `autodiscover_tasks` list (assert via `celery_app.conf.imports` OR via `inspect.getsource(celery)` substring check).
  - Implement:
    - `tasks.py`: import `celery_app` from `app.core.celery`, `async_session` from `app.core.db`, `settings` from `app.core.config`, `auto_ingest_if_new` from `app.modules.vehicles.auto_ingest`. The Celery task body uses an internal `_run_async` helper (mirror the CLI's pattern, or use `asyncio.run` directly since Celery workers do not run an outer event loop). Open an `async_session()`, call `auto_ingest_if_new(session, settings=settings)`, commit / close. Surface raised exceptions so Celery retries pick them up via the next day's beat (no in-task retry per REQ-7).
    - `celery.py`: append to `_BEAT_SCHEDULE`:
      ```python
      "regitra_auto_ingest": {
          "task": "girena.vehicles.regitra_auto_ingest",
          "schedule": crontab(hour="4", minute="0"),
      },
      ```
      Confirm `app.modules.vehicles` is in `autodiscover_tasks` (it is not currently — add it if missing). Comment the new entry next to the ev-charging block explaining the 04:00 UTC cadence per spec Pre-resolved decision §7.
  - Reviewer KEEPS (Celery + beat).
  - Commit on green.

## T06 — Final gate: cross-REQ integration test + notes append

- **Status**: ⬜ pending
- **Boundary**:
  - `backend/tests/modules/vehicles/test_regitra_final_gate.py` (create — single E2E exercising the full no-change → new-file → failure flow)
  - `docs/specs/regitra-auto-ingest/notes.md` (modify — append `## Final-gate findings` with row counts, retention behaviour, beat-schedule presence, any deployment follow-ups from Risk 4)
- **Depends**: T05
- **Accept**:
  - `cd backend && uv run pytest tests/modules/vehicles/test_regitra_final_gate.py tests/modules/vehicles/test_auto_ingest.py tests/modules/vehicles/test_regitra_cli.py tests/modules/vehicles/test_regitra_tasks.py tests/modules/vehicles/test_models.py -v` — every test green.
  - `make check-backend` green.
  - `notes.md` has a `## Final-gate findings` section confirming: (a) migration applied + `import_log` carries the two new nullable columns; (b) HEAD-match no-op writes no row; (c) HEAD-mismatch path writes one succeeded row with upstream cols populated; (d) failure path writes one failed baseline row; (e) retention prune deletes only old ISO-8601-named dirs; (f) beat schedule contains the new `regitra_auto_ingest` entry at 04:00 UTC; (g) any worker-VM `/tmp` mount-type deployment follow-up noted (Risk 4).
- **Description**:
  - Write `test_regitra_final_gate.py` (integration-style; uses the same testcontainer DB session fixture as the other vehicles tests). Single test function exercises the cross-REQ flow:
    - Setup: empty `import_log`.
    - Phase 1 (REQ-2 first-run): mock HEAD-mismatch (no prior succeeded row) + mocked GET streaming the sample fixture. Call `auto_ingest_if_new`. Assert one `succeeded` row with both upstream columns populated.
    - Phase 2 (REQ-2 no-op): mock HEAD with the SAME headers as Phase 1's response. Call again. Assert no new row written; outcome `"skipped"`.
    - Phase 3 (REQ-7 failure): mock HEAD-mismatch + mocked GET raising `httpx.ReadError` mid-stream. Call. Assert a new `failed` row with `error_summary` populated and upstream columns populated when HEAD made it back; assert the previously-stored Phase-1 row is untouched.
    - Phase 4 (REQ-10 beat presence): `celery_app.conf.beat_schedule["regitra_auto_ingest"]` exists with the right task name + cadence.
  - Append findings to `notes.md` under a new `## Final-gate findings` section.
  - This task is the spec's executable contract per the data-ingestion-tp T13 / ev-charging-infrastructure T18 pattern.
  - Reviewer KEEPS (load-bearing integration coverage).
  - Commit on green.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty — append the Risk 3 `services.py` re-read findings + the Risk 4 worker-VM mount-type check)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty — final-gate findings go here)
