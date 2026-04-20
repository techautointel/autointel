# Design: Polish — Brand & Model Dashboard (Wave 2)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

We extend the existing brand-model bounded context end-to-end rather than introducing
new modules. Backend: widen the existing 6 brand-model endpoints to accept the canonical
`FilterSpec` shape (REQ-2) by adding **additive** axes to `BrandModelFilters` (`include_unknown`,
plus the missing `kategorija_klase_code` / `kilmes_salis` / `gamybos_metai_range` /
`rida_range` axes that the canonical `<FilterModal>` emits) — backward-compat with today's
narrow `?marke=…` callers is preserved by leaving every field optional and the legacy
single-axis behaviour unchanged when those new axes are omitted. Four new endpoints land
under `/api/v1/vehicles/stats/{age-mileage-heatmap, county-by-top-models,
avg-mileage-by-reg-year, brand-fuel-mix-over-time}` next to the existing 6, sharing the
same `_apply_brand_model_filters` helper (also extended with the
`include_unknown` `MARKE != 'Nuasmeninta'` predicate). Frontend: delete `<FilterPanel>`
and rewire the route to consume the canonical `<FilterModal>` + `<ActiveFilterChips>`
(already proven on `/fleet-database` per ADR-0026); collapse the 2-up `<SimpleGrid>` into
a single-column `<VStack>` (ADR-0027); add a shared `<UnknownToggle>` component under
`frontend/src/components/Common/` (sibling spec `polish-fuel-emissions` is the second
consumer; its component contract is pinned below); ship four new chart components
under `frontend/src/components/BrandModel/` consuming the four new endpoints. The
production-year semantics fix from Wave 1 `polish-data-quality` is consumed (no
re-derivation here). All UI uses Chakra v3 + theme tokens per CLAUDE.md hard rules.

## Architecture

```mermaid
flowchart LR
    A[Client / brand-model.tsx] -->|FilterSpec + include_unknown| B[FastAPI routes]
    B -->|6 widened + 4 new| C[stats.py helpers]
    C -->|_apply_brand_model_filters| D[(Postgres vehicle_snapshots)]
    A -->|UnknownToggle| E[URL ?include_unknown=true]
    A -->|FilterModal| F[ActiveFilterChips]
    F --> A
    G[polish-fuel-emissions] -.shared.-> H[<UnknownToggle>]
    A --> H
```

## Open-question resolutions (planner-pinned design decisions)

The spec listed three open questions deferred to the planner. Each is resolved here as
a design decision; implementer treats these as binding.

### D1 — Heatmap color tier count: **N=5**

Both `<AgeMileageHeatmapPerBrand>` and `<CountyByTopModelsMatrix>` use a **5-tier** color
ramp built from quantiles (Q0/Q20/Q40/Q60/Q80) over the rendered cell `count` values,
mapped to `system.token.var("colors.ui.primary")` at five opacity stops `[0.10, 0.30,
0.50, 0.70, 0.95]`. Rationale: matches the existing `<AgeMileageMatrix>` from
`dashboard-age-mileage` so the visual language is consistent across the dashboard suite;
quantile-based tiering avoids the "one outlier flattens everything else" failure mode of
linear ramps. Empty cells (count=0) render as the surface background (`ui.surface`) with
the cell number `0` as text in `ui.text.secondary` so the matrix stays AA-readable
without color. Each cell carries `aria-label="<axis-x>, <axis-y>: N vehicles"` so the
data is not color-only (REQ-A11y).

### D2 — `<BrandFuelMixOverTimeArea>` fill semantics: **percentage stacks**

The chart renders a `<AreaChart stackOffset="expand">` Recharts pattern: each year's
fuel slices sum to 1.0 ± 1e-6 (server-side; pinned by REQ-7 acceptance for that endpoint).
Y-axis is `0..100%`; tooltip shows both the share and the raw count. Rationale: the user
question this widget answers is "how is the fuel **mix** shifting over time" — a mix
question is a share question, not a volume question. For absolute volumes the existing
`<YearChart>` (registrations by year) already covers volume; if a future iteration wants
volume-by-fuel-by-year that is a Wave 3 follow-on (`brand-fuel-mix-over-time` would gain
a `?mode=absolute` query param then; out of scope for this spec).

### D3 — Empty-state pattern for the 4 new widgets: **per-widget inline empty state**

