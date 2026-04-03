# Spec: Fuel Category Derivation

> **Slug:** `fuel-category-derivation`  **Priority:** P0  **Source:** `docs/features.md` § DB-1, § DB-4, § AI-1

## Background

After ingesting the real January 2026 snapshot (~2.33M rows), the Fleet Overview
dashboard's by-fuel chart shows ~60% of vehicles in a `"--"` bucket — the
publisher's literal "no fuel info" sentinel from the `DEGALAI` column.
`/api/v1/vehicles/stats/by-fuel` currently groups by `degalai_id` (the lookup
table FK), and `"--"` is by far the dominant value. That makes the chart
useless for both DB-4 (Fuel & Emissions) and AI-1 (Parts Demand Estimation),
which depend on a meaningful diesel/petrol/electric/hybrid breakdown.

Investigation showed `DEGALAI` itself is genuinely sparse (~38% of rows
populated), but **multiple orthogonal columns** carry fuel-relevant signal
that the publisher just doesn't fold into one labelled string:

| Source field | Signal | Coverage |
|---|---|---|
| `KATEGORIJA_KLASE` (rows 15) | `O1`/`O2`/`O3`/`O4` are TRAILERS — no engine | ~235k rows |
| `ELEKTRINE_TP` (row 33) | `'Y'` flag for confirmed pure-EVs | ~28k rows |
| `HIBRIDINES_TP_KATEGORIJA` (row 34) | populated for hybrids (`NOVC-HEV`, `OVC-HEV`, …) | ~129k rows |
| `DEGALAI` (row 31) | clean fuel string (`'Dyzelinas'`, `'Benzinas'`, `'Benzinas / Dujos'`, …) | ~38% |
| `DARBINIS_TURIS` (row 27) | engine displacement > 0 ⇒ combustion engine present | ~1.13M of the `"--"` rows |
| `GALIA_ELEKTR` (row 30) | electric motor power > 0 ⇒ electric motor present | sparse |
| `CO2_KIEKIS` (row 36) | CO₂ > 0 ⇒ confirms combustion (corroborating only) | sparse |
| `DEGALU_REZIMAS` (row 32) | fuel-mode flag (`N`/`M`/`B`/`F`/`D`/`0`) | sparse |

Cross-tabs against `KATEGORIJA_KLASE` confirm trailers are 100% `"--"` by
design (they have no engine). Cross-tabs against `DARBINIS_TURIS` show ~80%
of the remaining `"--"` rows have non-zero engine displacement — i.e. they
are combustion-engine vehicles whose fuel type the publisher just didn't
label. Folding these orthogonal signals into a single derived
`fuel_category` column collapses the `"--"` bucket and gives the dashboard
+ AI-1 a usable powertrain dimension.

### Decision: 8-bucket deterministic precedence ladder

A pure helper `compute_fuel_category(row)` returns a 2-tuple
`(fuel_category, fuel_category_source)` per the ladder below. Precedence is
top-to-bottom; **first match wins**. Order matters: trailers can never have
another category; EV / hybrid evidence overrides any partial DEGALAI label;
the `'ice_unspecified'` row is the explicit "combustion engine, fuel type
unknown" bucket where a follow-up LLM-prediction spec will fire.

| Rank | Bucket | Trigger |
|---|---|---|
| 1 | `'no_engine'` | `KATEGORIJA_KLASE` ∈ (`O1`, `O2`, `O3`, `O4`) |
| 2 | `'electric'` | `ELEKTRINE_TP = 'Y'` OR (`GALIA_ELEKTR > 0` AND (`DARBINIS_TURIS` IS NULL OR `DARBINIS_TURIS = 0`)) |
| 3 | `'hybrid'` | `HIBRIDINES_TP_KATEGORIJA` IS NOT NULL |
| 4 | `'diesel'` | `DEGALAI = 'Dyzelinas'` |
| 5 | `'petrol'` | `DEGALAI = 'Benzinas'` |
| 6 | `'petrol_gas'` | `DEGALAI` contains `'Dujos'` / `'Suskystintos_dujos'` / `'Gamtinės_dujos'` |
| 7 | `'ice_unspecified'` | `DARBINIS_TURIS > 0` (combustion engine present, no clean DEGALAI label) |
| 8 | `'unknown'` | none of the above |

The companion `fuel_category_source` column records WHICH signal fired:
`'kategorija_klase'`, `'elektrine_tp'`, `'galia_elektr'`,
`'hibridines_tp_kategorija'`, `'degalai'`, `'darbinis_turis'`, or NULL (only
for the `'unknown'` bucket). This lets analysts filter to high-precision
subsets — e.g. AI-1 can train its parts-demand model on
`WHERE fuel_category_source = 'degalai'` for publisher-labelled rows only.

