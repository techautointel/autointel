# Design: Fleet Database

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Compose a single new page at `/fleet/explore` that fans out to one new POST
endpoint `POST /api/v1/vehicles/query` carrying a structured `FilterSpec` +
a list of named aggregation keys + paginated row request. The backend keeps
existing modular-monolith patterns (handler in
`backend/app/modules/vehicles/routes.py`, business logic split across a new
`filters.py` + `queries.py` pair next to the existing `stats.py`, schemas in
`schemas.py`). Filter validation is a per-dimension whitelist registry —
each dimension declares the operators it accepts (`in`, `eq`, `contains`,
`gte`, `lte`) — so adding a new dimension in v2 is a one-entry addition,
not a rewrite. Aggregations are also a registry of named functions
(`total`, `by_marke_top_20`, `by_fuel_category`, `by_apskritis`) so v2 can
add new aggregations without breaking the request shape. On the frontend,
mirror `lib/dashboard.ts` for the typed query-options factory + retry-on-401
discipline; the row table reuses the existing
`frontend/src/components/DataTable/DataTable.tsx` primitive (passing a
custom `endpoint` string + `initialState` derived from URL search params),
and a thin Zustand-free reducer pushes filter changes into URL search params
via TanStack Router so the entire view is bookmarkable. The `FilterModal`
opens via a top-bar button and houses the 5 sectioned form (locked layout
in spec § Constraints); active-filter chips render between the modal button
and the aggregate panel; the aggregate panel is 4 `<Card.Root>` cards (Total
big-number + 3 Recharts bars). No Redis caching in v1 — the helper is
written as a pure (filters → SQL) function so a Redis decorator can wrap it
in a future spec without re-architecting.

## Architecture

```mermaid
flowchart LR
    A["URL search params<br/>?marke=BMW,AUDI<br/>&gamybos_metai_min=2020"] --> B[validateSearch<br/>zod schema]
    B --> C[FleetDatabasePage<br/>/fleet/explore]
    C --> D[FilterModal<br/>5 sections]
    C --> E[ActiveFilterChips]
    C --> F[AggregatePanel<br/>4 cards]
    C --> G[DataTable]
    D --> H[lib/fleet.ts<br/>fleetQueryOptions]
    F --> H
    G --> H
    H -->|POST /api/v1/vehicles/query<br/>{filters, aggregations,<br/>page, page_size, sort}| I[FastAPI route<br/>get_vehicles_query]
    I --> J[FilterSpec validate<br/>per-dim operator whitelist]
    J --> K[build_where_clause<br/>filters → SQLAlchemy WHERE]
    K --> L[run_named_aggregations<br/>4 GROUP BY queries]
    K --> M[paginate rows<br/>SELECT ... LIMIT/OFFSET]
    L --> N[(vehicle_snapshots<br/>2.33M rows)]
    M --> N
    N --> O["Response: {rows, total,<br/>aggregates, page, page_size,<br/>total_pages, applied_filters,<br/>snapshot_date}"]
```

## File plan

Files this feature creates or modifies. Grouped by module.

### Create

- `backend/app/modules/vehicles/filters.py` — pure module hosting:
  - `FilterSpec` Pydantic model (REQ-1) with the 14-key whitelist;
    each field's type carries operator constraints
    (e.g. `MarkeFilter = Annotated[InOp[list[str]], ...]`).
  - `OPERATOR_REGISTRY` dict mapping each filter dimension to the
    operator(s) it allows + the bound validators (e.g.
    `gamybos_metai → {"gte": int, "lte": int}` with `1900 ≤ v ≤ 2100`).
  - `build_where_clause(spec: FilterSpec) -> ColumnElement[bool]` that
    translates a validated spec to a SQLAlchemy boolean expression
    over `VehicleSnapshot`. AND between dimensions, OR within `in`
    arrays. `contains` uses Postgres `ILIKE %X%`. Empty spec returns
    `sa.true()` (matches every row).
  - Module-level constants `ALLOWED_FILTER_KEYS` (frozenset of 14
    strings) and `ALLOWED_OPERATORS` (per-key op set), exposed for the
    tests + the route's 422 message.
