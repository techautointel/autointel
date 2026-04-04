# Spec: Fleet Database

> **Slug:** `fleet-database`  **Priority:** P1  **Source:** `docs/features.md#qb-1-filter--explore`

## Summary

A new top-level "Fleet Database" page (sidebar entry, route `/fleet/explore`) that lets transport-SME users browse the full ~2.33M Lithuanian vehicle registry as a paginated table, narrow it with ~13 filter dimensions (make, model, year, region, municipality, fuel category, vehicle category, owner type, status, mileage range, power range, origin country, color, LT import-date range), and see live aggregates (total count + by-make top-20 + by-fuel-category + by-region) that respond to the active filters. Filter state is reflected in URL search params so views are bookmarkable and shareable. Read-only; auth-guarded; additive — does not replace the existing `/` Fleet Overview dashboard. This is the canonical implementation of the roadmap's `QB-1. Filter & Explore` feature, extended with in-page aggregates per user request.

## Requirements (EARS-lite)

- **REQ-1**: WHEN the backend receives a `POST /api/v1/vehicles/query` body, THE SYSTEM SHALL validate `filters` against a `FilterSpec` Pydantic model that whitelists each filter dimension (`marke`, `komercinis_pav`, `kategorija_klase_code`, `apskritis_code`, `savivaldybe`, `fuel_category`, `vald_tipas_code`, `dae_statusas_code`, `kilmes_salis`, `spalva`, `gamybos_metai`, `rida`, `galia`, `pirm_reg_data_lt`) together with the operator(s) each dimension supports.
  - **Acceptance**:
    - Posting an unknown filter key returns HTTP 422 with a body identifying the offending key.
    - Posting a supported key with an unsupported operator (e.g., `gamybos_metai: {contains: "20"}`) returns HTTP 422.
    - Posting an out-of-range bound (e.g., `gamybos_metai.gte` < 1900 or > 2100) returns HTTP 422.

- **REQ-2**: WHEN a validated `FilterSpec` is supplied, THE SYSTEM SHALL translate it into a SQLAlchemy `where(...)` clause that combines fields with AND and combines `in` array members with OR within a single field, supporting operators `in`, `eq`, `contains` (case-insensitive substring), `gte`, `lte`.
  - **Acceptance**:
    - A filter like `{"marke": {"in": ["BMW","AUDI"]}, "gamybos_metai": {"gte": 2020, "lte": 2026}}` produces a query that returns only rows where `marke ∈ {BMW,AUDI}` AND `gamybos_metai BETWEEN 2020 AND 2026`.
    - `contains` against `komercinis_pav` performs case-insensitive substring match (Postgres `ILIKE %X%`).
    - An empty `filters: {}` returns the full snapshot universe (subject to pagination).

- **REQ-3**: WHEN `POST /api/v1/vehicles/query` is invoked by an authenticated user, THE SYSTEM SHALL return a JSON object containing `snapshot_date`, `applied_filters` (echo), `total`, `aggregations` (only those requested), `items` (page rows), `page`, `page_size`, and `total_pages`.
  - **Acceptance**:
    - Unauthenticated requests return HTTP 401.
    - Default `snapshot_date` is the latest snapshot (matches `/snapshots/latest`); explicit `snapshot_date` is honoured if present.
    - Default `page=1`, `page_size=25`, `sort=-gamybos_metai`; bounds enforced (`page_size` ≤ 100).

- **REQ-4**: WHEN `aggregations` lists a name from the v1 registry (`total`, `by_marke_top_20`, `by_fuel_category`, `by_apskritis`), THE SYSTEM SHALL compute that aggregation against the filtered universe in a single SQL `GROUP BY` and include it in the response under `aggregations.<name>`.
  - **Acceptance**:
    - `by_marke_top_20` returns up to 20 `{marke, count}` rows ordered by `count DESC`.
    - `by_fuel_category` returns 8 `{fuel_category, fuel_category_description_en, count}` rows in the canonical fuel-category display order (consistent with `fuel-category-derivation`).
    - `by_apskritis` returns up to 10 `{apskritis_code, apskritis_description_en, count}` rows ordered by `count DESC`.
    - Unknown aggregation name returns HTTP 422.
    - Aggregations not in the request are not computed.