### Decision: backfill via Alembic migration, not re-ingest

Existing snapshot rows are repaired with a single Alembic migration that
adds both columns and runs one `UPDATE vehicle_snapshots SET ...` with the
same precedence CASE-WHEN logic the Python helper implements. No re-running
of the streaming ingest. The migration is HUMAN-GATED per CLAUDE.md
autonomous-loop policy in general; the orchestrator surfaces the
`alembic upgrade head` command and the user authorises auto-apply for this
spec's loop (continuing the session-authorized auto-apply pattern from
`vehicle-age-fallback`).

### Architectural template

Same shape as `vehicle-age-fallback`: derived column + companion
`*_source` column, backfilled via UPDATE migration, populated by both
ingest paths going forward. This spec follows that template exactly.

### Relationship to `fuel-prediction-llm` (future, NOT in scope)

A separate follow-up spec will use Gemini Flash to predict petrol-vs-diesel
for rows where `fuel_category = 'ice_unspecified'`, populating its OWN
column `fuel_category_predicted`. This spec's `fuel_category` is fully
deterministic and reproducible from publisher data; the LLM layer is
strictly additive on top of it.

## Summary

Add a derived `fuel_category` column (8 buckets) plus a companion
`fuel_category_source` column to `vehicle_snapshots`, populated at ingest
time from a deterministic precedence ladder over six orthogonal signal
columns (`KATEGORIJA_KLASE`, `ELEKTRINE_TP`, `GALIA_ELEKTR`,
`HIBRIDINES_TP_KATEGORIJA`, `DEGALAI`, `DARBINIS_TURIS`). Backfill ~2.33M
existing rows via a single Alembic UPDATE migration. Switch
`/api/v1/vehicles/stats/by-fuel` to group by the new column so the Fleet
Overview chart shows a meaningful 8-bucket distribution instead of a
~60% `"--"` slab. The `degalai` lookup table and `degalai_id` /
`degalu_rezimas_id` columns stay untouched for analysts who want raw
publisher labels.

## Requirements (EARS-lite)

- **REQ-1**: WHEN the new helper `compute_fuel_category(row)` is invoked
  for a CSV row during ingestion, THE SYSTEM SHALL return a 2-tuple
  `(fuel_category, fuel_category_source)` per the locked precedence ladder.
  - **Acceptance**:
    - Helper is a pure function — no DB, no I/O — taking a parsed-row
      mapping (or equivalent typed input) and returning two strings (or
      `(string, None)` only for the `'unknown'` bucket).
    - For each of the 8 buckets, a positive case from the precedence
      table evaluates to the expected bucket and source.
    - Precedence is enforced: a trailer (`KATEGORIJA_KLASE='O2'`) with
      `DARBINIS_TURIS > 0` still classifies as `'no_engine'`; an EV
      (`ELEKTRINE_TP='Y'`) with a stray `DEGALAI='Benzinas'` still
      classifies as `'electric'`; a hybrid
      (`HIBRIDINES_TP_KATEGORIJA='NOVC-HEV'`) with `DEGALAI='Dyzelinas'`
      still classifies as `'hybrid'`.
    - The returned `fuel_category` is one of the 8 whitelisted strings;
      the returned `fuel_category_source` is one of the 6 whitelisted
      strings or `None`.

- **REQ-2**: WHEN the migration introduced by this spec is applied, THE
  SYSTEM SHALL add `fuel_category` and `fuel_category_source` columns
  to `vehicle_snapshots`.
  - **Acceptance**:
    - Both columns are `Text`, nullable, no default. Implementer's choice
      whether to enforce the value whitelist via a CHECK constraint at
      the DB layer or via a Pydantic `Literal` type at the API layer
      (one or the other, not neither).
    - Columns are additive — no existing column shape changes. The old
      `degalai_id` and `degalu_rezimas_id` FK columns + their lookup
      tables are untouched.
    - Total column count on `vehicle_snapshots` is now 80 (was 78 after
      `vehicle-age-fallback`).
    - `downgrade()` cleanly drops both new columns and leaves the schema
      in a shape the previous Alembic head expects.

- **REQ-3**: WHEN the migration is applied against an existing snapshot,
  THE SYSTEM SHALL backfill `fuel_category` and `fuel_category_source`
  for every existing row using the same precedence ladder as REQ-1.
  - **Acceptance**:
    - Backfill runs as a single SQL `UPDATE vehicle_snapshots SET ...`
      with a CASE-WHEN expression mirroring the precedence ladder — no
      per-row Python loop.
    - Wall-time on a 2.33M-row local-Postgres snapshot is ≤2 minutes
      (target ~30s; 2 min is the alarm threshold).
    - Migration is HUMAN-GATED per CLAUDE.md general policy; the
      orchestrator surfaces `alembic upgrade head` and the user has
      authorised auto-apply for this spec's autonomous loop.
    - The migration's UP and DOWN both run cleanly against a populated
      DB (UP backfills; DOWN drops the columns without touching other
      data).

