# Spec: Table Foundation

> **Slug:** `table-foundation`  **Priority:** P0  **Source:** Net-new — covers cross-cutting frontend primitive used by `docs/features.md#dynamic-query-builder-p1` (QB-1) and the dashboards under `docs/features.md#pre-built-dashboards-p0` (DB-1..6) plus Technical Requirements / Frontend.

## Summary

A reusable, server-driven `<DataTable>` primitive for the React frontend, plus the canonical FastAPI list-endpoint contract (query params + response envelope) it consumes. All data-heavy pages (vehicle list, brand/model breakdowns, regional rollups, etc.) compose on top of this primitive instead of hand-rolling pagination/sort/filter/search per page. The frontend uses **TanStack Table v8 (headless)** for state management, **TanStack Router search-params** for URL-state sync, and **Chakra UI 3's `Table.*` namespace components** for the rendering substrate; the backend ships a Pydantic `Page[T]` envelope plus a canonical query-param contract so every list endpoint is interchangeable from the table's point of view. Rendering, network transport, and component-library primitives reuse the conventions already pinned by `auth-1-frontend-login` and `settings-foundation` (hand-rolled `fetch` carve-out + `queryOptions()` from `@tanstack/react-query`).

This spec is the **foundation only**. It does NOT migrate any existing page to use the primitive, and it does NOT ship a real list endpoint. Those are picked up by per-feature specs (DB-*, QB-*). The contract ships as code (`Page[T]` model + a canonical query-param Pydantic dependency) plus a backend unit test against the model and a frontend integration test that mocks the contract via `vi.spyOn(global, "fetch")`.

## Background — current frontend stack survey

The user prose explicitly asked: "what we use now". Captured here as the source of truth for the planner.

### Component & dependency inventory (`frontend/package.json`, audited 2026-04-25)

| Concern | Library | Version | Notes |
|---|---|---|---|
| UI primitives | `@chakra-ui/react` | `^3.14.2` (installed: 3.35.0) | Chakra **v3** — major rewrite from v2; component imports use namespace pattern (`Card.Root`, `Card.Body`). See `routes/_layout/index.tsx` for live usage. |
| Emotion runtime | `@emotion/react` | `^11.14.0` | Required peer for Chakra. |
| Color mode | `next-themes` | `^0.4.4` | Wrapped by `components/ui/color-mode.tsx`. |
| Routing | `@tanstack/react-router` | `1.19.1` | File-based via `routeTree.gen.ts`; ADR-0012. Search-params API used for URL-state sync (REQ-11). |
| Server state | `@tanstack/react-query` | `^5.28.14` | Established `queryOptions()` pattern in `lib/auth.ts` + `lib/settings.ts`. |
| HTTP transport | `fetch` (hand-rolled in `lib/*.ts`) + generated client at `client/` | — | The generated client (`@hey-api/client-fetch ^0.13.1`, axios under the hood) exists but **is not the runtime transport** for AUTH-1 / settings-foundation per their design notes. New features mirror the hand-rolled carve-out unless a generator regen makes the generated client ergonomic. |
| Icons | `react-icons` (`fi/*` set) | `^5.4.0` | Used in `Sidebar.tsx`, `index.tsx`. |
| Charts | `recharts` | `^3.1.0` | Out of scope for this spec. |
| Forms / form-state | — | — | **No form-state library installed and none added by this spec** (resolution of former Open Q 4). Filter inputs use uncontrolled `<input>` + a small `useDebouncedCallback` hook. |
| Test stack | `vitest ^2.0.0`, `@testing-library/react ^16`, `jsdom ^25`, `@testing-library/jest-dom ^6` | — | `renderWithProviders` helper at `src/test/renderWithProviders.tsx` wraps Chakra + react-query QueryClient with deterministic test defaults. |

### Chakra UI v3 `Table` namespace — verified availability

Verified 2026-04-25 against the installed package at `frontend/node_modules/@chakra-ui/react/`. Exact line of evidence (from `dist/types/components/table/index.d.ts`):

```ts
export { TableRoot, TableRootPropsProvider, TableCaption, TableScrollArea, TableColumnHeader, TableFooter, TableRow, TableCell, TableHeader, TableBody, TableColumnGroup, TableColumn, useTableStyles, } from "./table";
export type { TableRootProps, TableCaptionProps, TableScrollAreaProps, TableColumnHeaderProps, TableFooterProps, TableRowProps, TableCellProps, TableHeaderProps, TableBodyProps, TableColumnProps, TableColumnGroupProps, } from "./table";
export * as Table from "./namespace";
```

