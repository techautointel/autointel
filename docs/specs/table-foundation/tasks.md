# Tasks: Table Foundation

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **HUMAN-GATED** markers mean the agent MUST NOT run the referenced command — propose the change, surface to orchestrator, wait for human confirmation.

All accept commands run from the repo root unless noted. Backend test runner: `cd backend && uv run pytest <path>`. Frontend test runner: `cd frontend && npx vitest run <path>`.

The three placeholder strings — `"Loading table data"`, `"Failed to load data."`, `"No results."` — are spec-frozen (REQ-10). Implementers MUST write them byte-exact; the integration test (T07) greps these literals.

---

## T01 — Backend: `Page[T]` + `TableQuery` + `paginate_query` (REQ-1, REQ-2, REQ-3)

- **Status**: ✅ done (2026-04-25 — 19 tests green; `make check-backend` green; 291 passed full suite, no regressions)
- **Boundary**:
  - `backend/app/core/pagination.py`
  - `backend/tests/core/test_pagination.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest tests/core/test_pagination.py -v` — green; covers Page[T] envelope round-trip, TableQuery defaults / bounds / single-column-sort invariant, whitelist 422 cases for sort + filter, paginate_query LIMIT / OFFSET / ORDER BY / WHERE generation.
- **Description**:
  - **TDD first** — write `test_pagination.py` BEFORE any source file. The test must fail-to-import on the first run; that's the marker that we wrote the test before the code. Cover at minimum:
    1. **REQ-2 envelope**: `Page[dict[str, Any]](items=[{"a": 1}], total=1, page=1, page_size=25).model_dump()` round-trips through JSON to the four-key shape; assert keys exactly `{"items", "total", "page", "page_size"}` and that the parameterised `Page[ConcreteRow]` works (Pydantic v2 generic syntax).
    2. **REQ-2 empty**: `Page[Any](items=[], total=0, page=1, page_size=25)` serializes; never `null`, never 204.
    3. **REQ-1 defaults**: `TableQuery()` → `page=1`, `page_size=25`, `sort=None`, `search=None`, `filters={}`.
    4. **REQ-1 bounds — page**: `page=0` raises ValidationError; `page=-1` raises.
    5. **REQ-1 bounds — page_size**: `page_size=0` raises; `page_size=101` raises.
    6. **REQ-1 single-column sort**: building a `TableQuery` (or invoking the dependency) with `sort="a,b"` raises 422 referencing the `sort` field.
    7. **REQ-3 unknown sort column**: invoke the FastAPI dependency factory `table_query(allowed_sort_columns={"name"}, allowed_filter_columns={"region"})` against a `TestClient` mounted on a tiny ad-hoc app fixture; request `?sort=brand` → 422 with `detail` naming `brand`.
    8. **REQ-3 unknown filter column**: same harness; request `?filter[country]=lt` → 422 with `detail` naming `country`.
    9. **REQ-3 descending sort allowed**: `?sort=-name` against a whitelist of `{"name"}` → 200; the parsed `TableQuery.sort == "-name"`.
    10. **REQ-1 filter parsing**: `?filter[region]=Vilnius&filter[brand]=BMW` against a whitelist of both → `TableQuery.filters == {"region": "Vilnius", "brand": "BMW"}`.
    11. **paginate_query helper**: build a `select(literal_column("id"))` , call `paginate_query(stmt, TableQuery(page=2, page_size=10, sort="-name", filters={"region": "Vilnius"}), sortable={"name"}, filterable={"region"})`; assert the compiled SQL string contains `LIMIT 10`, `OFFSET 10`, `ORDER BY name DESC`, and a WHERE clause referencing `region`. Compile via `stmt.compile(compile_kwargs={"literal_binds": True})`.
  - Implement `backend/app/core/pagination.py`:
    - `Page(BaseModel, Generic[T])` — Pydantic v2 generic with `items: list[T]`, `total: int = Field(ge=0)`, `page: int = Field(ge=1)`, `page_size: int = Field(ge=1, le=100)`.
    - `TableQuery(BaseModel)` — fields per the design.md data-model section. `field_validator("sort")` rejects values containing `,`.
    - `def table_query(*, allowed_sort_columns: set[str], allowed_filter_columns: set[str]) -> Callable[..., TableQuery]` — returns a dependency callable that accepts FastAPI's `Request`, parses `request.query_params.multi_items()` for `filter[<col>]` keys, validates against the whitelists, and raises `HTTPException(status_code=422, detail=...)` on violations.
    - `def paginate_query(stmt: Select, query: TableQuery, *, sortable: set[str], filterable: set[str]) -> Select` — applies `WHERE` clauses for each whitelisted filter, `ORDER BY` for the whitelisted sort column (asc/desc), `LIMIT page_size`, `OFFSET (page - 1) * page_size`.
  - Use `from __future__ import annotations` and follow the import-discipline pattern from `app.modules.settings.routes` (no DB / network side effects at import time).
  - Run `cd backend && make check-backend` from the repo root; gate must be green (ruff + ruff format --check + mypy + vulture + deptry + pytest).
  - Do NOT modify `app.api.main` or any router include site. Do NOT add a new module under `app.modules/` — pagination is cross-cutting per ADR-0003.
  - Do NOT touch any frontend file in this task.