- **REQ-4**: WHEN a future ingest runs (either `stream_ingest` or
  `stream_ingest_legacy`), THE SYSTEM SHALL populate `fuel_category`
  and `fuel_category_source` alongside the existing derived columns.
  - **Acceptance**:
    - `compute_fuel_category(...)` is invoked from `_build_row_dict`
      (or its equivalent) so both ingest paths share a single
      call site — no per-path special-casing.
    - There is no code path that writes `fuel_category` without also
      writing `fuel_category_source`, and no path that writes either
      without invoking the shared helper.
    - The idempotency contract from `data-ingestion-tp` REQ-4 is
      preserved — adding the new derived columns does not change
      `row_hash` composition (which is over the 69 *source* columns
      only). Re-ingesting an already-loaded snapshot still produces
      `row_count_loaded == 0` and `row_count_skipped == row_count_in`.

- **REQ-5**: WHEN a client calls `GET /api/v1/vehicles/stats/by-fuel`,
  THE SYSTEM SHALL return the per-fuel-category count distribution
  grouped by the new `fuel_category` column.
  - **Acceptance**:
    - Response shape is a list of
      `{fuel_category: str, fuel_category_description_en: str, count: int}`,
      sorted by `count` descending. Where the previous response shape
      keyed by `degalai_id` / `degalai_label` differed, the frontend
      Fleet Overview chart is updated in lockstep to consume the new
      shape.
    - All 8 categories that have ≥1 row in the current snapshot appear
      in the response; categories with 0 rows are omitted.
    - The response is generated from a single `GROUP BY fuel_category`
      SQL query against `vehicle_snapshots` filtered to the latest
      snapshot — no joins to the `degalai` lookup table on this
      endpoint's hot path.
    - Backward-compat: `degalai_id` and `degalu_rezimas_id` columns
      remain populated and queryable by other endpoints / future
      dynamic-query-builder use; this spec does not deprecate them.

- **REQ-6**: WHEN `make check-backend` runs, THE SYSTEM SHALL pass the
  fuel-category test matrix.
  - **Acceptance**:
    - Parametrized unit-test matrix for `compute_fuel_category(...)`
      covers all 8 buckets with at least one positive case AND at
      least one "would be misclassified by simpler logic" precedence
      case per bucket (trailer-with-displacement → `no_engine`;
      EV-with-stray-DEGALAI → `electric`; hybrid-with-DEGALAI →
      `hybrid`; clean diesel → `diesel`; clean petrol → `petrol`;
      gas-variant → `petrol_gas`; ICE-no-label → `ice_unspecified`;
      no-signal-at-all → `unknown`).
    - Migration byte-equivalence test: against a fixture of ~20
      hand-crafted rows covering all 8 buckets, the SQL CASE-WHEN
      backfill produces row-for-row identical
      `(fuel_category, fuel_category_source)` to the Python helper.
    - Dashboard endpoint smoke test: `GET /stats/by-fuel` against a
      seeded snapshot returns the expected 8 buckets in count
      ranges (rough order-of-magnitude — exact counts are not
      asserted because they depend on snapshot state).
    - Backward-compat smoke test: `degalai_id` and
      `degalu_rezimas_id` are still populated on newly-ingested rows
      and remain queryable via direct SQL.
    - The fleet-overview by-fuel integration test is updated to the
      new response shape; no tests deleted.

## Non-goals

- **No LLM-based prediction.** Predicting petrol-vs-diesel for the
  `'ice_unspecified'` bucket is a SEPARATE spec (`fuel-prediction-llm`)
  with its own column `fuel_category_predicted`. This spec ships only
  the deterministic ladder.
- **No Postgres ENUM type.** `fuel_category` and `fuel_category_source`
  are plain `Text`, consistent with `vehicle_age_years_source`. The
  whitelist is enforced at the application layer (Pydantic `Literal`)
  or as a CHECK constraint at the implementer's discretion. Migrating
  to a true Postgres ENUM is a future optimisation, not on the
  critical path.
- **No frontend chart label improvements.** Friendly labels like
  "Pure Electric" instead of `"electric"` are a separate UX concern;
  the chart in this spec uses the raw bucket strings as axis labels
  (with the description string from the API response if the
  implementer adds one). Re-styling is deferred.
- **No deprecation of `degalai_id` / `degalu_rezimas_id`.** Both stay.
  Analysts who want the raw publisher fuel string can still query the
  `degalai` lookup table directly. `fuel_category` is purely additive.
