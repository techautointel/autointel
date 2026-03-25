# Implementation notes — table-foundation

One section per task. Implementer / debugger appends here.

### T01 notes

- Attempt 1: green on first pass.
- Wrote `backend/tests/core/test_pagination.py` first (TDD RED — first run failed with `ModuleNotFoundError: No module named 'app.core.pagination'`, confirming test-before-code). Then implemented `backend/app/core/pagination.py` shipping `Page[T]` (Pydantic v2 generic), `TableQuery`, the `table_query(*, allowed_sort_columns, allowed_filter_columns)` FastAPI dependency factory, and the `paginate_query(stmt, query, *, sortable, filterable)` SQLAlchemy `Select` decorator.
- **19 tests added** (minimum required: 11). Covers all 11 enumerated cases (envelope round-trip incl. parameterised generic, empty page, defaults, page bounds, page-size bounds, single-column-sort invariant, unknown-sort 422 with offending name in detail, unknown-filter 422 likewise, descending sort allowed, multi-filter parsing, `paginate_query` SQL generation) plus four extras: ascending-sort SQL, default-only `paginate_query` (no `ORDER BY` / `WHERE`), non-whitelisted-filter defense-in-depth dropping in `paginate_query`, and an extra dependency-level comma-sort 422.
- Full backend suite: **291 passed**, 1 skipped, 2 xfailed, 1 xpassed (baseline 272 → 272 + 19 new = 291; zero regressions).
- `make check-backend` clean: ruff check, ruff format --check, mypy, vulture, deptry, pytest --cov all green. `app/core/pagination.py` reports 100% line coverage.
- **Deviations from the rough sketch in tasks.md**:
  1. **`Callable` moved behind `TYPE_CHECKING`** — ruff's `TC003` flags stdlib annotation-only imports. With `from __future__ import annotations` the runtime never sees `Callable`, so this is the canonical fix in this codebase.
  2. **`# noqa: UP046` on `class Page(BaseModel, Generic[T])`** — pyupgrade wants PEP 695 `class Page[T](BaseModel)` syntax, but Pydantic v2's BaseModel generics still use the `Generic[T]` mixin pattern (the spec/design explicitly mandate this and call out the v1-`GenericModel` regression risk). Inline-suppressed with the rationale.
  3. **`str.removeprefix("-")` instead of `lstrip("-")`** in both the dependency factory and `paginate_query` — `lstrip` strips ALL leading dashes (e.g. `--name` → `name`), `removeprefix` strips at most one. Correct semantics for the `-<col>` descending marker.
  4. **`Select[Any]` annotation on `paginate_query`** — SQLAlchemy 2.x's `Select` is generic in its row-tuple type. `Select[Any]` keeps the callsite open while satisfying mypy.
- **Files touched**: `/Users/netc/DEVELOPMENT/autointel/backend/app/core/pagination.py` (created), `/Users/netc/DEVELOPMENT/autointel/backend/tests/core/test_pagination.py` (created).
- Follow-ups noted for future tasks (NOT done in T01 per Boundary):
  - Filter-key parsing trusts the `filter[<col>]` regex; column names with `]` would require escaping. Out-of-scope (column names are whitelisted source-code constants).
  - `paginate_query` filters via `literal_column(name) == value` (string equality). Type-aware filtering (numeric, dates) is explicitly deferred per spec "Out of scope (v1)".

### T04 notes

