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

(Placeholder — T06 appends here after the final-gate integration test
passes. Required bullets per `tasks.md` T06 Accept:
(a) migration applied + `import_log` carries the two new nullable columns,
(b) HEAD-match no-op writes no row,
(c) HEAD-mismatch path writes one succeeded row with upstream cols populated,
(d) failure path writes one failed baseline row,
(e) retention prune deletes only old ISO-8601-named dirs,
(f) beat schedule contains the new `regitra_auto_ingest` entry at 04:00 UTC,
(g) any worker-VM `/tmp` mount-type deployment follow-up noted (Risk 4).)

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

- (empty — append the Risk 3 `services.py` re-read findings + the Risk 4
  worker-VM mount-type check)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty — final-gate findings go here)
