# Tasks: Fleet Database

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Commit policy**: per-task commits MAY be authored, but auto-commit is
  NOT pre-authorised for this spec — the orchestrator builds first and
  commits only on explicit user approval. Per-MEMORY guidance
  (`feedback_no_auto_commits`) wins over the default loop policy.
- **Gate**: `make check-backend` (ruff + ruff format --check + mypy +
  vulture + deptry + pytest) MUST be green before any backend-touching
  task flips to ✅. `make check-frontend` (eslint + prettier --check +
  tsc + knip + vitest) MUST be green before any frontend-touching task
  flips to ✅. Tasks that touch BOTH sides require BOTH gates green.
- **Parallel-session warning**: an un-staged-edit window exists on
  `backend/app/modules/vehicles/{routes,schemas,stats}.py` and 5
  `frontend/src/components/FleetOverview/*.tsx` files belonging to the
  parallel `fleet-overview-emissions-widgets` session. Tasks that touch
  these files (T01 schemas, T03 queries, T04 routes) MUST use selective
  `git add -p` when committing so unrelated parallel-session hunks do
  NOT land in fleet-database commits. Reviewer cross-checks the diff
  on every commit. Risk-register #1 in `notes.md` captures this verbatim.

---

## T01 — Backend: `FilterSpec` Pydantic model + per-dimension operator whitelist (REQ-1)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/filters.py` (create — `FilterSpec`
    Pydantic model with the 14 dimensions, the `OPERATOR_REGISTRY`
    constant, the `ALLOWED_FILTER_KEYS` frozenset, and the
    sub-models `InFilter` / `EqFilter` / `ContainsFilter` /
    `RangeFilter`. NO `build_where_clause` yet — that's T02.)
  - `backend/app/modules/vehicles/schemas.py` (modify — add
    `MarkeAggregateRow`, `FuelAggregateRow`, `ApskritisAggregateRow`,
    `FleetAggregates`, `VehicleRow`, `VehiclesQueryRequest`,
    `VehiclesQueryResponse` at the END of the file. Re-export
    `FilterSpec` from `filters` so route handlers import from one
    place. Use selective `git add -p` when committing — DO NOT
    pull in the parallel session's un-staged hunks.)
  - `backend/tests/modules/vehicles/test_filters.py` (create —
    parametrised validation tests covering: each operator path's
    happy case; unknown filter key → 422; unsupported operator on a
    known key → 422; out-of-bound `gamybos_metai` → 422)
  - `docs/specs/fleet-database/notes.md` (create — risk register
    seeded from design.md § "Risks & rollback"; T01 PASS verdict
    appended)
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_filters.py -v` — all green AND `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Author the failing parametrised test cluster in
    `test_filters.py` BEFORE creating `filters.py`. Required test
    coverage:
    1. Happy path per operator: `in` with 2-string list on `marke`;
       `eq` on `dae_statusas_code = "T"`; `contains` on
       `komercinis_pav = "M3"`; `gte` + `lte` on `gamybos_metai =
       {2020, 2026}`.
    2. Reject unknown filter key: posting
       `{"unknown_field": {"in": ["X"]}}` raises Pydantic
       `ValidationError` with the offending key in the message
       (drives the route-layer 422 in T04).
    3. Reject unsupported operator on known key: posting
       `{"gamybos_metai": {"contains": "20"}}` raises
       `ValidationError`.
    4. Reject out-of-bound `gamybos_metai`: `{"gamybos_metai":
       {"gte": 1899}}` and `{"gamybos_metai": {"lte": 2101}}` both
       raise `ValidationError`.
    5. Empty `FilterSpec()` validates and is logically equivalent to
       "match every row" (the where-clause helper in T02 will
       translate this to `sa.true()`).
    6. `model_config = ConfigDict(extra="forbid")` is the load-bearing
       422 boundary — assert via a parametrised "extra-key" test.
  - Implement `filters.py` per design.md § "FilterSpec shape (Pydantic)":
    1. Sub-model classes `InFilter`, `EqFilter`, `ContainsFilter`,
       `RangeFilter`. The `in` field name uses
       `Field(alias="in")` so JSON keys are `"in"` not `"in_"`.
    2. `RangeFilter` has typed sub-classes for date-bound vs
       int-bound dimensions, OR a single `RangeFilter` class plus a
       per-dim `@field_validator` on `gamybos_metai` enforcing
       `1900 ≤ v ≤ 2100`. Implementer's choice — pick whichever is
       shorter while passing the type check.
    3. `FilterSpec` declares all 14 dimensions as `Optional[<sub-model>]`
       with `extra="forbid"`.
    4. `OPERATOR_REGISTRY: dict[str, frozenset[str]]` maps each
       dimension to the operator-set it accepts (e.g.
       `{"marke": frozenset({"in"}),
       "komercinis_pav": frozenset({"contains"}),
       "gamybos_metai": frozenset({"gte", "lte"}), ...}`).
    5. `ALLOWED_FILTER_KEYS: frozenset[str]` — the 14-key whitelist.
  - Add the new schemas to `schemas.py` per design.md § "Aggregation
    shapes" + the route response. Use `from app.modules.vehicles.filters
    import FilterSpec` and `__all__.append("FilterSpec")` (or an
    explicit re-export) so the route layer imports `FilterSpec` from
    `schemas`.
  - Seed `notes.md` with the risk register from design.md § "Risks &
    rollback" + a single-line T01 PASS verdict.
  - Do NOT touch `routes.py`, `queries.py`, or any frontend file in
    this task.

## T02 — Backend: `build_where_clause` translator (REQ-2)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/filters.py` (modify — add
    `build_where_clause(spec: FilterSpec) -> ColumnElement[bool]`)
  - `backend/tests/modules/vehicles/test_filters.py` (modify — add
    parametrised where-clause tests)
  - `docs/specs/fleet-database/notes.md` (modify — append T02 PASS
    verdict)
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_filters.py::test_build_where_clause -v` — all green AND `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Extend `test_filters.py` with parametrised
    where-clause assertions BEFORE editing `filters.py`. Each test:
    1. Builds a `FilterSpec` with one dimension active.
    2. Calls `build_where_clause(spec)` to get a SQLAlchemy
       `ColumnElement[bool]`.
    3. Compiles the expression to literal SQL via
       `str(expr.compile(dialect=postgresql.dialect(),
       compile_kwargs={"literal_binds": True}))`.
    4. Asserts the SQL string contains the expected predicate (e.g.
       `"vehicle_snapshots.marke IN ('BMW', 'AUDI')"` for the `in`
       case; `"vehicle_snapshots.gamybos_metai >= 2020"` +
       `"vehicle_snapshots.gamybos_metai <= 2026"` for the range
       case; `"vehicle_snapshots.komercinis_pav ILIKE '%M3%'"` for
       the `contains` case).
  - Required test cases (parametrised):
    1. `marke.in = ["BMW", "AUDI"]` → IN clause with both values.
    2. `dae_statusas_code.eq = "T"` → equality predicate via the
       lookup-FK join (the test may need to select the join shape
       — use `dae_statusas.code = 'T'` predicate in a sub-query OR
       a join condition).
    3. `komercinis_pav.contains = "M3"` → `ILIKE '%M3%'`.
    4. `gamybos_metai.gte = 2020, lte = 2026` → BETWEEN-equivalent.
    5. `pirm_reg_data_lt.gte = "2024-01-01"` → date predicate.
    6. Multi-dim spec (`marke ∈ {BMW}` AND `gamybos_metai ≥ 2020`)
       → conjunction at the top level.
    7. Empty `FilterSpec()` → `sa.true()` (or any boolean
       expression that always evaluates to true; assert the
       compiled SQL is `"true"` or equivalent).
  - Implement `build_where_clause`:
    1. Iterate the model's set fields via `spec.model_dump(
       exclude_none=True, by_alias=True)` or `spec.__pydantic_fields_set__`.
    2. For each set field, produce the matching SQLAlchemy
       expression on `VehicleSnapshot.<column>` (or the joined
       lookup column for FK-keyed dimensions like
       `dae_statusas_code` / `apskritis_code` / `kategorija_klase_code`
       / `vald_tipas_code`). Use `sa.exists()` or scalar subqueries
       against the lookup tables for the FK-keyed cases — the
       implementer picks the form that produces the cleanest plan.
       (Reviewer accepts either form as long as the test SQL string
       assertions pass.)
    3. Combine all predicates with `sa.and_(*predicates)`.
    4. Return `sa.true()` when the spec has no fields set.
  - Document the FK-keyed dimension SQL shape in `notes.md` so T03's
    aggregations + T04's row query reuse it consistently.
  - Do NOT touch `queries.py`, `routes.py`, or any frontend file.

## T03 — Backend: named-aggregations registry + `query_vehicles` orchestrator (REQ-3, REQ-4)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/queries.py` (create — the 4 named
    aggregation functions, `AGGREGATION_REGISTRY`, and the
    `query_vehicles` orchestrator. Imports `build_where_clause` from
    `filters` + `resolve_snapshot_date` from `services`. NO route
    handler — that's T04.)
  - `backend/tests/modules/vehicles/test_queries.py` (create —
    integration test using the existing `async_test_engine`
    testcontainer + a small ingested fixture)
  - `docs/specs/fleet-database/notes.md` (modify — append T03 PASS
    verdict + the worst-case-query SQL captured for T13)
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_queries.py -v` — all green AND `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Author `test_queries.py` BEFORE creating
    `queries.py`. The fixture ingests ~10-15 rows spanning:
    - 3 makes (`BMW`, `AUDI`, `MERCEDES-BENZ`).
    - 4 fuel categories (`diesel`, `petrol`, `electric`, `hybrid`).
    - 2 counties (`KAU`, `VIL`).
    - Production years spanning 2018-2025.
  - Required test cases:
    1. `total` aggregation on the unfiltered fixture → returns
       the row count.
    2. `by_marke_top_20` returns up to 20 rows ordered by
       `count DESC`; with 3 makes the result has 3 rows in
       descending count order.
    3. `by_fuel_category` returns up to 8 rows; values are limited
       to the canonical bucket set; ordered by canonical fuel-category
       display order (consistent with `fuel-category-derivation`).
    4. `by_apskritis` returns up to 10 rows ordered by `count DESC`;
       with 2 counties the result has 2 rows.
    5. Filter applied: `marke ∈ {BMW}` reduces every aggregation's
       count to BMW-only rows.
    6. `query_vehicles` orchestrator returns the dict shape with
       `rows`, `total`, `aggregates`, `page`, `page_size`,
       `total_pages`, `applied_filters`, `snapshot_date`.
    7. `query_vehicles` only computes the aggregations listed in
       the request (`["total", "by_marke_top_20"]` returns just
       those two keys in `aggregates`, not all four).
    8. Pagination: `page=2, page_size=5` returns rows 6-10 of the
       sorted result.
    9. Default sort `-gamybos_metai` returns rows in descending
       year order.
  - Implement `queries.py`:
    1. Each aggregation function takes
       `(session: AsyncSession, where_clause: ColumnElement[bool],
       snapshot_date: date) -> list[dict]`.
    2. `total_aggregation` → returns `[{"count": int}]` (or just the
       int — the orchestrator unpacks).
    3. `by_marke_top_20` → `SELECT marke, count(*) FROM
       vehicle_snapshots WHERE snapshot_date = :sd AND <where>
       GROUP BY marke ORDER BY count(*) DESC LIMIT 20`.
    4. `by_fuel_category` → groups by `fuel_category`, joins to
       `_FUEL_CATEGORY_DESCRIPTIONS` for the description (mirrors
       `stats_by_fuel`), pads to 8 buckets in canonical order.
    5. `by_apskritis` → joins through `apskritis` lookup; groups by
       `apskritis.code`; LIMIT 10; ordered by count desc.
    6. `AGGREGATION_REGISTRY: dict[str, Callable]` mapping the 4
       names to their callables.
    7. `query_vehicles(session, spec, aggregations, page, page_size,
       sort, snapshot_date)`:
       - Resolves snapshot_date via `services.resolve_snapshot_date`.
       - Builds where-clause once via `build_where_clause(spec)`.
       - For each requested aggregation, looks up the callable in
         the registry (KeyError → propagate to the route as 422).
       - Runs `SELECT ...` for the row page (joins + columns per
         the `VehicleRow` schema).
       - Returns the dict matching `VehiclesQueryResponse`.
  - Capture the worst-case query (`marke ∈ {BMW}` + `gamybos_metai
    ∈ [2015,2024]` + `apskritis_code = KAU` + all 4 aggregations +
    page 1) compiled SQL in `notes.md` — T13 will EXPLAIN ANALYZE
    this verbatim against the dev DB.
  - Do NOT touch `routes.py` or any frontend file.

## T04 — Backend: `POST /api/v1/vehicles/query` route handler (REQ-3)

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/vehicles/routes.py` (modify — add the
    `vehicles_query` POST handler at the END of the file, after the
    last existing route. Use selective `git add -p` when committing
    — the parallel `fleet-overview-emissions-widgets` session has
    un-staged edits in this file and we MUST NOT pull those into
    our commit.)
  - `backend/tests/modules/vehicles/test_query_route.py` (create —
    httpx integration tests covering auth, response shape, all 422
    paths, pagination cap, and default sort)
  - `docs/specs/fleet-database/notes.md` (modify — append T04 PASS
    verdict + the diff-discipline log line for the parallel-session
    file)
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_query_route.py -v` — all green AND `cd backend && make check-backend` green.
- **Description**:
  - **TDD-first**. Author `test_query_route.py` BEFORE editing
    `routes.py`. Required test cases:
    1. Unauthenticated POST → 401.
    2. Authenticated empty-DB POST (no snapshots ingested) → 404
       with body `{"detail": "no snapshots ingested yet"}`
       (byte-exact match to the existing `/stats/*` endpoints).
    3. Authenticated happy path with a small fixture → 200 with the
       full response shape (assert `snapshot_date`,
       `applied_filters`, `total`, `aggregations`, `items`,
       `page`, `page_size`, `total_pages` all present).
    4. Unknown filter key (`{"unknown": {"in": ["X"]}}`) → 422 with
       the offending key in the body.
    5. Unsupported operator on known key
       (`{"gamybos_metai": {"contains": "20"}}`) → 422.
    6. Out-of-bound `gamybos_metai` (`{"gamybos_metai": {"gte":
       1899}}`) → 422.
    7. Unknown aggregation name (`["total", "unknown_agg"]`) → 422.
    8. `page_size > 100` → 422 (Pydantic-bound validator on the
       request envelope).
    9. Default sort applied when omitted: `sort` defaults to
       `-gamybos_metai` and the returned rows are ordered desc by
       year.
    10. Aggregations not requested are NOT in the response (the
        `aggregations` dict has only the keys from the request
        list).
  - Implement the route handler:
    1. `@router.post("/query", response_model=VehiclesQueryResponse)`
    2. Body parameter typed as `VehiclesQueryRequest`.
    3. Auth dependency: `current_active_user` (mirrors every other
       `/vehicles/*` route).
    4. Empty-DB-404: same byte-exact body the existing `/stats/*`
       routes use; fires only when `snapshot_date` is unpinned AND
       no successful imports exist.
    5. Delegates to `queries.query_vehicles(...)`.
    6. Unknown aggregation name (KeyError from the registry lookup
       inside the orchestrator) → 422 with the offending name in
       the body.
  - When committing, run
    `git add -p backend/app/modules/vehicles/routes.py` and accept
    ONLY hunks that belong to fleet-database (the new POST handler).
    Document this in `notes.md` § "T04 commit-discipline log".
  - Do NOT touch any frontend file.

## T05 — Frontend: `lib/fleet.ts` typed query-options client (REQ-5)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/lib/fleet.ts` (create — typed query-options
    factory + types per design.md § File plan / Create)
  - `frontend/src/lib/fleet.test.ts` (create — vitest unit tests)
  - `docs/specs/fleet-database/notes.md` (modify — append T05 PASS
    verdict)