- `backend/app/modules/vehicles/queries.py` — pure module hosting:
  - `AGGREGATION_REGISTRY` dict mapping aggregation name to a callable
    `(session, where_clause, snapshot_date) -> list[dict]`. Names:
    `"total"`, `"by_marke_top_20"`, `"by_fuel_category"`, `"by_apskritis"`.
  - 4 named aggregation functions, one per registry entry. Each runs a
    single `SELECT ... GROUP BY` against `vehicle_snapshots` filtered
    by the shared where-clause + the snapshot-date predicate.
  - `query_vehicles(session, spec, aggregations, page, page_size, sort,
    snapshot_date) -> dict` orchestrator that:
    1. Resolves snapshot_date via the existing
       `services.resolve_snapshot_date`.
    2. Builds the where-clause once via `build_where_clause`.
    3. Runs the requested aggregations (only those in the request
       list).
    4. Runs the paginated row SELECT.
    5. Returns a dict matching the response schema.
- `backend/tests/modules/vehicles/test_filters.py` — pure unit tests for
  `FilterSpec` validation + `build_where_clause`. Parametrised over:
  - Each operator path (`in`, `eq`, `contains`, `gte`, `lte`).
  - Each dimension's accepted operator set (rejection 422 cases for
    out-of-set operators).
  - `gamybos_metai` bound validation (1900 ≤ v ≤ 2100).
  - Empty spec → `sa.true()` smoke check.
- `backend/tests/modules/vehicles/test_queries.py` — integration tests
  for the 4 named aggregations + the paginated query. Uses the existing
  `async_test_engine` testcontainer; ingests a small fixture with rows
  spanning multiple makes / fuel categories / counties; asserts the 4
  aggregates produce expected counts.
- `backend/tests/modules/vehicles/test_query_route.py` — httpx
  integration tests for `POST /api/v1/vehicles/query`. Covers:
  - 401 unauthenticated.
  - 200 happy path returns expected response shape.
  - 422 unknown filter key.
  - 422 unsupported operator on a known key.
  - 422 out-of-bound `gamybos_metai`.
  - 422 unknown aggregation name.
  - Pagination + `page_size` cap (≤ 100).
  - Default sort `-gamybos_metai`.
- `frontend/src/lib/fleet.ts` — typed query-client + types module.
  Mirrors `lib/dashboard.ts` shape:
  - Hand-rolled `fetch` with `credentials: "include"`.
  - Shared 401 error class re-exported from `lib/auth.ts`
    (`FleetUnauthorizedError`).
  - `FleetEmptyError` for 404 sentinel (matches dashboard pattern).
  - Types: `FilterSpec`, `VehicleRow`, `FleetQueryResponse`,
    `FleetAggregates`, `MarkeAggregateRow`, `FuelAggregateRow`,
    `ApskritisAggregateRow`.
  - `fleetQueryOptions(spec, aggregations, page, sort)` factory
    returning a `useQuery`-compatible options object whose `queryKey`
    is `["vehicles", "query", spec, aggregations, page, sort]` —
    stable across renders for unchanged inputs (REQ-5).
- `frontend/src/lib/fleet.test.ts` — vitest unit tests covering
  `fleetQueryOptions` queryKey stability, retry predicate, and the
  POST body shape.
- `frontend/src/lib/fleetSearchParams.ts` — pure module hosting:
  - `fleetSearchSchema` — TanStack Router-compatible `validateSearch`
    function (zod schema or hand-rolled record narrower) producing the
    typed `FleetSearchParams` shape.
  - `searchParamsToFilterSpec(search)` and `filterSpecToSearchParams(
    spec)` round-trip codecs.
  - `addFilter` / `removeFilter` / `clearFilters` reducer-style helpers
    used by the chip-click + modal-apply paths.
  - Range-key convention: `<field>_min` / `<field>_max` for `gte`/`lte`.
  - `in` operator → CSV (`?marke=BMW,AUDI`).
- `frontend/src/lib/fleetSearchParams.test.ts` — vitest tests asserting
  the round-trip is lossless for every filter dimension; URL with
  `marke=BMW,AUDI&gamybos_metai_min=2020` parses to the expected
  FilterSpec.
- `frontend/src/components/FleetDatabase/FilterModal.tsx` — Chakra
  modal containing the 5 locked sections (Vehicle Identity / Engine +
  Fuel / Geography / Owner / Dates). Pending state is local; "Apply"
  fires the parent's `onApply(spec)`; "Cancel" / Esc discards;
  "Clear all" zeroes pending sections.
