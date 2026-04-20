# Spec: Polish — Data Quality (Wave 1 cross-cutting backend rework)

> **Slug:** `polish-data-quality`  **Priority:** P0  **Source:** Wave 1 polish program (user feedback 2026-04-29)

## Summary

Wave 1 of the dashboard polish program. This spec is a **cross-cutting backend rework** that
implements ADR-0025 (Domestic-bucket redefinition using registration-date signals) and
ADR-0028 (production-year derivation with asterisk provenance). Both decisions exist because
the underlying source-data NULL rates (`KILMES_SALIS` 33.1% NULL, `GAMYBOS_METAI` 94.8% NULL,
per `docs/data-analysis/tp-parko-report.md`) make today's dashboards look structurally
broken: the Domestic origin bucket is permanently zero, and ~95% of vehicles fall into an
"Unknown" production-year bucket. This spec is the **sequential blocker** for Wave 2 polish
specs (`polish-fleet-database`, `polish-brand-model`, `polish-age-mileage`,
`polish-import-origins`); Wave 2 cannot start until this lands.

## Background

- ADR-0025 establishes a 4-bucket Domestic/EU/Non-EU/Unknown rule keyed off
  `PIRM_REG_DATA_LT`, `PIRM_REG_DATA`, and `KILMES_SALIS` triplets, replacing the broken
  `KILMES_SALIS == 'LTU'` Domestic test currently in
  `backend/app/modules/vehicles/services.py:3822`.
- ADR-0028 establishes a derived `production_year_derived = snapshot_date.year -
  vehicle_age_years` field plus an asterisk UI convention surfacing whether the year came
  from publisher-asserted `gamybos_metai` or from a registration-date estimate. The
  3-tier `vehicle_age_years` fallback already lands `vehicle_age_years_source` per
  `docs/specs/vehicle-age-fallback/spec.md`, so this spec only needs to surface the year
  value and the provenance flag.

## Requirements (EARS-lite)

- **REQ-1** (production-year derivation backend): WHEN the client requests
  `GET /api/v1/vehicles/stats/by-production-year` for a populated snapshot, THE SYSTEM
  SHALL GROUP rows on a derived `production_year` SQL expression
  (`snapshot_date.year - vehicle_age_years`) instead of raw `gamybos_metai`.
  - **Acceptance**:
    - Empty-DB still returns HTTP 404 with byte-exact body
      `{"detail": "no snapshots ingested yet"}`.
    - Buckets remain 31 numeric years (e.g. 1996..2026 for `snapshot_date=2026-01-01`),
      plus a `">30 yrs"` overflow bucket and an `"Unknown"` bucket. The Unknown bucket
      holds rows where `vehicle_age_years IS NULL`.
    - Response envelope shape (`BucketCountItem[]`) is byte-equal to today's contract;
      only the per-bucket counts change.

- **REQ-2** (production-year row projection): WHEN the client requests
  `POST /api/v1/vehicles/query`, THE SYSTEM SHALL include
  `production_year_derived: int | None` AND `vehicle_age_years_source: str | None`
  fields on each row.
  - **Acceptance**:
    - Existing `gamybos_metai: int | None` field on each row is unchanged in name,
      type, and value.
    - Both new fields are present on every row (value may be `null` for the ~3% of
      rows where `vehicle_age_years` is NULL).
    - `vehicle_age_years_source` value is one of `'gamybos_metai' |
      'pirm_reg_data' | 'pirm_reg_data_lt' | null`.