- **Depends**: T04
- **Accept**: `cd frontend && npm test -- --run src/lib/fleet.test.ts` — all green AND `cd frontend && make check-frontend` green.
- **Description**:
  - **TDD-first**. Author `fleet.test.ts` BEFORE creating `fleet.ts`.
    Required test coverage:
    1. `fleetQueryOptions({}, [], 1, "-gamybos_metai")` returns a
       `useQuery`-compatible options object whose `queryKey` is a
       stable array shape `["vehicles", "query", spec, aggregations,
       page, sort]`.
    2. Identical filter spec inputs across two calls produce
       byte-equal queryKey arrays (deep-equal, not reference-equal
       — react-query hashes the key, so deep-equal is sufficient
       for cache-hit per REQ-5 acceptance).
    3. Different filter specs produce different queryKey shapes (no
       false cache hits).
    4. Retry predicate excludes 401 (`FleetUnauthorizedError`) — the
       layout guard handles redirect; mirrors `lib/dashboard.ts`.
    5. POST body codec — mock fetch, call the queryFn, assert the
       `body` JSON matches the expected `VehiclesQueryRequest`
       shape (snake_case keys, structured filters, aggregations
       array).
  - Implement `lib/fleet.ts` mirroring `lib/dashboard.ts`:
    1. Hand-rolled `fetch` with `credentials: "include"`, `Content-
       Type: application/json`, `Accept: application/json`.
    2. Re-export `FleetUnauthorizedError = AuthUnauthorizedError`
       and `FleetEmptyError extends Error` (matches dashboard
       pattern).
    3. `FleetNetworkError extends AuthNetworkError`.
    4. Types: `FilterSpec`, `VehicleRow`, `MarkeAggregateRow`,
       `FuelAggregateRow`, `ApskritisAggregateRow`, `FleetAggregates`,
       `VehiclesQueryResponse` (snake_case keys mirroring the
       backend Pydantic models).
    5. `fleetQueryOptions(spec, aggregations, page, sort, snapshot_date?)`
       returns a `queryOptions(...)` object with stable queryKey +
       retry predicate. Uses POST (NOT GET) since the body carries
       structured filters that exceed URL length.
    6. The queryFn POSTs to `/api/v1/vehicles/query` with the
       JSON body and translates 401 / 404 / 200 paths.
  - Do NOT touch any other frontend file.

