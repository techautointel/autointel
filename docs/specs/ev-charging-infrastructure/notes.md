# EV Charging Infrastructure — implementation notes

> Per-task notes appended by implementer / debugger / design-reviewer.

## Risk register (seeded from design.md § Risks & rollback)

1. **DATEX II parser correctness** — xmlns prefixes must be tracked via lxml's
   namespace map; hard-coded `{namespace}localname` strings break when the
   publisher renames a prefix. Mitigation: parser tests against vendored
   fixture FIRST; on first live run, diff parsed counts against `xmllint
   --xpath 'count(...)'` sanity check (T02; record in this file).
2. **Map bundle size** — `leaflet` + `react-leaflet` + `react-leaflet-cluster`
   adds ~150 KB minified. Mitigation: dynamic import the map component inside
   the EV tab so the AI tab / unrelated routes don't pay the cost; `knip`
   catches unused imports.
3. **`leaflet` CSS** — `import "leaflet/dist/leaflet.css"` must land in the
   panel or the main entry; if `knip` flags it as unused, surface here.
4. **Status table growth** — at 50 k rows / 5 min worst-case the 30-day
   retention bound is ~432 M rows. Mitigation: prune task ships in the same
   migration wave (T08); follow-up ADR-candidate captures the option to
   materialise an hourly rollup.
5. **Tabbed-refactor regression** — the AI tab content MUST be byte-exact
   identical post-refactor. Mitigation: vitest regression pinned in T11
   BEFORE refactoring the route file.
6. **Dependency lockfile drift** — new backend dep (`lxml`) and frontend
   deps require lockfile updates. Mitigation: T02/T05 (backend) and T11
   (frontend) gated on `make check-*` post-install, which catches lockfile
   mismatches.
7. **Coordinate system** — DATEX II publishes WGS84 lat/lng directly;
   verify against fixture before trusting. Mitigation: T02 parser test
   asserts the fixture's known lat/lng tuple matches the parser output to
   6 decimal places.

Reserved slots (filled later in the loop):

- **Parser sanity check** (T02) — `xmllint --xpath 'count(...)'` diff vs.
  parser counts on the live feed. Status: pending.
- **Operator-name dupes ADR-candidate** (post-live ingest) — if the
  by-operator breakdown surfaces obvious collisions, raise an ADR for a
  follow-up canonicalisation step (spec § Non-goals). Status: pending.
- **Final-gate findings** (T18) — row counts, cache hits, beat schedule
  presence, ADR-candidate flags. Status: pending.

---

## Implementation notes

### T01 notes

- Scaffolded `backend/app/modules/ev_charging/__init__.py` (empty package
  marker) and `models.py` with the 4 ORM classes (`EvStation`,
  `EvConnector`, `EvStatusSnapshot`, `EvIngestionRun`) per the design.md
  sketch. Status column is free-form `Text` (no Postgres ENUM) per
  Pre-resolved decision §7; the CHECK lives on `current_type` (AC/DC OR
  NULL) and `feed_kind` (catalog/status) only.
- Wrote `tests/modules/ev_charging/test_models.py` (52 parametrized
  column-shape + index/CHECK/UNIQUE cases) and `test_migration_file.py`
  (25 regex/text-match cases) FIRST per TDD. Confirmed RED
  (`ModuleNotFoundError`) before implementing models / migration.
- Wired `alembic/env.py` with the `_ev_models` import so autogenerate sees
  the tables on `Base.metadata`.
- Migration `8f1a3c2e9b4d_ev_charging.py` hand-rolled (not
  `--autogenerate`) to keep file-text shape predictable for the regex
  test; chains off `c4a7e2d1b803` (parts demand CI). Downgrade drops
  tables in reverse-FK order (`status_snapshot` → `ingestion_run` →
  `connector` → `station`).
- Applied via `alembic upgrade head` directly per
  `feedback_apply_migrations` grant; `alembic current` confirms head =
  `8f1a3c2e9b4d`. Inspected each of the 4 tables with `\d` in psql; all
  columns / FKs / UNIQUE / CHECK constraints / indexes match the spec.
- Final scoped suite: 77 ev_charging tests, all green.

**Pre-existing failures NOT introduced by T01** (out-of-Boundary, surfaced
for the parent agent's awareness):

- `tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`
  fails on `main` BEFORE T01 (verified by `git stash` + re-run). It
  compares `VehicleSnapshot.__table_args__` to
  `app.modules.vehicles.services.INDEX_DDL` and finds 2 model indexes
  missing from the constant (`ix_vehicle_snapshots_snap_marke_model`,
  `ix_vehicle_snapshots_snap_marke`). Fix is outside T01's Boundary —
  needs an edit to `backend/app/modules/vehicles/services.py` (or a
  matching ORM `__table_args__` deletion). Recommend a separate
  orchestrator iteration for `vehicles`.
- `uv run alembic check` reports drift on `vehicle_snapshots` (3 removed
  indexes: `ix_vehicle_snapshots_snap_keb_pavadinimas`,
  `ix_vehicle_snapshots_snap_pirm_reg_data_lt`,
  `ix_vehicle_snapshots_snap_status_marke`). These indexes exist in the
  DB but are not declared on the ORM. Also pre-existing; outside T01's
  Boundary. The 4 new `ev_*` tables show ZERO drift in the same `alembic
  check` run (INFO-level sequence-detection messages only).

**Gate state**: `ruff check`, `ruff format --check`, `mypy`, `vulture`,
`deptry` all green project-wide. `pytest --cov` has 1 pre-existing
failure in `vehicles/` (above) plus 1667 passing tests including all 77
new T01 tests. Per lean-mode Tier 1 #4 (scoped per-task gate; full
`make check-*` deferred to end-of-spec) the T01 scoped suite is green
and the pre-existing failure is escalated to the parent agent.

- No parser / services / routes / CLI in this task (deferred to T02+).