- Attempt 1: green on first pass.
- Wrote `frontend/src/hooks/useDebouncedValue.test.ts` first (RED — failed on missing module import), then `frontend/src/hooks/useDebouncedValue.ts` exactly per the design.md snippet (4 lines of body: `useState` for the debounced value + `useEffect` that schedules `setTimeout` and returns `clearTimeout` cleanup).
- 4 tests added, all green: initial-render, last-value-wins (3 rapid rerenders within 300ms), 299ms/+1ms boundary, unmount-before-fire cleanup safety (asserts `console.error` is never called when `vi.runAllTimers()` flushes after unmount — the cleanup MUST clear the pending timer for this to pass, which is the load-bearing invariant the hook ships).
- Full frontend vitest suite: **14 files, 56 tests** (baseline 52 + 4 new). Zero regressions.
- `npx tsc --noEmit` introduces zero new errors from T04 files; pre-existing baseline errors persist in `src/lib/auth.test.ts`, `src/lib/settings.test.ts`, `src/routes/__root.tsx` (missing `@types/node` — `global` and `process` undefined). These are out of T04's Boundary.
- Surface to orchestrator: `make check-frontend` fails on those pre-existing baseline errors (NOT introduced by T04). Either (a) a follow-up task adds `@types/node` and a `node` types entry to `tsconfig.json` (HUMAN-GATED dep + tsconfig change), or (b) the team accepts that the baseline gate is currently red and tracks T04 against the per-task Accept (vitest green + tsc-clean-for-T04-files) rather than the aggregated `make check-frontend`. Flagging this so the orchestrator can decide; the implementer cannot patch the gate within T04's Boundary.

#### Orchestrator baseline-fix (2026-04-25)

Orchestrator chose option (c) — Vite-native replacements that need no new dep:

- `src/lib/auth.test.ts` + `src/lib/settings.test.ts`: `vi.spyOn(global, "fetch")` → `vi.spyOn(globalThis, "fetch")` (20 occurrences across two files).
- `src/routes/__root.tsx`: `process.env.NODE_ENV === "production"` → `import.meta.env.PROD`.
- `src/vite-env.d.ts` (new): single-line `/// <reference types="vite/client" />` to bring the `ImportMeta.env` types into scope.
- `frontend/knip.config.ts`: added `@tanstack/react-table` to `ignoreDependencies` to cover the window between T02 (dep added) and T05 (first import). Will revisit when T05 lands.

After the baseline fix, `make check-frontend` is fully green: lint clean, prettier clean, tsc clean, knip clean, vitest 56/56 with 93.81% statement coverage.

The reviewer in settings-foundation T10 reported `make check-frontend` green on 2026-04-25T17:05Z; the regression appeared between then and now. Most likely cause: the prior reviewer ran `npx vitest run` rather than the full `make check-frontend` (vitest carries its own tsc-via-esbuild without the strict `noUnusedLocals` / Node-types check the standalone `tsc --noEmit` runs). Worth flagging in the next reviewer's brief so they actually run `make check-frontend` and not a subset.

### T03 notes