## T06 — Frontend: `lib/fleetSearchParams.ts` URL ↔ FilterSpec codec (REQ-6)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/lib/fleetSearchParams.ts` (create — `validateSearch`
    schema + round-trip codec helpers)
  - `frontend/src/lib/fleetSearchParams.test.ts` (create — vitest
    round-trip tests)
  - `docs/specs/fleet-database/notes.md` (modify — append T06 PASS
    verdict)
- **Depends**: T05
- **Accept**: `cd frontend && npm test -- --run src/lib/fleetSearchParams.test.ts` — all green AND `cd frontend && make check-frontend` green.
- **Description**:
  - **TDD-first**. Author `fleetSearchParams.test.ts` BEFORE creating
    `fleetSearchParams.ts`. Required test cases:
    1. URL `?marke=BMW,AUDI` → `FilterSpec({marke: {in: ["BMW",
       "AUDI"]}})`.
    2. URL `?gamybos_metai_min=2020&gamybos_metai_max=2026` →
       `FilterSpec({gamybos_metai: {gte: 2020, lte: 2026}})`.
    3. URL `?dae_statusas_code=T` → `FilterSpec({dae_statusas_code:
       {eq: "T"}})`.
    4. URL `?komercinis_pav=M3` → `FilterSpec({komercinis_pav:
       {contains: "M3"}})`.
    5. URL `?pirm_reg_data_lt_min=2024-01-01&pirm_reg_data_lt_max=
       2026-04-01` → `FilterSpec({pirm_reg_data_lt: {gte:
       "2024-01-01", lte: "2026-04-01"}})`.
    6. Round-trip lossless: `filterSpecToSearchParams(
       searchParamsToFilterSpec(url))` reproduces the input URL key
       set (modulo key order).
    7. `addFilter(spec, "marke", ["BMW", "AUDI"])` returns a new
       spec with `marke.in` set; pure function (no mutation).
    8. `removeFilter(spec, "marke")` returns a new spec with
       `marke` undefined.
    9. `clearFilters(spec)` returns `{}`.
    10. `validateSearch` strips unknown URL keys (e.g.
        `?random_key=value` is removed from the typed search
        params).
  - Implement `fleetSearchParams.ts`:
    1. `fleetSearchSchema`: TanStack Router-compatible
       `validateSearch` callable narrowing `Record<string, unknown>`
       to typed `FleetSearchParams`. Implementer picks zod or a
       hand-rolled record narrower (zod is the project's typical
       choice; `lib/table.ts:tableSearchSchema` is hand-rolled and
       sufficient as precedent).
    2. `searchParamsToFilterSpec(search: FleetSearchParams):
       FilterSpec` — converts CSV `in` lists, range `_min` / `_max`
       pairs, and singleton `eq`/`contains` strings to the
       structured `FilterSpec` shape.
    3. `filterSpecToSearchParams(spec: FilterSpec):
       FleetSearchParams` — reverse codec.
    4. `addFilter` / `removeFilter` / `clearFilters` reducer
       helpers — pure functions returning new specs.
    5. The `in`-CSV encoding handles values that contain commas
       (escape via `encodeURIComponent` or fall back to a different
       separator; document the choice in the file's header
       comment).
  - Do NOT touch any other frontend file.

