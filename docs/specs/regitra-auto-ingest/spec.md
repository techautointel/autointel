# Spec: Regitra Auto-Ingest (Daily Upstream Pull)

> **Slug:** `regitra-auto-ingest`  **Priority:** P1  **Source:** `docs/features.md` § DL-2 (Incremental Data Updates — automation layer on top of `data-ingestion-tp` + `data-ingestion-tp-perf`)

## Background

`data-ingestion-tp` shipped a behaviorally-correct CLI loader for the
publisher's TP CSV and `data-ingestion-tp-perf` brought the wall-time down
to ≤15 min via `COPY`-into-staging. Both still require an operator to
manually download the ZIP from `data.gov.lt/datasets/1211` and run
`python -m app.modules.vehicles.cli ingest --csv ... --snapshot-date ...`.

This spec automates the upstream pull: a daily Celery beat task checks the
publisher for a new snapshot, downloads + extracts it when the upstream
`Last-Modified` or `ETag` has changed since the last successful run, and
hands the CSV to the existing `vehicles ingest` service. On no-change days
the task is a single HEAD request — cheap enough to run nightly without
hammering the publisher.

It is the automation layer that turns DL-2 ("Incremental Data Updates")
from a manual operator workflow into a hands-off cadence, while leaving
`data-ingestion-tp` / `-perf` as the underlying primitive (no duplication
of CSV-parse / `vehicle_snapshots` write paths).

### Pre-resolved decisions (do NOT re-litigate)

1. **Change detection: HEAD-only on no-change days.** The daily task
   issues a single `HEAD` request to the upstream URL, reads
   `Last-Modified` and `ETag`, and compares them against the values
   stored on the most-recent `import_log` row whose `status='succeeded'`.
   If both match the latest successful row, the task is a no-op (no
   download, no ImportLog row, single info log line).
2. **Download + ingest on change.** On mismatch (or when no successful
   ImportLog row exists yet), the task issues a streaming `GET`
   (`httpx.AsyncClient`, no in-memory load of the ~155 MB ZIP), extracts
   defensively (size-limit guard against 10× expansion), and invokes the
   existing `vehicles ingest` service against the extracted CSV. The new
   `ImportLog` row records the upstream `Last-Modified` + `ETag` so the
   next day's HEAD compare has something to anchor on.
3. **Schema migration.** One Alembic revision adds two **nullable**
   columns to `import_log`: `upstream_last_modified TIMESTAMPTZ` and
   `upstream_etag TEXT`. Historical rows (from `data-ingestion-tp` and
   `-perf`) stay untouched (`NULL` in both columns). Manual `ingest` CLI
   invocations continue to write `NULL` — only the new auto-ingest path
   populates them.
4. **Storage policy.** A single config setting
   `REGITRA_AUTO_INGEST_CACHE_DIR` controls where downloads land.
   Defaults differ by `ENVIRONMENT`: production →
   `/tmp/regitra-auto-ingest/`; dev → `./data/regitra-cache/`.
   Each run creates an ISO-8601 timestamped subdirectory
   (e.g. `2026-05-13T04-00-00Z/`). After ingest completes (success or
   failure), the task prunes subdirectories whose timestamp is older
   than 7 days.
5. **CLI surface.**
   `python -m app.modules.vehicles.cli regitra-pull [--force]` is the
   operator-facing one-shot. Same code path as the Celery task. `--force`
   skips the HEAD compare and always downloads + ingests.
6. **Make targets.** `make regitra-pull` and `make regitra-pull-force`
   wrap the CLI for parity with the existing `make` ergonomics.
7. **Celery beat.** Daily at `04:00 UTC` via `crontab(hour="4",
   minute="0")`. Task name `girena.vehicles.regitra_auto_ingest`. Sits in
   `app.modules.vehicles.tasks` next to the existing parts-demand refresh
   dispatcher and is wired into `_BEAT_SCHEDULE` in
   `backend/app/core/celery.py` alongside the three `ev_charging`
   entries.
8. **Failure handling.** On any uncaught exception during HEAD,
   download, extract, or ingest, leave the `ImportLog` row at
   `status='failed'` with a single-line `error_summary` capped at 4 KB.
   No in-task retry, no exponential backoff — the next day's beat run
   retries naturally. No alerting beyond standard logger output;
   Logfire picks up structured logs automatically per ADR-0011.