**Decision (former Open Q 10 / 13): use Chakra v3's `Table.*` namespace** (`Table.Root`, `Table.Header`, `Table.Body`, `Table.Row`, `Table.Cell`, `Table.ColumnHeader`, `Table.ScrollArea`). No fallback to native `<table>` + `chakra()` factory needed. This matches the `Card.*` namespace pattern already used in `routes/_layout/index.tsx`.

### Existing component-library wrappers (`frontend/src/components/ui/`)

Confirmed from direct reads:

- `provider.tsx` — `CustomProvider` wraps `ChakraProvider` + `ColorModeProvider`.
- `color-mode.tsx` — `ColorModeProvider` shim around `next-themes`.

(No table primitive exists today. No button/input/form wrappers exist yet either — pages import directly from `@chakra-ui/react`.)

### Pages that today render placeholder cards (migration candidates for the new primitive — out of scope here)

All seven of these currently ship a single Chakra `Card.Root` with literal "coming soon" copy. None of them render real tabular data yet:

- `routes/_layout/index.tsx` — Fleet Overview (the dashboard).
- `routes/_layout/brands.tsx` — Brands & Models.
- `routes/_layout/regions.tsx` — Regional Distribution.
- `routes/_layout/fuel.tsx` — Fuel & Emissions.
- `routes/_layout/age.tsx` — Age & Mileage.
- `routes/_layout/origins.tsx` — Import Origins.
- `routes/_layout/analytics.tsx` — AI Analytics.
- `routes/_layout/settings.tsx` — Settings (NOT a table candidate; preserved for completeness).

### Backend list-endpoint state today (`backend/app/api/main.py`)

Only `users_router` (mounted from `fastapi-users.get_users_router`) currently exposes any list shape, and fastapi-users' default convention is `?limit=&offset=` returning a flat list. The seven `/analytics/*` stubs all return ad-hoc dict shapes (`{"brands": []}`, `{"regions": []}`, etc.). No canonical pagination/sort/filter/search contract exists yet — this spec defines it, **without** retrofitting `fastapi-users`' `/users` route (see "Out of scope (v1)" below).

## Requirements (EARS-lite)

### Backend contract

- **REQ-1**: WHEN any FastAPI list endpoint adopts the table-foundation contract, THE SYSTEM SHALL accept the canonical query parameters `page` (1-indexed int, default 1, min 1), `page_size` (int, default 25, min 1, max 100), `sort` (string, format `<column>` ascending or `-<column>` descending, optional, **single-column only**), `search` (string, optional, full-text), and per-column filters under the `filter[<column>]=<value>` style (optional, repeatable).
  - **Acceptance**:
    - The contract is exposed as a reusable Pydantic / FastAPI dependency (e.g., `TableQuery`) in `backend/app/core/pagination.py` (or a closely-related shared module per ADR-0003), so each adopting endpoint declares it once.
    - Validation rejects `page < 1`, `page_size < 1`, `page_size > 100` with HTTP 422 referencing the offending field.
    - Validation rejects multiple comma-separated columns in `sort` (e.g., `sort=a,b`) with HTTP 422 — single-column sort only in v1.
    - The dependency exposes the parsed values as a typed object the route handler can pass to its data layer.

- **REQ-2**: WHEN a list endpoint adopting this contract returns successfully, THE SYSTEM SHALL respond with the JSON envelope `{ "items": T[], "total": int, "page": int, "page_size": int }` where `total` is the count of all matching records before pagination, and `page` / `page_size` echo the effective values used.
  - **Acceptance**:
    - Schema is implemented as a shared Pydantic generic `Page[T]` in `backend/app/core/pagination.py` so every list endpoint reuses it.
    - `total` is an integer ≥ 0; `page * page_size` may exceed `total` on the last page (no error).
    - Empty result is `{"items": [], "total": 0, "page": 1, "page_size": 25}` — never `null`, never 204.
    - A backend unit test in `backend/tests/core/test_pagination.py` constructs `Page[SomeRow]` with concrete data, serializes it, and asserts the four-key envelope shape.

- **REQ-3**: WHEN a list endpoint receives an unknown sort column or unknown filter column, THE SYSTEM SHALL respond with HTTP 422 and a structured detail naming the offending field.
  - **Acceptance**:
    - The shared dependency from REQ-1 accepts an `allowed_sort_columns` and `allowed_filter_columns` whitelist (configured per adopting endpoint) and produces a 422 with the rejected key in `detail` when the request references a non-whitelisted column.
    - Each adopting endpoint declares its allowed sort/filter columns explicitly (whitelist, not reflection over the model).
    - Backend unit test asserts the 422 + detail content on at least one whitelist-violation case.

