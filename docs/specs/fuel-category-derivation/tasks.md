# Tasks: Fuel Category Derivation

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commit policy**: auto-commit IS allowed for this spec's loop (per the
  user's session authorization). One commit per completed task with message
  format `fuel-category-derivation: T<NN> <short summary>`.
- **Gate**: `make check-backend` (ruff + ruff format --check + mypy +
  vulture + deptry + pytest) MUST be green before any task flips to ✅.
  T06 ALSO requires `make check-frontend` (eslint + prettier --check +
  tsc + knip + vitest) green because the frontend `FuelStatItem` type
  changes in lockstep with the backend schema.

---

## T01 — `compute_fuel_category` helper + 8-bucket parametrized tests (REQ-1, REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (modify — add the
    `compute_fuel_category` pure helper, the `FuelCategory` /
    `FuelCategorySource` Literal aliases, and the
    `_FUEL_CATEGORY_DESCRIPTIONS` constant; do NOT modify
    `_build_row_dict` to write the new keys yet — that's T02's wiring
    step. Per the same atomicity pattern used in
    `vehicle-age-fallback` T01, the implementer MAY invoke the helper
    from `_build_row_dict` and discard the return values via
    `_fc, _fcs = compute_fuel_category(raw)` so the call site exists
    but the row dict isn't yet populated.)
  - `backend/tests/modules/vehicles/test_parsers.py` (modify — add
    the parametrized 8-bucket matrix + the precedence edge-case tests
    per REQ-6 acceptance)
  - `docs/specs/fuel-category-derivation/notes.md` (create — risk
    register seeded; T01 PASS verdict appended)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_parsers.py -v -k "fuel_category"` — all green; `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Author the failing parametrized test cluster in
    `test_parsers.py` BEFORE editing `services.py`. The matrix MUST
    cover (per REQ-6 acceptance):
    1. **Positive cases**: one row per bucket with the cleanest
       possible signal (e.g. `KATEGORIJA_KLASE='O2'` → `no_engine`;
       `ELEKTRINE_TP='Y'` → `electric`; `HIBRIDINES_TP_KATEGORIJA='NOVC-HEV'`
       → `hybrid`; `DEGALAI='Dyzelinas'` → `diesel`; `DEGALAI='Benzinas'`
       → `petrol`; `DEGALAI='Suskystintos_dujos'` → `petrol_gas`;
       `DARBINIS_TURIS='2000'` → `ice_unspecified`; empty row →
       `unknown`).
    2. **Precedence edge cases**: trailer (`KATEGORIJA_KLASE='O2'`)
       with `DARBINIS_TURIS='2000'` → still `no_engine`; EV
       (`ELEKTRINE_TP='Y'`) with `DEGALAI='Benzinas'` → still
       `electric`; hybrid (`HIBRIDINES_TP_KATEGORIJA='OVC-HEV'`) with
       `DEGALAI='Dyzelinas'` → still `hybrid`; pure-EV-by-power
       (`GALIA_ELEKTR='150'` with empty `DARBINIS_TURIS`) → `electric`
       via `'galia_elektr'` source.
    3. **Source-label assertions**: for each positive case AND each
       edge case, assert the second tuple element equals the expected
       source string (or `None` for the `'unknown'` bucket).
    4. **Closed-set membership**: a separate test asserts every
       returned `fuel_category` is in the 8-string whitelist and every
       returned `fuel_category_source` is in the 6-string whitelist or
       `None`.
  - Add `FuelCategory` and `FuelCategorySource` `Literal` type aliases
    near the top of `services.py` (alongside `EmissionStandardLabel`
    which uses the same pattern). Add the `_FUEL_CATEGORY_DESCRIPTIONS:
    dict[FuelCategory, str]` constant — the canonical English-prose
    description per bucket, used by T06's stats endpoint:
    ```
    'no_engine'        -> "No engine (trailer)"
    'electric'         -> "Pure electric"
    'hybrid'           -> "Hybrid"
    'diesel'           -> "Diesel"
    'petrol'           -> "Petrol"
    'petrol_gas'       -> "Petrol / gas"
    'ice_unspecified'  -> "ICE — fuel unspecified"
    'unknown'          -> "Unknown"
    ```
    The exact wording is the implementer's choice within the bounds of
    "honest user-facing English"; the canonical strings are then
    frozen and referenced verbatim by T06's tests.
  - Implement `compute_fuel_category(row: Mapping[str, Any]) -> tuple[FuelCategory, FuelCategorySource | None]`
    with the if/elif precedence ladder mirroring design.md §"Helper
    signature" exactly. Inline-call `_str_or_none`, `parse_int`,
    `parse_float` for the field coercions so the helper handles
    publisher sentinels (`""`, `"--"`, `"Nuasmeninta"`) consistently
    with the rest of the parsing layer. The helper takes RAW
    UPPER_SNAKE_CASE keys (`KATEGORIJA_KLASE`, `ELEKTRINE_TP`, etc.)
    so it's invokable from migration tests with a hand-crafted dict.
  - Update `_build_row_dict` to invoke the helper and discard the
    return values (`_fc, _fcs = compute_fuel_category(raw)`) so the
    call site exists but the new ORM columns aren't touched yet — T02
    flips the discards to real assignments after the columns ship.
  - Update the `compute_fuel_category` docstring to explicitly reference
    the migration's CASE-WHEN ladder in T03 as the load-bearing mirror
    that MUST stay byte-equivalent.
  - Do NOT touch `models.py`, `stats.py`, `schemas.py`, or any
    migration file in this task.
  - Seed `notes.md` with the risk register from design.md § "Risks &
    rollback" + a single-line T01 PASS verdict.