When a widget's `data.items.length === 0` (filter narrowed to zero rows; the dashboard-
level "no snapshots ingested" 404 is handled at the route level upstream), each new
widget renders the byte-exact string **`No data matches the selected filters.`** inside
its `Card.Root` body, in `ui.text.secondary`, with the chart frame omitted. Note: the
existing brand-model frozen empty-result string is `No vehicles match the selected
filters.` (verified in `frontend/src/components/BrandModel/ResultsTable.tsx:54`); we
intentionally use the slightly broader **`No data matches the selected filters.`** for
the four NEW widgets because they are not all "vehicle"-keyed (the heatmap is age × mileage
cells, not a vehicle list). The `<ResultsTable>` keeps its existing copy unchanged. Both
strings live as exported `const` per file so test files can `getByText` them
independently. Pinned in REQ-4 acceptance via this design.

## Cross-spec coordination — `<UnknownToggle>` shared component contract

This component is owned by **this** spec (`polish-brand-model`) but consumed by sibling
spec `polish-fuel-emissions`. The contract below is binding for both specs; the
implementer of either side edits this design.md and the sibling design.md in lockstep
when changing the contract.

```ts
// frontend/src/components/Common/UnknownToggle.tsx — exported props.
export interface UnknownToggleProps {
  /** Visible label text, byte-exact rendered to the right of the toggle.
   *  Brand & Model passes "Show anonymized records".
   *  Fuel & Emissions passes its own copy (TBD by polish-fuel-emissions).
   */
  label: string
  /** Current toggle state — controlled by parent; URL is the source of truth. */
  checked: boolean
  /** Fired on user change; parent writes to URL search via its own hook. */
  onChange: (next: boolean) => void
  /** Optional helper hint rendered below the toggle in `ui.text.secondary`. */
  helpText?: string
}
```

Rules:
- Component is **controlled** (no internal state). Parent owns URL persistence.
- Renders Chakra v3 `<Switch>` from `@chakra-ui/react` with `htmlFor` linkage to the
  visible `<chakra.label>` (matches `<FilterModal>`'s `ChakraLabel` polymorph pattern).
- Theme tokens only — no hex literals; checked-state color is `ui.primary`.
- Numeric / date copy is N/A here (no numerals in the toggle UI).
- Default `checked={false}` is the parent's responsibility (URL absence => false).
- File path is **frozen** at `frontend/src/components/Common/UnknownToggle.tsx`.
- Component must ship in T01–T02 of THIS spec **before** either dashboard wires it up.
  Sibling spec `polish-fuel-emissions` adds `polish-brand-model:T02` as a hard `Depends`
  on its first wiring task.

## File plan

### Create

#### Backend
- `backend/tests/vehicles/test_polish_brand_model_filter_widening.py` — REQ-2 backward-
  compatibility regression tests (existing `?marke=BMW` callers still work; new axes
  AND-compose).
- `backend/tests/vehicles/test_stats_age_mileage_heatmap.py` — REQ-7a tests.
- `backend/tests/vehicles/test_stats_county_by_top_models.py` — REQ-7b tests.
- `backend/tests/vehicles/test_stats_avg_mileage_by_reg_year.py` — REQ-7c tests.
- `backend/tests/vehicles/test_stats_brand_fuel_mix_over_time.py` — REQ-7d tests.
- `backend/tests/vehicles/test_brand_model_unknown_toggle.py` — REQ-6 default-OFF
  exclusion (`MARKE = 'Nuasmeninta'` filtered out unless `?include_unknown=true`).

#### Frontend
- `frontend/src/components/Common/UnknownToggle.tsx` — shared toggle (D-cross-spec).
- `frontend/src/components/Common/UnknownToggle.test.tsx` — controlled-mode + label
  byte-exact tests.
- `frontend/src/components/BrandModel/AgeMileageHeatmapPerBrand.tsx` — REQ-4a widget.
- `frontend/src/components/BrandModel/AgeMileageHeatmapPerBrand.test.tsx`.
- `frontend/src/components/BrandModel/CountyByTopModelsMatrix.tsx` — REQ-4b widget.
- `frontend/src/components/BrandModel/CountyByTopModelsMatrix.test.tsx`.
- `frontend/src/components/BrandModel/AvgMileageByRegYearLine.tsx` — REQ-4c widget.
- `frontend/src/components/BrandModel/AvgMileageByRegYearLine.test.tsx`.
- `frontend/src/components/BrandModel/BrandFuelMixOverTimeArea.tsx` — REQ-4d widget.
- `frontend/src/components/BrandModel/BrandFuelMixOverTimeArea.test.tsx`.

### Modify

#### Backend
- `backend/app/modules/vehicles/filters.py` — extend `BrandModelFilters` with
  `include_unknown: bool = False`, `kategorija_klase_code: list[str]`, `kilmes_salis:
  list[str]`, `gamybos_metai_gte/lte: int | None`, `rida_gte/lte: int | None` (additive,
  every field optional/default-empty); extend `_apply_brand_model_filters` with the
  matching predicates AND the `MARKE != 'Nuasmeninta'` clause when
  `include_unknown=False`.
- `backend/app/modules/vehicles/stats.py` — add 4 new helpers:
  `stats_age_mileage_heatmap_per_brand`, `stats_county_by_top_models`,
  `stats_avg_mileage_by_reg_year`, `stats_brand_fuel_mix_over_time`. Each accepts a
  `BrandModelFilters | None`. Reuse existing buckets (DB-5 7×6 age/mileage axes from
  `dashboard-age-mileage`).
- `backend/app/modules/vehicles/routes.py` — register the 4 new GET routes; **no
  changes** to the 6 existing routes' decorators (the filter widening rides on the
  Pydantic model expansion alone; FastAPI auto-resolves the new query params).