9. **Observability.** Stdlib `logger.info` / `logger.warning` only
   (no custom Sentry events, no PagerDuty hook). Logfire scrapes them
   per ADR-0011.
10. **Constraints.** `httpx.AsyncClient` (no headless browser, no
    Selenium). ZIP extraction uses `zipfile.ZipFile` with a defensive
    cumulative-uncompressed-size guard (abort if total > 10× the
    downloaded ZIP size, i.e. > ~1.55 GB worst case). Historical
    `ImportLog` rows are untouched. The publisher's CSV file inside the
    ZIP is the only artifact handed to the ingest service; any sibling
    files (PDFs, READMEs) are ignored.

### Architectural placement

Per ADR-0003 / ADR-0017 (modular monolith, bounded contexts) the code
lands in `backend/app/modules/vehicles/` next to the existing CSV-ingest
primitives:

- `services.py` (new module-level helper, e.g. `regitra_auto_ingest`)
  for the HEAD-compare + stream-download + extract + dispatch-to-ingest
  flow.
- `cli.py` (the `regitra-pull` subcommand sits next to `ingest` at line
  ~151).
- `tasks.py` (existing module — adds one Celery task that calls the
  service function).
- `backend/app/core/celery.py` (one new entry in `_BEAT_SCHEDULE`).
- `backend/app/core/config.py` (one new setting,
  `REGITRA_AUTO_INGEST_CACHE_DIR`).

A single Alembic revision adds the two nullable columns to `import_log`.

The closest prior art is `ev-charging-infrastructure` — same shape
(Celery beat + service + CLI + retention prune + fixture-based tests).

## Summary

A `vehicles` module addition that (a) adds a daily Celery beat task at
04:00 UTC that HEAD-checks the publisher's TP CSV ZIP URL for a new
`Last-Modified` / `ETag` against the most-recent successful
`ImportLog`; (b) on mismatch, stream-downloads the ZIP to a timestamped
cache subdir, extracts it defensively, and invokes the existing
`vehicles ingest` service with the extracted CSV; (c) records the
upstream `Last-Modified` + `ETag` on the new `ImportLog` row so the
next day's compare has an anchor; (d) prunes cache subdirs older than
7 days each run; (e) ships a `regitra-pull [--force]` CLI for ad-hoc
operator use plus `make regitra-pull` / `make regitra-pull-force`
wrappers. One Alembic revision adds two nullable columns to
`import_log`. No read-API or frontend changes.

## Requirements (EARS-lite)

### Schema & migration

- **REQ-1**: WHEN `alembic upgrade head` is applied, THE SYSTEM SHALL
  add two nullable columns to `import_log`:
  `upstream_last_modified TIMESTAMPTZ` and `upstream_etag TEXT`.
  - **Acceptance**:
    - A single Alembic revision adds exactly these two columns to
      `import_log`; both are nullable; both default to NULL on existing
      rows; no other column / index / constraint changes.
    - The `ImportLog` SQLAlchemy model in
      `backend/app/modules/vehicles/models.py` gains matching
      `Mapped[datetime | None]` / `Mapped[str | None]` attributes.
    - The migration is **HUMAN-GATED** by default per CLAUDE.md
      autonomous-loop policy; the implementer surfaces the
      `uv run alembic upgrade head` command (the orchestrator may apply
      it directly when the loop runs under a standing user grant).
    - Historical `ImportLog` rows from `data-ingestion-tp` /
      `data-ingestion-tp-perf` remain unchanged (NULL in both new
      columns).

### Change detection

- **REQ-2**: WHEN the auto-ingest service runs (either via the daily
  beat task or the `regitra-pull` CLI without `--force`), THE SYSTEM
  SHALL issue a `HEAD` request to the publisher's CSV-ZIP URL and
  compare the response's `Last-Modified` and `ETag` against the
  most-recent `ImportLog` row whose `status='succeeded'`.
  - **Acceptance**:
    - The HEAD request uses `httpx.AsyncClient` with a sensible
      timeout (e.g. 30 s); no headless browser, no Selenium.
    - If both `upstream_last_modified` and `upstream_etag` on the latest
      successful row match the HEAD response, the service exits early
      as a no-op: NO `ImportLog` row is inserted, NO download is
      attempted, a single `logger.info` line records the skip.
    - If no successful `ImportLog` row exists yet (fresh DB), the
      service proceeds to download + ingest regardless of HEAD values.
    - If exactly one of the two upstream values is present on the
      latest row (e.g. publisher previously omitted `ETag`), the
      service treats the comparison as a mismatch and proceeds to
      download + ingest (conservative).