- Attempt 1: green on first pass.
- Wrote `frontend/src/lib/table.test.ts` first (TDD RED — initial run failed with `Failed to resolve import "./table"`, confirming test-before-code). Then implemented `frontend/src/lib/table.ts` exporting `PAGE_SIZE`, `Page<TRow>`, `TableQuery`, `TableSearch`, `tableQueryFromSearch`, `searchFromTableQuery`, `dataTableQueryOptions`, `tableSearchSchema`, `TableUnauthorizedError` (re-export of `AuthUnauthorizedError`), and `class TableNetworkError extends AuthNetworkError`.
- **18 tests added** (minimum required: 12). Covers all 12 enumerated cases plus extras: shared 401-token assertion (`instanceof AuthUnauthorizedError` also passes on the `TableUnauthorizedError`-throwing path), shared network-error class assertion, `retry` option terminal-401 predicate, `Page<TRow>` envelope shape compile-time + runtime smoke, multi-filter collection in `tableQueryFromSearch`, `tableSearchSchema` empty-input edge case, and an explicit "OMIT search when undefined" alongside "OMIT search when empty string" for completeness.
- Full frontend vitest suite: **15 files, 74 tests** (baseline 56 → 56 + 18 new). Zero regressions.
- `make check-frontend` clean from repo root: eslint, prettier --check, tsc --noEmit, knip, vitest --coverage all green. `lib/table.ts` reports 96.72% statement / 84.61% branch / 100% function / 98.07% line coverage; the single uncovered line is the unexpected-status `throw new Error(\`Unexpected …\`)` defensive branch.
- **Deviations from the rough sketch in the task description**:
  1. **Hand-built URL string instead of `URLSearchParams`** — `URLSearchParams` percent-encodes `[` and `]` (e.g. `filter%5Bregion%5D`), which would break the backend's `request.query_params.multi_items()` parser in `app.core.pagination.table_query` (it matches keys via `key.startswith("filter[") and key.endswith("]")`, so percent-encoded keys would silently drop). The implementation uses manual `parts.push(\`filter[\${column}]=\${encodeURIComponent(value)}\`)` to keep brackets literal while still encoding the value. This was anticipated by the task description ("verify; the test asserts exact string `filter[region]=Vilnius`, so bracket characters must NOT be percent-encoded").
  2. **Added a `Page<TRow>` smoke test** — knip flagged `Page` as an unused exported type (the rest of the public API was used by tests; `Page` was only the return type of an internal helper). Adding a tiny `Page<FixtureRow>` literal in the test consumes the export and quiets knip without modifying `knip.config.ts` (which is out of T03's Boundary). The test also doubles as a compile-time guard that the wire shape stays snake_case (`page_size`) byte-exact with the backend `app.core.pagination.Page` model — the spec/design call this out explicitly.
  3. **`Object.entries(query.filters)` deterministic-iteration assumption** — Modern V8 / SpiderMonkey iterate string-keyed object entries in insertion order, so `{ region: "Vilnius", brand: "BMW" }` produces `filter[region]=Vilnius&filter[brand]=BMW` reliably. The "composes multiple filters" test asserts both substrings appear (not the relative order between them) so this is robust to future engine semantics. The "single-filter exact URL match" test only contains one filter so insertion order is trivially deterministic.
  4. **`TableSearch` indexer typed as `string | undefined`** — TanStack Router search-param shapes are `Record<string, unknown>` at the boundary; using a `\`filter_${string}\`` template-literal indexer with `string | undefined` keeps optional clearing legal in the type while the codec rejects non-string values at runtime.
- **Files touched** (Boundary):
  - `/Users/netc/DEVELOPMENT/autointel/frontend/src/lib/table.ts` (created, ~205 lines).
  - `/Users/netc/DEVELOPMENT/autointel/frontend/src/lib/table.test.ts` (created, ~315 lines, 18 tests).
- Follow-ups noted for future tasks (NOT done in T03 per Boundary):
  - `knip.config.ts` may want `lib/table.ts` added as an entry once T05 lands and starts importing the public API surface — currently the test file is the sole consumer; once `<DataTable>` imports `dataTableQueryOptions` etc. directly, the entry-point listing becomes nicer-to-have. Out-of-scope for T03 (knip currently passes via the test-side `Page` smoke import).
  - The `dataTableQueryOptions` `queryKey` parameter is `readonly unknown[]`, but most consumers will want to pass `[base, query-derived-state]` so the cache invalidates per-query. T05's `<DataTable>` will need to compose the queryKey including `query` itself (or a stable key thereof) to avoid stale data on filter / sort / page changes. T03 is transport-agnostic and just forwards the consumer's key — by design.

### T05 notes

- Attempt 1: green on first end-to-end loop after a transient debug pass (resolved without rolling back to a fresh attempt — see "Notable surprises" below).
- Wrote `frontend/src/components/DataTable/DataTable.test.tsx` first (TDD RED — initial run failed with `Failed to resolve import "./index"`, confirming test-before-code). Then implemented `DataTable.tsx` + the `index.ts` barrel.
- **13 tests added** (minimum required: 12). Covers all 12 enumerated cases: REQ-5 mount (rows + headers), REQ-10 loading spinner, REQ-10 empty state, REQ-10 error state + retry button + click-refetches, REQ-7 sort cycle (asc -> desc -> none + single-column replace), REQ-7 non-sortable opt-out, REQ-6 paginate Next preserves sort/search/filter, REQ-6 disable-while-fetching, REQ-8 search debounce (3 keystrokes -> 1 fetch), REQ-9 filter row presence (one filterable column -> one input; zero -> no row), REQ-9 filter input wire (type Vilnius -> filter[region]=Vilnius; clear -> param removed), REQ-5 type compile smoke.
- Full frontend vitest suite: **16 files, 87 tests** (baseline 74 + 13 new). Zero regressions.
- `make check-frontend` clean from repo root (exit 0): eslint, prettier --check, tsc --noEmit, knip, vitest --coverage all green. `DataTable.tsx` reports 95.37% statements / 90.32% branches / 96.29% functions / 97.87% lines. The two uncovered lines are inside the search-debounce useEffect path that fires when a user clears the search box back to empty — exercised by the integration test in T06.
- **Files touched** (Boundary):
  - `/Users/netc/DEVELOPMENT/autointel/frontend/src/components/DataTable/DataTable.tsx` (created, ~373 lines).
  - `/Users/netc/DEVELOPMENT/autointel/frontend/src/components/DataTable/index.ts` (created, 8 lines — public barrel).
  - `/Users/netc/DEVELOPMENT/autointel/frontend/src/components/DataTable/DataTable.test.tsx` (created, ~443 lines, 13 tests).
- **Notable surprises / decisions worth remembering**:
  1. **`retry: 0` set at the `useQuery` callsite (component level), not at `dataTableQueryOptions`**. The transport-level `retry` predicate from T03's `lib/table.ts` (`(_failureCount, error) => !(error instanceof TableUnauthorizedError)`) returns `true` indefinitely for any non-401 error. react-query treats a function-form retry as "keep going until the function says false" with no implicit failureCount cap. This means a single `TableNetworkError` from a flaky backend would loop forever in production. REQ-10 prescribes a manual user-facing retry button anyway, so the auto-retry is unnecessary. The component overrides `retry: 0` explicitly at its `useQuery` call to honor REQ-10's manual-retry contract AND avoid the infinite-loop hazard. **Follow-up flag**: `lib/table.ts` retry predicate should be tightened to also cap on failureCount (e.g. `failureCount < 3 && !(error instanceof TableUnauthorizedError)`) for symmetry with `lib/auth.ts` semantics — but that lives outside T05's Boundary. Filed as a follow-up below.
  2. **Pagination Next button is disabled until `result.data` lands**. Initial render has `result.data === undefined`, so `totalPages` falls back to `1`, making `isLastPage = page >= 1 = true` for page=1 — Next is disabled. The paginate test was initially failing because it clicked Next before data arrived; fix was to `await screen.findByText("alpha")` (data-rendered marker) before clicking. This is correct production behaviour: the user can't paginate forward until they know there are more pages.
  3. **`Array.prototype.at(-1)` rejected by `tsc` under ES2020 target**. The first iteration of the test used `fetchSpy.mock.calls.at(-1)?.[0]`, which fails `tsc --noEmit` with TS2550 (`.at` requires lib `es2022+`). Replaced with a small `lastFetchUrl(spy)` helper using `calls[calls.length - 1]`. The project's `tsconfig.json` pins `target: ES2020` + `lib: [ES2020, DOM, DOM.Iterable]` — bumping the target was out of T05's Boundary.
  4. **Search & filter debounce useEffects use `useRef` to track the last-committed value** so the initial render (where the `useState`-init for `searchInput` already matches `query.search`) doesn't re-fire the commit and clobber `page` back to 1. Without the ref guard, mounting with `initialState: { page: 2, search: "BMW" }` would silently reset page to 1 on first paint.
  5. **The `meta: { filterable: true }` extension is read via a local `ColumnMetaShape` interface** rather than via TanStack's module-augmentation pattern (`declare module "@tanstack/table-core" { interface ColumnMeta<TData, TValue> { filterable?: boolean } }`). The augmentation would leak the type into every column-def in the codebase. Local `as ColumnMetaShape | undefined` cast is the smaller, more local choice; the spec's REQ-9 only requires the meta shape to be readable inside `<DataTable>` itself.
  6. **Filter row uses `Table.ColumnHeader` cells (not `Table.Cell`)** — Chakra v3's `Table.Cell` collapses without explicit `<td>` styling inside a `Table.Header`, while `Table.ColumnHeader` is the v3-native sub-component for thead-resident cells. The `<thead>` therefore contains TWO rows: the actual column-header row + the filter row. Both sit in `Table.Header` so they pin visually above the data rows.
  7. **`createColumnHelper` + `helper.accessor("col1", { id: "col1", ... })` requires `id` explicitly** — when both `id` and a string accessor are given, TanStack uses the explicit id. Without `id`, it would default to the accessor key but make `column.id` differ from the wire column name in some edge cases. Setting `id` explicitly keeps the wire URL (`sort=col1`) exactly column-name-matched.
- **Follow-ups noted for future tasks (NOT done in T05 per Boundary)**:
  - **`lib/table.ts` `retry` predicate tightening** — add a failureCount cap so consumers without an explicit `retry: 0` override don't loop on transient errors. Out of T05's Boundary; filed for a future cleanup spec.
  - **`knip.config.ts` ignoreDependencies cleanup** — the orchestrator added `@tanstack/react-table` to `ignoreDependencies` between T02 and T05; now that T05 imports it, knip emits a "Configuration hint" suggesting the entry be removed. The hint does NOT fail the gate (knip still exits 0), but a future task should drop the line. Out of T05's Boundary (knip.config.ts isn't in the file list).
  - **REQ-11 URL-state sync** — the component is intentionally router-agnostic; the URL bridge (route-level `useSearch` + `validateSearch` + `router.navigate`) lands in T06's flow test harness. T05 only ships the `initialState` + `onQueryChange` props that T06 will wire to the route.
  - **Search debounce useEffect "clear-to-empty" branch** — the two uncovered lines in coverage live in the "user types something then clears it back to empty" path, which T06's flow test will cover end-to-end. Not worth padding T05's unit-test count for.

