# Spec: Vehicle Age Fallback Hierarchy

> **Slug:** `vehicle-age-fallback`  **Priority:** P0  **Source:** `docs/features.md` § DL-1, § DB-5, § AI-1

## Background

The `data-ingestion-tp` spec materialises `vehicle_age_years` at ingest time
using the strict semantic `snapshot_year − GAMYBOS_METAI` (see
`docs/specs/data-ingestion-tp/spec.md` § "Pre-resolved decisions" #1).

After ingesting the real January 2026 snapshot (2.33M rows), the assumption
that `GAMYBOS_METAI` (production year) is reliably populated turned out to be
wrong. **94.7% of rows have `GAMYBOS_METAI` NULL** — the publisher only ships
production year for ~125k mostly-vintage vehicles. The visible consequence:
the fleet-overview dashboard's `/stats/by-age` endpoint puts ~2.2M of 2.33M
rows in the `"unknown"` bucket. That makes the chart useless for the
parts-demand prediction use case the contract requires (DB-5 Vehicle Age &
Mileage; AI-1 Parts Demand Estimation).

Empirical analysis on the same 2.33M-row snapshot shows alternative date
sources are well-populated for the rows where `GAMYBOS_METAI` is missing:

| Source field | Coverage on rows where `GAMYBOS_METAI` is NULL |
|---|---|
| `PIRM_REG_DATA` (first registration anywhere) | **94.5%** |
| `PIRM_REG_DATA_LT` (first registration in LT) | **99.5%** |

These are imperfect proxies (a vehicle registered in 2020 may have been
manufactured in 2018) but they collapse the unknown bucket from ~94% to
~0.5% — a far more useful signal for downstream parts-demand modelling than
"unknown".

### Decision: fallback hierarchy + companion source column

The `vehicle_age_years` semantic becomes:

```
vehicle_age_years = snapshot_year − year_source

where year_source = first non-null among:
  1. GAMYBOS_METAI                              (production year — best signal)
  2. EXTRACT(YEAR FROM PIRM_REG_DATA)           (first registration anywhere)
  3. EXTRACT(YEAR FROM PIRM_REG_DATA_LT)        (first LT registration — last resort)
  else NULL
```

A new companion column `vehicle_age_years_source` records which fallback
fired for each row, with values from the closed set
`{'gamybos_metai', 'pirm_reg_data', 'pirm_reg_data_lt', NULL}`. This lets
analysts and ML pipelines filter by precision tier (e.g. AI-1 may train on
`gamybos_metai`-only rows for highest fidelity but predict over the full
fleet for coverage). The dashboard's age-bucket chart does NOT surface the
source column — it just benefits from the higher coverage.

### Decision: backfill via Alembic migration, not re-ingest

Existing snapshot rows are repaired with a single Alembic migration that
adds `vehicle_age_years_source` and recomputes both columns via one
`UPDATE ... SET vehicle_age_years = ..., vehicle_age_years_source = ...`
statement. No re-running of the ~4-minute ingest, no risk of partial
double-loads. The single SQL UPDATE on 2.33M rows is expected to complete
in roughly 30 seconds against local Postgres. New ingest runs (both
streaming code paths) populate the source column going forward so backfill
is a one-time event, not a recurring task.

### Relationship to `data-ingestion-tp`

This spec **partially supersedes** the `compute_derived_columns` portion of
`data-ingestion-tp` REQ-1 / REQ-3 / REQ-13. The schema shape of the existing
columns does NOT change (`vehicle_age_years` stays nullable int;
`years_on_lt_roads` and `imported_as_used` are untouched). Existing
`data-ingestion-tp` tests for `compute_derived_columns` are updated, not
deleted; downstream readers (dashboards, future ML) see the same column
shape with denser values plus an additive new column they can ignore.

## Summary

Refine the `vehicle_age_years` semantic to use a three-tier fallback
hierarchy (`GAMYBOS_METAI` → `PIRM_REG_DATA` → `PIRM_REG_DATA_LT`) so the
dashboards' age chart and future parts-demand model see ~99.5% coverage
instead of ~5.3%. Track the chosen source per row in a new
`vehicle_age_years_source` column so precision-sensitive consumers can
filter. Backfill existing rows via an Alembic UPDATE migration; update
ingest paths to populate the new column for future loads.

## Requirements (EARS-lite)

- **REQ-1**: WHEN `compute_derived_columns` (or its rename) is invoked for a
  CSV row during ingestion, THE SYSTEM SHALL apply the three-tier fallback
  hierarchy and return `vehicle_age_years` plus the new
  `vehicle_age_years_source` value alongside the existing
  `years_on_lt_roads` and `imported_as_used` outputs.
  - **Acceptance**:
    - When `GAMYBOS_METAI` is non-null and parseable, `vehicle_age_years =
      snapshot_year − GAMYBOS_METAI` and `vehicle_age_years_source =
      'gamybos_metai'`.
    - When `GAMYBOS_METAI` is NULL/unparseable but `PIRM_REG_DATA` is
      non-null, `vehicle_age_years = snapshot_year −
      year(PIRM_REG_DATA)` and `vehicle_age_years_source =
      'pirm_reg_data'`.
    - When both `GAMYBOS_METAI` and `PIRM_REG_DATA` are NULL/unparseable
      but `PIRM_REG_DATA_LT` is non-null, `vehicle_age_years =
      snapshot_year − year(PIRM_REG_DATA_LT)` and
      `vehicle_age_years_source = 'pirm_reg_data_lt'`.
    - When all three sources are NULL/unparseable, both
      `vehicle_age_years` and `vehicle_age_years_source` are NULL (the
      ~0.5%-of-fleet residual goes to the `"unknown"` age bucket as
      before).
    - The function's existing return values for `years_on_lt_roads` and
      `imported_as_used` are unchanged.

- **REQ-2**: WHEN the migration introduced by this spec is applied,
  THE SYSTEM SHALL add a `vehicle_age_years_source` column to
  `vehicle_snapshots`.
  - **Acceptance**:
    - Column type is `Text`, nullable, no default; no Postgres ENUM (the
      whitelist of three values + NULL is enforced at the application
      layer in REQ-1, not the schema).
    - The column is additive — no existing column shapes change. In
      particular `vehicle_age_years` remains a nullable integer.
    - The migration's `downgrade()` cleanly drops the column and reverts
      `vehicle_age_years` to its pre-migration values for any rows whose
      new value differs (or, equivalently, recomputes the pre-migration
      strict-`GAMYBOS_METAI` semantic). Downgrade does NOT need to be
      bit-for-bit identical — it just needs to leave the schema in a
      shape the previous Alembic head expects.

- **REQ-3**: WHEN the migration is applied against an existing snapshot,
  THE SYSTEM SHALL backfill `vehicle_age_years` and
  `vehicle_age_years_source` for every existing row using the same
  fallback hierarchy as REQ-1.
  - **Acceptance**:
    - Backfill runs as a single SQL `UPDATE vehicle_snapshots SET ...`
      using `COALESCE`/`CASE` over `gamybos_metai`,
      `EXTRACT(YEAR FROM pirm_reg_data)`, and
      `EXTRACT(YEAR FROM pirm_reg_data_lt)` — no per-row Python loop.
    - The `snapshot_year` term in the UPDATE is derived per row from
      `EXTRACT(YEAR FROM snapshot_date)` so multi-snapshot databases get
      correct values without hard-coding 2026.
    - Wall-time on a 2.33M-row local-Postgres snapshot is ≤2 minutes
      (target ~30s; 2 min is the alarm threshold).
    - The migration is **HUMAN-GATED** per CLAUDE.md autonomous-loop
      policy — the orchestrator surfaces the `alembic upgrade head`
      command and does NOT auto-run it.

- **REQ-4**: WHEN a future ingest runs (either `stream_ingest` or
  `stream_ingest_legacy`, whichever the data-ingestion-tp module exposes),
  THE SYSTEM SHALL populate `vehicle_age_years_source` alongside
  `vehicle_age_years` per row.
  - **Acceptance**:
    - Both ingest entry points pass the source value through to the row
      insert (no path that writes `vehicle_age_years` without also
      writing `vehicle_age_years_source`).
    - The idempotency contract from `data-ingestion-tp` REQ-4
      (`ON CONFLICT (snapshot_date, row_hash) DO NOTHING`) is preserved
      — adding the source column does not change `row_hash` composition
      (which is over the 69 *source* columns only).
    - Re-ingesting an already-loaded snapshot still produces
      `row_count_loaded == 0` and `row_count_skipped == row_count_in`,
      matching the existing data-ingestion-tp REQ-4 behaviour.

- **REQ-5**: WHEN any current or future read endpoint exposes per-row
  `vehicle_age_years` (e.g. a dynamic-query-builder result row), THE
  SYSTEM SHALL also expose `vehicle_age_years_source` alongside it.
  - **Acceptance**:
    - This spec adds NO new endpoints; the existing fleet-overview
      `/stats/by-age` endpoint is aggregate-only and intentionally does
      NOT surface the source column (the chart's bucket semantics don't
      change).
    - The contract is captured in a docstring on the model layer (the
      `VehicleSnapshot` SQLAlchemy model and any Pydantic row schema
      derived from it) so downstream specs that ship per-row endpoints
      inherit the rule without re-deriving it.
    - When the dynamic query builder (QB-1) or a per-vehicle endpoint
      lands later and surfaces `vehicle_age_years`, it MUST surface
      `vehicle_age_years_source` in the same response shape; reviewer
      enforces this against the docstring.

- **REQ-6**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  fallback-hierarchy test matrix.
  - **Acceptance**:
    - Unit tests for the derived-columns helper exercise all 8
      combinations of (`GAMYBOS_METAI` present/absent ×
      `PIRM_REG_DATA` present/absent × `PIRM_REG_DATA_LT`
      present/absent), asserting the chosen source for each.
    - Existing `data-ingestion-tp` derived-columns tests are updated to
      the new return shape (4 outputs instead of 3); none are deleted.
    - Migration test: against a fixture of ~50 hand-crafted rows
      covering all 8 source-combination buckets, applying the
      backfill UPDATE produces (a) the right `vehicle_age_years` value
      per row and (b) the right `vehicle_age_years_source` per row.
      Row counts before / after the migration are identical (no data
      loss).
    - The fleet-overview `/stats/by-age` integration test is verified
      to still pass — its existing fixture populates `GAMYBOS_METAI`
      on every row, so the fallback never fires and bucket counts are
      unchanged. If the test happens to depend on rows with
      missing-`GAMYBOS_METAI`-and-present-`PIRM_REG_DATA*` (it should
      not), the assertions are updated to the new semantic.

## Non-goals

- **No dashboard UI changes.** The `/stats/by-age` chart's bucket
  boundaries (`<3`, `3-5`, `6-10`, `11-15`, `16-20`, `>20`, `unknown`)
  and rendering are untouched — the chart simply gets denser data.
- **No multi-source confidence weighting.** A future ML model (AI-1)
  may want to weight `gamybos_metai`-derived ages higher than
  `pirm_reg_data_lt`-derived ages; that decision is deferred to the
  AI-1 spec.
- **No ENUM column type.** `vehicle_age_years_source` is plain `Text`;
  the value whitelist is enforced in the Python layer (REQ-1) only.
  Migrating to a Postgres `ENUM` is a future optimisation if/when the
  whitelist stops drifting — it's not on the critical path.
- **No re-ingest of existing snapshots.** The migration backfills via
  UPDATE; we do not re-run the ~4-minute streaming load.
- **No changes to `years_on_lt_roads` or `imported_as_used`.** Those
  derived columns retain their `data-ingestion-tp` semantics.
- **No changes to `row_hash` composition.** `row_hash` is over the 69
  *source* columns; derived columns (including the new source column)
  are not part of the hash.

## Constraints

- **Stack**: SQLAlchemy 2.x async + Alembic + Postgres 16 (per ADR-0001,
  ADR-0005). No new dependencies.
- **Module placement**: changes are confined to
  `backend/app/modules/vehicles/` (models, services / parsers, the new
  Alembic revision under `backend/alembic/versions/`) plus
  `backend/tests/vehicles/`. No cross-module touchpoints.
- **Migration safety**: `alembic upgrade head` is HUMAN-GATED per
  CLAUDE.md autonomous-loop policy. The orchestrator surfaces the
  command; it does not execute it.
- **Performance**: backfill UPDATE target ≤30s on a 2.33M-row local
  Postgres snapshot; ≤2 min alarm threshold (REQ-3).
- **Backward compatibility**: `vehicle_age_years` column shape unchanged.
  `vehicle_age_years_source` is additive. Pre-existing readers continue
  to work unmodified.
- **Gate**: `make check-backend` (ruff + ruff format --check + mypy +
  vulture + deptry + pytest) MUST be green before any task in
  `tasks.md` flips to ✅.

## Open questions

- [ ] None at draft time — the user pre-resolved the fallback hierarchy,
  the source-column shape, the UPDATE-vs-re-ingest strategy, the
  `Text`-vs-`ENUM` choice, the test-impact scope, and the deferred items
  (UI changes, ML confidence weighting). Reviewer to confirm during
  `/plan` that no further unknowns surface from inspecting the existing
  `data-ingestion-tp` code paths.

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DL-1 (CSV ingestion), § DB-5 (Vehicle Age &
  Mileage), § AI-1 (Parts Demand Estimation)
- `docs/findings.md` — frozen 69-column schema (rows 57 `GAMYBOS_METAI`,
  60 `PIRM_REG_DATA`, 61 `PIRM_REG_DATA_LT`)
- `docs/specs/data-ingestion-tp/spec.md` § "Pre-resolved decisions" #1 —
  the strict-`GAMYBOS_METAI` semantic this spec partially supersedes;
  REQ-1 / REQ-3 / REQ-13 ingestion + schema contracts
- `docs/specs/fleet-overview-dashboard/spec.md` REQ-6 — `/stats/by-age`
  endpoint that benefits from denser coverage
- `backend/app/modules/vehicles/schemas.py` — `StatsByAge` /
  `AgeStatItem` (no shape change required)
- `docs/decisions/0003-*.md`, `0005-*.md` — module-shape + Alembic ADRs

## Change log

- 2026-04-25 — initial draft (6 REQs, 0 open questions). Refines the
  `vehicle_age_years` semantic introduced by `data-ingestion-tp` to a
  three-tier fallback hierarchy (`GAMYBOS_METAI` → `PIRM_REG_DATA` →
  `PIRM_REG_DATA_LT`) plus a companion `vehicle_age_years_source` column,
  backfilled via a single Alembic UPDATE migration; lifts age-chart
  coverage from ~5.3% to ~99.5% on the real Jan-2026 snapshot.