- **REQ-4**: ~~WHEN the contract is documented, THE SYSTEM SHALL ship a single canonical example endpoint exercising the full surface (page + page_size + sort + search + ≥2 filter columns) so the frontend integration test in REQ-13 has a real target.~~  **Deprecated 2026-04-25** — resolution of former Open Q 8: no public example endpoint ships in this spec. The contract is enforced via the type-only `Page[T]` model + `TableQuery` dependency in `backend/app/core/pagination.py`; the backend unit test in REQ-2/REQ-3 exercises the model directly, and the frontend integration test in REQ-13 mocks the contract via `vi.spyOn(global, "fetch")`. The first real consumer (a vehicles or brands list) is deferred to its own spec. **Trade-off note:** this means the backend contract is not exercised against a real route-handler integration in this spec — that round-trip lands with the first real consumer. Accepted because shipping a fixture-only smoke endpoint into the public app surface adds noise (route, deletion later) without testing anything the model-level test doesn't already cover.

### Frontend primitive

- **REQ-5**: WHEN a page imports `<DataTable>`, THE SYSTEM SHALL accept (a) a column definition array typed via TanStack Table v8's `ColumnDef<TRow>`, (b) a function `queryFn(state) => Promise<Page<TRow>>` (or equivalent `queryOptions` factory), and (c) an `initialState` for `{ page, pageSize, sort, search, filters }`; and SHALL render a Chakra-styled tabular UI driven by TanStack Table v8 headless hooks, using **Chakra UI v3's `Table.*` namespace** (`Table.Root`, `Table.Header`, `Table.Body`, `Table.Row`, `Table.Cell`, `Table.ColumnHeader`) for markup.
  - **Acceptance**:
    - `<DataTable<VehicleRow> columns={...} queryOptions={...} initialState={...} />` compiles under `tsc --strict`.
    - Re-rendering the table with new columns or a new query function does not throw, does not leak state, and refetches via react-query as expected.
    - The implementation file lives under `frontend/src/components/DataTable/` and re-exports a single public `<DataTable>` plus its types.
    - Adding `@tanstack/react-table` (v8, pin `^8.x` for the version current as of 2026-04-25) to `package.json` is **human-gated** per CLAUDE.md (dependency addition); the planner surfaces this rather than auto-installing.

- **REQ-6**: WHEN the user changes page (next / prev / explicit page number), THE SYSTEM SHALL fetch from the backend with the new `page` value and re-render with the new rows; pagination controls SHALL be disabled (not hidden) while a fetch is in flight. Page size is **fixed at 25** for v1 (no selector); the constant `DEFAULT_PAGE_SIZE = 25` lives in `frontend/src/lib/table.ts`.
  - **Acceptance**:
    - Clicking "Next" issues exactly one new fetch with `?page=2&page_size=25` (and unchanged sort/search/filters).
    - While `isFetching` is true, all pagination buttons return `aria-disabled="true"` (or are `disabled`); click handlers do not fire.
    - No page-size selector renders in v1; `DEFAULT_PAGE_SIZE = 25` is the only value sent on the wire and is exported from `frontend/src/lib/table.ts`.

- **REQ-7**: WHEN the user clicks a sortable column header, THE SYSTEM SHALL toggle that column's sort state through (asc → desc → none) and refetch with the corresponding `sort=<col>` / `sort=-<col>` / no-`sort` query. Only **one** column can be sorted at a time in v1.
  - **Acceptance**:
    - Click asserts: first click → `?sort=col`, second click → `?sort=-col`, third click → no `sort=` param sent.
    - Clicking a different column's header replaces the active sort (single-column invariant) — never produces a comma-separated multi-column `sort=a,-b`.
    - A non-sortable column (declared via `enableSorting: false` in `ColumnDef`) does not respond to clicks and does not show a sort affordance.

- **REQ-8**: WHEN the user types in the global search input, THE SYSTEM SHALL debounce the input by 300ms and then refetch with `search=<value>`; an empty string SHALL omit the param entirely.
  - **Acceptance**:
    - Three rapid keystrokes within 300ms produce exactly one fetch (the last value wins).
    - Clearing the input back to empty produces a fetch with no `search` param.
    - The search input has an accessible label ("Search") and `role="searchbox"` (or native `<input type="search">`).
    - The input is **uncontrolled** (`defaultValue` + ref) and uses the local `useDebouncedCallback` hook — no form-state library.