- **REQ-5**: WHEN the frontend needs fleet-query data, THE SYSTEM SHALL expose a typed client (`frontend/src/lib/fleet.ts`) with a `fleetQueryOptions(filterSpec)` react-query helper that calls the openapi-ts-generated `vehiclesQuery` operation and caches by `filterSpec` JSON shape.
  - **Acceptance**:
    - `fleetQueryOptions({})` returns a `useQuery`-compatible options object whose `queryKey` is stable across renders for an unchanged filter spec.
    - Identical filter specs in different render passes produce a single network call (cache hit).

- **REQ-6**: WHEN the user changes filters in the UI, THE SYSTEM SHALL reflect the active filter spec in the URL search params and SHALL rehydrate filter state on page load from those params.
  - **Acceptance**:
    - Selecting `marke ∈ {BMW,AUDI}` updates the URL to include `?marke=BMW,AUDI` (CSV for `in`).
    - Range filters use `<field>_min` / `<field>_max` keys (e.g., `?gamybos_metai_min=2020&gamybos_metai_max=2026`, `?pirm_reg_data_lt_min=2024-01-01&pirm_reg_data_lt_max=2026-04-01`).
    - Reloading the page with the URL above reproduces the same filter state and same query result.
    - Browser back/forward navigates filter history.

- **REQ-7**: WHEN the user clicks the "Filters" button, THE SYSTEM SHALL open a Chakra modal containing five collapsible sections (Vehicle Identity, Engine + Fuel, Geography, Owner, Dates) with the filter controls described in the Constraints section, and SHALL apply the chosen filters only on "Apply"; "Cancel" discards pending changes; "Clear all" resets to empty.
  - **Acceptance**:
    - Modal opens and closes via the "Filters" button and the modal's footer buttons; Esc closes (Chakra default).
    - Pending in-modal edits are not reflected in the page until "Apply" is clicked.
    - "Clear all" empties every section's controls and clears active chips when "Apply" follows.

- **REQ-8**: WHEN one or more filter dimensions are active, THE SYSTEM SHALL render an active-filter chip per dimension above the table; clicking a chip's × removes that dimension's filter; a "Clear all" button removes every active chip.
  - **Acceptance**:
    - With `marke ∈ {BMW,AUDI}` active, a chip "Make: BMW, AUDI ✕" is visible.
    - Clicking ✕ removes the `marke` key from the filter spec, updates the URL, and triggers a refetch.
    - "Clear all" appears only when ≥1 chip is active and clears all dimensions.

- **REQ-9**: WHEN the page renders, THE SYSTEM SHALL show an aggregate panel of four cards — Total (big number), By Make (Recharts bar, top 20), By Fuel Category (Recharts bar, 8 buckets), By Region (Recharts bar, 10 counties) — each updating in response to the active filter spec.
  - **Acceptance**:
    - Total card displays the `total` value from the response with `Intl.NumberFormat("en-US")` and `tabular-nums`.
    - Each chart card uses `Card.Root`, theme tokens (no hardcoded hex), and `system.token.var("colors.ui.primary")` for bar fill, `cursor="default"`.
    - Charts re-render with new data when filters change (no stale data after a filter apply).

- **REQ-10**: WHEN the user navigates to `/fleet/explore`, THE SYSTEM SHALL render the Fleet Database page composed of: top filter bar (Filters button + active chips + Clear all), aggregate panel, and a paginated row table (via the existing `<DataTable>` primitive) with columns `MARKE`, `KOMERCINIS_PAV`, `GAMYBOS_METAI`, `KATEGORIJA_KLASE`, `fuel_category`, `RIDA`, `GALIA`, `APSKRITIS`, `DAE_STATUSAS` (rendered as Active/Deregistered).
  - **Acceptance**:
    - Page mounts under the existing `_layout` and is auth-guarded (unauthenticated visit redirects to login like other `_layout` routes).
    - Default page renders 25 rows, sorted descending by `GAMYBOS_METAI`, with a page indicator showing `total` rows.
    - Sorting any sortable column issues a refetch with a new `sort` parameter.

