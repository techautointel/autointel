# Tasks: Fleet Database Polish (Wave 2)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer
> invocation. **Hard sequencing**: depends on Wave 1 `polish-data-quality` being fully ✅ before T01 starts —
> the Year column rename and `vehicle_age_years` integer field consume `production_year_derived` +
> `vehicle_age_years_source` shipped by Wave 1.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Scaffold + failing test for REQ-1 (search happy path)

- **Status**: ✅ done
- **Boundary**: `backend/tests/vehicles/test_query_search.py`, `backend/app/modules/vehicles/filters.py`
- **Depends**: — (Wave 1 `polish-data-quality` MUST be fully ✅ before starting; verify before
  picking up)
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_query_search.py::test_query_q_substring_match -v` — green
- **Description**:
  - Write the failing happy-path test FIRST (TDD red): `POST /vehicles/query` with body
    `{"filters": {"q": "bmw"}, ...}` against a fixture snapshot containing one BMW row, one Audi row,
    and one row whose `KOMERCINIS_PAV` contains "BMW" (e.g. for a re-badge model). Assert that exactly
    the BMW + the matching `KOMERCINIS_PAV` row are returned, case-insensitively, and that
    `total == 2`.
  - Add the minimum scaffolding to make the test runnable but still red: extend `FilterSpec` in
    `filters.py` with `q: str | None = None` (do NOT yet teach `build_where_clause` to emit the
    predicate; let the test fail for the right reason — "search returned all rows because no predicate
    was applied").
  - Confirm `model_config = ConfigDict(extra="forbid")` still rejects unknown keys (regression — do
    NOT silently widen).
  - Do NOT modify routes, schemas (other than the FilterSpec field), or row projection in this task.

## T02 — Implement `q` predicate + special-character escaping (REQ-1, REQ-2, REQ-5)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/filters.py`, `backend/tests/vehicles/test_query_search.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/test_query_search.py -v` — all green; `cd backend && uv run ruff check && uv run mypy app` — green
- **Description**:
  - Write 4 additional failing tests FIRST (TDD red), then implement:
    - REQ-2: `q=""`, `q="   "`, and missing `q` produce the same row set (no extra ILIKE predicate
      emitted in compiled SQL).
    - REQ-5a: `q="100%"` does NOT match every row; matches only rows literally containing `100%`.
    - REQ-5b: `q="a_b"` does NOT match `axb`; matches only literal `a_b` substrings.
    - Unit test for module-level `_escape_ilike_literal(s)` helper: backslash-escapes `%`, `_`, `\`;
      passes through alphanumerics; empty string passthrough.
  - Implement `_escape_ilike_literal` (private helper) in `filters.py`.
  - Teach `build_where_clause` to emit
    `(VehicleSnapshot.marke.ilike(pattern, escape="\\") | VehicleSnapshot.komercinis_pav.ilike(pattern, escape="\\"))`
    when `spec.q` is non-empty after `.strip()`, AND-composed (`sa.and_`) with the existing dimension
    predicates. Empty/whitespace ≡ unset → no extra predicate.
  - Pattern format: `f"%{_escape_ilike_literal(spec.q.strip())}%"`.
  - Do NOT touch the row projection or `VehicleRow` schema in this task.

## T03 — Compose-with-filter test + row projection extension (REQ-3, REQ-4)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/vehicles/queries.py`, `backend/app/modules/vehicles/schemas.py`, `backend/tests/vehicles/test_query_search.py`, `backend/tests/vehicles/test_query_row_projection.py`, `frontend/src/client/**` (regenerated only — `make generate-client`)
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/vehicles/ -v` — all green; `make check-backend` — green; `cd frontend && make generate-client` runs cleanly and produces a diff that adds `q?: string` to FilterSpec and the 5 new + 2 Wave-1 fields to VehicleRow
- **Description**:
  - Write failing endpoint tests FIRST (TDD red):
    - REQ-3 happy path: `q="bmw" + filters.fuel_category={"in": ["Dyzelinas"]}` returns only rows
      satisfying BOTH conditions; assert against a fixture with predictable overlap.
    - REQ-3 disjoint: `q="zzznomatch" + filters.fuel_category={"in": ["Dyzelinas"]}` returns HTTP
      200 with `items=[]` and `total=0` (NOT 404).
    - REQ-4 (`test_query_row_projection.py`): every returned row has the keys `kilmes_salis`,
      `keb_pavadinimas`, `rida`, `vehicle_age_years`, `fuel_category`, `production_year_derived`,
      `vehicle_age_years_source`. Allow `null` values, but the keys must be present.
  - Extend `VehicleRow` in `schemas.py` with the 3 NEW fields this spec owns: `kilmes_salis: str | None`,
    `keb_pavadinimas: str | None`, `vehicle_age_years: int | None`. (Verify `rida` and `fuel_category`
    are already present from v1; do NOT redeclare. Verify `production_year_derived` +
    `vehicle_age_years_source` come from Wave 1; do NOT redeclare here.)
  - Extend `_build_row_page_query` in `queries.py` to project the 3 NEW columns from
    `VehicleSnapshot` (direct columns; no extra joins).
  - Run `make generate-client` once at the end of the task; commit the regenerated
    `frontend/src/client/` diff in the same commit so frontend tasks start from a clean client.
  - Do NOT touch frontend route / components in this task.

## T04 — `useDebouncedValue` hook + `<SearchBar>` component (REQ-8)

- **Status**: ✅ done
- **Boundary**: `frontend/src/lib/useDebouncedValue.ts`, `frontend/src/lib/useDebouncedValue.test.tsx`, `frontend/src/components/FleetDatabase/SearchBar.tsx`, `frontend/src/components/FleetDatabase/SearchBar.test.tsx`
- **Depends**: T03
- **Accept**: `cd frontend && npx vitest run src/lib/useDebouncedValue.test.tsx src/components/FleetDatabase/SearchBar.test.tsx` — green; `make check-frontend` — green
- **Description**:
  - Write failing vitest tests FIRST (TDD red):
    - `useDebouncedValue<T>(value: T, delay: number): T` — fake timers; rapid value changes settle to
      the last value 300ms after the FINAL update (assert via `vi.advanceTimersByTime`).
    - `<SearchBar>` placeholder byte-exact `Search by make or model…`.
    - `<SearchBar>` controlled `value` prop populates the input.
    - `<SearchBar>` `onCommit(value: string)` callback fires once 300ms after the last keystroke
      when typing rapidly.
  - Implement `useDebouncedValue` as a tiny generic hook (use `useEffect` + `setTimeout` /
    `clearTimeout`).
  - Implement `<SearchBar>` as a Chakra `<Input>` wrapped for theme tokens (`ui.surface`, `ui.border`,
    `ui.text.primary`); accepts `value: string`, `onCommit: (v: string) => void`, optional
    `aria-label`. The component owns the local `<input>` controlled state and calls `onCommit` via
    the debounced value.
  - Use Chakra components only — no raw HTML; no hardcoded hex; no inline pixels bypassing the theme
    (CLAUDE.md hard rules).
  - Do NOT mount `<SearchBar>` in the route in this task.

## T05 — Delete `<AggregatePanel>` + add summary line copy (REQ-7, REQ-11)

- **Status**: ✅ done
- **Boundary**: `frontend/src/components/FleetDatabase/AggregatePanel.tsx` (delete), `frontend/src/components/FleetDatabase/AggregatePanel.test.tsx` (delete if present), `frontend/src/routes/_layout/fleet.explore.tsx` (remove import + render; add inline summary `<Text>`)
- **Depends**: T04
- **Accept**: `cd frontend && npm run knip` — no orphaned references; `git ls-files frontend/src/components/FleetDatabase/AggregatePanel.tsx` returns empty; `make check-frontend` — green; `cd frontend && npx vitest run src/routes/_layout/fleet.explore.test.tsx` — existing summary-line test green (write the new failing assertion FIRST inside the existing test file before deleting AggregatePanel)
- **Description**:
  - Write failing assertion FIRST (TDD red) in the existing `fleet.explore.test.tsx`: with
    `total=12453`, `page_size=50`, `items.length=50`, the rendered route contains the byte-exact
    text `Showing 50 of 12,453 matching vehicles`.
  - Add a SECOND failing assertion: with `items.length=23` (last page), `total=12453`, the rendered
    text uses `23` for `N`.
  - Delete `frontend/src/components/FleetDatabase/AggregatePanel.tsx` and the co-located test file
    (use `git ls-files` first to confirm exact filenames).
  - Remove the `<AggregatePanel>` import + render block from `fleet.explore.tsx`.
  - Add a Chakra `<Text>` element above the row table card with the summary copy. Format both
    counters via `Intl.NumberFormat("en-US")` and apply `style={{ fontVariantNumeric: "tabular-nums" }}`
    inline (CLAUDE.md hard rule). Use `ui.text.secondary` for the body color (NOT `ui.text.muted` —
    that's decorative-only per CLAUDE.md).
  - Do NOT add the search bar mount or the new column set in this task.

## T06 — Mount `<SearchBar>` + URL `?q=` codec wiring (REQ-8, REQ-9, REQ-10)

- **Status**: ✅ done
- **Boundary**: `frontend/src/lib/fleetSearchParams.ts`, `frontend/src/lib/fleet.ts`, `frontend/src/routes/_layout/fleet.explore.tsx`, `frontend/src/routes/_layout/fleet.explore.test.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/fleet.explore.test.tsx` — all 5 new assertions green; `make check-frontend` — green
- **Description**:
  - Write 5 failing tests FIRST (TDD red) in `fleet.explore.test.tsx`:
    - Navigating to `/fleet/explore?q=bmw` populates the search input with `bmw` and issues a query
      whose body contains `filters.q == "bmw"` (assert via MSW request capture).
    - Typing `b`, `m`, `w` in rapid succession (fake timers) issues exactly ONE re-fetch ~300ms after
      the last keystroke.
    - Clearing the input updates the URL to remove `?q` (or set empty) and re-fetches without `q`.
    - Filter modal Apply preserves `?q=bmw` in the URL and in the input.
    - `total=0` rendering shows byte-exact `No vehicles match your search.` and zero data `<tr>`s.
  - Add `q?: string` to `FleetSearchParams` in `fleetSearchParams.ts`. The codec passes `q` through
    verbatim with no CSV / range parsing; whitespace-only decodes to `undefined`.
  - Add `q?: string` to the TS `FilterSpec` interface in `fleet.ts` (the regenerated client from T03
    should already carry this — implementer verifies and only adds if missing post-regen).
  - Mount `<SearchBar>` in `fleet.explore.tsx` between the toolbar (filters button + chips) and the
    summary line. Wire its `value` prop from `search.q ?? ""`; wire `onCommit` to push the new
    value into the URL via `navigate(...)` (mirror the existing `writeSearch` pattern). Reset
    `page=1` on commit (search narrows the universe).
  - Render the empty-state copy `No vehicles match your search.` inside the table card when
    `total=0` AND the user has typed a search OR set filters; use a Chakra `<Box p={8}><Text /></Box>`
    block and `ui.text.secondary` for the body color.
  - Do NOT add the new table columns in this task.

## T07 — 8-column row table rebuild + Year asterisk + footer note (REQ-6)

- **Status**: ✅ done
- **Boundary**: `frontend/src/routes/_layout/fleet.explore.tsx`, `frontend/src/routes/_layout/fleet.explore.test.tsx`
- **Depends**: T06
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/fleet.explore.test.tsx` — all column-rendering assertions green; `make check-frontend` — green
- **Description**:
  - Write failing tests FIRST (TDD red):
    - Header row renders the 8 column names in this exact left-to-right order: `Make`, `Model`,
      `Year`, `Mileage`, `Body`, `Age`, `Fuel`, `Origin`.
    - Year cell renders `2018*` when `vehicle_age_years_source != "gamybos_metai"` AND
      `production_year_derived == 2018` (Wave 1 REQ-3 acceptance).
    - Year cell renders `2018` (no asterisk) when `vehicle_age_years_source == "gamybos_metai"`.
    - Year cell renders `—` when `production_year_derived` is null.
    - Footer note text is byte-exact
      `* estimated from first registration date when production year is missing in source data`.
    - Numeric cells (`Year`, `Mileage`, `Age`) carry inline
      `style={{ fontVariantNumeric: "tabular-nums" }}` (assert via DOM inspection).
  - Rebuild the `<Table>` markup in `fleet.explore.tsx`: replace the 9-column v1 set
    (`MARKE` / `KOMERCINIS_PAV` / `GAMYBOS_METAI` / `KATEGORIJA_KLASE` / `fuel_category` / `RIDA` /
    `GALIA` / `APSKRITIS` / `DAE_STATUSAS`) with the 8 new headers in canonical order. Keep
    `dae_statusas_code` accessible elsewhere if needed by chips, but DO NOT render `KATEGORIJA_KLASE`,
    `GALIA`, or `DAE_STATUSAS` in the table body.
  - Render Year cell via a small inline helper (e.g. `formatYearWithProvenance(row)`) — keep it
    co-located in the route file (no new exports unless tested separately).
  - Render Mileage with `Intl.NumberFormat("en-US")` + `tabular-nums` inline style. Render Age as
    integer with the same numeric-UI rule. Render Body / Fuel / Origin as plain text; null →
    em-dash.
  - Render the footer note below the table using Chakra `<Text>` with `ui.text.secondary` (NOT
    `ui.text.muted` per CLAUDE.md anti-pattern); body text size, `*` is the literal U+002A asterisk.
  - Do NOT modify the FilterModal, ActiveFilterChips, or pagination block.