- **REQ-3** (Fleet Database table column): WHEN the Fleet Database table at
  `frontend/src/routes/_layout/fleet.explore.tsx` renders a row, THE SYSTEM SHALL
  render the production-year cell using `production_year_derived` with provenance:
  - **Acceptance**:
    - WHEN `vehicle_age_years_source != 'gamybos_metai'` AND
      `production_year_derived IS NOT NULL` → cell renders as `{year}*` (e.g.
      `2018*`).
    - WHEN `vehicle_age_years_source == 'gamybos_metai'` AND
      `production_year_derived IS NOT NULL` → cell renders as `{year}` with no
      suffix (e.g. `2018`).
    - WHEN `production_year_derived IS NULL` → cell renders an em-dash `—`.
    - The table includes a column-level footer note (or column-header tooltip)
      with the **byte-exact frozen string**:
      `* estimated from first registration date when production year is missing in source data`.
    - Footer note styling uses Chakra theme tokens per ADR-0021 (`ui.text.secondary`
      for body, no hardcoded hex). Asterisk is rendered as the `*` character
      (Unicode `U+002A`), not a glyph or icon.

- **REQ-4** (Domestic-bucket rewrite): WHEN the client requests
  `GET /api/v1/vehicles/stats/origin-bloc-breakdown`, THE SYSTEM SHALL classify
  each row using the ADR-0025 4-bucket rule via a private
  `_classify_origin_bloc()` SQL CASE helper:
  - **Acceptance**:
    - Domestic: `PIRM_REG_DATA_LT IS NOT NULL AND (PIRM_REG_DATA IS NULL OR
      PIRM_REG_DATA = PIRM_REG_DATA_LT) AND (KILMES_SALIS IS NULL OR KILMES_SALIS = '')`.
    - EU: `KILMES_SALIS IN EU_MEMBER_ISO3` (existing 26-set in `services.py:152`).
    - Non-EU: `KILMES_SALIS` is set, not in `EU_MEMBER_ISO3`, and the row does not
      satisfy the Domestic predicate (covers bare `'LTU'` passthrough).
    - Unknown: residual.
    - Response envelope is 4 entries in fixed `Domestic / EU / Non-EU / Unknown`
      order — unchanged shape; only counts shift.
    - Against the refreshed `sample-origins.csv` fixture, the Domestic bucket
      count is **non-zero** for the populated rows that satisfy the new rule
      (regression guard against the pre-ADR-0025 zero-Domestic state).
    - Empty-DB returns HTTP 404 byte-exact `{"detail": "no snapshots ingested yet"}`.

- **REQ-5** (other-origin-endpoints contract — decision pinned): WHEN the client
  requests any of `stats_by_origin`, `stats_origin_by_year`, `stats_origin_by_county`,
  `stats_brand_by_origin`, or `stats_avg_age_by_origin`, THE SYSTEM SHALL classify
  on raw `KILMES_SALIS` codes only.
  - **Acceptance**:
    - These 5 endpoints **do not** introduce bloc concepts (no Domestic / EU /
      Non-EU labels in their responses).
    - `stats_origin_bloc_breakdown` is the **single source of truth** for the
      Domestic figure across the whole API.
    - Their existing test contracts in `backend/tests/vehicles/test_stats_origins.py`
      that pin raw-`KILMES_SALIS` behaviour remain valid except where they
      previously asserted `'LTU' → Domestic` semantics (none of these 5 endpoints
      should be asserting Domestic at all).

- **REQ-6** (fixture refresh): The `sample-origins.csv` and `sample-age-mileage.csv`
  fixtures SHALL be updated to exercise the new branches.
  - **Acceptance**:
    - `sample-origins.csv` includes at least one row per ADR-0025 bucket
      (Domestic / EU / Non-EU / Unknown), each constructed from explicit
      `(PIRM_REG_DATA_LT, PIRM_REG_DATA, KILMES_SALIS)` triplets that match the
      target bucket's predicate.
    - `sample-age-mileage.csv` includes at least 2 rows where
      `vehicle_age_years_source != 'gamybos_metai'` (one row exercising the
      `pirm_reg_data` source tier, one exercising the `pirm_reg_data_lt` source
      tier), so both UI asterisk paths and both backend fallback tiers are
      covered.
    - At least one row per fixture has `vehicle_age_years_source = 'gamybos_metai'`
      (no asterisk path) so both branches are tested.