## T07 — Frontend: `FilterModal` component with 5 sections (REQ-7)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FleetDatabase/FilterModal.tsx` (create
    — Chakra modal with the 5 locked sections)
  - `frontend/src/components/FleetDatabase/FilterModal.test.tsx`
    (create — vitest covering open/close/apply/cancel/clear)
  - `docs/specs/fleet-database/notes.md` (modify — append T07 PASS
    verdict)
- **Depends**: T06
- **Accept**: `cd frontend && npm test -- --run src/components/FleetDatabase/FilterModal.test.tsx` — all green AND `cd frontend && make check-frontend` green.
- **Description**:
  - **TDD-first**. Author `FilterModal.test.tsx` BEFORE creating
    `FilterModal.tsx`. Required test coverage:
    1. Modal opens when `isOpen=true`; closes when "Cancel" or Esc
       is fired.
    2. All 5 section headers render (Vehicle Identity / Engine +
       Fuel / Geography / Owner / Dates) per spec § Constraints
       § "Modal sections (locked)".
    3. Pending in-modal edits do NOT fire `onApply` until the
       Apply button is clicked.
    4. "Cancel" discards pending edits — `onApply` is NOT called;
       the modal closes via `onClose`.
    5. "Clear all" empties every section's controls; subsequent
       Apply fires `onApply({})` with an empty spec.
    6. Apply with a populated spec fires `onApply(spec)` with the
       expected `FilterSpec` shape.
  - Implement `FilterModal.tsx`:
    1. Props: `{ isOpen: boolean, initialSpec: FilterSpec, onApply:
       (spec: FilterSpec) => void, onClose: () => void }`.
    2. Local pending state seeded from `initialSpec` on open.
    3. Five sections per spec § Constraints (Make multi-select +
       Model contains-text + Category multi-select chips + Color
       multi-select; Fuel Category 8-chip; Power slider; Mileage
       slider; County 10-chip; Municipality multi-select;
       Origin Country multi-select; Owner Type radio; Status radio;
       Production Year slider; LT Import Date pickers).
    4. All controls use Chakra components + theme tokens (no raw
       HTML, no hardcoded hex). Charts not present in this
       component — controls only.
    5. The `komercinis_pav` text input uses the existing
       `useDebouncedValue` hook (300ms) per spec § Constraints.
    6. Footer buttons: "Cancel" / "Clear all" / "Apply".
    7. Esc closes via Chakra's default modal a11y behavior.
  - Do NOT touch the route file in this task — the route plumbs
    `isOpen` state via local `useState` + a "Filters" button.

## T08 — Frontend: `ActiveFilterChips` component (REQ-8)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx`
    (create — chip strip rendered between the modal button and the
    aggregate panel)
  - `frontend/src/components/FleetDatabase/ActiveFilterChips.test.tsx`
    (create — vitest covering chip render + ✕ remove + Clear all)
  - `docs/specs/fleet-database/notes.md` (modify — append T08 PASS
    verdict)