## T02 — Add `fuel_category` + `fuel_category_source` columns to `VehicleSnapshot` (REQ-2)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/models.py` (modify — add TWO column
    declarations + extend the class docstring's derived-column count
    from 4 → 6; do NOT touch other columns)
  - `backend/app/modules/vehicles/services.py` (modify — flip the
    `_build_row_dict` call site from `_fc, _fcs = compute_fuel_category(raw)`
    discards to real assignments: `out["fuel_category"] = fc;
    out["fuel_category_source"] = fcs`. Bump the docstring's "4 derived
    columns" count to "6 derived columns".)
  - `backend/tests/modules/vehicles/test_models.py` (modify — bump
    column-count assertion from 78 → 80; add
    `test_vehicle_snapshots_fuel_category_columns_shape` asserting both
    new columns are `Text`, nullable, no default; extend the
    derived-columns nullability test to include the two new columns)
  - `backend/tests/modules/vehicles/test_stream_ingest_perf.py` (modify
    if needed — perf-test column-mapping fixture might enumerate the
    column types and need the new pair added; check & extend if so)
  - `docs/specs/fuel-category-derivation/notes.md` (modify — append T02 PASS verdict)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_models.py -v` — all green; `cd backend && uv run python -c "from app.modules.vehicles.models import VehicleSnapshot; cols = VehicleSnapshot.__table__.columns; assert cols['fuel_category'].nullable and cols['fuel_category'].type.python_type is str; assert cols['fuel_category_source'].nullable and cols['fuel_category_source'].type.python_type is str"` exits 0; `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Extend `test_models.py` BEFORE editing `models.py`.
    Required assertions:
    1. Column-count test: `len(VehicleSnapshot.__table__.columns) == 80`
       (was 78). Replace the existing `78` literal in the assertion.
    2. New `test_vehicle_snapshots_fuel_category_columns_shape`:
       both columns exist on `VehicleSnapshot.__table__.columns`,
       both are `Text`-typed (`isinstance(col.type, Text)`),
       both `nullable=True`, both with no `server_default` and no
       Python-side `default`, both `primary_key is False`.
    3. Extend `test_vehicle_snapshots_derived_columns_nullable` (or
       its equivalent) to include the two new columns alongside
       `vehicle_age_years_source`.
  - Add the column declarations to `VehicleSnapshot`:
    ```python
    fuel_category: Mapped[str | None] = mapped_column(Text, nullable=True)
    fuel_category_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    ```
    Place them adjacent to `vehicle_age_years_source` so future readers
    can see all derived-column-with-source pairs declared together.
  - Update the `VehicleSnapshot` class docstring to bump the derived-
    column count from "4 derived columns" to "6 derived columns" and
    capture the closed-set whitelist for both new columns verbatim
    (8 buckets + 6 source labels). Reference the precedence ladder
    pattern as inherited from `vehicle-age-fallback`.
  - Flip `_build_row_dict` in `services.py` from the T01 discard to
    real assignments. Bump the docstring's "4 derived columns" count
    accordingly. The 4-tuple unpack from `compute_derived_columns`
    stays unchanged; the new 2-tuple from `compute_fuel_category` is
    unpacked alongside.
  - Verify (read-only) that the perf-path's `column_order` /
    `column_types` lists in `services.py` are derived from
    `VehicleSnapshot.__table__.columns` and auto-pick-up the two new
    columns. If any explicit column-list in `test_stream_ingest_perf.py`
    enumerates types and needs the new pair, add them.
  - Do NOT touch the migration file in this task —
    `Base.metadata.create_all` (used by the testcontainer fixture)
    picks up the new columns automatically so `test_parsers.py`,
    `test_models.py`, `test_cli_ingest.py`, etc. keep working.

## T03 — Alembic migration: add columns + backfill via single UPDATE (REQ-2, REQ-3, REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/alembic/versions/<rev>_fuel_category_derivation.py`
    (create — generated via `cd backend && uv run alembic revision -m
    "fuel category derivation"` with the body authored by the
    implementer; do NOT use `--autogenerate` because the backfill
    UPDATE is hand-written)
  - `backend/tests/modules/vehicles/test_fuel_category_migration.py`
    (create — fixture-driven backfill correctness + byte-equivalence test)
  - `docs/specs/fuel-category-derivation/notes.md` (modify — append
    T03 PASS verdict)
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_fuel_category_migration.py -v` — all green; `cd backend && uv run alembic check` reports the model is consistent with the new HEAD revision (the test runs against the migration's UP SQL, NOT against `alembic upgrade` — that's T04); `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Author `test_fuel_category_migration.py` BEFORE
    the revision file. The test:
    1. Uses the `async_test_engine` testcontainer fixture (same
       harness as `test_age_fallback_migration.py` from
       `vehicle-age-fallback` T03 — copy that file's structure).
    2. Pre-populates the lookup tables (`kategorija_klase`,
       `elektrine_tp`, `degalai`, `hibridines_tp_kategorija`) with the
       codes referenced by the SQL backfill (`O1`/`O2`/`O3`/`O4`,
       `Y`, `Dyzelinas`/`Benzinas`/`Suskystintos_dujos`/`Gamtinės_dujos`,
       `NOVC-HEV`/`OVC-HEV`).
    3. Inserts ~16 hand-crafted rows: at minimum 8 positive cases
       (one per bucket) + the 5 precedence edge cases from REQ-6 +
       the `petrol_gas` Lithuanian-collation edge case (a row with
       `degalai_id` pointing at the `Gamtinės_dujos` lookup row).
       Each row pre-populates `fuel_category` and
       `fuel_category_source` with sentinel values
       (e.g. `'PRE-MIGRATION-SENTINEL'`) so the assertions verify the
       UPDATE actually overwrote them.
    4. Imports the `UP_BACKFILL_SQL` module-level constant from the
       new revision file and executes it.
    5. **Byte-equivalence assertion** (REQ-6): for every fixture row,
       construct the equivalent raw-row dict
       (`{KATEGORIJA_KLASE: 'O2', ...}`), invoke
       `compute_fuel_category(raw)`, and assert the result tuple
       matches the `(fuel_category, fuel_category_source)` pair that
       Postgres now stores for that row. This is the load-bearing
       Python↔SQL parity check.
    6. Asserts `count(*) before == count(*) after` (REQ-6: no data
       loss).
    7. DOWN-direction test: after applying UP, run the DOWN SQL
       (DROP COLUMN x2) and assert
       `'fuel_category' not in VehicleSnapshot.__table__.columns`
       AFTER reflecting the table's columns from the live DB
       (NOT from the static ORM mapping).
  - Generate the revision skeleton via `cd backend && uv run alembic
    revision -m "fuel category derivation"`. Hand-edit the body:
    - `upgrade()`:
      ```python
      op.add_column('vehicle_snapshots', sa.Column('fuel_category', sa.Text(), nullable=True))
      op.add_column('vehicle_snapshots', sa.Column('fuel_category_source', sa.Text(), nullable=True))
      op.execute(sa.text(UP_BACKFILL_SQL))
      ```
    - `downgrade()`:
      ```python
      op.drop_column('vehicle_snapshots', 'fuel_category_source')
      op.drop_column('vehicle_snapshots', 'fuel_category')
      ```
  - Move the UP SQL string to a module-level constant `UP_BACKFILL_SQL`
    in the revision file so the test imports it byte-identically.
    (No DOWN SQL constant needed — DOWN is just two DROP COLUMN
    operations the test invokes directly.)
  - VERIFY the CASE-WHEN branch order in the UP SQL matches
    `compute_fuel_category`'s if/elif ladder line-by-line. Reviewer
    flags this as a load-bearing equivalence check.
  - Surface — but do NOT auto-run — `cd backend && uv run alembic
    upgrade head` in the implementer's final output. T04 is the
    explicit (and session-authorised) apply step.
  - Do NOT commit ingest-path changes in this task; T05 owns that.

## T04 — Apply migration + sanity-check backfill against the live 2.33M-row dev DB (REQ-3)

- **Status**: ✅ done (2026-04-27 — orchestrator auto-applied per session authorization; `alembic upgrade 4f0a9c75db47 → f4f825345ec7`; wall-time 10m 34s; 8-bucket distribution: ice_unspecified 1,029,824 / diesel 626,635 / no_engine 236,064 / petrol 222,261 / hybrid 121,267 / petrol_gas 53,935 / electric 26,164 / unknown 17,515 — see notes.md § "T04 backfill sanity check")
- **Boundary**:
  - `docs/specs/fuel-category-derivation/notes.md` (modify — append
    the sanity-query results, the wall-time, and any anomalies under
    a dedicated `## Backfill sanity check — 2026-04-27 dev DB` section)
- **Depends**: T03
- **Accept**: `cd backend && uv run alembic current` shows the new
  revision as HEAD; `notes.md` has a "## Backfill sanity check —
  2026-04-27 dev DB" section with: wall-time of the UPDATE, before /
  after row counts, the `fuel_category` distribution from the GROUP BY
  query below, and a one-line PASS / FAIL verdict against the expected
  ~631k diesel / ~223k petrol / ~54k petrol_gas / ~129k hybrid / ~28k
  electric / ~235k no_engine / ~1.13M ice_unspecified / ~50k unknown
  distribution.
- **Description**:
  - This is a **HUMAN-GATED** step per CLAUDE.md autonomous-loop policy
    that has been **lifted for this spec's loop** by the user's session
    authorization (continuing the pattern from `vehicle-age-fallback`
    T04). The orchestrator MAY auto-run the upgrade. If the
    kill-switch is set or the user revokes the authorisation
    mid-loop, the orchestrator stops and surfaces `cd backend && uv
    run alembic upgrade head` for human approval instead.
  - Run `cd backend && uv run alembic upgrade head`. Capture the UP
    statement's wall-time and append to `notes.md`.
  - Run sanity queries against the dev DB (use `docker compose exec
    db psql -U autointel -d autointel`):
    1. `SELECT count(*) FROM vehicle_snapshots WHERE
        snapshot_date = '2026-01-01'` — expect ~2.33M (REQ-3
        acceptance: no data loss).
    2. `SELECT fuel_category, count(*) FROM vehicle_snapshots
        WHERE snapshot_date = '2026-01-01' GROUP BY 1
        ORDER BY 2 DESC` — expect 8 buckets in roughly the
        expected magnitudes from the briefing (~1.13M
        ice_unspecified, ~631k diesel, ~235k no_engine, ~223k
        petrol, ~129k hybrid, ~54k petrol_gas, ~50k unknown,
        ~28k electric).
    3. `SELECT fuel_category_source, count(*) FROM vehicle_snapshots
        WHERE snapshot_date = '2026-01-01' GROUP BY 1 ORDER BY 2 DESC`
        — verify NULL count equals the `unknown` bucket count from
        query 2; verify all 6 source labels appear.
    4. `SELECT count(*) FROM vehicle_snapshots WHERE
        fuel_category IS NULL` — expect 0 (every row should have
        a category post-backfill since `'unknown'` is itself a
        bucket, not NULL).
  - Document each query's output verbatim in `notes.md` under a fenced
    code block. If the distribution differs significantly from the
    expected magnitudes (e.g. `unknown` >250k or `electric` <10k), STOP
    — append a "## Anomaly" section to `notes.md` and pause the loop
    for human review (do NOT proceed to T05).
  - DO NOT modify any code in this task — it is a forensic /
    verification step only. The single touchable file is `notes.md`.

## T05 — Pipe `fuel_category` through both ingest paths (REQ-4)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/services.py` (modify — confirm
    `_build_row_dict` writes the new columns AND verify the perf
    path's `column_order` / `column_types` lists derived from
    `VehicleSnapshot.__table__.columns` automatically include the new
    columns. If any explicit column-list reference omits them, fix it
    here. Also add a comment to `_ROW_HASH_FIELDS` reaffirming that
    the new derived columns are NOT in the hash. NO touching
    `compute_fuel_category` again.)
  - `backend/tests/modules/vehicles/test_cli_ingest.py` (modify —
    extend the existing legacy-path ingest assertion to cover the new
    columns on at least 4 fixture rows, one per representative bucket:
    diesel, petrol, electric, no_engine)
  - `backend/tests/modules/vehicles/test_stream_ingest_perf.py`
    (modify — mirror the assertion on the perf path; the existing
    cross-pipeline equivalence test
    `test_stream_ingest_equivalence` should auto-cover both columns
    via its loop over `VehicleSnapshot.__table__.columns`)
  - `backend/tests/modules/vehicles/conftest.py` (modify — extend
    the `tp_fixture_csv` / equivalent factory if needed to add
    fixture rows covering the new buckets; touching `conftest.py` is
    in-scope for T05's boundary by extension via the import path)
  - `docs/specs/fuel-category-derivation/notes.md` (modify — append
    T05 PASS verdict + perf-path auto-pickup confirmation)
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/ -v -k "ingest or cli"` — all green; `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Extend the ingest test fixture CSV with rows that
    map to at least 4 buckets:
    1. diesel: `DEGALAI='Dyzelinas'`, all other signals empty;
    2. petrol: `DEGALAI='Benzinas'`;
    3. electric: `ELEKTRINE_TP='Y'`, `DEGALAI=''`;
    4. no_engine: `KATEGORIJA_KLASE='O2'`, `DEGALAI=''`,
       `DARBINIS_TURIS='2000'` (precedence-edge case — should still
       bucket as `no_engine`).
    The existing fixture may already cover (1) and (2); extend with
    (3) and (4) if not present.
  - Add a new test `test_ingest_writes_fuel_category_columns` (legacy
    path) that runs the ingest against the fixture CSV and asserts
    the resulting `vehicle_snapshots` rows expose the right
    `fuel_category` AND `fuel_category_source` per bucket.
  - Add a mirror test on the perf path (`test_stream_ingest_perf.py`)
    or rely on the existing `test_stream_ingest_equivalence` test if
    it already iterates `VehicleSnapshot.__table__.columns` and
    asserts equality of every column between the two pipelines (which
    means adding the columns to the model auto-extends the parity
    assertion).
  - Verify (read-only inspection) that the perf-path `column_order`
    list is derived from `VehicleSnapshot.__table__.columns` — this
    means the new columns are auto-picked-up by the COPY pipeline
    with no code change. The implementer's deliverable is to confirm
    this claim and, if false, fix it.
  - Verify that `_ROW_HASH_FIELDS` is NOT touched (REQ-4 idempotency
    contract): the hash still composes only the 69 publisher source
    columns; the new derived columns are NOT in the hash. Add a
    comment to `_ROW_HASH_FIELDS` reaffirming this (mirror the
    comment vehicle-age-fallback added).
  - Re-ingest a fixture snapshot a second time and assert
    `row_count_loaded == 0` and `row_count_skipped == row_count_in`
    (REQ-4 acceptance). The existing
    `test_stream_ingest_*_idempoten*` tests should already cover this
    transitively; extend if needed.
  - Update `notes.md` with a one-line PASS verdict on the perf-path
    auto-pickup claim.

## T06 — Reshape `/stats/by-fuel` endpoint + frontend type update (REQ-5, REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/stats.py` (modify — replace
    `stats_by_fuel`'s LEFT-JOIN-through-Degalai shape with a direct
    `GROUP BY VehicleSnapshot.fuel_category` query; populate
    `fuel_category_description_en` from
    `_FUEL_CATEGORY_DESCRIPTIONS` after the SQL returns)
  - `backend/app/modules/vehicles/schemas.py` (modify — replace
    `FuelStatItem`'s field set from `{degalai_code,
    degalai_description_en, count}` to `{fuel_category,
    fuel_category_description_en, count}`; `description_en` is now
    NON-nullable since every bucket has a canonical description)
  - `backend/app/modules/vehicles/routes.py` (modify — update the
    `get_stats_by_fuel` handler to construct `FuelStatItem` instances
    with the new field names; the docstring's REQ-3 reference can
    stay since REQ-3 is fleet-overview-dashboard's, but add a one-line
    note that fuel-category-derivation REQ-5 reshaped the response)
  - `backend/tests/modules/vehicles/test_stats.py` (modify — update
    the existing `/stats/by-fuel` integration tests to the new
    response shape; add a per-bucket regression test ingesting 8
    fixture rows — one per bucket — and asserting an 8-bucket
    distribution in the API response, ordered by count desc)
  - `frontend/src/lib/dashboard.ts` (modify — update the
    `FuelStatItem` interface fields from `degalai_code` /
    `degalai_description_en` to `fuel_category` /
    `fuel_category_description_en`; description is now
    `string` not `string | null`)
  - `frontend/src/lib/dashboard.test.ts` (modify — update the
    `FuelStatItem` shape-test to the new field names; if a fixture
    object exists, update it)
  - The frontend chart consumer file(s) — update the file(s) that
    currently read `degalai_code` / `degalai_description_en` from
    a `FuelStatItem`. Locate via
    `grep -r "degalai_code\|degalai_description_en" frontend/src`.
    Likely one or two files (the FuelChart component + perhaps a
    test). Add the file(s) found via grep to the boundary at runtime;
    document them in `notes.md`.
  - `docs/specs/fuel-category-derivation/notes.md` (modify — append
    T06 PASS verdict + the list of frontend files actually touched)
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_stats.py -v` — all green; `cd backend && make check-backend` green; `cd frontend && npm test -- src/lib/dashboard.test.ts` — all green; `cd frontend && make check-frontend` (from repo root: `make check-frontend`) green.
- **Description**:
  - **TDD-first** for both backend and frontend. Update the failing
    tests BEFORE the implementation:
    - Backend `test_stats.py`: change the existing `/stats/by-fuel`
      assertions to look for `fuel_category` + `fuel_category_description_en`
      keys instead of `degalai_code` + `degalai_description_en`. The
      fixture's `DEGALAI='Dyzelinas'` row now buckets as `'diesel'`,
      etc. Add a new
      `test_stats_by_fuel_returns_8_bucket_distribution` test:
      ingest 8 fixture rows (one per bucket) and assert all 8
      buckets appear in the response with count 1 each (or the
      expected per-bucket count if some buckets share fixture rows).
    - Frontend `lib/dashboard.test.ts`: update the
      `expectTypeOf<FuelStatItem>().toMatchTypeOf<...>()`
      assertions to the new field names. Test the response shape
      (200 path) returns an object with the new field names.
  - Backend implementation:
    1. Update `FuelStatItem` Pydantic schema in `schemas.py`. Ensure
       `fuel_category_description_en` is `str` (NOT `str | None`).
    2. Replace `stats_by_fuel` in `stats.py` with a direct GROUP BY
       query: `SELECT fuel_category, count(*) ... FROM
       vehicle_snapshots WHERE snapshot_date = :sd GROUP BY
       fuel_category ORDER BY count(*) DESC`. After the result set
       is fetched, map each row to a dict
       `{fuel_category: row.fuel_category,
       fuel_category_description_en: _FUEL_CATEGORY_DESCRIPTIONS[
       row.fuel_category], count: row.count}`. Theoretically every
       row has a non-NULL `fuel_category` post-T04; defensively
       handle NULL by collapsing to the `'unknown'` bucket.
    3. Update `routes.py:get_stats_by_fuel` to construct items with
       the new field names. The empty-DB-404 contract is unchanged.
  - Frontend implementation:
    1. Update `FuelStatItem` in `lib/dashboard.ts`. The interface
       comment block above it explains the field renaming +
       references this spec.
    2. Update the chart consumer to read the new fields. The
       chart MAY use either `fuel_category` (snake_case bucket
       string) or `fuel_category_description_en` (friendly English)
       as the axis label — implementer's call. Per spec § Non-goals,
       UX polish is deferred; the simplest change is to swap the
       field name. If the chart currently reads
       `degalai_description_en` as a label, swapping to
       `fuel_category_description_en` is a one-line change.
    3. Run `cd frontend && npm run lint` + `npm run build` to catch
       any missed rename via tsc.
  - Run BOTH `make check-backend` AND `make check-frontend` from the
    repo root. Both must be green for this task to flip ✅.
  - Note: `make generate-client` is NOT triggered by this spec —
    `lib/dashboard.ts` is hand-rolled (see ADR comment). The
    TypeScript interface is the manual mirror; updating it in
    lockstep with the Pydantic schema IS the deliverable.

## T07 — Cross-REQ verification + final-gate review (REQ-6)

- **Status**: ✅ done (2026-04-27 — both gates green; per-REQ verification matrix appended to notes.md; live API call confirms 8-bucket shape; spec complete; `'ice_unspecified'` 1.03M rows handed off to future `fuel-prediction-llm` spec)
- **Boundary**:
  - `docs/specs/fuel-category-derivation/notes.md` (modify — append
    the before/after fuel-bucket distribution comparison + the final
    PASS verdict against all 6 REQs)
- **Depends**: T06
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/ -v` — ALL green; `cd backend && make check-backend` green; `cd frontend && make check-frontend` green; `notes.md` has a "## Final verification — fuel-category-derivation" section with: (a) a 6-row table mapping each REQ to its passing test name, (b) the before/after `/stats/by-fuel` distribution as a one-table comparison (before: ~60% in `"--"` bucket; after: 8-bucket distribution), (c) a single-line "PASS" verdict, (d) an explicit one-liner calling out the `'ice_unspecified'` bucket (~1.13M rows) as the LLM-prediction target for the future `fuel-prediction-llm` spec.
- **Description**:
  - Re-run the full backend test suite + both `make check-*` gates.
    If any pre-existing test fails, the failure is a real regression
    — investigate and fix; do NOT silence the failure.
  - Run a one-off live-DB query (no fixture, hits the 2.33M-row
    snapshot via the running dev server) to capture the post-migration
    `/stats/by-fuel` API response. Document the result in `notes.md`
    alongside the pre-migration `degalai_code` distribution captured
    in T04. Ideally include a `curl http://localhost:8000/api/v1/vehicles/stats/by-fuel`
    output (or its `httpx` Python equivalent) showing the 8-bucket
    JSON response.
  - Append the final verification table to `notes.md` mapping each of
    REQ-1 .. REQ-6 to the test that exercises it:
    - REQ-1 → `test_compute_fuel_category_*` in `test_parsers.py`
    - REQ-2 → `test_vehicle_snapshots_fuel_category_columns_shape` in `test_models.py`
    - REQ-3 → migration test + T04 sanity-query notes
    - REQ-4 → `test_ingest_writes_fuel_category_columns` (legacy + perf)
    - REQ-5 → `test_stats_by_fuel_*` in `test_stats.py`
    - REQ-6 → `make check-backend` + `make check-frontend` green
  - Conclude with a PASS verdict and explicitly call out the
    `'ice_unspecified'` bucket (~1.13M rows) as the LLM target for
    the next spec (`fuel-prediction-llm`). This is NOT in scope for
    this spec but the notes-level handoff helps the next spec's
    refiner.
  - Document any deviations from the design (e.g. if the SQL `LIKE
    '%Gamtinės_dujos%'` had to be swapped for an explicit code list
    due to collation issues) so the change log captures the
    implementation reality.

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