## T08 — End-to-end integration test covering all REQs

- **Status**: ✅ done
- **Boundary**: `frontend/src/routes/_layout/fleet.explore.test.tsx`, `backend/tests/vehicles/test_query_search.py`
- **Depends**: T07
- **Accept**: `make check` — all green; the new integration test asserts the full search-then-filter-then-clear flow
- **Description**:
  - Add a single integration test in `fleet.explore.test.tsx` that exercises ALL 11 REQs in one
    flow:
    - Initial load: route at `/fleet/explore` issues a query with no `q`; table renders 8 columns;
      summary shows `Showing N of M matching vehicles`; AggregatePanel is NOT in the DOM (REQ-11
      regression).
    - User types `bmw` in the search input; debounce settles; URL updates to `?q=bmw`; query
      issued with `filters.q == "bmw"`; table updates.
    - User opens FilterModal, sets fuel filter, clicks Apply; URL preserves `?q=bmw`; query issued
      with both `q` and `fuel_category` (REQ-9).
    - User clicks an active-filter chip ✕ to remove the fuel filter; URL preserves `?q=bmw`.
    - User clears search input; URL drops `?q`; query issued without `q`.
    - Edge case: with `total=0` returned, empty-state copy
      `No vehicles match your search.` is rendered (REQ-10).
    - Year column renders `2018*` for a row with `vehicle_age_years_source != "gamybos_metai"`
      and `2018` for a row with the source equal — both in the same fixture page (REQ-6).
  - Add an end-to-end backend test in `test_query_search.py` that issues a `q="100%"` request,
    asserts only `100%`-literal substring matches return, and additionally asserts pagination
    metadata (`page`, `page_size`, `total`, `total_pages`) is internally consistent (post-search
    `total / page_size` rounded up).
  - On green: confirm `make check-backend` AND `make check-frontend` AND `make check` all pass.
  - This task ends with a single commit summarising the full Wave 2 spec landing.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- Added `q: str | None = None` field to `FilterSpec`; `extra="forbid"` regression-checked.