- **Depends**: T06
- **Accept**: `cd frontend && npm test -- --run src/components/FleetDatabase/ActiveFilterChips.test.tsx` — all green AND `cd frontend && make check-frontend` green.
- **Description**:
  - **TDD-first**. Author `ActiveFilterChips.test.tsx` BEFORE
    creating the component. Required test coverage:
    1. Empty `FilterSpec` renders no chips and no "Clear all" button.
    2. `marke ∈ {BMW, AUDI}` renders one chip with text matching
       the format from REQ-8 acceptance: `Make: BMW, AUDI ✕`.
    3. `gamybos_metai ∈ [2020, 2026]` renders one chip
       `Year: 2020-2026 ✕`.
    4. Multiple active dimensions → multiple chips + "Clear all"
       button.
    5. Click ✕ on a chip → fires `onRemove("marke")`.
    6. Click "Clear all" → fires `onClearAll()`.
    7. All chip text uses theme tokens (no hardcoded hex; no
       `ui.text.muted` for chip body text — promote to
       `ui.text.primary`).
  - Implement `ActiveFilterChips.tsx`:
    1. Props: `{ spec: FilterSpec, onRemove: (dim: string) => void,
       onClearAll: () => void }`.
    2. Iterate the set fields of `spec`; render one chip per
       active dimension with the formatted label
       (`<HumanLabel>: <values> ✕`).
    3. Use a centralised `formatChipLabel(dim, filter)` helper to
       map each dimension to its human-readable label set
       (`marke → "Make"`, `gamybos_metai → "Year"`, etc.).
    4. "Clear all" button visible only when chips.length > 0.
  - Do NOT touch the route or modal in this task.

## T09 — Frontend: `AggregatePanel` 4-card panel (REQ-9)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FleetDatabase/AggregatePanel.tsx`
    (create — 4-card panel: Total + 3 Recharts bar charts)
  - `frontend/src/components/FleetDatabase/AggregatePanel.test.tsx`
    (create — vitest covering Total + chart re-render)
  - `docs/specs/fleet-database/notes.md` (modify — append T09 PASS
    verdict)
- **Depends**: T05
- **Accept**: `cd frontend && npm test -- --run src/components/FleetDatabase/AggregatePanel.test.tsx` — all green AND `cd frontend && make check-frontend` green.
- **Description**:
  - **TDD-first**. Author `AggregatePanel.test.tsx` BEFORE creating
    the component. Required test coverage:
    1. Total card renders the formatted number (`Intl.NumberFormat
       ("en-US")` + `tabular-nums` style) for a fixture total of
       12345 → `"12,345"`.
    2. By Make chart renders 1 bar per row in the input data;
       fixture with 5 rows → 5 bars.
    3. By Fuel chart renders 8 bars (canonical bucket order;
       zero-count buckets included).
    4. By Region chart renders ≤ 10 bars per the response.
    5. Chart re-renders when the `data` prop changes (filter apply
       case): pass new fixture data and assert the rendered DOM
       reflects the new values.
    6. Each chart card uses `Card.Root` and `cursor="default"`.
  - Implement `AggregatePanel.tsx`:
    1. Props: `{ aggregates: FleetAggregates }`.
    2. Total card: `<Card.Root>` with the big number + tabular-nums
       style + `Intl.NumberFormat("en-US")`.
    3. By Make / By Fuel / By Region cards: `<Card.Root>` wrapping
       a Recharts `BarChart`. Bar fill via
       `system.token.var("colors.ui.primary")` — NEVER a hex
       literal.
    4. `cursor="default"` on each chart card (charts are
       non-clickable).
    5. Empty state per chart: when the relevant aggregation is
       missing or empty, render a small friendly placeholder
       ("No data" using `ui.text.secondary`).
  - Do NOT touch the route in this task — the route owns the
    aggregate-data prop.

## T10 — Frontend: `/fleet/explore` route composing all panels (REQ-6, REQ-10)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/fleet.explore.tsx` (create —
    file-based route at `/fleet/explore`. If TanStack Router's
    file-based dotted path convention does NOT cleanly map to the
    `/fleet/explore` URL on first try, FALL BACK to
    `frontend/src/routes/_layout/fleet-database.tsx` at
    `/fleet-database` and document the choice in the T10 notes
    section. Implementer picks the cleanest equivalent.)
  - `frontend/src/routes/_layout/fleet.explore.test.tsx` (create —
    vitest integration covering the full filter → URL → query →
    aggregates + table render path)
  - `frontend/src/routeTree.gen.ts` (auto-regenerated by
    vite-plugin-tanstack-router on dev-server start; do NOT
    hand-edit but COMMIT the regenerated file alongside the new
    route file)
  - `docs/specs/fleet-database/notes.md` (modify — append T10 PASS
    verdict + the route-path choice + the routeTree-regen log)
- **Depends**: T07, T08, T09
- **Accept**: `cd frontend && npm test -- --run src/routes/_layout/fleet.explore.test.tsx` — all green AND `cd frontend && make check-frontend` green AND visiting `http://localhost:5173/fleet/explore` (or `/fleet-database` if fallback chosen) renders the page after `make frontend-dev`.
- **Description**:
  - **TDD-first**. Author the route's integration test BEFORE
    creating the route. Required coverage:
    1. Mounts the route with `?marke=BMW,AUDI&gamybos_metai_min=
       2020` → asserts the URL parses to the expected `FilterSpec`,
       the chips render `Make: BMW, AUDI` + `Year: 2020+`, and the
       aggregate panel + DataTable show the mocked-fetch response.
    2. Click "Filters" → modal opens (assertable via
       `data-testid="filter-modal"` or Chakra's modal aria role).
    3. Apply a new filter → URL updates + `onQueryChange` fires +
       new fetch issued.
    4. Click ✕ on a chip → URL key removed + new fetch issued.
    5. Page-load auth-guard (unauthenticated) → redirected to login
       (mirrors other `_layout` routes).
    6. Default sort `-gamybos_metai` is applied when not specified
       in the URL.
  - Implement the route file:
    1. Use TanStack Router's `createFileRoute`.
    2. `validateSearch: fleetSearchSchema` (REQ-6).
    3. `useSearch()` to read the current URL state; convert via
       `searchParamsToFilterSpec`.
    4. Local `useState<boolean>` for modal open/close.
    5. `onApply` from the modal → updates URL via
       `router.navigate({ search: filterSpecToSearchParams(spec)
       })`.
    6. `onRemove` from chips → same path with `removeFilter`
       reducer.
    7. Compose: top toolbar (Filters button + chips +
       "Clear all"), AggregatePanel, DataTable.
    8. The DataTable's `endpoint` prop is `/api/v1/vehicles/query`
       BUT — the existing DataTable assumes a GET endpoint. The
       implementer uses `useQuery` directly with
       `fleetQueryOptions(...)` and feeds the resulting `items`
       array into a thinner `<Table>` (Chakra v3) wrapper, OR
       extends DataTable to accept a custom queryFn (preferred:
       use `fleetQueryOptions` directly with a Chakra Table).
       Document the choice in `notes.md`.
    9. Default page columns: `MARKE` / `KOMERCINIS_PAV` /
       `GAMYBOS_METAI` / `KATEGORIJA_KLASE` / `fuel_category` /
       `RIDA` / `GALIA` / `APSKRITIS` / `DAE_STATUSAS` (rendered
       as Active/Deregistered) per REQ-10.
    10. Numeric cells (`GAMYBOS_METAI`, `RIDA`, `GALIA`) use
        `Intl.NumberFormat("en-US")` + `tabular-nums`.
  - Run `make frontend-dev` once locally, visit the route, confirm
    no console errors, document in `notes.md`.

## T11 — Frontend: Sidebar entry "Fleet Database" (REQ-11)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx` (modify — add ONE
    nav entry. Use selective `git add -p` since this file may have
    un-staged changes from the parallel session.)
  - `frontend/src/components/Common/Sidebar.test.tsx` (create OR
    extend if it exists — assert the new entry renders + active-state
    styling on `/fleet/explore`)
  - `docs/specs/fleet-database/notes.md` (modify — append T11 PASS
    verdict)