- `frontend/src/components/FleetDatabase/FilterModal.test.tsx` —
  vitest covering open/close/apply/cancel/clear interactions with
  React Testing Library + the modal-portal mock used elsewhere.
- `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx` —
  renders a chip per active filter dimension above the row table; ✕
  click invokes `onRemove(dimension)`; "Clear all" appears only when
  ≥ 1 chip is active.
- `frontend/src/components/FleetDatabase/ActiveFilterChips.test.tsx`
  — vitest covering chip rendering, ✕ removal, and the "Clear all"
  visibility rule.
- `frontend/src/components/FleetDatabase/AggregatePanel.tsx` — 4-card
  panel: Total card (big number, `Intl.NumberFormat("en-US")` +
  `tabular-nums`) + 3 Recharts bar charts wrapped in `Card.Root`.
  Bar fill: `system.token.var("colors.ui.primary")`. `cursor="default"`
  on each chart card.
- `frontend/src/components/FleetDatabase/AggregatePanel.test.tsx` —
  vitest covering the Total render + chart re-render on filter change.
- `frontend/src/routes/_layout/fleet.explore.tsx` — TanStack Router
  file-based route at `/fleet/explore`. Owns:
  - `validateSearch` via `fleetSearchSchema`.
  - URL-state ↔ FilterSpec sync via `useSearch` + `navigate`.
  - Composition of FilterButton / ActiveFilterChips / AggregatePanel /
    DataTable.
  - Auth guard inherited from the existing `_layout` parent.
  - Note: if the dotted file convention breaks in the implementer's
    test runs, fall back to `frontend/src/routes/_layout/fleet-database.tsx`
    at route `/fleet-database`. The implementer documents the choice
    in `tasks.md` § T10 notes.
- `frontend/src/routes/_layout/fleet.explore.test.tsx` — vitest
  integration covering the full filter → URL → query → aggregates +
  table render path with mocked fetch.
- `docs/specs/fleet-database/notes.md` — risk register seeded by the
  implementer in T01; per-task PASS verdicts; final-gate review.

### Modify

- `backend/app/modules/vehicles/routes.py` — add ONE new POST handler
  `vehicles_query` mounted at `POST /vehicles/query`:
  - Auth-guarded via `current_active_user` (mirrors every other
    `/vehicles/*` route).
  - Body validated via `VehiclesQueryRequest` (Pydantic) which carries
    `snapshot_date?`, `filters`, `aggregations`, `page=1`, `page_size=25`,
    `sort="-gamybos_metai"`.
  - Delegates to `queries.query_vehicles(...)`.
  - Returns `VehiclesQueryResponse`.
  - Empty-DB-404 contract: same byte-exact 404 body as the existing
    `/stats/*` endpoints when no snapshot exists AND no explicit
    snapshot_date pinned.
  - Note: this file is currently un-staged-edited by the parallel
    `fleet-overview-emissions-widgets` session (lines 459-722); use
    selective `git add` when committing T04 to avoid pulling in the
    parallel session's lines.
- `backend/app/modules/vehicles/schemas.py` — add new Pydantic models
  (placed at the bottom of the file, after `StatsCo2Total`):
  - `FilterSpec` (re-exported from `filters.py` for the route signature).
  - `VehiclesQueryRequest` — request body envelope.
  - `VehicleRow` — single row shape returned in `rows`. Columns:
    `marke`, `komercinis_pav`, `gamybos_metai`, `kategorija_klase_code`,
    `kategorija_klase_description_en`, `fuel_category`,
    `fuel_category_description_en`, `rida`, `galia`, `apskritis_code`,
    `apskritis_description_en`, `dae_statusas_code` (with helpers to
    render Active/Deregistered).
  - `MarkeAggregateRow`, `FuelAggregateRow`, `ApskritisAggregateRow`
    — per-aggregation row shapes.
  - `FleetAggregates` — envelope with optional `total: int`,
    `by_marke_top_20: list[MarkeAggregateRow]`, etc.
  - `VehiclesQueryResponse` — top-level response with `snapshot_date`,
    `applied_filters`, `total`, `aggregations`, `items`, `page`,
    `page_size`, `total_pages`.
  - Note: this file is currently un-staged-edited by the parallel
    `fleet-overview-emissions-widgets` session (`StatsByPowertrain` /
    `StatsByEmissionStandard` schemas). Use selective `git add` when
    committing T01 — only the new fleet-database schemas should land
    in our commits.
