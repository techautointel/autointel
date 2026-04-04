# Design: Table Foundation

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Ship two parallel, decoupled deliverables that meet the same contract: (1) on the backend, a generic `Page[T]` Pydantic envelope and a `TableQuery` Pydantic dependency in `backend/app/core/pagination.py` (cross-cutting per ADR-0003), enforcing single-column sort and per-endpoint sort/filter-column whitelists with HTTP 422 on violations; (2) on the frontend, a headless-stateful `<DataTable>` primitive at `frontend/src/components/DataTable/` built on **TanStack Table v8** + **Chakra UI v3's `Table.*` namespace**, wired to **TanStack Router search-params** for URL-state sync and to a thin `frontend/src/lib/table.ts` query-options factory that mirrors the hand-rolled `fetch` carve-out from `lib/auth.ts` / `lib/settings.ts`. Page-size is fixed at 25 in v1; the search box and per-column filter inputs are uncontrolled refs paired with a small `useDebouncedValue` hook. Three placeholder strings — `"Loading table data"`, `"Failed to load data."`, `"No results."` — are spec-frozen and asserted byte-exact by the integration test. **Adding `@tanstack/react-table` to `package.json` is HUMAN-GATED** per CLAUDE.md; the planner surfaces this as its own task that the agent does not auto-execute. There is no real consumer in this spec — the executable contract is the unit + integration tests; the first list endpoint and its routed table land in a follow-up spec.

## Architecture

```mermaid
flowchart LR
    Browser["Browser route"] -->|"useSearch + useNavigate"| URLState["TanStack Router<br/>search params"]
    URLState <-->|"tableQueryFromSearch /<br/>searchFromTableQuery"| TableLib["lib/table.ts<br/>(types + URL codec +<br/>queryOptions factory)"]
    TableLib --> DataTable["<DataTable> component<br/>(TanStack Table v8 +<br/>Chakra Table.* namespace)"]
    DataTable -->|"useReactTable headless"| RowState["row / sort / filter state"]
    DataTable -->|"useDebouncedValue 300ms"| Inputs["search input +<br/>per-column filter row"]
    TableLib -->|"hand-rolled fetch<br/>credentials: include"| Wire["GET /api/v1/&lt;list&gt;?<br/>page&page_size&sort&search&filter[col]"]
    Wire --> Route["FastAPI list route<br/>(future consumer spec)"]
    Route -->|"Depends(TableQuery)"| Pagination["app.core.pagination<br/>TableQuery (whitelist) +<br/>paginate_query helper"]
    Pagination -->|"select(...) → page-decorated"| ORM[("SQLAlchemy /<br/>Postgres")]
    ORM --> Pagination --> Route -->|"Page[T] JSON envelope<br/>{items,total,page,page_size}"| Wire
    Wire --> DataTable
```

## File plan

Files this feature will create or modify. Paths are absolute from the repo root (`/Users/netc/DEVELOPMENT/autointel/`).

### Create

Backend (cross-cutting per ADR-0003):
- `/Users/netc/DEVELOPMENT/autointel/backend/app/core/pagination.py` — `Page[T]` generic Pydantic v2 envelope (`items: list[T]`, `total: int`, `page: int`, `page_size: int`); `TableQuery` Pydantic model parsed from a FastAPI dependency factory `table_query(*, allowed_sort_columns, allowed_filter_columns)` that emits `Depends(...)` and rejects non-whitelisted sort / filter keys with HTTP 422; `paginate_query(stmt, query, *, sortable, filterable)` helper that takes a SQLAlchemy `select(...)` and returns the page-decorated select.
- `/Users/netc/DEVELOPMENT/autointel/backend/tests/core/test_pagination.py` — REQ-1 / REQ-2 / REQ-3 unit tests against the model + dependency + helper. No DB required for envelope / dependency tests; the helper test may use a sync `select(literal_column(...))` in-memory or a tiny SQL string assertion (no `async_db_session` fixture needed for v1 — the helper is pure-stmt transformation).

Frontend types + URL codec + query-options factory:
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/lib/table.ts` — exports `PAGE_SIZE = 25` constant, the `TableQuery` TypeScript type (mirrors backend Pydantic `TableQuery`), the `Page<TRow>` response type, `tableQueryFromSearch(search)` and `searchFromTableQuery(query)` URL-codec helpers (translating wire `filter[<col>]=v` ↔ URL `filter_<col>=v` per REQ-11), `tableSearchSchema(filterableColumns)` that returns a `validateSearch` function for TanStack Router routes, and `dataTableQueryOptions<TRow>({ endpoint, query, queryKey })` returning a `queryOptions(...)` object that mirrors `lib/auth.ts` + `lib/settings.ts`. Hand-rolled `fetch` with `credentials: 'include'`; throws `TableUnauthorizedError` on 401 (re-export of `AuthUnauthorizedError`) and `TableNetworkError` on rejected promise.
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/lib/table.test.ts` — unit tests: URL ↔ wire round-trips for filters, sort encoding (`col` / `-col` / undefined), `dataTableQueryOptions` builds correct URL strings (mock `fetch`), 401 → `TableUnauthorizedError`, default `page=1` / `page_size=25`.