- **No re-ingest of existing snapshots.** The migration backfills via
  UPDATE; we do not re-run the ~4-minute streaming load.
- **No changes to `row_hash` composition.** `row_hash` remains over
  the 69 *source* columns only.
- **No changes to `vehicle_age_years_source` or other previously-shipped
  derived columns.** They're orthogonal and untouched.

## Constraints

- **Stack**: SQLAlchemy 2.x async + Alembic + Postgres 16 (per ADR-0001,
  ADR-0005). No new dependencies.
- **Module placement**: changes are confined to
  `backend/app/modules/ingestion/` (helper, ingest paths, Alembic
  revision under `backend/alembic/versions/`),
  `backend/app/modules/analytics/` (the `/stats/by-fuel` endpoint and
  schemas), `frontend/src/` (the Fleet Overview by-fuel chart consumer
  + regenerated openapi-ts client), and corresponding tests under
  `backend/tests/` and `frontend/src/`. No cross-module touchpoints
  beyond these.
- **Migration safety**: `alembic upgrade head` is HUMAN-GATED in
  general per CLAUDE.md autonomous-loop policy. For this spec's loop,
  the user has authorised auto-apply (continuing the session pattern
  from `vehicle-age-fallback`); the orchestrator MAY apply the
  migration but MUST log it in `progress.md`.
- **Performance**: backfill UPDATE target ≤30s on a 2.33M-row local
  Postgres snapshot; ≤2 min alarm threshold (REQ-3). The new
  `/stats/by-fuel` endpoint must remain ≤500ms on the same data
  volume (existing dashboard latency budget).
- **Backward compatibility**: `degalai_id` / `degalu_rezimas_id` and
  the `degalai` lookup table are untouched. `fuel_category` and
  `fuel_category_source` are additive.
- **Stack hygiene**: chart consumer (frontend) follows ADR-0021 — uses
  Chakra theme tokens, no hardcoded hex colors; chart colours come
  from the theme via `system.token("colors.ui.primary")` family.
- **Gate**: `make check-backend` AND `make check-frontend` (per touched
  side per ADR-0006) MUST be green before any task in `tasks.md`
  flips to ✅.

## Open questions

- [ ] None at draft time — the user pre-resolved the 8-bucket taxonomy,
  the precedence ordering, the `Text`-vs-`ENUM` choice, the
  `fuel_category_source` value set, the UPDATE-vs-re-ingest strategy,
  the API response shape, the deprecation policy for `degalai_id`,
  the auto-apply authorisation for the migration, and the deferred
  items (LLM prediction, ENUM upgrade, friendly chart labels).
  Reviewer to confirm during `/plan` that no further unknowns surface
  from inspecting the existing `analytics` and `ingestion` code paths.

## References

- `docs/scope.md` — contract scope (frozen)
- `docs/features.md` § DB-1 (Fleet Overview), § DB-4 (Fuel & Emissions),
  § AI-1 (Parts Demand Estimation)
- `docs/findings.md` — frozen 69-column schema (rows 15
  `KATEGORIJA_KLASE`, 27 `DARBINIS_TURIS`, 30 `GALIA_ELEKTR`, 31
  `DEGALAI`, 32 `DEGALU_REZIMAS`, 33 `ELEKTRINE_TP`, 34
  `HIBRIDINES_TP_KATEGORIJA`, 36 `CO2_KIEKIS`)
- `docs/specs/vehicle-age-fallback/spec.md` — architectural template
  (derived column + `*_source` column + UPDATE backfill + dual-ingest
  wiring)
- `docs/specs/data-ingestion-tp/spec.md` — `_build_row_dict`,
  `stream_ingest` / `stream_ingest_legacy`, `row_hash` composition,
  idempotency contract (REQ-4)
- `docs/specs/fleet-overview-dashboard/spec.md` — `/stats/by-fuel`
  endpoint that this spec reshapes
- Future spec (NOT in scope): `fuel-prediction-llm` — Gemini Flash
  petrol-vs-diesel prediction layered on top of `'ice_unspecified'`,
  populating a separate `fuel_category_predicted` column

## Change log

- 2026-04-27 — initial draft (6 REQs, 0 open questions). Adds derived
  `fuel_category` (8-bucket) and `fuel_category_source` columns to
  `vehicle_snapshots`, populated via a deterministic precedence ladder
  over six orthogonal publisher signals; backfilled via single Alembic
  UPDATE; switches `/api/v1/vehicles/stats/by-fuel` to group by the new
  column. Eliminates the ~60% `"--"` slab on the Fleet Overview by-fuel
  chart and prepares the substrate for the follow-up
  `fuel-prediction-llm` spec.