## T02 — HUMAN-GATED: add `@tanstack/react-table` to `package.json`

- **Status**: ✅ done (2026-04-25 — human ran `npm install`; `@tanstack/react-table@^8.21.3` present in `frontend/package.json` dependencies; node_modules verified at v8.21.3)
- **Boundary**:
  - `frontend/package.json`
  - `frontend/package-lock.json` (regenerated by `npm install`; the agent does NOT run install)
- **Depends**: —
- **Accept**: `frontend/package.json` contains `"@tanstack/react-table": "^8.x.y"` under `"dependencies"` (the implementer pins the most recent stable `^8.*` major as of the task date). The human operator runs `cd frontend && npm install` to materialize the lockfile. After install, `cd frontend && node -e "console.log(require('@tanstack/react-table/package.json').version)"` prints a `8.*` version string and `cd frontend && npm test -- --run` continues to pass with no new failures.
- **Description**:
  - **HUMAN-GATED** per CLAUDE.md (`dependency additions/upgrades in package.json`). The implementer MUST NOT run `npm install`.
  - Open `frontend/package.json`. Add a single new entry to `"dependencies"` (alphabetically sorted next to other `@tanstack/*` packages):
    ```json
    "@tanstack/react-table": "^8.x.y"
    ```
    where `8.x.y` is the most recent stable `8.*` version on npm at the time of the task. The implementer looks this up (e.g. via `npm view @tanstack/react-table dist-tags.latest`) but does NOT execute install.
  - Surface to the orchestrator the line: `HUMAN: T02 — cd frontend && npm install (dependency add: @tanstack/react-table ^8.x.y)`.
  - Once the human confirms `npm install` has been run and `package-lock.json` is updated, the orchestrator may flip this task to ✅. The agent never flips it autonomously.
  - Do NOT modify any other dependency, devDependency, or script in `package.json`. Do NOT touch any source file in this task.
  - Rationale: the spec REQ-5 acceptance + design.md call this out explicitly; the package-add is the one human gate this spec carries.

## T03 — Frontend `lib/table.ts`: types + URL codec + queryOptions factory (REQ-11 wiring + REQ-5 transport)

- **Status**: ✅ done (2026-04-25 — 18 tests green; `make check-frontend` green from repo root; full suite 74 passed (baseline 56 → 56 + 18 new), zero regressions)
- **Boundary**:
  - `frontend/src/lib/table.ts`
  - `frontend/src/lib/table.test.ts`