- `frontend/src/components/Common/Sidebar.tsx` — add a single nav entry
  `{ label: "Fleet Database", icon: FiDatabase, to: "/fleet/explore" }`
  (or `/fleet-database` if the route fallback is used). Insert
  alphabetically below "Fleet Overview".
- `frontend/src/routeTree.gen.ts` — regenerated by TanStack Router
  via `vite-plugin-tanstack-router` on the next dev server start;
  not hand-edited.

## Data model

This spec is **read-only** — no new tables, no new columns, no new
indexes. The `vehicle_snapshots` table already has the indexes the
worst-case query needs (per `data-ingestion-tp` REQ-2):
`(snapshot_date, marke)`, `(snapshot_date, fuel_category)` (added by
`fuel-category-derivation` migration), `(snapshot_date, apskritis_id)`,
`(snapshot_date, gamybos_metai)`. The implementer flags as a follow-on
task if `EXPLAIN ANALYZE` of the worst-case query
(`marke ∈ {BMW}` + `gamybos_metai ∈ [2015,2024]` +
`apskritis_code = KAU` + all 4 aggregations + page 1) shows a
sequential scan or a sort that's not index-backed.

### `FilterSpec` shape (Pydantic)

```python
class InFilter(BaseModel):
    in_: list[str]  # serialized as "in" via Field(alias="in")

class EqFilter(BaseModel):
    eq: str

class ContainsFilter(BaseModel):
    contains: str

class RangeFilter(BaseModel):
    gte: int | str | None = None  # date-as-ISO-string for date dims
    lte: int | str | None = None

class FilterSpec(BaseModel):
    """Each field is Optional; only those present are applied."""
    marke: InFilter | None = None
    komercinis_pav: ContainsFilter | None = None
    kategorija_klase_code: InFilter | None = None
    apskritis_code: InFilter | None = None
    savivaldybe: InFilter | None = None
    fuel_category: InFilter | None = None
    vald_tipas_code: InFilter | EqFilter | None = None
    dae_statusas_code: EqFilter | None = None
    kilmes_salis: InFilter | None = None
    spalva: InFilter | None = None
    gamybos_metai: RangeFilter | None = None
    rida: RangeFilter | None = None
    galia: RangeFilter | None = None
    pirm_reg_data_lt: RangeFilter | None = None
    model_config = ConfigDict(extra="forbid")  # 422 on unknown keys
```

`extra="forbid"` is the load-bearing 422 boundary for unknown filter
keys (REQ-1 acceptance). Out-of-bound `gamybos_metai` is enforced via a
`@field_validator` on `RangeFilter` for that specific dimension (or via
typed sub-classes if the implementer prefers explicit typing).

### Aggregation shapes

```python
class MarkeAggregateRow(BaseModel):
    marke: str
    count: int

class FuelAggregateRow(BaseModel):
    fuel_category: str
    fuel_category_description_en: str
    count: int

class ApskritisAggregateRow(BaseModel):
    apskritis_code: str
    apskritis_description_en: str | None
    count: int

class FleetAggregates(BaseModel):
    total: int | None = None
    by_marke_top_20: list[MarkeAggregateRow] | None = None
    by_fuel_category: list[FuelAggregateRow] | None = None
    by_apskritis: list[ApskritisAggregateRow] | None = None
```

Aggregations not requested are omitted from the response (`None`,
serialised as missing keys).

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| POST | `/api/v1/vehicles/query` | `VehiclesQueryRequest` JSON body | `VehiclesQueryResponse` (200) · `{"detail": "..."}` (401/422/404) | session cookie (current_active_user) |

**Request body (200 case):**

```json
{
  "snapshot_date": "2026-01-01",
  "filters": {
    "marke": {"in": ["BMW", "AUDI"]},
    "gamybos_metai": {"gte": 2020, "lte": 2026}
  },
  "aggregations": ["total", "by_marke_top_20", "by_fuel_category", "by_apskritis"],
  "page": 1,
  "page_size": 25,
  "sort": "-gamybos_metai"
}
```

**Response body (200):**