- **REQ-7** (regression): All currently-passing tests in
  `backend/tests/vehicles/test_stats_origins.py` AND
  `backend/tests/vehicles/test_age_mileage_stats.py` SHALL continue to pass after
  the rewrite, OR be updated in the same change.
  - **Acceptance**:
    - `make check-backend` is green at the end of the implementation.
    - Tests that previously asserted `'LTU' → Domestic` are rewritten to drive
      the new ADR-0025 rule via `(PIRM_REG_DATA_LT, PIRM_REG_DATA, KILMES_SALIS)`
      triplets.
    - Tests in `test_age_mileage_stats.py` that previously pinned
      `GAMYBOS_METAI=2010 → "2010"` bucket are rewritten to drive the new
      bucketing through `vehicle_age_years` + `snapshot_date` arithmetic.
    - The `tasks.md` produced by `/plan` MUST include the byte-exact diff (or
      a new-test-shape sketch) for any test that needs updating, captured under
      a "Test impact" sub-section.

## Decisions (pinned — NOT open questions)

1. **Asterisk suffix UI string** is byte-exact frozen:
   `* estimated from first registration date when production year is missing in source data`
   (per ADR-0028).
2. **Other 5 origin endpoints stay raw-KILMES_SALIS** (per ADR-0025 + REQ-5
   recommendation): only `stats_origin_bloc_breakdown` is bloc-aware. Single source
   of truth for the Domestic figure.
3. **Raw `gamybos_metai` column is NOT removed** from the schema, the row projection,
   or any response DTO — AI/ML downstream consumers may want the strict
   publisher-asserted field. The derived field is **additive**, not destructive.
4. **Bare `'LTU'` in `KILMES_SALIS`** (rare passthrough) routes to **Non-EU** under
   the new CASE, NOT back to Domestic (per ADR-0025 alternatives section). When
   `KILMES_SALIS = 'LTU'` we lack an LT-side registration signal, so we cannot assert
   Domestic.
5. **Empty-DB-404 behaviour unchanged** for both `stats_by_production_year` and
   `stats_origin_bloc_breakdown` — byte-exact body
   `{"detail": "no snapshots ingested yet"}` when no snapshots exist.

## Non-goals (Scope-out — explicitly deferred)

The following are **deferred to other specs** and MUST NOT be implemented here:

- Fleet Database column-search bar (item 2.4) → `polish-fleet-database`
- Fleet Database aggregate-panel removal (item 2.3) → `polish-fleet-database`
- Adding more table columns (item 2.1: `KILMES_SALIS`, `KEB_PAVADINIMAS`, `RIDA`,
  `vehicle_age_years`, `fuel_category`) → `polish-fleet-database`
- Brand & Model FilterModal swap (item 4.1) → `polish-brand-model`
- The Nuasmeninta toggle (item 4.3) and Unknown toggle (item 3.1) → per-dashboard
  polish specs
- All frontend chart axis / layout fixes → Wave 2 polish specs
- The `global-filters` Wave 3 spec
- New endpoints (monthly registrations, regional drill-down extras, parts-trader
  slicing) → dedicated `feature-*` specs

This spec is a **backend-cross-cutting + one frontend column tweak**. Anything
beyond REQ-1..REQ-7 is out of scope.

## Constraints

- **Performance**: derived expression `snapshot_date.year - vehicle_age_years` is a
  cheap integer subtraction per row; SQL planner should handle it without an extra
  index. If `stats_by_production_year` regresses past its current latency budget on
  the 2.4M-row dataset, planner / implementer SHALL flag and consider a generated
  column.
- **Data**: `vehicle_age_years` and `vehicle_age_years_source` are already populated
  on `vehicle_snapshots` per the `vehicle-age-fallback` spec — no new ingestion logic
  here. Both columns are therefore safe to project into responses without migration.