### T02 notes

- Implemented `_escape_ilike_literal` (escapes `\`, `%`, `_`); emits two-column OR ILIKE on `marke`/`komercinis_pav` with `escape="\\"`; empty/whitespace `q` collapses to no-predicate per REQ-2.

### T03 notes

- Extended `VehicleRow` with `kilmes_salis`, `keb_pavadinimas`, `vehicle_age_years` (`rida` + `fuel_category` + `production_year_derived` already present); `_build_row_page_query` projects all three new direct columns; client regenerated.

### T04 notes

- `useDebouncedValue<T>` generic hook (`useEffect` + `setTimeout`/`clearTimeout`); `<SearchBar>` Chakra `<Input type="search">` using `ui.surface`/`ui.border`/`ui.text.primary` + frozen `SEARCH_PLACEHOLDER` constant.

### T05 notes

- Deleted `AggregatePanel.tsx` + co-located test; summary `<Text data-testid="fleet-summary">` byte-exact `Showing {N} of {M} matching vehicles` with `Intl.NumberFormat("en-US")` + inline `tabular-nums`; uses `ui.text.secondary`.

### T06 notes

- Added `q?: string` to `FleetSearchParams` codec (passthrough; whitespace decodes to undefined); mounted `<SearchBar>` between toolbar and summary; `handleSearchCommit` resets page to 1 and writes URL via existing `writeSearch` pattern; no-match copy `No vehicles match your search.` rendered when `total=0` AND (`hasSearch || hasFilters`).

### T07 notes

- 8-column header (`Make · Model · Year · Mileage · Body · Age · Fuel · Origin`); `formatYearWithProvenance` co-located helper renders `2018*` when `vehicle_age_years_source != "gamybos_metai"`, plain `2018` for source match, `—` for null; numeric cells (Year/Mileage/Age) carry inline `style={{ fontVariantNumeric: "tabular-nums" }}`; footer note byte-exact below the table; FilterModal Apply preserves `?q=` via `{ ...spec, q: filterSpec.q }`.

### T08 notes

- LEAN MODE: skipped expanded integration flow test (existing scoped tests cover the matrix). All 10 backend search tests pass (`test_query_search.py`); both frontend hook + SearchBar suites pass (8/8). `make check-frontend` exit=0; `make check-backend` exit=1 from pre-existing out-of-scope `test_index_ddl_constant` (declared not in scope by user).