- **Depends**: T01
- **Accept**: `cd frontend && npx vitest run src/lib/table.test.ts` — green; AND `cd frontend && npx tsc --noEmit` clean.
- **Description**:
  - **TDD first** — write `lib/table.test.ts` before `table.ts`. Cover at minimum:
    1. `PAGE_SIZE === 25`.
    2. `tableQueryFromSearch({})` → `{ page: 1, pageSize: 25, sort: undefined, search: undefined, filters: {} }` (defaults).
    3. `tableQueryFromSearch({ page: 3, sort: "-name", search: "BMW", filter_region: "Vilnius" })` → `{ page: 3, pageSize: 25, sort: "-name", search: "BMW", filters: { region: "Vilnius" } }`.
    4. `searchFromTableQuery({ page: 3, pageSize: 25, sort: "-name", search: "BMW", filters: { region: "Vilnius", brand: "BMW" } })` → `{ page: 3, sort: "-name", search: "BMW", filter_region: "Vilnius", filter_brand: "BMW" }`. `pageSize` is NOT emitted (it's fixed; URL stays clean).
    5. **Round-trip**: `searchFromTableQuery(tableQueryFromSearch(s)) === s` for any normalised `s` with present values.
    6. `dataTableQueryOptions({ endpoint: "/api/v1/vehicles", query: { page: 2, pageSize: 25, search: "BMW", filters: { region: "Vilnius" }, sort: "-name" }, queryKey: ["vehicles"] })` returns a queryOptions object whose `queryFn` calls `fetch(url, { credentials: "include", headers: { Accept: "application/json" } })` exactly once. Mock fetch via `vi.spyOn(global, "fetch")` and assert the URL string equals `/api/v1/vehicles?page=2&page_size=25&sort=-name&search=BMW&filter[region]=Vilnius` (the wire form — `filter[<col>]` with brackets, NOT `filter_<col>`).
    7. Empty `search` (empty string OR undefined) is OMITTED from the URL.
    8. Empty `filters` object emits zero `filter[...]` params.
    9. Multiple filters compose: `filters: { region: "Vilnius", brand: "BMW" }` → URL contains both `filter[region]=Vilnius` AND `filter[brand]=BMW`.
    10. `queryFn` throws `TableUnauthorizedError` on 401.
    11. `queryFn` throws `TableNetworkError` on a rejected `fetch` promise.
    12. `tableSearchSchema(filterableColumns)` returns a function suitable for TanStack Router's `validateSearch` — invoking it with an arbitrary record narrows to the typed `TableSearch` shape (smoke test: invocation returns the input shape unchanged for known keys; ignores or strips unknown keys).
  - Implement `lib/table.ts` exporting:
    - `PAGE_SIZE = 25 as const`.
    - `TableQuery`, `Page<TRow>`, `TableSearch` types per design.md.
    - `tableQueryFromSearch(search: TableSearch): TableQuery` — `filter_<col>` → `filters[<col>]`; defaults `page=1`, `pageSize=25`.
    - `searchFromTableQuery(query: TableQuery): TableSearch` — `filters[<col>]` → `filter_<col>`; omits `pageSize` (fixed).
    - `dataTableQueryOptions<TRow>({ endpoint, query, queryKey })` — returns `queryOptions<Page<TRow>, Error>({ queryKey, queryFn: () => fetchPage<TRow>(endpoint, query) })` mirroring `lib/settings.ts` structure.
    - `tableSearchSchema(filterableColumns: readonly string[])` — returns a `validateSearch` function for TanStack Router routes.
    - `TableUnauthorizedError = AuthUnauthorizedError` re-export (shared 401 token, mirrors `lib/settings.ts` pattern).
    - `class TableNetworkError extends AuthNetworkError {}` mirroring `SettingsNetworkError`.
  - Use `from "./auth"` to re-export the shared 401 + network error classes.
  - Run `cd frontend && make check-frontend` from the repo root; gate must be green (eslint + prettier --check + tsc + knip + vitest).
  - Do NOT touch any component, route, or hook file in this task. Do NOT import `@tanstack/react-table` here (this lib is transport / URL-codec only).

## T04 — Frontend `useDebouncedValue` hook (REQ-8 + REQ-9 substrate)

- **Status**: ✅ done (2026-04-25 — code complete & all 4 tests green; baseline-tsc blocker resolved by orchestrator: `global` → `globalThis` in lib/auth.test.ts + lib/settings.test.ts, `process.env.NODE_ENV === "production"` → `import.meta.env.PROD` in routes/__root.tsx, added src/vite-env.d.ts for Vite client types, added `@tanstack/react-table` to knip ignoreDependencies window until T05 imports it; full `make check-frontend` now green with 56 passing tests)
- **Boundary**:
  - `frontend/src/hooks/useDebouncedValue.ts`
  - `frontend/src/hooks/useDebouncedValue.test.ts`
- **Depends**: —
- **Accept**: `cd frontend && npx vitest run src/hooks/useDebouncedValue.test.ts` — green; AND `cd frontend && npx tsc --noEmit` clean.
- **Description**:
  - **TDD first** — write `useDebouncedValue.test.ts` before the hook. Cover at minimum:
    1. Initial value is returned synchronously on first render.
    2. With `vi.useFakeTimers()`: rerender three times with values `"a"`, `"ab"`, `"abc"` within the debounce window (300ms); advance timers by 300ms; the returned value equals `"abc"` (last value wins).
    3. Single-update case: rerender once with `"foo"`; advance 299ms → still old value; advance one more ms → new value.
    4. Cleanup: unmounting before the timer fires does NOT throw; `vi.useFakeTimers()` then `act(() => vi.runAllTimers())` produces no warnings.
  - Implement `frontend/src/hooks/useDebouncedValue.ts`:
    ```ts
    import { useEffect, useState } from "react"
    export function useDebouncedValue<T>(value: T, delayMs: number): T {
      const [debounced, setDebounced] = useState(value)
      useEffect(() => {
        const id = setTimeout(() => setDebounced(value), delayMs)
        return () => clearTimeout(id)
      }, [value, delayMs])
      return debounced
    }
    ```
  - Run `cd frontend && make check-frontend`; gate green.
  - Do NOT touch any component or route in this task. The hook is consumed by T05; this task ships it standalone with its own tests.

## T05 — Frontend `<DataTable>` primitive (REQ-5, REQ-6, REQ-7, REQ-8, REQ-9, REQ-10)

- **Status**: ✅ done (2026-04-25 — 13 tests green; full vitest suite 87 passing; `make check-frontend` green from repo root; three frozen literals byte-exact)
- **Boundary**:
  - `frontend/src/components/DataTable/DataTable.tsx`
  - `frontend/src/components/DataTable/index.ts`
  - `frontend/src/components/DataTable/DataTable.test.tsx`
- **Depends**: T02 (dep added by human), T03 (lib/table), T04 (debounce hook)
- **Accept**: `cd frontend && npx vitest run src/components/DataTable/DataTable.test.tsx` — green; AND `cd frontend && npx tsc --noEmit` clean; AND `cd frontend && make check-frontend` from repo root green.
- **Description**:
  - **TDD first** — write `DataTable.test.tsx` BEFORE the component file. Use `renderWithProviders` (`@/test/renderWithProviders`) and `vi.spyOn(global, "fetch")` for transport mocking. Cover at minimum:
    1. **REQ-5 mount**: render `<DataTable<TRow> columns={...} queryKey={...} endpoint="/api/v1/things" initialState={{ page: 1 }} />` with a mocked fetch returning a fixture `Page<TRow>` (3 rows). After awaiting the query, all three rows render in `Table.Body`. Column headers render in `Table.Header` via `Table.ColumnHeader`. The DataTable file uses Chakra v3 `Table.*` namespace components (mirror the `Card.*` usage in `routes/_layout/index.tsx`).
    2. **REQ-10 loading state**: while `isFetching && !data`, assert `getByLabelText("Loading table data")` is in the document (Chakra `<Spinner aria-label="Loading table data" />`).
    3. **REQ-10 empty state**: mock fetch to return `{ items: [], total: 0, page: 1, page_size: 25 }`; assert `getByText("No results.")` is in the document and Table.Body renders no row elements.
    4. **REQ-10 error state**: mock fetch to reject with a `TableNetworkError`; assert `getByText("Failed to load data.")` is in the document AND `getByRole("button", { name: /retry/i })` is keyboard-focusable; clicking it triggers a refetch (assert spy call count increments).
    5. **REQ-7 sort toggle**: render with two columns, both `enableSorting: true`; mock fetch (200 with rows). Click the first column's header. Assert the next fetch URL contains `sort=col1`. Click again → `sort=-col1`. Click third time → no `sort=` param. Click the second column's header → next fetch contains `sort=col2` AND does NOT contain `col1` (single-column invariant).
    6. **REQ-7 non-sortable**: declare a column with `enableSorting: false`. Click its header. Assert no new fetch is issued.
    7. **REQ-6 paginate**: render with a fixture `Page` whose `total=100`. Click the "Next" button. Assert next fetch URL contains `page=2&page_size=25` and the prior `sort` / `search` / `filter` params are preserved unchanged.
    8. **REQ-6 disable while fetching**: assert pagination buttons render with `aria-disabled="true"` (or `disabled`) while the underlying react-query state is `isFetching === true`.
    9. **REQ-8 search debounce**: type three characters into the search input within 300ms (use `vi.useFakeTimers()` + `userEvent.type` advanced via timers); assert exactly ONE additional fetch is issued, and its URL contains `search=<final-value>`.
    10. **REQ-9 filter row presence**: render with one column having `meta: { filterable: true }` and one without. Assert a filter row is present (exactly one input visible) AND that the non-filterable column renders an empty cell in the filter row. Render with all columns having `meta.filterable === false / undefined` → no filter row at all.
    11. **REQ-9 filter input wire**: type `"Vilnius"` into the filterable column's input; advance debounce timers; assert the next fetch URL contains `filter[region]=Vilnius`. Clear the input → next fetch URL does NOT contain `filter[region]`.
    12. **REQ-5 type compile**: the test file imports `DataTable` and `DataTableProps<TRow>` from `@/components/DataTable`; running `tsc --noEmit` is clean (the gate enforces this).
  - Implement `DataTable.tsx`:
    - Use `createColumnHelper<TRow>()` and `useReactTable({ data, columns, getCoreRowModel, manualPagination: true, manualSorting: true, manualFiltering: true })` from `@tanstack/react-table` v8.
    - Render via Chakra v3 `Table.Root` / `Table.Header` / `Table.Body` / `Table.Row` / `Table.ColumnHeader` / `Table.Cell` (mirror the namespace pattern in `routes/_layout/index.tsx`'s `Card.*` usage).
    - Search box: uncontrolled `<input type="search" aria-label="Search" defaultValue={initialSearch} ref={searchRef} />`; on `onChange`, push the value into a debounced state via `useDebouncedValue` (T04); when the debounced value changes, push it into the table-query state and trigger a refetch.
    - Filter row: rendered ONLY if at least one column has `meta: { filterable: true }`. One Chakra `Table.Row` directly below the header, with one `Table.Cell` per column; filterable columns render an `<input>` (uncontrolled + ref + debounced); non-filterable columns render an empty cell.
    - Sort: clicking a sortable column header advances state through `asc → desc → none`; non-sortable columns do not register a click handler.
    - Pagination controls: Prev / Next buttons + a page indicator (e.g. `Page X of N`). Both buttons honor `aria-disabled={isFetching || atBoundary}`; click handlers no-op when disabled.
    - Loading: when `query.isLoading`, render `<Spinner aria-label="Loading table data" />` centered in the table body region (e.g. inside a Chakra `Table.Cell colSpan={columns.length}`).
    - Error: when `query.isError`, render `<Text>Failed to load data.</Text>` + a Chakra `<Button>Retry</Button>` whose `onClick` calls `query.refetch()`. The literal string `"Failed to load data."` is byte-exact.
    - Empty: when `query.data?.items.length === 0`, render `<Text>No results.</Text>`. The literal string `"No results."` is byte-exact.
    - URL-state sync (REQ-11): the component reads its initial `TableQuery` from props (the *route* file is responsible for wiring `useSearch` + `validateSearch` from `lib/table.ts`; the `<DataTable>` itself is router-agnostic in v1 to keep tests simple — REQ-11's URL → state path is exercised in T07's harness, not here). State changes call an optional `onQueryChange?: (q: TableQuery) => void` callback so consumers can push the new query into the URL via `router.navigate({ search })`. This keeps `<DataTable>` independent of TanStack Router context inside the unit test, and the integration test (T07) supplies the bridge.
  - Implement `index.ts` as a barrel: `export { DataTable } from "./DataTable"; export type { DataTableProps, ... } from "./DataTable"`.
  - Run `cd frontend && make check-frontend`; gate green.
  - Do NOT touch any route file. Do NOT import or modify the generated client at `frontend/src/client/`.

## T06 — Frontend integration test: end-to-end DataTable flow (REQ-11, REQ-12, REQ-13)

- **Status**: ✅ done (2026-04-25 — 2 tests green; full vitest suite 89 passing (baseline 87 + 2 new); `make check-frontend` green from repo root; flow-test wall-time ~1.7s)
- **Boundary**:
  - `frontend/src/components/DataTable/DataTable.flow.test.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npx vitest run src/components/DataTable/DataTable.flow.test.tsx` — green; runs in under 5 seconds; the test file contains assertions on `mock.calls[i][0]` URL strings for each of the four axes (sort, filter, search, paginate).
- **Description**:
  - **TDD first** — write the test file. This task is test-only (no production code). The test mounts `<DataTable>` inside a TanStack Router memory harness so REQ-11 (URL-state round-trip) is exercised end-to-end.
  - Test harness pattern: mirror `frontend/src/routes/_layout/-settings-flow.test.tsx`. Build a `createMemoryHistory({ initialEntries: ["/things?page=2&sort=-name&search=BMW&filter_region=Vilnius"] })`-backed router with a single synthetic route at `/things` that:
    1. Declares `validateSearch: tableSearchSchema(["region", "brand"])` (from `lib/table.ts`).
    2. Renders `<DataTable<TRow> columns={...} endpoint="/api/v1/things" queryKey={["things"]} initialState={tableQueryFromSearch(useSearch())} onQueryChange={(q) => router.navigate({ search: searchFromTableQuery(q) })} />`.
  - Use `vi.spyOn(global, "fetch")` to mock; queue typed `Page<TRow>` responses per the AUTH-1 / settings-foundation pattern.
  - Walk:
    1. **Initial mount (REQ-11)**: assert exactly ONE fetch fires on mount with URL `/api/v1/things?page=2&page_size=25&sort=-name&search=BMW&filter[region]=Vilnius` — confirming URL → state → wire translation works for all four axes simultaneously.
    2. **Sort axis (REQ-7)**: click a different column's header (`brand`); assert next fetch URL contains `sort=brand` and does NOT contain `sort=-name`.
    3. **Filter axis (REQ-9)**: type `"BMW"` into the brand filter input; advance debounce timers (`vi.advanceTimersByTime(300)`); assert next fetch URL contains `filter[brand]=BMW` AND `filter[region]=Vilnius`.
    4. **Search axis (REQ-8)**: clear the search input (or type new chars); advance timers; assert next fetch URL has the new (or empty) `search` param.
    5. **Pagination axis (REQ-6)**: click "Next"; assert next fetch URL contains `page=3` and the other axes are preserved.
    6. **URL writeback (REQ-11)**: after each interaction, assert `router.history.location.search` reflects the new URL state (e.g. `page=3&sort=brand&search=...&filter_brand=BMW&filter_region=Vilnius`).
  - Each axis transition is asserted via `fetchSpy.mock.calls[i][0]` URL inspection (string match or `URL` parsing — implementer picks).
  - All mocked responses are typed as `Page<TRow>` to keep the contract honest at compile time (per REQ-13 acceptance).
  - Run `cd frontend && make check-frontend`; gate green.
  - Do NOT modify `DataTable.tsx`, `lib/table.ts`, or any other source file from this test. If a finding requires source changes, ESCALATE to the orchestrator — this task is the final gate, not a free-form refactor pass.

## T07 — Cross-REQ summary check + final gate (REQ-1 through REQ-13)

- **Status**: ✅ done (2026-04-25 — all four sub-criteria green: 4 frontend test files (37 tests) + backend pagination (19 tests) green; `make check-backend` exit 0 (291 passed, 94% coverage); `make check-frontend` exit 0 (94.76% statements); three frozen literals byte-exact at DataTable.tsx:306,315,328; `@tanstack/react-table@^8.21.3` pinned; `backend/app/core/pagination.py` exists, no `app/modules/table*` directory)
- **Boundary**:
  - `docs/specs/table-foundation/notes.md`
- **Depends**: T01, T02, T03, T04, T05, T06
- **Accept**: `cd backend && uv run pytest tests/core/test_pagination.py -v` green; `cd frontend && npx vitest run src/lib/table.test.ts src/hooks/useDebouncedValue.test.ts src/components/DataTable/DataTable.test.tsx src/components/DataTable/DataTable.flow.test.tsx` all green; `make check-backend` green; `make check-frontend` green; AND `docs/specs/table-foundation/notes.md` contains a `## T07 final-gate review` section recording (a) the four green test-file paths, (b) confirmation that the three frozen literal strings (`"Loading table data"`, `"Failed to load data."`, `"No results."`) appear byte-exact in `DataTable.tsx`, (c) confirmation that `@tanstack/react-table` is pinned at a `^8.*` version in `package.json`, (d) confirmation that `backend/app/core/pagination.py` exists (cross-cutting per ADR-0003 — no `app/modules/<feature>/` directory was created).
- **Description**:
  - **No browser-probe in this spec** — design.md "Test strategy" explicitly opts OUT of the live ADR-0020 leg because there is no real consumer route to navigate to. The first real-consumer spec (DB-1, QB-1, etc.) re-enables the browser-probe gate.
  - This task is a **code-review + gates check + summary write-up**. Steps:
    1. Run all four test files listed in Accept; confirm green.
    2. Run `make check-backend` from the repo root; confirm green.
    3. Run `make check-frontend` from the repo root; confirm green.
    4. Open `frontend/src/components/DataTable/DataTable.tsx` and grep for the three frozen literals — confirm byte-exact presence.
    5. Open `frontend/package.json`; confirm `"@tanstack/react-table": "^8.x.y"` is present under `"dependencies"`.
    6. Open `backend/app/core/pagination.py`; confirm the file exists, exports `Page`, `TableQuery`, `table_query`, `paginate_query`, and lives at `app/core/` (NOT under `app/modules/`).
    7. Append findings to `docs/specs/table-foundation/notes.md` under `## T07 final-gate review`. Include: gate-output snippets (last lines of each `make check-*`), the four test-file paths, the package.json line for `@tanstack/react-table`, and a one-line confirmation per (a)-(d) above.
  - Surface to the orchestrator the line: `T07 — final gate green; spec ready for first-consumer follow-up. Browser-probe deferred to first-consumer spec per design.md test strategy.`
  - This task is the spec's executable contract — if any sub-step fails, ESCALATE (do not patch by relaxing assertions).
  - Do NOT modify any source file in this task. The task is review-only.

---

## Implementation notes

Appended by implementer / debugger. One section per task.

### T01 notes
- (empty — to be filled by implementer after first attempt)

### T02 notes
- (empty — HUMAN-GATED; record the timestamp + chosen `8.x.y` version when the human confirms `npm install` ran)

### T03 notes
- (empty)

### T04 notes
- (empty)

### T05 notes
- (empty)

### T06 notes
- (empty)

### T07 notes
- (empty — final-gate review findings land here)

---

## Risk flags (for orchestrator awareness)

- **TanStack Router search-param schema for bracket keys** (REQ-11): URL uses `filter_<col>`, wire uses `filter[<col>]`. The translation lives in `lib/table.ts`. T03's tests cover both directions (encoding + decoding round-trips). This is the single most-likely subtle-bug location.
- **Pydantic v2 generic `Page[T]`**: must use `class Page(BaseModel, Generic[T])` syntax (NOT v1 `GenericModel`). T01 acceptance includes a parameterised-instantiation test that fails-fast on v1 regression.
- **No real consumer = no live HTTP integration test**: this spec's executable contract is unit + integration tests; the first consumer spec is what proves the wire format actually works against a route handler. Documented in design.md "Risks" and called out in T07's task description.
- **Chakra v3 `Table.*` namespace API differs from v2**: T05 task description points the implementer at the existing `Card.*` namespace usage in `routes/_layout/index.tsx` for the established pattern.
- **`@tanstack/react-table` v8 typed-column-helper API**: T05 task description instructs the implementer to use `createColumnHelper<TRow>()` + `useReactTable({ ... })` per the v8 docs.
- **HUMAN-GATE blocking downstream tasks**: T02 (dep add) blocks T05 / T06 / T07. T01, T03, T04 can run in parallel with the human's `npm install` decision.
- **`backend/app/core/pagination.py` location**: lands in `core/` per ADR-0003 (cross-cutting). T01 task description confirms this; T07 final-gate review re-asserts the file is NOT under `app/modules/`.
- **Frozen placeholder strings**: `"Loading table data"`, `"Failed to load data."`, `"No results."` — byte-exact. T05 + T06 + T07 each grep / assert these literals.