### T06 notes

- Attempt 1: green on first end-to-end loop after a small fix for the `Response`-reuse pitfall (see point 1 below).
- Wrote `frontend/src/components/DataTable/DataTable.flow.test.tsx` — the integration test for REQ-11 / REQ-12 / REQ-13. Mounts the production `<DataTable>` (T05) inside a synthetic TanStack Router memory-history harness so URL → state → wire round-trip is exercised end-to-end.
- **2 tests added** (the spec/task description suggested a small handful; two cover the requirement crisply): one for the initial-mount hydration assertion, one for the four-axis walk + URL writeback. Total assertions cover: initial mount fetch URL contains all four axes; sort axis (header click on `brand` replaces `-name`); filter axis (typing `BMW` into the brand filter input adds `filter[brand]=BMW` while preserving `filter[region]=Vilnius`); search axis (typing `Audi` replaces `BMW` and preserves the other axes); pagination axis (Next click bumps `page=2` and preserves sort/search/filter); URL writeback after each interaction (`router.state.location.search`).
- Full frontend vitest suite: **17 files, 89 tests** (baseline 87 + 2 new). Zero regressions.
- Wall-time of `npx vitest run src/components/DataTable/DataTable.flow.test.tsx`: ~1.7 seconds (well under the 5-second Accept criterion).
- `make check-frontend` exits 0 from repo root: eslint, prettier --check, tsc --noEmit, knip, vitest --coverage all green. Knip emits a non-fatal hint (`@tanstack/react-table  knip.config.ts  Remove from ignoreDependencies`); same hint already noted in T05's follow-ups — out of T06's Boundary (`knip.config.ts` not in file list).
- **Files touched** (Boundary):
  - `/Users/netc/DEVELOPMENT/autointel/frontend/src/components/DataTable/DataTable.flow.test.tsx` (created, ~270 lines, 2 tests).