Frontend hook:
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/hooks/useDebouncedValue.ts` — generic `useDebouncedValue<T>(value: T, delayMs: number): T` hook (~20 lines).
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/hooks/useDebouncedValue.test.ts` — unit tests using `vi.useFakeTimers()`.

Frontend `<DataTable>` primitive:
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/components/DataTable/DataTable.tsx` — public `<DataTable<TRow>>` component. Wires TanStack Table v8 (`createColumnHelper`, `useReactTable`, `getCoreRowModel`) to Chakra v3 `Table.*` namespace markup. Renders search box above table, header row, pinned filter row directly below header (only if any column has `meta.filterable`), data rows, pagination controls below. Single-column sort indicators on sortable column headers (chevron-up / chevron-down / none). Loading / error / empty states with the three frozen literal strings (`<Spinner aria-label="Loading table data" />`, `<Text>Failed to load data.</Text>` + retry button, `<Text>No results.</Text>`). Pagination buttons render `aria-disabled="true"` while `isFetching`. Re-exports types: `DataTableProps<TRow>`, `DataTableColumnMeta`, etc.
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/components/DataTable/index.ts` — barrel re-export of `DataTable` + types.
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/components/DataTable/DataTable.test.tsx` — colocated component-level tests (mounting + state-mutation interactions, mocked-fetch). Lives outside `routes/` so no `-` prefix needed.
- `/Users/netc/DEVELOPMENT/autointel/frontend/src/components/DataTable/DataTable.flow.test.tsx` — REQ-13 integration test: end-to-end flow (initial load → sort → filter → search → paginate) against `vi.spyOn(global, 'fetch')`, asserting URL strings on each `mock.calls[i][0]`.

### Modify

Frontend dependency manifest (HUMAN-GATED):
- `/Users/netc/DEVELOPMENT/autointel/frontend/package.json` — add `"@tanstack/react-table": "^8.x.y"` to `dependencies`. **The agent proposes the diff; only a human runs `npm install`.**
- `/Users/netc/DEVELOPMENT/autointel/frontend/package-lock.json` — regenerated by the human's `npm install`.

(No backend `pyproject.toml` changes — `Page[T]` and `TableQuery` use only Pydantic v2 + SQLAlchemy 2.x, both already pinned. No backend route is added in this spec.)

(No `routes/` files are touched — the integration test mounts `<DataTable>` directly, with mocked fetch, exactly per REQ-12 and REQ-13. The first real consumer spec wires a route.)

(No new ADR — pagination is a cross-cutting primitive that lands under `app/core/` per the existing ADR-0003 convention; this is a routine application of an established decision, not a new one.)

## Data model

### Backend — Pydantic v2

```python
# backend/app/core/pagination.py
from typing import Generic, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")

class Page(BaseModel, Generic[T]):
    """Canonical list-endpoint response envelope (REQ-2)."""
    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)

class TableQuery(BaseModel):
    """Parsed canonical query parameters (REQ-1, REQ-3)."""
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)
    sort: str | None = None        # "col" or "-col" — single-column only
    search: str | None = None
    filters: dict[str, str] = Field(default_factory=dict)  # parsed from filter[<col>]
```

The `table_query(*, allowed_sort_columns, allowed_filter_columns)` factory returns a FastAPI dependency callable that:
1. Reads `page`, `page_size`, `sort`, `search` query params.
2. Reads `filter[<col>]=<v>` query params via FastAPI's `Request` (no native bracket-key syntax in `Query`; implementer iterates `request.query_params.multi_items()` and matches `filter[...]` keys).
3. Validates `sort` does not contain a comma (REQ-1 single-column invariant).
4. Validates the sort column (after stripping leading `-`) is in `allowed_sort_columns`; emits 422 with `detail` naming the rejected key (REQ-3).
5. Validates every filter key is in `allowed_filter_columns`; emits 422 likewise.
6. Returns a `TableQuery` instance.

### Frontend — TypeScript

```ts
// frontend/src/lib/table.ts
export const PAGE_SIZE = 25 as const

export interface TableQuery {
  page: number          // 1-indexed
  pageSize: number      // fixed at 25 in v1
  sort?: string         // "col" or "-col"
  search?: string
  filters: Record<string, string>
}