- **Stack**: pure-SQL CASE helper for the bloc rule (no Python-side classification);
  Chakra theme tokens for the column footer note (no hardcoded hex); `Intl.NumberFormat`
  + `tabular-nums` for the year cell rendering per CLAUDE.md.
- **Security**: no PII surface change. The asterisk does not expose any field that
  was not already exposed.
- **No migrations**: this spec adds no columns to `vehicle_snapshots`. If `/plan`
  decides a generated column would help performance, the migration is human-gated
  per CLAUDE.md.

## Risk / dependency surface

- **Wave 2 dependency**: `polish-fleet-database` (item 2.2), `polish-brand-model`
  (item 4.2), `polish-age-mileage` (item 6.1), and `polish-import-origins` (item 7.1)
  all consume the contract changes here. They cannot start until this spec lands.
- **Frozen UI string**: REQ-3's footer note text is byte-exact and is part of the
  contract — design-reviewer (ADR-0022) will verify it on the Fleet Database route.
- **Real test churn**: ~30 tests in `test_stats_origins.py` and 18+ in
  `test_age_mileage_stats.py` need rewrites. This is **real work**, not a footnote;
  `/plan` MUST size it accordingly and produce per-test diffs in `tasks.md`.
- **No frontend route reshuffles**: the Fleet Database table cell change is a
  column-render tweak, not a layout change. The Age & Mileage Production Year
  chart consumes a contract-stable response (same `BucketCountItem[]` envelope) —
  no chart-component change.
- **Negative / future-year derived values**: if `snapshot_date.year -
  vehicle_age_years` ever produces a negative or future-year value (theoretically
  possible only via corrupt `vehicle_age_years` data, which the 3-tier fallback
  already guards against), it falls into the `">30 yrs"` overflow or the numeric
  bucket window naturally — no special handling required. (See Open questions §1
  for the explicit non-question.)

## Open questions

None. All upstream questions are resolved by ADR-0025, ADR-0028, and the Decisions
section above. The spec is ready for `/plan` immediately.

## References

- `docs/decisions/0025-redefine-domestic-bucket-using-registration-date-signals.md` — Domestic-bucket rule
- `docs/decisions/0028-bucket-production-year-on-derived-field-with-asterisk-provenance.md` — production-year derivation + asterisk convention
- `docs/decisions/0021-*.md` — Chakra UI v3 + theme tokens (referenced for column footer-note styling)
- `docs/decisions/0022-*.md` — design-reviewer agent (iteration trigger for the table cell rendering polish)
- `docs/data-analysis/tp-parko-report.md` — NULL-rate evidence (94.8% NULL on `GAMYBOS_METAI`; 33.1% NULL on `KILMES_SALIS`)
- `docs/specs/vehicle-age-fallback/spec.md` — 3-tier age derivation source for `vehicle_age_years` + `vehicle_age_years_source`
- `backend/app/modules/vehicles/services.py:152` — `EU_MEMBER_ISO3` frozenset
- `backend/app/modules/vehicles/services.py:3822` — current Domestic CASE branch (to be replaced)
- `backend/app/modules/vehicles/stats.py:1814` — current `stats_by_production_year` (to be rewritten)
- `frontend/src/routes/_layout/fleet.explore.tsx:295` — Fleet Database table column (to be migrated)
- `backend/tests/vehicles/test_stats_origins.py` — origin-endpoint tests (to be refreshed)
- `backend/tests/vehicles/test_age_mileage_stats.py` — age/mileage tests (to be refreshed)
- `docs/scope.md` — contract scope (frozen)
- `docs/findings.md` — data schema (frozen)

## Change log

- 2026-04-29 — initial spec; encodes ADR-0025 + ADR-0028 as REQ-1..REQ-7 with 5 pinned decisions and 0 open questions; sequential blocker for Wave 2 polish specs.