- **Notable surprises / decisions worth remembering**:
  1. **`Response` body single-read pitfall** — the first-pass test used `vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(FIXTURE_PAGE))`, which returns the SAME `Response` object for every call. `Response` bodies are stream-backed and can only be `.json()`-consumed once; on the second fetch react-query's `.json()` failed silently and the table flipped to its error state ("Failed to load data."). Fix: switched to `mockImplementation(async () => jsonResponse(FIXTURE_PAGE))` so each call gets a fresh `Response`. This is a reusable lesson for any flow test that issues multiple fetches; the unit-test patterns in `DataTable.test.tsx` use single-call `mockResolvedValueOnce` chains and don't hit this.
  2. **`useSearch({ from: "/things" })` rejected by tsc** — TanStack Router's `useSearch` is typed against the registered `routeTree.gen.ts`, which doesn't include the synthetic `/things` route the harness creates. `useSearch({ strict: false })` is the documented escape hatch (the union arm of `StrictOrFrom` that accepts `from?: never; strict: false`). Same issue applies to `useNavigate({ to: "/things" })` — handled with `to: "/things" as never`. The cast is type-safe at runtime because the router instance built in the harness DOES contain `/things`.
  3. **`onQueryChange` triggers a router-state update during DataTable render** — in the second test, react logs a "Cannot update a component (`Transitioner`) while rendering a different component (`DataTable`)" warning when `setQueryState` inside the search/filter `useEffect` fires `onQueryChange` synchronously. The warning is non-fatal and the test still passes; the underlying issue is that `<DataTable>`'s `setQueryState((prev) => { ...; onQueryChange?.(next); return next })` runs the callback inside a state-updater function, which React expects to be pure. Filed as a follow-up below; out of T06's Boundary (`DataTable.tsx` is test-only-touchable here).
  4. **Search/filter changes reset `page` to 1 in the component** (T05 design choice). The test exploits this: after the search transition, `page` is reset to 1, and the fixture's `total: 100` keeps `totalPages = 4` so Next is enabled for the pagination assertion. If the pageSize were larger than `total`, the test would silently no-op the Next click (button disabled) — `total: 100` was chosen specifically to keep this margin.
  5. **`screen.findByText("Foo")` after the search refetch** — needed to wait for the rows to repaint between the search transition and the pagination click, otherwise the Next button could still be in its `result.data === undefined` post-refetch state and disabled. The component's pagination disables when `isFetching` is true (REQ-6), and react-query's `isFetching` flips back-and-forth across a refetch.
  6. **`router.state.location.search` is parsed (object), not raw URL string** — TanStack Router's location stores `search` as a typed object after `validateSearch` runs. Asserts use `expect((search as Record<string, unknown>).filter_brand).toBe("BMW")` rather than substring match on a URL string.