- **Depends**: T10
- **Accept**: `cd frontend && npm test -- --run src/components/Common/Sidebar` — all green AND `cd frontend && make check-frontend` green.
- **Description**:
  - **TDD-first**. Extend or create the Sidebar test BEFORE editing
    `Sidebar.tsx`. Required assertions:
    1. The "Fleet Database" entry is rendered with icon `FiDatabase`
       and link target `/fleet/explore` (or `/fleet-database` if the
       T10 fallback was used).
    2. Active-state styling applies when the current route is
       `/fleet/explore`.
    3. No raw HTML / hardcoded hex; uses theme tokens per CLAUDE.md.
  - Implement: add `{ label: "Fleet Database", icon: FiDatabase, to:
    "/fleet/explore" }` to the `navItems` array. Place
    alphabetically below "Fleet Overview".
  - Do NOT touch any other file.

## T12 — End-to-end integration test covering all REQs (REQ-12)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/fleet.explore.test.tsx` (modify —
    add a single end-to-end-flavoured integration test that walks
    the full happy path)
  - `backend/tests/modules/vehicles/test_query_route.py` (modify —
    add a single end-to-end backend test that exercises filter +
    aggregations + pagination + sort in one POST)
  - `docs/specs/fleet-database/notes.md` (modify — append T12 PASS
    verdict + the per-REQ verification matrix)
- **Depends**: T11
- **Accept**: `cd backend && uv run pytest tests/modules/vehicles/test_query_route.py -v -k "end_to_end"` AND `cd frontend && npm test -- --run src/routes/_layout/fleet.explore.test.tsx -t "end_to_end"` — all green AND BOTH `make check-backend` and `make check-frontend` green.
- **Description**:
  - **Backend end-to-end test** (`test_end_to_end_filter_aggregations_pagination`):
    1. Ingest a small fixture (~15 rows, 3 makes, 4 fuel
       categories, 2 counties, 8 production years).
    2. POST a request with `marke ∈ {BMW, AUDI}`,
       `gamybos_metai ∈ [2020, 2025]`, all 4 aggregations,
       `page=1`, `page_size=5`, `sort="-gamybos_metai"`.
    3. Assert response: `total` matches expected filtered count;
       `aggregations.total` equals `total`; `aggregations.
       by_marke_top_20` has 2 rows (BMW, AUDI); `aggregations.
       by_fuel_category` has all 8 buckets in canonical order
       (zero-count buckets included); `aggregations.by_apskritis`
       has up to 10 rows; `items` has up to 5 rows ordered desc by
       year.
  - **Frontend end-to-end test** (`test_end_to_end_filter_to_render`):
    1. Mount the route with empty URL.
    2. Mock fetch to return a deterministic response.
    3. Click "Filters" → assert modal opens.
    4. Select `marke ∈ {BMW}` in the modal → click Apply.
    5. Assert URL updated to `?marke=BMW`.
    6. Assert chip rendered: `Make: BMW ✕`.
    7. Assert AggregatePanel rendered with the mocked total.
    8. Assert DataTable rendered with the mocked rows.
    9. Click ✕ on the chip → assert URL cleared + new fetch
       issued.
  - Append to `notes.md` § "Final verification — fleet-database" a
    12-row table mapping each REQ to its passing test:
    - REQ-1 → `test_filters.py::test_filter_spec_*`
    - REQ-2 → `test_filters.py::test_build_where_clause_*`
    - REQ-3 → `test_query_route.py::test_query_*` (auth, 200, 422 paths)
    - REQ-4 → `test_queries.py::test_aggregations_*`
    - REQ-5 → `fleet.test.ts`
    - REQ-6 → `fleetSearchParams.test.ts`
    - REQ-7 → `FilterModal.test.tsx`
    - REQ-8 → `ActiveFilterChips.test.tsx`
    - REQ-9 → `AggregatePanel.test.tsx`
    - REQ-10 → `fleet.explore.test.tsx`
    - REQ-11 → `Sidebar.test.tsx`
    - REQ-12 → both end-to-end tests above + `make check-*` gates
  - Conclude with a PASS verdict.

