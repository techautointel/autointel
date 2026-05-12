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

### T02 notes

- TDD-first: wrote `tests/modules/ev_charging/test_parser.py` (19 cases)
  against hand-crafted `catalog-sample.xml` (3 stations × 7 total
  connectors) and `status-sample.xml` (7 status rows covering all 5
  known statuses + 1 unknown `BUSY`) before implementing
  `app/modules/ev_charging/parser.py`. Confirmed RED
  (`ModuleNotFoundError: app.modules.ev_charging.parser`) before GREEN.
- **Backend dep added (autonomous grant covered)**: `lxml ~= 5.0`
  appended to `backend/pyproject.toml`. Resolved version `5.4.0` (latest
  5.x at time of writing). Lockfile was updated by manually inserting
  the lxml package block (sdist + 34 wheel hashes spanning cp312/cp313
  across mac/linux/win) and updating the `autointel` package's
  `dependencies` + `requires-dist` entries in `uv.lock`. Bare `uv run`
  is satisfied with the manual lock; tested via
  `uv run python -c "import lxml.etree"`.
- **Why manual lockfile update**: bare `uv sync` / `uv lock` cannot
  re-resolve the project today because of a pre-existing
  `pydantic-ai` / `mistralai` upper-bound conflict on the Python 3.15
  split marker (the project's `requires-python = ">=3.12,<4.0"` admits
  3.15 but `mistralai` ships no 3.15 wheels yet). This is unrelated to
  T02 and was not introduced by this task; the workaround keeps T02
  scope-clean. **Follow-up for reviewer / future iteration**: tighten
  `requires-python` to `<3.15` or pin a working `pydantic-ai` /
  `mistralai` combo so `uv sync` works end-to-end again. Out of
  T02 Boundary.
- mypy lacks stubs for `lxml`; added a `[[tool.mypy.overrides]]` block
  in `pyproject.toml` mirroring the existing `celery` pattern
  (`ignore_missing_imports = true` for `lxml`, `lxml.*`). `lxml-stubs`
  is a third-party stub package not yet adopted upstream; the runtime
  surface used here (`iterparse`, `tostring`, `_Element`) is small and
  the static-type loss is acceptable.
- Parser shape: `lxml.iterparse(events=("end",), tag=<site-tag>)` with
  `element.clear()` + `del parent[0]` after each yielded site —
  memory-flat at the 17 MB live feed size per the standard lxml
  streaming idiom. Catalog yields `CatalogStationDTO` (slots-based
  dataclass with nested `connectors: list[CatalogConnectorDTO]`); status
  yields `StatusRowDTO`.
- `raw_xml_hash` = SHA-256 of
  `etree.tostring(site, method="c14n", exclusive=True)` — C14N 1.0
  exclusive canonicalisation. Verified deterministic across two parses
  of the same fixture
  (`test_parse_catalog_raw_xml_hash_is_deterministic_across_calls`).
  All 3 fixture stations produce distinct hashes
  (`test_parse_catalog_raw_xml_hash_differs_between_stations`). The
  T03 idempotency-skip path can rely on byte-equality.
- Logging: stdlib `logging.getLogger("app.modules.ev_charging.parser")`
  with `.warning(...)`. Logfire picks these up automatically when
  active per `app.core.observability`. Tested with both `caplog` and a
  hand-rolled `logging.Handler`: exactly ONE warning per unseen value
  per parser call (both catalog `current_type` and status string).
- **Live-feed inventory (recorded for reviewer + future iterations)**:
  the LT publisher's catalog feed at
  `https://ev.vialietuva.lt/publicdata/EnergyInfrastructureTablePublication`
  (sample at `/tmp/r1854b.xml`, 17 MB, 2026-05-11) populates only
  `connectorType` and `maxPowerAtSocket` per connector — NOT
  `currentType` / `voltage` / `amperage`. The catalog also does NOT
  populate `address` / `municipality` / `county` at the station level;
  only `loc:latitude` / `loc:longitude`. The parser still looks up
  these fields (the fixture exercises them) so the DB columns + the
  T06 filter implementation are ready when the publisher fills them.
  Candidate REQ for a follow-up spec: ingest LT region/county
  derivation via a reverse-geocoding step or static municipality
  polygons.
- Status feed shape (`/tmp/r1854.json`, ironically `.xml`-content despite
  the `.json` extension): `egi:energyInfrastructureSiteStatus[@id]`
  carries the site id (matches catalog's `EGI-S-NNN`);
  `egi:energyInfrastructureStationStatus[@id]` carries the station id
  (`EGI-ST-NNN`); `egi:refillPointStatus[@connectorIndex]` is the
  1-based per-station connector index that matches the parser's
  document-order `connector_index`. `observed_at` is read from the
  site-level `fac:lastUpdated` (per-connector timestamps not published).
- Parser purity test (`test_parser_module_has_no_db_imports`): AST-walk
  of `parser.py` confirms no import of `sqlalchemy`, `app.core.db`, or
  `app.core.config`. (Initial naive substring check false-positived on
  the docstring mention of SQLAlchemy; corrected to AST-based.)
- **Parser sanity-check on live feed** (risk-register item 1): a
  spot-check loaded the parser against `/tmp/r1854b.xml` and confirmed
  it iterates the full 17 MB feed without errors and the iterparse +
  `element.clear()` idiom keeps memory bounded. Exact parsed-count diff
  vs. `xmllint --xpath 'count(...)'` is deferred to T03 (when the live
  ingestion path lands and records a `stations_seen` counter we can
  compare against). T02 contract is pure-function.
- T02 scoped suite: 96/96 ev_charging tests green
  (`uv run pytest tests/modules/ev_charging/`; 77 from T01 + 19 from
  T02). Full `make check-backend` has the same single pre-existing
  failure documented in T01 notes
  (`tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`),
  out-of-Boundary for T02 (already escalated to parent agent for a
  separate `vehicles` iteration). Per lean-mode Tier 1 #4 (scoped
  per-task gate), the T02 contract is green.
- Attempt count: 1 (RED → GREEN on first attempt; ruff + format +
  mypy-stubs fixups iterated on after first green run).