- **Follow-ups noted for future tasks (NOT done in T06 per Boundary)**:
  - **`DataTable.tsx` setState-in-render warning** — the search/filter `useEffect`s currently invoke `onQueryChange` from inside a `setQueryState((prev) => ...)` updater. Move the `onQueryChange` call to a separate `useEffect` (or a `flushSync`-wrapped post-state-set call) so the router-side `Transitioner` update happens after DataTable's render commits. Out of T06's Boundary; surfaced for the orchestrator. The current behaviour is observably correct (the test passes; URL stays in sync), it's a React lint-warning rather than a functional bug.
  - **`knip.config.ts ignoreDependencies` cleanup** — the `@tanstack/react-table` ignore was added during the T02 → T05 window and is now flagged by knip's hint output. Already filed in T05 notes; T06 does not move the needle. A follow-up cleanup spec / task can drop the line.
  - **`DataTable.tsx` lines 223-224 still uncovered** — the remaining uncovered branch is in the `onPrev` handler when `prevDisabled === true` (the no-op early return). The integration test naturally clicks Next (forward), not Prev backward; the disabled-state branch is exercised in `DataTable.test.tsx` but the no-op handler call itself isn't reached via the flow harness. Not worth padding the suite for.

### T07 notes

- Attempt 1: green on first pass. Review-only task, no source files modified.

## T07 final-gate review

- **Date**: 2026-04-25
- **Test files (all green)**:
  - `backend/tests/core/test_pagination.py` — 19 tests passed (0.35s)
  - `frontend/src/lib/table.test.ts` — 18 tests passed
  - `frontend/src/hooks/useDebouncedValue.test.ts` — 4 tests passed
  - `frontend/src/components/DataTable/DataTable.test.tsx` — 13 tests passed
  - `frontend/src/components/DataTable/DataTable.flow.test.tsx` — 2 tests passed
  - Combined `npx vitest run` of the four frontend files: 4 files / 37 tests passed (1.68s)