- **REQ-11**: WHEN the sidebar renders, THE SYSTEM SHALL display a "Fleet Database" entry (icon `FiDatabase` or equivalent) that links to `/fleet/explore` and uses the same active-state styling as existing sidebar entries.
  - **Acceptance**:
    - Sidebar entry visible to authenticated users, ordered consistently with the existing layout.
    - Clicking the entry navigates to `/fleet/explore`; the entry shows active styling on that route.
    - No raw HTML / hardcoded hex; uses theme tokens per CLAUDE.md.

- **REQ-12**: WHEN the implementer wires up tests, THE SYSTEM SHALL include backend integration tests covering each operator (`in`, `eq`, `contains`, `gte`/`lte`) and each named aggregation, plus frontend tests covering filter-state ↔ URL round-trip, modal open/apply/cancel/clear, chip-remove behavior, and a route render with mocked fetch; qa-engineer runs a two-pass browser-probe per ADR-0020.
  - **Acceptance**:
    - `make check-backend` and `make check-frontend` green.
    - Backend tests assert HTTP 422 on invalid keys/operators/bounds and HTTP 401 on unauthenticated calls.
    - Frontend tests assert that an initial URL with filter params hydrates the filter state and renders matching chips.
    - qa-engineer passes browser-probe verifying modal interaction, chip removal, and chart updates after filter apply.

## Non-goals

- Materialized views or Redis-backed query caching — only added in a follow-on spec if the perf budget (REQ in Constraints below) is missed.
- Custom column visibility, column reordering, or per-user column presets — column set is fixed in v1.
- CSV / Excel export — separate spec when usage validates demand.
- Saved-filter presets / "My BMWs in Kaunas" — separate spec.
- Cross-snapshot filtering ("vehicles that disappeared between Jan and Mar") — that's the `delta-tracker` spec.
- A dedicated full-text search index. v1 uses Postgres `ILIKE` for `komercinis_pav.contains`; if slow, separate spec adds FTS.
- Mobile-responsive layout — desktop-only per CLAUDE.md.
- Write operations on vehicle records — open data, read-only.
- Adding filter dimensions beyond the v1 set of 13 listed in REQ-1 — extension is by follow-on specs that register new keys in `FilterSpec`.

## Constraints

- **Performance**: a representative filtered query (e.g., `marke ∈ {BMW}`, `gamybos_metai ∈ [2015,2024]`, `apskritis_code = KAU`, all four aggregations requested, page 1) returns end-to-end in under 1s on the latest snapshot at the full ~2.33M-row scale on the dev Postgres. Total card budget < 500ms server-side.
- **Endpoint shape**: single `POST /api/v1/vehicles/query` endpoint accepting JSON body with keys `snapshot_date?`, `filters`, `aggregations`, `page`, `page_size`, `sort`. Response contains `snapshot_date`, `applied_filters`, `total`, `aggregations`, `items`, `page`, `page_size`, `total_pages`. POST chosen over GET because filter-array sizes can exceed URL length limits; operation is idempotent and read-only.
- **Filter operators (v1)**: `in` (array, OR within field), `eq` (single value), `contains` (case-insensitive substring), `gte`, `lte` (numeric or ISO date). Multiple dimensions combine with AND.
- **Filter dimensions (v1, 13)**: `marke` (in), `komercinis_pav` (contains), `kategorija_klase_code` (in), `apskritis_code` (in), `savivaldybe` (in), `fuel_category` (in — values consistent with `fuel-category-derivation`), `vald_tipas_code` (in or eq), `dae_statusas_code` (eq), `kilmes_salis` (in), `spalva` (in), `gamybos_metai` (gte/lte), `rida` (gte/lte), `galia` (gte/lte), `pirm_reg_data_lt` (gte/lte ISO dates).
- **Aggregations registry (v1, 4)**: `total`, `by_marke_top_20`, `by_fuel_category`, `by_apskritis`. Registry is extensible — new specs add named aggregations without breaking the API.
- **Snapshot context**: defaults to latest snapshot (matches `/snapshots/latest`); same query semantics as the rest of the vehicles module.
- **Auth**: every call is gated by `current_active_user` like every other vehicle endpoint.
- **Frontend search debounce**: `komercinis_pav` text input debounces 300ms via the existing `useDebouncedValue` pattern.
- **Routing**: route at `/fleet/explore` if TanStack Router cleanly supports the nested-path file convention (mirror existing `_layout` routes such as `frontend/src/routes/_layout/age.tsx`); otherwise fall back to `/fleet-database` with `frontend/src/routes/_layout/fleet-database.tsx`. Implementer picks the cleanest equivalent at file-create time and documents the choice in `tasks.md`.
- **URL encoding**: `in` operators encoded as CSV (`?marke=BMW,AUDI`); range operators use `<field>_min` / `<field>_max` (`?gamybos_metai_min=2020&gamybos_metai_max=2026`); ISO dates for date ranges.
- **Filter-state ownership**: implementer's call between a Zustand store or a URL-search-params hook, but URL must remain authoritative for shareability (REQ-6).
- **Modal sections (locked)**:
  1. Vehicle Identity — Make (multi-select w/ search), Model (text-contains, debounced), Vehicle Category (multi-select chips), Color (multi-select).
  2. Engine + Fuel — Fuel Category (multi-select 8 chips, ordered consistent with `fuel-category-derivation`), Power range (slider kW), Mileage range (slider km).
  3. Geography — County (multi-select 10 chips), Municipality (multi-select w/ search, ~60 entries), Origin Country (multi-select w/ search).
  4. Owner — Owner Type (radio Fizinis / Juridinis / Both), Status (radio Active / Deregistered / Both).
  5. Dates — Production Year range (slider), LT Import Date range (date pickers, `pirm_reg_data_lt`).