- `backend/app/modules/vehicles/schemas.py` — append 4 new response schemas:
  `StatsAgeMileageHeatmapPerBrand` + `HeatmapCellItem`, `StatsCountyByTopModels` +
  `CountyByTopModelItem`, `StatsAvgMileageByRegYear` + `AvgMileageByRegYearItem`,
  `StatsBrandFuelMixOverTime` + `BrandFuelMixOverTimeItem`.
- `backend/tests/vehicles/test_stats_top_brands.py` (and similar for the other 5 existing
  endpoint tests touched by the widening) — additive coverage only; existing assertions
  unchanged. Per-test diffs in tasks.md "Test impact".

#### Frontend
- `frontend/src/routes/_layout/brand-model.tsx` — replace `<FilterPanel>` with
  `<FilterModal>` + `<ActiveFilterChips>` mounting (REQ-1); collapse 2-up
  `<SimpleGrid>` into single-column `<VStack>` (REQ-3); mount `<UnknownToggle>` above the
  chart grid (REQ-5); mount the 4 new widgets in the spec's pinned order (REQ-4); verify
  welcome line is gone (no-op task if already verified).
- `frontend/src/lib/brand-model.ts` — extend `BrandModelFilters` interface with
  `include_unknown?: boolean` plus the 5 missing axes; add 4 new
  `dashboardStats{Endpoint}QueryOptions` factories and their response interfaces.
- `frontend/src/hooks/useBrandModelFilters.ts` — add `include_unknown` boolean to
  `BrandModelSearch`; wire validator + `setFilter` for it.
- `frontend/src/components/BrandModel/FilterPanel.tsx` — **DELETED** (REQ-1).
- `frontend/src/components/BrandModel/FilterPanel.test.tsx` — **DELETED**.
- `frontend/src/routes/_layout/-brand-model.test.tsx` — update to assert
  `<FilterModal>`/`<ActiveFilterChips>` mount + single-column layout + `<UnknownToggle>`
  presence + 4 new widgets in declared order.

## Data model

**`BrandModelFilters` (Pydantic — extended additively)**

```python
class BrandModelFilters(BaseModel):
    # Existing 7 axes — unchanged.
    snapshot_date: date | None = None
    brand: list[str] = Field(default_factory=list, max_length=200)
    model: list[str] = Field(default_factory=list, max_length=200)
    year_from: int | None = None
    year_to: int | None = None
    region: list[str] = Field(default_factory=list, max_length=200)
    fuel: list[str] = Field(default_factory=list, max_length=200)
    owner_type: list[str] = Field(default_factory=list, max_length=200)
    status: Literal["T", "N"] | None = None

    # New axes (REQ-2 widening).
    include_unknown: bool = False                  # REQ-5/REQ-6
    kategorija_klase_code: list[str] = Field(default_factory=list, max_length=200)
    kilmes_salis: list[str] = Field(default_factory=list, max_length=200)
    gamybos_metai_gte: int | None = Field(default=None, ge=1900, le=2100)
    gamybos_metai_lte: int | None = Field(default=None, ge=1900, le=2100)
    rida_gte: int | None = Field(default=None, ge=0)
    rida_lte: int | None = Field(default=None, ge=0)
```