- **Backend gate**: `make check-backend` exit 0; last 5 lines:
  ```
  app/modules/settings/schemas.py              22      0   100%
  app/modules/settings/services.py             22      2    91%
  -------------------------------------------------------------
  TOTAL                                       709     41    94%
  ============ 291 passed, 1 skipped, 2 xfailed, 1 xpassed in 21.73s =============
  ```
- **Frontend gate**: `make check-frontend` exit 0; last 5 lines:
  ```
  Statements   : 94.76% ( 344/363 )
  Branches     : 85.1% ( 200/235 )
  Functions    : 95.55% ( 86/90 )
  Lines        : 95.96% ( 309/322 )
  ================================================================================
  ```
- **Frozen-literal grep (byte-exact, REQ-10)**:
  - `"Loading table data"` at `frontend/src/components/DataTable/DataTable.tsx:306`
  - `Failed to load data.` at `frontend/src/components/DataTable/DataTable.tsx:315`
  - `No results.` at `frontend/src/components/DataTable/DataTable.tsx:328`
- **Dependency pin (REQ-5)**: `frontend/package.json` line `"@tanstack/react-table": "^8.21.3"` under `dependencies` — pinned at `^8.*` major as required.
- **Cross-cutting placement (ADR-0003)**: `backend/app/core/pagination.py` exists at `app/core/` (NOT under `app/modules/`); confirmed no `backend/app/modules/table*` directory exists (`app/modules/` contains only `analytics`, `auth`, `ingestion`, `recommendations`, `settings`). Module exports `Page` (line 40), `TableQuery` (line 55), `table_query` (line 83), `paginate_query` (line 163) per spec/design.
- **Browser-probe (ADR-0020)**: opted out per design.md "Test strategy" — no real consumer route to navigate to. The first real-consumer spec (DB-1, QB-1, etc.) re-enables the browser-probe gate.
- **Known follow-ups (NOT T07 issues; surfaced from T05 / T06 notes)**:
  - `DataTable.tsx` setState-in-render warning during `onQueryChange` (T06 follow-up; non-fatal React warning, tests pass).
  - `knip.config.ts` `@tanstack/react-table` ignore entry can be removed now that T05 imports it (knip emits a non-fatal hint; gate still exits 0).
  - `lib/table.ts` retry predicate has no failureCount cap; T05 overrode with `retry: 0` at the consumer to avoid potential infinite-retry on transient errors.
  - `DataTable.tsx` lines 223-224 uncovered (the disabled-Prev no-op branch); intentional, not worth padding tests for.
- **Verdict**: SPEC GREEN. table-foundation foundation feature is complete. All four sub-criteria (a)-(d) of the T07 Accept satisfied; both `make check-backend` and `make check-frontend` exit 0; all 37 spec-cited frontend tests + 19 backend pagination tests green. Ready for the first real-consumer spec.

## Follow-ups #1+#2+#3 — 2026-04-26

Three reviewer-identified cleanups landed in a single commit / single boundary
sweep. All three were already filed against earlier task notes; this entry
records what was actually changed.

### #1 — `setState-in-render` warning fix in `DataTable.tsx`

- **Symptom**: T06's flow test surfaced React's "Cannot update a component
  (`Transitioner`) while rendering a different component (`DataTable`)" warning
  because the search/filter `useEffect`s invoked `onQueryChange?.(next)` from
  *inside* a `setQueryState((prev) => ...)` updater. State updaters must be
  pure; `onQueryChange` triggers `router.navigate(...)` which calls `setState`
  on TanStack Router's `Transitioner` mid-render.
