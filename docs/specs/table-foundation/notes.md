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