- **UI tokens**: all components use Chakra v3 + theme tokens per CLAUDE.md. Charts wrapped in `Card.Root`, bar fill via `system.token.var("colors.ui.primary")`, numeric cells with `tabular-nums`, `cursor="default"` on chart cards. No `ui.text.muted` on body text. Desktop-only.
- **Reused primitives**: `<DataTable>` from `table-foundation`, `Page[T]` / `app/core/pagination.py` for paged response shape, `fuel_category` column from `fuel-category-derivation`, `vehicle_age_years_source` from `vehicle-age-fallback` (read but not displayed in v1; available for future filter dims).
- **File-write boundaries (anticipated, planner finalizes)**: backend new module under `backend/app/modules/vehicles/` (query route + filter spec + aggregations registry), no migration; frontend new files `frontend/src/lib/fleet.ts`, `frontend/src/components/FleetDatabase/*`, `frontend/src/routes/_layout/fleet*.tsx`, sidebar edit at `frontend/src/components/Common/Sidebar.tsx`. Concurrent `fleet-overview-emissions-widgets` session edits `dashboard.ts` and chart components — no overlap, but orchestrator must use selective `git add` when committing.

## Open questions

- [ ] None at spec time. All naming, operator surface, route, UX pattern, aggregation set, and performance target are pre-resolved by the user. Any new ambiguity that surfaces at plan or implementation time should be raised via `/refine fleet-database` rather than guessed.

## References

- `docs/scope.md` — contract scope (F3 Visualization & Reporting, F1 Data Aggregation)
- `docs/features.md#qb-1-filter--explore` — roadmap source feature (P1)
- `docs/findings.md` — vehicle schema (`MARKE`, `KOMERCINIS_PAV`, `GAMYBOS_METAI`, `KATEGORIJA_KLASE`, `RIDA`, `GALIA`, `APSKRITIS`, `SAVIVALDYBE`, `KILMES_SALIS`, `SPALVA`, `VALD_TIPAS`, `DAE_STATUSAS`, `PIRM_REG_DATA_LT`)
- `docs/specs/fuel-category-derivation/spec.md` — provides the `fuel_category` column + canonical bucket order used in REQ-4 and the modal
- `docs/specs/vehicle-age-fallback/spec.md` — provides `vehicle_age_years_source` (read-only context; not displayed in v1)
- `docs/specs/table-foundation/spec.md` — `<DataTable>` primitive reused in REQ-10
- `docs/decisions/0020-browser-probe-mcp.md` — qa-engineer two-pass browser-probe in REQ-12
- `docs/decisions/0021-chakra-v3-ui.md` — UI tokens / chart-card pattern referenced in REQ-9, REQ-11
- `docs/design-rubric.md` §10–§11 — anti-patterns and proven patterns the design-reviewer enforces

## Change log

- 2026-04-27 — initial spec; 12 REQs, 0 open questions.