```json
{
  "snapshot_date": "2026-01-01",
  "applied_filters": { /* echo of request.filters */ },
  "total": 12345,
  "aggregations": {
    "total": 12345,
    "by_marke_top_20": [{"marke": "BMW", "count": 7000}, ...],
    "by_fuel_category": [{"fuel_category": "petrol", "fuel_category_description_en": "Petrol", "count": 5000}, ...],
    "by_apskritis": [{"apskritis_code": "KAU", "apskritis_description_en": "Kaunas", "count": 4500}, ...]
  },
  "items": [ /* up to 25 VehicleRow */ ],
  "page": 1,
  "page_size": 25,
  "total_pages": 494
}
```

OpenAPI delta: 1 new POST op + ~10 new schema components. The frontend
client is hand-rolled (`lib/fleet.ts`) per the precedent set by
`lib/dashboard.ts` / `lib/table.ts` — `make generate-client` is NOT
required by this spec. The TS interface is the manual mirror; any
future drift surfaces in the route's integration tests + the
frontend's vitest assertions.

## Test strategy

- **Unit (T01)**: `test_filters.py` — `FilterSpec` validation matrix
  (each dimension × each operator, accept + reject); `build_where_clause`
  parametrised over each operator path producing the expected
  SQLAlchemy expression string (compile to dialect-agnostic SQL via
  `str(expr.compile(...))` and assert substring matches).
- **Integration (T02-T04)**: `test_queries.py` (4 named aggregations
  against a small ingested fixture); `test_query_route.py` (httpx full
  POST round-trip with auth, 422 paths, pagination cap, sort default).
- **Frontend unit (T05-T08)**: `fleet.test.ts` (queryKey stability +
  POST body codec); `fleetSearchParams.test.ts` (URL ↔ FilterSpec
  round-trip); `FilterModal.test.tsx` (5-section render +
  open/apply/cancel/clear); `ActiveFilterChips.test.tsx` (chip render
  + remove + clear-all).
- **Frontend component (T09)**: `AggregatePanel.test.tsx` (Total
  formatting + chart-card render with token-derived fill).
- **Frontend integration (T10, T12)**: `fleet.explore.test.tsx` —
  mounts the route with mocked fetch; asserts initial URL with
  `?marke=BMW,AUDI` rehydrates filter state, modal apply pushes new
  URL, chip × removes filter + refetches, table + aggregates render
  with response data.
- **Performance check (T13, optional)**: orchestrator runs
  `EXPLAIN ANALYZE` against the dev DB on the worst-case query
  (top-20-makes + 3 filters + page 1) and records the wall-time + plan
  shape in `notes.md`. If the plan shows a sequential scan on
  `vehicle_snapshots`, the implementer flags a follow-on index task.
- **Browser-probe (qa-engineer, post-implementer)**: per ADR-0020
  two-pass, exercises modal interaction, chip removal, chart updates
  after filter apply. Not a `/loop` gate.

## Risks & rollback