- **REQ-9**: WHEN a column declares `meta: { filterable: true }`, THE SYSTEM SHALL render a filter input for that column in a **pinned filter row positioned directly below the table's header row and above the data rows**; entering a value debounces 300ms and refetches with `filter[<col>]=<value>`; clearing a filter removes its query param. v1 ships **equality only** (single string value per column).
  - **Acceptance**:
    - Filter row renders only when at least one column has `meta: { filterable: true }`; otherwise the row is omitted entirely.
    - Filter inputs are aligned column-for-column with their data column (one cell per filterable column; non-filterable columns render an empty cell).
    - Multiple active filters compose into multiple `filter[...]` params on the same request.
    - Clearing a filter clears its param on the next fetch.
    - Filter inputs are uncontrolled (`defaultValue` + ref) + `useDebouncedCallback`; no form-state library.

- **REQ-10**: WHEN the table fetch is in flight on first mount, THE SYSTEM SHALL render a Chakra `<Spinner aria-label="Loading table data" />` centered in the table body region; WHEN the fetch errors, THE SYSTEM SHALL render the literal text `"Failed to load data."` with a retry button; WHEN the fetch resolves to zero rows, THE SYSTEM SHALL render the literal text `"No results."` in place of the table body.
  - **Acceptance**:
    - The three states are mutually exclusive and observable via `getByLabelText("Loading table data")`, `getByText("Failed to load data.")`, `getByText("No results.")` respectively.
    - The retry button is keyboard-focusable and triggers a refetch.
    - The exact strings above are spec-frozen (mirrors the `settings-foundation` convention) — refining wording requires a `/refine`.

- **REQ-11**: WHEN the user reloads the page or shares the URL, THE SYSTEM SHALL restore the table to the same `page`, `sort`, `search`, and `filter[...]` state by reading them from TanStack Router search params; state changes inside the table SHALL write back to the URL using `router.navigate({ search })`. The URL search-param schema is: `page` (number, default 1), `sort` (string, optional), `search` (string, optional), and per-column filter params keyed as `filter_<col>` (TanStack Router search params do not support bracket-keyed names ergonomically; on the wire to the backend, they are translated to `filter[<col>]=<value>` form).
  - **Acceptance**:
    - Loading `/<table-route>?page=3&sort=-name&search=BMW` mounts the table with page 3, descending sort on `name`, search "BMW", and immediately fires exactly one backend fetch carrying those params (with the URL→wire translation applied for filters).
    - Clicking "Next" updates the browser URL (back-button restores the prior page).
    - URL params and table state never diverge for more than one render cycle (no flicker test required, but no observable mismatch in the integration test).
    - The route's `validateSearch` (or equivalent TanStack Router search-schema function) declares the typed shape and the `<DataTable>` consumes it via `useSearch`.

- **REQ-12**: WHEN integrators of `<DataTable>` write tests, THE SYSTEM SHALL be testable using the existing `renderWithProviders` helper without requiring new global mocks; network calls SHALL be mockable via `vi.spyOn(global, "fetch")` exactly as in `lib/auth.ts` + `lib/settings.ts`.
  - **Acceptance**:
    - The DataTable's own test file colocated at `frontend/src/components/DataTable/DataTable.test.tsx` runs green under `npm test`.
    - If REQ-11 (URL-state sync) requires router context in the test, `renderWithProviders` is **extended** with an opt-in router-aware variant rather than mutated; existing call sites continue to work unchanged.

- **REQ-13**: WHEN the integration loop is exercised end-to-end, THE SYSTEM SHALL provide one Vitest integration test that mounts `<DataTable>` against a **mocked** fetch (via `vi.spyOn(global, "fetch")`) returning hand-crafted `Page<T>` payloads, asserting a full round-trip: initial load → sort → filter → search → paginate, observing the correct `?page=...&page_size=...&sort=...&search=...&filter[...]=...` strings on each fetch and the rendered rows after each transition.
  - **Acceptance**:
    - One test file exists with ≥5 user-event interactions covering all four axes (sort, filter, search, paginate).
    - Each axis transition is asserted via the spy's `mock.calls[i][0]` URL inspection.
    - The mocked responses are typed as `Page<TRow>` to keep the contract honest at compile time.
    - The test runs under 5 seconds locally.

## Out of scope (v1)

Captured here from the answers to the previously-open questions. Each item is a candidate for a follow-up spec.