export interface Page<TRow> {
  items: TRow[]
  total: number
  page: number
  page_size: number     // wire-name preserved for honest typing
}

export type TableSearch = {
  page?: number
  sort?: string
  search?: string
  // per-column filters keyed as filter_<col> (no brackets — TanStack Router
  // search params don't support bracket-keyed names ergonomically, REQ-11).
  [filterKey: `filter_${string}`]: string | undefined
}

export function tableQueryFromSearch(search: TableSearch): TableQuery
export function searchFromTableQuery(query: TableQuery): TableSearch

export function dataTableQueryOptions<TRow>(args: {
  endpoint: string
  query: TableQuery
  queryKey: readonly unknown[]
}): UseQueryOptions<Page<TRow>, Error>
```

## API contract

### Query parameters (REQ-1)

| Param | Type | Default | Constraint | Notes |
|---|---|---|---|---|
| `page` | int | 1 | ≥ 1 | 1-indexed |
| `page_size` | int | 25 | 1–100 | Wire is always 25 in v1 (no UI selector) |
| `sort` | string | — | format `col` or `-col`; single-column | 422 on comma; 422 on non-whitelisted column |
| `search` | string | — | optional | Empty string = absent |
| `filter[<col>]` | string | — | optional, repeatable per col | 422 on non-whitelisted column |

### Response envelope (REQ-2)

```json
{
  "items": [...],
  "total": 0,
  "page": 1,
  "page_size": 25
}
```

| Field | Type | Notes |
|---|---|---|
| `items` | `T[]` | Empty list on no results — never `null`, never 204 |
| `total` | int ≥ 0 | Count of all matching records before pagination |
| `page` | int ≥ 1 | Echo of effective page |
| `page_size` | int ≥ 1 | Echo of effective page-size |

OpenAPI delta is auto-generated; the typed frontend client at `frontend/src/client/` is regenerated via `make generate-client` once a real consumer ships its route. The page itself uses the hand-rolled `lib/table.ts` per the existing transport carve-out — generated-client regen is non-blocking for this spec because there is no real route here yet.

### URL ↔ wire translation (REQ-11)

| Concept | URL search param | Wire query param |
|---|---|---|
| Page | `page=3` | `page=3` |
| Sort | `sort=-name` | `sort=-name` |
| Search | `search=BMW` | `search=BMW` |
| Filter on `region` | `filter_region=Vilnius` | `filter[region]=Vilnius` |

The translation lives in `lib/table.ts`; both directions are unit-tested via round-trip.

## Test strategy

- **Unit (backend)**: `test_pagination.py` — `Page[T]` envelope serialization round-trip; `TableQuery` defaults / bounds (`page < 1` → 422, `page_size > 100` → 422, comma-separated `sort` → 422, unknown sort column → 422 with `detail` naming key, unknown filter column → 422); `paginate_query(stmt, q, sortable, filterable)` produces the expected `LIMIT` / `OFFSET` / `ORDER BY` / `WHERE` SQL. Filter / sort whitelist tests use `TestClient` against a tiny ad-hoc app fixture mounted in the test file (no production route changes, no DB).
- **Unit (frontend, lib)**: `lib/table.test.ts` — URL ↔ wire round-trip for `filter_<col>` ↔ `filter[<col>]`; `dataTableQueryOptions` builds the expected URL string from a `TableQuery`; 401 → `TableUnauthorizedError`; network error → `TableNetworkError`; empty `search` / empty `filters` omits params.
- **Unit (frontend, hook)**: `useDebouncedValue.test.ts` — three rapid updates within 300ms produce one final value emission via `vi.useFakeTimers()`.
- **Component (frontend)**: `DataTable.test.tsx` — mount with primed `QueryClient` cache + mocked fetch returning a fixture `Page<TRow>`; assert: column headers render, sortable header click produces a `?sort=col` URL on the next fetch, non-sortable header (declared `enableSorting: false`) does not respond to clicks, pagination "Next" disables while `isFetching`, error state renders the literal `"Failed to load data."` + a retry button, empty results render the literal `"No results."`, loading state exposes a `Spinner` with `aria-label="Loading table data"`.
- **Integration (frontend)**: `DataTable.flow.test.tsx` — REQ-13 single-file walk through initial load → sort toggle → filter input → debounced search → paginate, asserting the `mock.calls[i][0]` URL string after each axis transition. Runs under 5 seconds. Uses `vi.useFakeTimers()` to fast-forward debounce timers; mounts under a TanStack Router memory harness (mirrors the harness from `routes/_layout/-settings-flow.test.tsx`) so `useSearch` / `useNavigate` resolve.
- **E2E (browser-probe)**: deferred to the first real consumer spec — there is no live route in this spec, so a Playwright probe has nothing user-visible to verify beyond the integration tests. The final `qa-engineer` task in this spec is therefore a **code-review + gates check** (run `make check-frontend` and `make check-backend`, confirm both green; review the integration test asserts each axis with a URL inspection); the planner explicitly opts OUT of the live browser-probe leg of ADR-0020 here. The first consumer spec re-enables the browser-probe gate.

## Risks & rollback

- **Risk**: Pydantic v2 generic-model syntax (`class Page(BaseModel, Generic[T])`) differs from v1; an implementer regressing to v1 idioms would silently break `Page[VehicleRow]` parameterization at consumer-import time.
  - **Mitigation**: T01 acceptance includes a test that uses `Page[dict[str, Any]]` and serializes / deserializes a fixture, exercising the generic path explicitly.
- **Risk**: TanStack Router search-params do not natively support bracket-keyed names (`filter[col]`), so URL ↔ wire translation lives in `lib/table.ts` and is the most likely place for a subtle bug. A round-trip mismatch corrupts URL state in production.
  - **Mitigation**: T03 acceptance includes both encoding and decoding round-trip tests; the wire translation is a pure function of the URL state and unit-tested in isolation. T06 integration test asserts the wire URL string after a filter change.
- **Risk**: `@tanstack/react-table` v8 has breaking changes vs v7 + a column-helper-typed API; an implementer unfamiliar with v8 may write code that compiles but does not type-check correctly under `tsc --strict`.
  - **Mitigation**: T05 task description explicitly instructs the implementer to use `createColumnHelper<TRow>()` + `useReactTable({ ... })` per the v8 docs and to mirror Chakra v3 namespace usage from `routes/_layout/index.tsx` (`Card.*` pattern). The colocated component test compiles under `tsc --strict` via `make check-frontend`.
- **Risk**: Chakra v3's `Table.*` namespace API may differ from v2 (which used `chakra()` factory + native `<table>` markup); the implementer reaches for the wrong import.
  - **Mitigation**: spec already verified `export * as Table from "./namespace"` exists in the installed 3.35.0; T05 task description references this and points the implementer at the production usage of `Card.*` for the established pattern.
- **Risk**: HUMAN-GATED dependency add (`@tanstack/react-table`) blocks all frontend tasks downstream of T02; if the human is not available, the implementer cannot proceed past T01 + T04 (the two tasks that don't import the library).
  - **Mitigation**: T01 and T04 are sequenced to be runnable before T02 lands, so the loop has parallel work while T02 is waiting for human approval.
- **Risk**: No real consumer in this spec means the wire format isn't tested against a real route handler — the contract is type-only.
  - **Mitigation**: explicitly called out in spec REQ-4 (deprecated) and reiterated in `notes.md` as a known trade-off; the first real-consumer spec exercises the round-trip end-to-end.
- **Risk**: `routes/` discovery — TanStack Router's vite plugin would harvest any `*.test.tsx` file inside `frontend/src/routes/` (per AUTH-1 T12 / settings-foundation T08). This spec colocates tests under `frontend/src/components/DataTable/` and `frontend/src/lib/`, so the convention does not apply, but the planner notes it for the implementer's awareness in case the integration test needs to mount a route harness.
  - **Mitigation**: all test files in this spec live OUTSIDE `routes/`; no `-` prefix needed. Documented in T05 / T06 task descriptions.
- **Rollback**: `git revert <commit-range>` is unconditionally safe. There is no DB schema change, no Alembic migration, no live route. The only stateful side effect is `npm install`, which the human controls and can revert by checking out the prior `package-lock.json`.

## Dependencies

Upstream specs that must be done first:
- `docs/specs/auth-1-frontend-login/spec.md` — provides the `lib/auth.ts` hand-rolled `fetch` carve-out + `currentUserQueryOptions` pattern + `renderWithProviders` test helper that this spec mirrors.
- `docs/specs/settings-foundation/spec.md` — provides the literal-placeholder-string convention this spec extends with the three new strings (`"Loading table data"`, `"Failed to load data."`, `"No results."`).

(No backend module dependencies — `app.core.pagination` only consumes Pydantic v2 + FastAPI + SQLAlchemy 2.x, all already pinned.)

## Decisions recorded

- ADR-0003 (modular monolith) — `Page[T]` + `TableQuery` land under `app/core/` because they are genuinely cross-cutting. No new ADR needed; this is a routine application of the existing decision.
- ADR-0006 (quality gates) — every task ends with `make check-backend` (T01) and/or `make check-frontend` (T03–T07) green.
- ADR-0012 (TanStack Router) — search-params API is the URL-state substrate for REQ-11.
- No new ADR is created by this spec.