**Heatmap response shape**

```python
class HeatmapCellItem(BaseModel):
    age_bucket: str        # 7 bucket labels — reuse dashboard-age-mileage AGE_BUCKETS
    mileage_bucket: str    # 6 bucket labels — reuse dashboard-age-mileage MILEAGE_BUCKETS
    count: int

class StatsAgeMileageHeatmapPerBrand(BaseModel):
    snapshot_date: date
    brand: str | None       # echoes the requested brand or null for global aggregate
    items: list[HeatmapCellItem]   # always 42 cells (7×6) in fixed order
    applied_filters: dict[str, Any] = {}
```

**County × Top-Models matrix**

```python
class CountyByTopModelItem(BaseModel):
    komercinis_pav: str
    marke: str
    apskritis_code: str        # e.g. "VIL"; "Unknown" for NULL apskritis_id
    count: int

class StatsCountyByTopModels(BaseModel):
    snapshot_date: date
    items: list[CountyByTopModelItem]   # 10 models × 15 counties = up to 150
    applied_filters: dict[str, Any] = {}
```

**Average mileage by registration year**

```python
class AvgMileageByRegYearItem(BaseModel):
    reg_year: int
    avg_rida_km: float | None      # null when count_with_rida == 0
    count_with_rida: int           # rows where rida IS NOT NULL

class StatsAvgMileageByRegYear(BaseModel):
    snapshot_date: date
    items: list[AvgMileageByRegYearItem]   # 30 entries asc by reg_year
    applied_filters: dict[str, Any] = {}
```

**Brand fuel mix over time**