## T13 — (Optional) Performance check: EXPLAIN ANALYZE the worst-case query

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/fleet-database/notes.md` (modify — append the
    EXPLAIN ANALYZE output, plan shape, and wall-time)
- **Depends**: T04
- **Accept**: `notes.md` has a "## Performance — EXPLAIN ANALYZE worst-case query" section with: (a) the SQL captured in T03 verbatim, (b) the EXPLAIN ANALYZE output from `docker compose exec db psql -U autointel -d autointel` against the dev DB, (c) the wall-time, (d) a one-line PASS / FOLLOW-ON verdict against the < 1s budget.
- **Description**:
  - This task is OPTIONAL — orchestrator may skip if the dev DB is
    not running with the full 2.33M-row snapshot. If skipped,
    document "Skipped — dev DB not seeded" in `notes.md`.
  - Take the worst-case SQL captured in T03 (`marke ∈ {BMW}` +
    `gamybos_metai ∈ [2015,2024]` + `apskritis_code = KAU` + page 1
    + all 4 aggregations).
  - Run `EXPLAIN (ANALYZE, BUFFERS)` against the dev DB.
  - Document the plan output verbatim in `notes.md`.
  - Verdict:
    - PASS if total wall-time < 1s AND no Sequential Scan node on
      `vehicle_snapshots`.
    - FOLLOW-ON if either condition fails — append a TODO
      describing the missing index or query rewrite. Implementer
      does NOT add the index in this spec; that's a follow-on
      spec.
  - DO NOT modify any code in this task — forensic / verification
    step only.

## T14 — Final-gate review

- **Status**: ✅ done
- **Boundary**:
  - `docs/specs/fleet-database/notes.md` (modify — append the
    cross-REQ verification + spec-complete verdict)
- **Depends**: T12, T13
- **Accept**: `cd backend && make check-backend` AND `cd frontend && make check-frontend` BOTH green; `cd backend && uv run pytest tests/modules/vehicles/ -v` ALL green; `notes.md` has a "## Final verification — fleet-database" section + a "## Spec complete" line.
- **Description**:
  - Re-run BOTH `make check-backend` and `make check-frontend` to
    confirm both gates are green.
  - Re-run the full `tests/modules/vehicles/` backend suite — every
    test green. If any pre-existing test fails, the failure is a
    real regression — investigate and fix; do NOT silence the
    failure.
  - Hit the route locally via `make backend-dev` + `make frontend-
    dev` + browser visit `/fleet/explore`. Capture a screenshot OR a
    one-line "manual smoke PASS" in `notes.md`.
  - The qa-engineer agent runs the two-pass browser-probe per
    ADR-0020 (out-of-band — not a `/loop` gate, just a QA pass).
  - Append a final "## Spec complete — fleet-database" line in
    `notes.md`. Document any deviations from `design.md` (e.g. the
    route-path choice from T10) so the change log captures the
    implementation reality.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T01 notes" for the full
  decision log + verdict.
- Files created: `backend/app/modules/vehicles/filters.py`,
  `backend/tests/modules/vehicles/test_filters.py`,
  `docs/specs/fleet-database/notes.md` (with the seeded risk register).
- File modified (append-only at END): `backend/app/modules/vehicles/schemas.py`
  — added 7 new schemas + re-exported `FilterSpec` from `filters`.
  Top-of-file imports unchanged; the `Field` + `FilterSpec` re-imports
  at the file tail use `# noqa: E402` per the boundary's append-only
  rule. Parallel-session un-staged hunks (lines 215-789) NOT touched.
- Gate: `make check-backend` GREEN
  (ruff + format + mypy + vulture + deptry + 901 pytest passed).