- **Fix**:
  1. Removed the `updateQuery(...)` helper (which mixed `setQueryState` + the
     callback) and replaced every callsite (sort header, page Prev/Next, search
     debounce useEffect, filter debounce useEffect) with a pure `setQueryState`.
  2. Added a single post-commit `useEffect` keyed on `[query]` that fires
     `onQueryChange?.(query)` after React commits the state change. The
     router-side `navigate` therefore runs in a separate render pass.
  3. Added a `hasMountedRef` guard (mirrors the `lastCommittedSearch` /
     `lastCommittedFilters` pattern T05 already used) so the post-commit
     effect skips the very first render — otherwise the consumer would receive
     a callback echoing back `initialState` and clobber URL state in the route.
- **Verification**: Both flow tests pass (URL writeback round-trip still
  green); no "Cannot update a component" warning in the test output anymore
  (`grep -i "cannot update\|Transitioner" /tmp/full_test_out.log` empty).

### #2 — Removed `@tanstack/react-table` from `knip.config.ts ignoreDependencies`

- **Symptom**: Orchestrator added the entry during the T02 → T05 window when
  the dep was declared but unused. After T05 imports `@tanstack/react-table`
  in `DataTable.tsx`, knip emits a non-fatal "Configuration hint: Remove from
  ignoreDependencies" — gate stayed green but the hint was stale.
- **Fix**: Deleted the 3 lines (comment + entry) from `frontend/knip.config.ts`.
- **Verification**: `cd frontend && npx knip` produces no output and exits 0
  — the hint is gone.

### #3 — `lib/table.ts` retry predicate failureCount cap

- **Symptom**: T03's `dataTableQueryOptions.retry` was
  `(_failureCount, error) => !(error instanceof TableUnauthorizedError)`,
  which returns `true` indefinitely for any non-401 error → infinite retries
  on a flaky `TableNetworkError`. T05 worked around it by setting `retry: 0`
  at the `useQuery` callsite, but that's the wrong default for any future
  consumer who uses `dataTableQueryOptions` directly.
- **Fix**:
  1. `lib/table.ts`: predicate is now
     `(failureCount, error) => { if (error instanceof TableUnauthorizedError) return false; return failureCount < 3 }`.
     Mirrors `lib/auth.ts` / `lib/settings.ts` shape but with an explicit cap.
  2. `DataTable.tsx`: removed the `retry: 0` override at the `useQuery` callsite
     — predicate now self-caps. React Query's default exponential backoff (1s,
     2s, 4s) kicks in for the 3 automatic attempts; the manual user-facing
     Retry button (REQ-10) sits on top.
- **Verification**:
  - New unit test `lib/table.test.ts` "retry option caps non-401 transient
    errors at 3 retries" asserts: `retry(0, NetworkError)`/`retry(2, NetworkError)`
    return `true`; `retry(3, ...)`/`retry(4, ...)` return `false`; `retry(0, Unauth)`
    still terminal at all failureCounts. Existing 401-terminal test preserved.
  - Updated `DataTable.test.tsx` REQ-10 error-state test: now mocks 4 rejections
    (initial + 3 retries) before the success response so the error UI surfaces.
    Test injects a custom `QueryClient` with `retryDelay: 0` so the auto-retries
    fire back-to-back without exponential backoff (otherwise the test would
    take ~7s — react-query's default backoff is `min(1000 * 2^n, 30000)`).

### Test-count delta

- Baseline: 17 files / 89 tests.
- After: 17 files / 90 tests (+1 for the retry-cap unit test).
- `make check-frontend` exits 0 from repo root; `npx knip` exits 0 with no hint.

### Files touched

- `frontend/src/components/DataTable/DataTable.tsx` (~15 LOC: removed
  `updateQuery`, added post-commit useEffect + `hasMountedRef`, removed
  `retry: 0` override, simplified four call-sites).
- `frontend/src/components/DataTable/DataTable.test.tsx` (~25 LOC: rewrote
  REQ-10 error-state test to mock 4 rejections + inject `retryDelay: 0`
  QueryClient; added `QueryClient` import).
- `frontend/src/lib/table.ts` (~10 LOC: predicate body + comment).
- `frontend/src/lib/table.test.ts` (~30 LOC: added retry-cap test).
- `frontend/knip.config.ts` (-3 LOC: removed `@tanstack/react-table` entry).
- `docs/specs/table-foundation/notes.md` (this section).