- **Risk**: parallel session has un-staged changes in
  `backend/app/modules/vehicles/{routes.py,schemas.py,stats.py}` and 5
  frontend chart files belonging to `fleet-overview-emissions-widgets`.
  Most fleet-database tasks create NEW files (filters.py, queries.py,
  lib/fleet.ts, components/FleetDatabase/*, new route file) so direct
  collision is rare — but T01 (schemas), T03 (queries+routes), and T04
  (POST handler) touch the same files as the parallel session.
  - **Mitigation**: implementer uses `git add -p` (selective hunk
    add) when committing T01/T03/T04 to ensure only fleet-database
    hunks land in our commits. Risk register #1 in `notes.md`
    captures this verbatim. Reviewer cross-checks the diff.
- **Risk**: `FilterSpec` shape rigidity — v1 has 14 dimensions; user
  signaled the set will GROW. Hard-coding field names per dimension
  on the Pydantic model trades ergonomics for type safety, and adding
  a 15th dimension is a Pydantic-model edit + a registry entry +
  potentially a frontend codec edit.
  - **Mitigation**: extension surface is well-defined (3 files: the
    Pydantic model in `filters.py`, the operator registry in the same
    file, and the frontend codec in `lib/fleetSearchParams.ts`). The
    `OPERATOR_REGISTRY` constant is the single source of truth for
    "which dimension allows which operator" — adding a new dimension
    is one entry in the registry + one Pydantic field. Reviewer
    enforces the registry-driven approach over hard-coded `if/elif`
    branches.
- **Risk**: worst-case query (no filters → entire 2.33M-row dataset +
  `by_marke_top_20` GROUP BY) takes > 1s p95 even on the dev DB.
  - **Mitigation**: T13 (optional) runs `EXPLAIN ANALYZE` and records
    plan + wall-time. The 2 indexes
    `(snapshot_date, marke)` + `(snapshot_date, fuel_category)` should
    cover the GROUP BY paths. If the no-filter case exceeds budget,
    follow-on spec adds a denormalised aggregate-cache table
    (out of scope here). Performance budget per spec § Constraints is
    < 1s for the typical filtered query — the no-filter case is
    flagged but not gated.
- **Risk**: `contains` operator on `komercinis_pav` (a high-cardinality
  free-text column) does a sequential scan via `ILIKE %X%` — there's no
  trigram index in the current schema.
  - **Mitigation**: the spec acceptance for `contains` is a
    case-insensitive substring match using ILIKE; it's not gated on
    < 1s p95 (REQ-2 acceptance is correctness, REQ-2's perf budget
    sits in the Constraints note covering the canonical filtered
    query, not the worst case). If usage shows it's slow, a follow-on
    spec adds a `pg_trgm` index. Document this in `notes.md` so the
    next planner has the context.
- **Risk**: `extra="forbid"` on `FilterSpec` breaks if a future spec
  adds a new dimension and the frontend ships an updated client
  before the backend deploys — old-backend would 422 the new
  filter key.
  - **Mitigation**: deploy backend first (always). Document this
    ordering rule in `notes.md` § risk register.
- **Risk**: TanStack Router `validateSearch` strips unknown keys
  silently — if a chip removal sets a key to `undefined` and the
  router preserves the previous value, filter state desyncs.
  - **Mitigation**: `fleetSearchParams.ts` uses explicit
    "remove key" semantics (`delete`-key on the search object before
    handing to `navigate({ search })`). Test in
    `fleetSearchParams.test.ts` asserts the round-trip is lossless +
    the explicit-remove path strips the key.

**Rollback**: this spec adds NO migrations, NO ingest changes, and NO
schema modifications. `git revert <commit-range>` is sufficient — no
DB rollback required. Revert order: front-most files first
(routes/components) then back-most (filters/queries).

## Dependencies

Upstream specs that must be done first:

- `docs/specs/data-ingestion-tp/spec.md` — ships `VehicleSnapshot` +
  the lookup tables this query reads (✅ done).
- `docs/specs/data-ingestion-tp-perf/spec.md` — ships the COPY pipeline
  used to bulk-load the 2.33M rows the query targets (✅ done).
- `docs/specs/fleet-overview-dashboard/spec.md` — ships
  `services.resolve_snapshot_date`, the `current_active_user` auth
  pattern this route reuses, and the empty-DB-404 contract this
  endpoint mirrors (✅ done).
- `docs/specs/fuel-category-derivation/spec.md` — ships the
  `fuel_category` column the `by_fuel_category` aggregation groups
  by + the canonical 8-bucket order (✅ done).
- `docs/specs/vehicle-age-fallback/spec.md` — ships
  `vehicle_age_years_source` (read-only context; not displayed in v1
  but the ORM column exists so the row schema can grow without a
  migration) (✅ done).
- `docs/specs/table-foundation/spec.md` — ships the `<DataTable>`
  primitive reused for the row table (✅ done).
- `docs/specs/fleet-overview-dashboard/spec.md` — `lib/dashboard.ts`
  is the structural template for `lib/fleet.ts` (✅ done).

## Decisions recorded

No new ADR. The architectural patterns this spec applies are all
already captured:

- ADR-0003 (modular monolith): `filters.py` + `queries.py` next to
  the existing `stats.py` keeps the `vehicles` module self-contained.
- ADR-0017 (cross-cutting only in `core/`): `paginate_query` from
  `core/pagination.py` is read-only; we don't extend it.
- ADR-0021 (Chakra v3): all new UI uses theme tokens + `Card.Root`.
- ADR-0006 (gates): `make check-backend` + `make check-frontend` are
  the per-task gates.
- ADR-0020 (browser-probe): qa-engineer's two-pass post-merge
  verification covers modal + chip + chart interactions.

If a future spec needs to formalise "pure filters → SQL helper +
named-aggregations registry" as a project pattern, that's a candidate
ADR — but this spec applies the existing modular-monolith pattern, it
doesn't introduce a new one.