```python
class BrandFuelMixOverTimeItem(BaseModel):
    year: int
    fuel_category: str        # 8-bucket scheme: petrol, diesel, hybrid_petrol, etc.
    share: float              # 0..1, per-year stack sums to 1.0 ± 1e-6
    count: int

class StatsBrandFuelMixOverTime(BaseModel):
    snapshot_date: date
    brand: str | None
    items: list[BrandFuelMixOverTimeItem]   # 20 years × 8 fuel categories = up to 160
    applied_filters: dict[str, Any] = {}
```

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/vehicles/stats/age-mileage-heatmap` | `?brand={MARKE}&include_unknown={bool}&{...FilterSpec}` | `StatsAgeMileageHeatmapPerBrand` | session |
| GET | `/api/v1/vehicles/stats/county-by-top-models` | `?include_unknown={bool}&{...FilterSpec}` | `StatsCountyByTopModels` | session |
| GET | `/api/v1/vehicles/stats/avg-mileage-by-reg-year` | `?include_unknown={bool}&{...FilterSpec}` | `StatsAvgMileageByRegYear` | session |
| GET | `/api/v1/vehicles/stats/brand-fuel-mix-over-time` | `?brand={MARKE}&include_unknown={bool}&{...FilterSpec}` | `StatsBrandFuelMixOverTime` | session |
| GET | `/api/v1/vehicles/stats/by-fuel` | (existing) + `&include_unknown={bool}&kategorija_klase_code=…&kilmes_salis=…&gamybos_metai_gte=…&gamybos_metai_lte=…&rida_gte=…&rida_lte=…` | (unchanged shape) | session |
| GET | `/api/v1/vehicles/stats/by-region` | as above | (unchanged shape) | session |
| GET | `/api/v1/vehicles/stats/by-year` | as above | (unchanged shape) | session |
| GET | `/api/v1/vehicles/stats/top-brands` | as above | (unchanged shape) | session |
| GET | `/api/v1/vehicles/stats/top-models` | as above | (unchanged shape) | session |
| GET | `/api/v1/vehicles/search` | as above | (unchanged shape) | session |

All 4 new endpoints return HTTP 404 with byte-exact body
`{"detail": "no snapshots ingested yet"}` when no successful snapshot is ingested AND
no explicit `snapshot_date` is supplied — same contract as every other `/vehicles/*`
endpoint. OpenAPI schema regenerates via `make generate-client`.

## Test strategy

- **Unit (backend pytest)**: per-helper SQL emission tests for each new stats helper,
  covering happy path + empty-snapshot + filter narrowing + `Nuasmeninta` exclusion.
- **Integration (backend pytest)**: per-route TestClient tests covering happy path,
  empty-DB-404 byte-exact body, 422 on invalid `gamybos_metai_gte/lte`, applied_filters
  echo, and the **regression** path "legacy `?marke=BMW` call returns same shape".
- **Frontend (vitest + RTL)**: per-component render + interaction tests (D3 empty
  state, controlled-mode `<UnknownToggle>`, chart cell aria-labels for heatmaps,
  `Intl.NumberFormat` numeric formatting, theme-token-only color use).
- **Integration (frontend vitest)**: route test for `/brand-model` asserting
  `<FilterModal>` mount, `<ActiveFilterChips>` strip, single-column `<VStack>` (no
  `SimpleGrid columns={2}`), `<UnknownToggle>` URL state round-trip, and the four new
  widget components rendering in declared order.
- **No e2e (Playwright) gate** — per ADR-0002.

## Risks & rollback

- **Risk**: `BrandModelFilters` widening breaks existing call sites that send only
  legacy axes.
  - **Mitigation**: every new field is optional with a safe default (`False` /
    `[]` / `None`); `_apply_brand_model_filters` short-circuits when each new axis is
    empty, so the no-filter SQL plan is byte-identical to the current one. T03
    ships dedicated backward-compatibility regression tests **before** the widening
    lands so the old assertions run unchanged through the rewrite.
- **Risk**: `<FilterPanel>` deletion + `<FilterModal>` mount churns route tests.
  - **Mitigation**: T17 (FilterPanel delete) and T18 (route layout rework) are
    isolated tasks with narrow boundaries; the existing route test file is
    rewritten in T19 (single source of truth for the new mount assertions).
- **Risk**: Performance regression on the 4 new endpoints at 2.4M rows.
  - **Mitigation**: every new helper executes a single `SELECT … GROUP BY` over
    `vehicle_snapshots` using the existing indexes on `MARKE`, `KOMERCINIS_PAV`,
    `APSKRITIS`, `PIRM_REG_DATA_LT`, `vehicle_age_years`, `RIDA`, `DEGALAI`. If a
    helper exceeds the p95 < 500 ms target on the 2.4M-row corpus, surface a
    composite-index migration recommendation as a human-gated follow-on (do
    not auto-apply per CLAUDE.md migration guard).
- **Risk**: `<UnknownToggle>` contract drift between this spec and
  `polish-fuel-emissions`.
  - **Mitigation**: contract pinned verbatim in this design.md; sibling spec's
    design.md must reference this section. Any contract change requires
    coordinated edits to both files (caller-task lock).
- **Risk**: Heatmap cells become color-only on screenshots.
  - **Mitigation**: D1 mandates a visible numeric `count` per cell + per-cell
    `aria-label` so the data is dual-encoded. Design-reviewer (ADR-0022)
    re-verifies on the route after T20 lands.
- **Rollback**: every backend task is additive; `git revert <commit>` on the
  4-new-endpoint commits restores the prior state without migration. Frontend
  rollback restores `<FilterPanel>` from history. **No alembic migrations are
  introduced by this spec.**

## Dependencies

Upstream specs that must be ✅ first:
- `docs/specs/polish-data-quality/spec.md` — Wave 1 production-year + origin-bucket
  fix (consumed implicitly by the widening of `gamybos_metai`-keyed widgets and the
  brand-fuel-mix-over-time year axis).

Sibling spec coordination:
- `docs/specs/polish-fuel-emissions/spec.md` — second consumer of `<UnknownToggle>`;
  must add `polish-brand-model:T02 ✅` as a `Depends` on its first toggle-wiring task.

## Decisions recorded

- ADR-0026 — canonical `<FilterModal>` pattern (consumed)
- ADR-0027 — single-graph-per-row layout (consumed)
- This design's D1/D2/D3 — open-question resolutions; binding for implementer.
- This design's "Cross-spec coordination" section — `<UnknownToggle>` props contract.