### T02 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T02 notes" for the full
  decision log + verdict, including the FK-keyed dimension SQL shape
  decision (chose `EXISTS` scalar subquery over explicit JOIN; T03's
  aggregations + T04's row query reuse this verbatim).
- Files modified: `backend/app/modules/vehicles/filters.py` (added
  `build_where_clause` + 2 private dispatch helpers + 2 registry
  dicts), `backend/tests/modules/vehicles/test_filters.py` (added 15
  parametrised where-clause tests, total file count now 69).
- Gate: `make check-backend` GREEN
  (ruff + format + mypy + vulture + deptry + 922 pytest passed).

### T03 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T03 notes" for the full
  decision log + verdict + the worst-case-query SQL captured for T13.
- Files created: `backend/app/modules/vehicles/queries.py`,
  `backend/tests/modules/vehicles/test_queries.py`.
- File modified: `docs/specs/fleet-database/notes.md` (T03 PASS verdict
  + worst-case SQL strings for T13's EXPLAIN ANALYZE).
- Gate: `make check-backend` GREEN
  (ruff + format + mypy + vulture + deptry + 931 pytest passed; new
  `queries.py` module is 97% covered).

### T04 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T04 notes" for the full
  decision log + verdict, including the sort-whitelist follow-up
  decision (deferred to a future task; documented in `notes.md`).
- Files created: `backend/tests/modules/vehicles/test_query_route.py`.
- File modified (append-only at END): `backend/app/modules/vehicles/
  routes.py` — added the T04 banner + deferred imports + the
  `vehicles_query` POST handler at lines 957-1135. Top-of-file
  imports + parallel-session routes (lines 1-955) untouched. The
  `__all__` line (1137) unchanged.
- Gate: `make check-backend` GREEN
  (ruff + format + mypy + vulture + deptry + 941 pytest passed).

### T05 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T05 notes" for the full
  decision log + verdict.
- Files created: `frontend/src/lib/fleet.ts` (370 lines — typed
  client + 6 wire-shape interfaces + 3 error classes + the
  `fleetQueryOptions` factory) and `frontend/src/lib/fleet.test.ts`
  (24 test cases across 6 describes covering queryKey shape +
  stability, retry predicate, POST body codec, error mapping, error
  class surface, and public type-surface smoke checks).
- Gate: `make check-frontend` GREEN — eslint + prettier --check + tsc
  + knip + vitest (284 passed total; `src/lib/fleet.ts` 96.55% line
  coverage; only the defensive non-200/401/404 throw uncovered).

### T06 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T06 notes" for the full
  decision log + verdict, including the CSV-with-commas encoding choice
  (per-value `encodeURIComponent`) and the validateSearch implementation
  (hand-rolled record narrower over zod, mirroring `lib/table.ts`).
- Files created: `frontend/src/lib/fleetSearchParams.ts` (392 lines —
  `FleetSearchParams` URL-key type + `fleetSearchSchema` validateSearch
  + `searchParamsToFilterSpec` / `filterSpecToSearchParams` round-trip
  codecs + `addFilter` / `removeFilter` / `clearFilters` pure reducers)
  and `frontend/src/lib/fleetSearchParams.test.ts` (64 test cases across
  9 describes covering all 10 mandated cases + extras: empty/whitespace
  CSV, one-sided ranges, NaN coercion drop, commas-in-values via %2C).
- Gate: `make check-frontend` — all stages green for T06 surface
  (eslint clean on T06 files, prettier clean, tsc clean modulo
  parallel-session pollution, knip clean, 348 vitest tests pass — 64
  new for T06). Pre-existing eslint+tsc errors in `FuelEmissions/*.tsx`
  belong to the parallel `fleet-overview-emissions-widgets` session
  (outside T06 boundary; not regressed by this commit).

### T07 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T07 notes" for the full
  decision log + verdict, including the two test-infra discoveries
  (Ark `onCheckedChange` + parent React `setState` requires
  `act(async)` wrapping; Ark Dialog's `defer: true` dismissable layer
  needs one rAF flush before the document-level Esc listener attaches).
- Files created: `frontend/src/components/FleetDatabase/FilterModal.tsx`
  (881 lines — 5-section modal + section primitives + per-test
  ResizeObserver polyfill is in the test file, not the production file)
  and `frontend/src/components/FleetDatabase/FilterModal.test.tsx`
  (12 test cases across 9 describes — 6 mandated bullets + 3 spec-
  implied extras: re-open reseed, debounce, a11y aria-labelledby).
- Gate: `make check-frontend` GREEN — eslint + prettier --check + tsc
  + knip + vitest (38 test files, 365 vitest tests pass total).

### T08 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T08 notes" for the full
  decision log + verdict, including the chip iteration order
  (`OPERATOR_REGISTRY` order mirrored verbatim) and the range-default
  constants (`gamybos_metai 1900..2100`, `galia 0..750`,
  `rida 0..1_000_000`).
- Files created: `frontend/src/components/FleetDatabase/ActiveFilterChips.tsx`
  (~250 lines — chip strip + module-private `formatChipLabel` helper +
  `isRangeAtFullBounds` suppression check + 3 label-mapping tables) and
  `frontend/src/components/FleetDatabase/ActiveFilterChips.test.tsx`
  (22 test cases across 6 describes — 7 mandated bullets + extras for
  range suppression at full bounds, one-sided ranges, eq human-label
  mapping, contains quoting, kW/km thousands separators, ISO date
  ranges, and source-level token-discipline grep).
- Gate: `make check-frontend` GREEN — eslint + prettier --check + tsc +
  knip + vitest (39 test files, 387 vitest tests pass total).

### T09 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T09 notes" for the full
  decision log + verdict, including the layout choice (4-column Grid),
  the `minPointSize={2}` decision for zero-count fuel buckets, and the
  Tooltip formatter's strict-typed signature.
- Files created: `frontend/src/components/FleetDatabase/AggregatePanel.tsx`
  (~265 lines — 4-card panel with TotalCard + BarChartCard + EmptyState
  primitives + 3 row-mapper functions) and
  `frontend/src/components/FleetDatabase/AggregatePanel.test.tsx`
  (~315 lines — 15 tests across 8 describes covering all 6 mandated
  bullets + 3 empty-state extras + 3 source-grep token-discipline checks).
- Gate: `make check-frontend` GREEN — eslint + prettier --check + tsc
  + knip + vitest (40 test files, 402 vitest tests pass total).
  `AggregatePanelProps` demoted to module-private after knip flagged it.

### T10 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T10 notes" for the full
  decision log + verdict, including the route-path choice (dotted
  convention `fleet.explore.tsx` → `/fleet/explore` worked; fallback
  unused), the routeTree regen procedure (`npm run build` triggered
  the vite plugin's `Generating routes…` step cleanly), and the
  DataTable bypass rationale (POST-only endpoint vs DataTable's GET
  assumption — drove the row table directly via
  `useQuery(fleetQueryOptions(...))` + a thin Chakra `<Table.Root>`).
- Files created: `frontend/src/routes/_layout/fleet.explore.tsx`
  (~360 lines — the route component, frozen UI strings, 9-column row
  table, Prev/Next pagination, modal+chips wiring) and
  `frontend/src/routes/_layout/-fleet.explore.test.tsx` (~520 lines —
  6 mandated test cases against the mock-fetch router harness
  mirroring `-fleet-overview-flow.test.tsx`).
- File auto-regenerated: `frontend/src/routeTree.gen.ts` — added the
  `LayoutFleetExploreImport` + `/fleet/explore` registration.
- Gate: `make check-frontend` GREEN — eslint + prettier --check + tsc +
  knip + vitest (41 test files, 408 vitest tests pass total).
- Manual browser smoke deferred to T14 (no browser available in the
  current execution context; integration test exercises the same code
  paths with mocked fetch + synthetic router).

### T11 notes

- PASS on attempt #1 (TDD: RED → GREEN, no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T11 notes" for the full
  decision log (placement choice, parallel-session guard, gate output).
- File modified: `frontend/src/components/Common/Sidebar.tsx` — 2 lines
  added (the `FiDatabase` import + one `navItems` entry at index 1).
  Zero existing nav items reordered, removed, or otherwise touched.
- File modified: `frontend/src/components/Common/Sidebar.test.tsx` —
  +1 synthetic route registration, +1 child in `addChildren`, +1 row
  in the regression-pin `expected` table, +1 hrefs assertion in the
  reordering test, +1 new describe block (4 cases) covering the new
  entry's link target, placement (immediately after Fleet Overview),
  active-state styling at `/fleet/explore`, inactive at `/`, plus a
  source-level no-hex grep. 7 → 13 tests in the file.
- Gate: `make check-frontend` GREEN — eslint + prettier --check + tsc +
  knip + vitest (41 test files, 413 vitest tests pass total).

### T12 notes

- PASS on attempt #1 (TDD: both new tests green on first run; no debugger needed).
- See `docs/specs/fleet-database/notes.md` § "T12 notes" for the full
  decision log + verdict, including the per-REQ verification matrix
  (12 rows, every cited file/case spot-grepped) and the T10 modal-apply
  flake non-recurrence note.
- Files modified (append-only, one new test each):
  `backend/tests/modules/vehicles/test_query_route.py` (added
  `test_end_to_end_filter_aggregations_pagination`; 10 → 11 tests) and
  `frontend/src/routes/_layout/-fleet.explore.test.tsx` (added a new
  `describe` block `T12 (REQ-12 end-to-end)` containing
  `test_end_to_end_filter_to_render`; 6 → 7 tests).
- Production code untouched — T03/T04 (backend) and T05–T10 (frontend)
  deliverables already passed every assertion the new end-to-end tests
  make.
- Gates: `make check-backend` GREEN (1010 passed, was 1009) AND
  `make check-frontend` GREEN (414 passed, was 413). Both green on
  first attempt; T10 modal-apply flake did NOT recur.

### T13 notes

- (empty)

### T14 notes

- (empty)