- **Multi-column sort** — single-column only in v1. Multi-column gets its own spec when a real consumer needs it.
- **Page-size selector** — fixed at 25; no UI control. Adding a `pageSizeOptions` prop is a future spec.
- **Density toggle** — deferred.
- **Column-visibility toggle** — deferred.
- **Row-selection (checkboxes)** — deferred.
- **Real list endpoint / first consumer migration** — no `/api/v1/<example>` ships in this spec. The first real consumer (vehicles, brands, regions, etc.) is its own feature spec and is the one that exercises REQ-1..3 against a route handler.
- **fastapi-users `/users` harmonization** — `/users` keeps fastapi-users' built-in `?limit=&offset=` (library-defined, not worth fighting). Only **new** list endpoints adopt the `page`/`page_size` contract from REQ-1. This carve-out is intentional.
- **No specific dataset wiring** — vehicle, brand, region columns/queries are not defined here.
- **No charts, no CSV/Excel export, no row-detail expansion, no virtual scrolling, no column resize/reorder/pinning.**
- **No advanced filter operators** — equality only in v1.
- **No backend ORM-level helper for translating `filter[col]=v` into SQLAlchemy** — each adopting endpoint owns its own predicate construction (with the whitelist from REQ-3); a shared helper may be added in a later refactor spec once 2–3 endpoints exist.
- **No new dependency on `react-hook-form` or any other form-state library.** Filter / search inputs use uncontrolled refs + a small `useDebouncedCallback` hook colocated with the DataTable.

## Constraints

- **Stack**: must use the libraries already in `frontend/package.json` for everything except TanStack Table itself. Adding `@tanstack/react-table` v8 (pin `^8.x` for the version current as of 2026-04-25) is a new dependency and is **human-gated** per CLAUDE.md (`dependency additions/upgrades in package.json`); the planner must surface this, not auto-install.
- **Backend stack**: must use the existing FastAPI + SQLAlchemy 2.x setup. The `Page[T]` envelope and `TableQuery` dependency live in `backend/app/core/pagination.py` per ADR-0003 (modular monolith — cross-cutting only goes in `core/`).
- **Performance**: a single page fetch SHALL return in ≤500ms p50 against the 2.4M-record vehicle dataset assumption from `docs/findings.md` once a real endpoint is wired (deferred to per-feature specs; this spec does not benchmark — there is no real route handler to benchmark).
- **Privacy**: when the underlying dataset includes "Nuasmeninta" rows, the table SHALL render those values verbatim — anonymization is the data layer's responsibility (`docs/findings.md`), not the table's.
- **Accessibility**: the table SHALL pass the same baseline as existing pages — semantic table markup via Chakra v3 `Table.*` (which renders `<table>` / `<thead>` / `<tbody>` / `<tr>` / `<th>` / `<td>` under the hood), labeled search/filter inputs, keyboard-operable pagination buttons.
- **Style**: existing project conventions — ruff/prettier/eslint/tsc/vitest gates from ADR-0006 (`make check-frontend` and `make check-backend` must be green before any task flips to ✅).
- **Auth**: any future adopters SHALL respect the existing session-cookie auth (`credentials: "include"`) — 401 responses bubble through to react-query and trigger the same redirect convention as `lib/auth.ts` / `lib/settings.ts`.

## Open questions

All resolved 2026-04-25. See "Out of scope (v1)" and the Background section for the resolutions.

## References

- `docs/scope.md` — contract scope (frontend SPA + dashboard navigation requirements)
- `docs/features.md` — feature backlog; QB-1 (P1) and DB-1..6 (P0) are the long-term consumers
- `docs/findings.md` — vehicle dataset schema (long-term row source for the first non-toy adopter)
- `docs/specs/auth-1-frontend-login/spec.md` — fetch carve-out + queryOptions convention to mirror
- `docs/specs/settings-foundation/spec.md` — placeholder-string convention ("No results." style mirrors this spec's REQ-10)
- `docs/decisions/0003-modular-monolith.md` (ADR-0003) — backend layout (`core/` reserved for cross-cutting like `Page[T]`)
- `docs/decisions/0006-quality-gates.md` (ADR-0006) — `make check-*` gates the planner / implementer must satisfy
- `docs/decisions/0012-tanstack-router.md` (ADR-0012) — search-params API used for REQ-11

## Change log

- 2026-04-25 — initial spec; 13 REQs (4 backend, 9 frontend), 10 open questions blocking `/plan`.
- 2026-04-25 — refined; all 10 open questions resolved. REQ-4 deprecated (no example endpoint ships; type-only contract). REQ-1, REQ-5, REQ-6, REQ-7, REQ-8, REQ-9, REQ-11 tightened with concrete decisions (single-column sort, `page`/`page_size` 1-indexed, page-size fixed at 25, pinned filter row below header, uncontrolled inputs + debounce hook, TanStack Router search-params with `filter_<col>`→`filter[<col>]` translation, Chakra v3 `Table.*` namespace verified against installed 3.35.0). New "Out of scope (v1)" section captures deferrals.