- **REQ-3**: WHEN the operator passes `--force` to the `regitra-pull`
  CLI, THE SYSTEM SHALL skip the HEAD compare and always proceed to
  download + ingest.
  - **Acceptance**:
    - `--force` short-circuits REQ-2 — no HEAD request is issued; the
      service goes straight to download.
    - The Celery beat task never passes `--force`; it always runs the
      HEAD compare.

### Download + extract + ingest

- **REQ-4**: WHEN the service decides to download (REQ-2 mismatch or
  REQ-3 `--force`), THE SYSTEM SHALL stream-download the ZIP from the
  publisher's URL to a timestamped subdirectory under
  `REGITRA_AUTO_INGEST_CACHE_DIR` and extract it defensively.
  - **Acceptance**:
    - Subdirectory name is the run's start time formatted as
      `YYYY-MM-DDTHH-MM-SSZ` (filesystem-safe ISO-8601, UTC).
    - The ZIP is streamed via `httpx.AsyncClient` (default chunk size
      suggestion: ~1 MB; implementer's call) — at no point is the
      entire ~155 MB ZIP held in memory as a single bytes/bytearray.
    - Extraction uses `zipfile.ZipFile`; the cumulative uncompressed
      size of all extracted members is checked against a guard of
      10× the on-disk ZIP size. If the guard is exceeded the service
      aborts extraction, marks the `ImportLog` row `failed` (REQ-7),
      and raises.
    - Only the CSV member matching the publisher's expected filename
      pattern (`Atviri_TP_parko_duomenys*.csv`) is handed off to the
      ingest service; any sibling files in the ZIP are ignored.
    - The downloaded ZIP and extracted CSV both live inside the
      timestamped subdir; the subdir is NOT deleted at the end of a
      successful run (retention is handled by REQ-8).

- **REQ-5**: WHEN extraction completes successfully, THE SYSTEM SHALL
  invoke the existing `vehicles ingest` service path (the same code
  that backs `python -m app.modules.vehicles.cli ingest`) with the
  extracted CSV and a snapshot date derived from the upstream
  `Last-Modified` (falling back to today's UTC date when
  `Last-Modified` is absent).
  - **Acceptance**:
    - The service is called via direct Python import (no subprocess
      shell-out) — same `stream_ingest` entry point used by the manual
      CLI; behavior (idempotency, `ON CONFLICT DO NOTHING`, derived
      columns, identity hashes) is unchanged.
    - The derived `snapshot_date` is the date portion of
      `Last-Modified` (UTC) when present, else `datetime.now(tz=UTC).date()`.
    - Exactly one ImportLog row per run (created by `stream_ingest`);
      both upstream columns populated via a post-`stream_ingest` UPDATE
      issued from the auto-ingest service.

  **Implementer note (decision §1, 2026-05-13):** Look up the
  freshly-created row by `source_file_path` equal to the CSV path
  passed to `stream_ingest` AND `started_at` >= the timestamp captured
  immediately before invoking `stream_ingest`. Update the matched row's
  `upstream_last_modified` + `upstream_etag` columns. If `stream_ingest`
  raised an exception (no row created, OR row exists but in `failed`
  state), the auto-ingest service must still record an ImportLog row
  with `status=failed` + the upstream columns populated, so the next
  day's HEAD compare has a baseline. The auto-ingest service's UPDATE
  is solely on the two new upstream columns — it MUST NOT touch any
  other field on the ImportLog row (status, row counts, error_summary,
  timestamps, etc. all remain owned by `stream_ingest`). Rationale:
  no signature change to `stream_ingest`; its 13-task ingest pipeline +
  test suite stays untouched; the auto-ingest feature owns only the new
  code path (HEAD check + download + upstream-columns UPDATE), not the
  existing ingest internals; one extra UPDATE per run is cheap;
  lowest blast-radius option of the three considered (a/b/c) at spec
  time.

- **REQ-6**: WHEN the upstream snapshot has already been ingested
  (e.g. operator force-pulls a snapshot whose `(snapshot_date,
  row_hash)` rows already exist), THE SYSTEM SHALL surface the
  underlying ingest service's idempotent no-op without raising.
  - **Acceptance**:
    - The `ImportLog` row lands at `status='succeeded'` with
      `row_count_loaded == 0` and `row_count_skipped == row_count_in`
      (inheriting `data-ingestion-tp` REQ-4 semantics).
    - `upstream_last_modified` and `upstream_etag` are still written
      so the next HEAD compare has the fresh anchor.
    - Process exit code is 0 (CLI) / task returns normally (Celery).

### Failure handling + ImportLog

- **REQ-7**: WHEN any uncaught exception is raised during HEAD,
  download, extract, or ingest, THE SYSTEM SHALL mark the run's
  `ImportLog` row `status='failed'` with a truncated `error_summary`
  and propagate a non-zero exit (CLI) / re-raise (Celery task).
  - **Acceptance**:
    - `error_summary` is a single-line string (newlines collapsed)
      truncated to 4 KB (4096 bytes).
    - On failures that occur before any download (e.g. HEAD network
      error), an `ImportLog` row is still written so the failure is
      auditable (status='failed', source_file_path empty or the URL
      string, both upstream columns NULL).
    - No in-task retry / exponential backoff — the next day's beat run
      is the retry surface.
    - The cache subdir for the failed run is NOT deleted by REQ-8's
      pruning unless it is older than 7 days; the operator can
      inspect partial downloads for forensics.

### Retention

- **REQ-8**: WHEN the auto-ingest service finishes (success or
  failure), THE SYSTEM SHALL prune subdirectories of
  `REGITRA_AUTO_INGEST_CACHE_DIR` whose timestamp is older than 7 days.
  - **Acceptance**:
    - Pruning runs in a `finally` block after the main flow so a
      failed run still cleans up old debris.
    - Only directories whose name parses as the timestamped ISO-8601
      pattern (`YYYY-MM-DDTHH-MM-SSZ`) are candidates; foreign files
      and unparseable directory names are left untouched.
    - Pruning failures (permission errors, ENOENT race) are logged at
      WARNING and swallowed — they do not propagate or mark the run
      `failed`.

### CLI + Makefile

- **REQ-9**: WHEN the operator runs
  `python -m app.modules.vehicles.cli regitra-pull [--force]`, THE
  SYSTEM SHALL execute the same service path as the Celery beat task.
  - **Acceptance**:
    - The subcommand is registered on the existing `typer` app in
      `backend/app/modules/vehicles/cli.py` next to the `ingest`
      subcommand.
    - `--force` is a boolean flag; default `False` (HEAD compare on).
    - Exit code 0 on no-op skip (REQ-2 match) and on successful
      ingest; non-zero on REQ-7 failure.
    - `make regitra-pull` invokes the CLI without `--force`;
      `make regitra-pull-force` invokes it with `--force`. Both
      targets live in the existing root `Makefile`.

### Celery beat

- **REQ-10**: WHEN the Celery beat schedule is loaded, THE SYSTEM
  SHALL register a `girena.vehicles.regitra_auto_ingest` task
  scheduled daily at 04:00 UTC.
  - **Acceptance**:
    - Beat schedule entry uses `crontab(hour="4", minute="0")`.
    - Entry name and task name follow the existing convention shown by
      the three `ev_charging` entries already in
      `backend/app/core/celery.py` `_BEAT_SCHEDULE`.
    - The task callable lives in `app/modules/vehicles/tasks.py` and
      delegates to the same service function the CLI calls (no
      duplicated logic).
    - A unit test asserts the schedule entry is present with the
      correct task name + cadence.

### Configuration

- **REQ-11**: WHEN the application boots, THE SYSTEM SHALL expose a
  single config setting `REGITRA_AUTO_INGEST_CACHE_DIR` with
  environment-specific defaults.
  - **Acceptance**:
    - Setting is added to `backend/app/core/config.py` as a typed
      `Path` field on the `Settings` model.
    - Default in production (`ENVIRONMENT='production'`) is
      `/tmp/regitra-auto-ingest/`.
    - Default in any other environment (dev, test) is
      `./data/regitra-cache/`.
    - The directory is created on first access (`mkdir(parents=True,
      exist_ok=True)`); absent directories are not an error.
    - Override via the same env-var name (`REGITRA_AUTO_INGEST_CACHE_DIR`)
      per the existing pydantic-settings pattern.

### Tests

- **REQ-12**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass
  the auto-ingest test matrix.
  - **Acceptance**:
    - Unit test: HEAD-match path is a no-op (mocked `httpx`; assert
      no `ImportLog` row is created, no download is attempted).
    - Unit test: HEAD-mismatch path proceeds to download + extract +
      ingest (mocked `httpx` + fixture CSV-ZIP; assert one `ImportLog`
      row with `upstream_last_modified` + `upstream_etag` populated).
    - Unit test: `--force` bypasses HEAD compare entirely.
    - Unit test: ZIP extraction 10× size-limit guard aborts and marks
      the run failed (fixture ZIP with a deliberately oversized
      member).
    - Unit test: failure during HEAD / download / ingest writes an
      `ImportLog` row at `status='failed'` with `error_summary`
      truncated to ≤4096 bytes.
    - Unit test: idempotent re-ingest (same `(snapshot_date,
      row_hash)`) reports `row_count_loaded == 0` and exit code 0.
    - Unit test: retention pruning removes subdirs older than 7 days
      and leaves fresher subdirs + foreign files untouched.
    - Unit test: beat schedule registers
      `girena.vehicles.regitra_auto_ingest` with
      `crontab(hour="4", minute="0")`.
    - Unit test: `REGITRA_AUTO_INGEST_CACHE_DIR` defaults differ
      between `ENVIRONMENT='production'` and dev.

## Non-goals

- Schema changes to `vehicle_snapshots`, the 13 lookup tables, hash
  functions, or any read API. Strictly an automation + audit-trail
  layer on top of `data-ingestion-tp` + `data-ingestion-tp-perf`.
- Alternate upstream sources (other `data.gov.lt` datasets, EU
  portal feeds, corporate-vehicle CSV). Out of scope; spec the next
  source as its own slug.
- Per-snapshot diff / delta detection (e.g. "vehicles added vs
  previous snapshot"). `data-ingestion-tp` REQ-13's
  `soft_identity_hash` is the foundation; delta-tracking is a
  separate spec.
- Alerting beyond stdlib `logger` output (no PagerDuty hook, no
  Sentry custom event). Logfire scrapes the logs per ADR-0011 —
  that is sufficient observability for the MVP.
- In-task retries / exponential backoff on transient HTTP failures.
  The next day's beat run is the retry surface.
- Frontend changes (no "last ingested at" banner in the UI). The
  read API already surfaces snapshot freshness via
  `GET /api/v1/vehicles/snapshots/latest`.
- Browser-driven downloads. `httpx.AsyncClient` only — no Selenium,
  no headless Chromium.
- Backfilling historical snapshots from the publisher's archive.
  This task pulls forward only; operators can still run the manual
  `ingest` CLI for backfills.
- Cache-dir compression / archival. Stale subdirs are deleted, not
  archived.

## Constraints

- **Stack**: FastAPI + SQLAlchemy 2.x async + Postgres 16
  (ADR-0001, ADR-0005). Module shape per ADR-0003 / ADR-0017
  (`vehicles` bounded context).
- **Background jobs**: Celery + Redis broker per ADR-0008. The beat
  entry sits next to the existing three `ev_charging` entries in
  `backend/app/core/celery.py`.
- **Observability**: Logfire + Sentry per ADR-0011. Stdlib `logger`
  output is sufficient; no custom Sentry events.
- **HTTP**: `httpx.AsyncClient` only. Sensible timeouts (e.g. 30 s
  HEAD, 10 min GET). No headless browser.
- **Filesystem**: defensive ZIP extraction (10× size-limit guard);
  timestamped subdirs; 7-day retention.
- **Idempotency**: REQ-6 inherits `data-ingestion-tp` REQ-4
  (`ON CONFLICT (snapshot_date, row_hash) DO NOTHING`); auto-ingest
  adds no new uniqueness contract.
- **Migration safety**: `alembic upgrade head` is HUMAN-GATED by
  default per CLAUDE.md autonomous-loop policy. One revision adds
  two nullable columns; safe and reversible.
- **Boundary**: backend-only. Changes confined to
  `backend/app/modules/vehicles/{services,cli,tasks,models}.py`,
  `backend/app/core/{celery,config}.py`,
  `backend/alembic/versions/`, `backend/tests/vehicles/`, and the
  root `Makefile`. No frontend, no ADRs.
- **Gate**: `make check-backend` (ruff + ruff format --check + mypy +
  vulture + deptry + pytest) MUST be green before any task in
  `tasks.md` flips to ✅ per CLAUDE.md autonomous-loop policy.

## Open questions

None — §1 resolved on 2026-05-13.

- **§1 (resolved 2026-05-13 by user):** `stream_ingest` re-entrancy /
  ImportLog-ownership → Option (b) post-update. See REQ-5 implementer
  note for the lookup contract.

## References

- `docs/scope.md` — contract scope (frozen); F1 Data Aggregation lists
  the publisher's TP CSV as a core data source.
- `docs/features.md` § DL-2 — Incremental Data Updates (P1 backlog item).
- `docs/findings.md` — frozen 69-column TP CSV schema (read-only here;
  this spec does not touch it).
- `docs/specs/data-ingestion-tp/spec.md` — predecessor manual loader
  (frozen schema + `ImportLog` shape this spec extends).
- `docs/specs/data-ingestion-tp-perf/spec.md` — `COPY`-pipeline rewrite
  of the loader (frozen write path this spec dispatches into).
- `docs/specs/ev-charging-infrastructure/spec.md` — closest prior art
  for the celery-beat + service + CLI + retention-prune pattern
  reused here.
- `backend/app/modules/vehicles/models.py` (line ~490) — `ImportLog`
  model the migration extends.
- `backend/app/modules/vehicles/cli.py` (line ~151) — existing
  `ingest` subcommand the new `regitra-pull` sits next to.
- `backend/app/core/celery.py` — beat-schedule home for the new entry.
- `docs/decisions/0003-adopt-modular-monolith-backend-layout.md` —
  bounded-context module shape.
- `docs/decisions/0008-adopt-celery-with-redis-broker-for-background-jobs.md`
  — Celery beat conventions.
- `docs/decisions/0011-adopt-sentry-plus-logfire-for-observability.md`
  — observability conventions (stdlib `logger` is sufficient).
- `docs/decisions/0017-add-auth-as-fourth-bounded-context.md` —
  module-shape reinforcement.

## Change log

- 2026-05-13 — initial draft. 12 REQs (REQ-1 schema migration, REQ-2/3
  change detection + `--force`, REQ-4/5/6 download + extract + ingest +
  idempotency, REQ-7 failure handling, REQ-8 retention pruning, REQ-9
  CLI + Makefile, REQ-10 Celery beat, REQ-11 config setting, REQ-12
  test matrix). 1 open question (`stream_ingest` re-entrancy + which
  layer owns the ImportLog row — flagged as planner-time decision; the
  user-facing "one ImportLog row per run" contract is fixed). No
  deviations from the input prose: all 10 pre-resolved decisions
  (HEAD-only no-change, stream download + safe extract, 2-column
  migration, env-keyed cache dir + 7-day retention, `regitra-pull
  [--force]` CLI, `make` targets, daily 04:00 UTC beat, fail-and-retry-
  next-day error policy, stdlib-logger observability, `httpx` + 10×
  ZIP-extract guard) preserved verbatim into REQs / Constraints.
- 2026-05-13 — §1 (open question on `stream_ingest` re-entrancy /
  ImportLog ownership) resolved by user: Option (b) post-update.
  REQ-5's third acceptance bullet rewritten to specify
  "exactly one ImportLog row per run (created by `stream_ingest`);
  both upstream columns populated via a post-`stream_ingest` UPDATE
  issued from the auto-ingest service". Added REQ-5 implementer note
  with the lookup contract (source_file_path + started_at >=
  pre-invoke timestamp), failure-path baseline (write a failed row
  with upstream columns populated when `stream_ingest` raised), and
  explicit scope guard ("UPDATE is solely on the two new upstream
  columns — MUST NOT touch any other field on the ImportLog row").
  Open-questions section now reads "None — §1 resolved on 2026-05-13"
  with the resolution pointer to the REQ-5 note. REQ count unchanged
  (still 12). No other REQ wording changed.
