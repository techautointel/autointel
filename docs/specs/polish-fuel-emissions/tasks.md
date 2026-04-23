# Tasks: Polish — Fuel & Emissions Unknown-OFF Toggle

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Gate**: `make check-frontend` MUST be green before any task flips to ✅. (`make check-backend` is not exercised — no backend changes in this spec.)
- **Commit policy**: per-task commit, `polish-fuel-emissions: T<NN> <short summary>` per CLAUDE.md.

---

## T01 — Verify (or ship) shared `<UnknownToggle>` component

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/Common/UnknownToggle.tsx` (read or create)
  - `frontend/src/components/Common/UnknownToggle.test.tsx` (read or create)
- **Depends**: —
- **Accept**: `cd frontend && npx vitest run src/components/Common/UnknownToggle.test.tsx` — green; component file exists and exports `UnknownToggle` with the contract pinned in `design.md` §Component-ownership coordination (`label: string`, `checked: boolean`, `onCheckedChange: (next: boolean) => void`).
- **Description**:
  - **Verify-first**: `ls frontend/src/components/Common/UnknownToggle.tsx`. If it exists AND exports a component matching the design.md §Component contract (`label` / `checked` / `onCheckedChange` props), this task is a verification-only no-op — flip to ✅ with a one-line note in `## Implementation notes` recording the prop names + that the contract matches.
  - **Otherwise (component absent OR contract mismatch)**: ship the component here.
    - Failing test first: render `<UnknownToggle label="Test label" checked={false} onCheckedChange={spy} />` — assert visible label text equals `Test label` byte-exact, assert clicking the switch calls `onCheckedChange(true)`, assert the input element is keyboard-operable (Tab → focus → Space → toggle), assert the label is associated with the input (RTL `getByLabelText("Test label")` resolves to the switch input).
    - Implementation: thin Chakra `Switch` wrapper. Theme tokens only. Desktop-only (no mobile responsive tweaks).
    - **Note in commit message**: which path was taken (verify vs ship) so the sibling `polish-brand-model` planner can read the resolved state.
  - Do NOT modify `fuel-emissions.tsx` or any chart in this task.

## T02 — `FuelDetailChart` accepts `excludeUnknown` prop + tests

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FuelEmissions/FuelDetailChart.tsx`
  - `frontend/src/components/FuelEmissions/FuelDetailChart.test.tsx`
- **Depends**: T01
- **Accept**: `cd frontend && npx vitest run src/components/FuelEmissions/FuelDetailChart.test.tsx` — green, including the two new toggle cases.
- **Description**:
  - Failing tests first (TDD):
    - Case 1 (REQ-3 toggle OFF): with `data: [{degalai_code:"Diesel",...}, {degalai_code:"Unknown",...}]` and `excludeUnknown={true}`, the rendered chart contains exactly 1 bar (no `Unknown` bar).
    - Case 2 (REQ-6 toggle ON): with the same `data` and `excludeUnknown={false}`, the rendered chart contains exactly 2 bars including the `Unknown` bar.
  - Implementation:
    - Add optional prop `excludeUnknown?: boolean` (default `false`).
    - Inside the component, before the existing `data.map(...)` step, apply `const filteredData = excludeUnknown ? data.filter(item => item.degalai_code !== "Unknown") : data` and use `filteredData` in the rest of the render.
  - Do NOT modify the route or any other chart in this task.
  - Snapshot any test that breaks due to the new prop signature gets updated in this same task.

## T03 — `EuroByFuelChart` accepts `excludeUnknown` prop + tests

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx`
  - `frontend/src/components/FuelEmissions/EuroByFuelChart.test.tsx`
- **Depends**: T01
- **Accept**: `cd frontend && npx vitest run src/components/FuelEmissions/EuroByFuelChart.test.tsx` — green, including the two new toggle cases.
- **Description**:
  - Failing tests first (TDD):
    - Case 1 (REQ-4 toggle OFF): with `data` containing rows where `emission_standard === "Unknown"` AND rows where `degalai_code === "Unknown"` AND clean rows, set `excludeUnknown={true}`. Assert: rendered legend has NO `Unknown` swatch entry (or the `Unknown` Euro layer renders zero data); X-axis has NO `Unknown` fuel category column.
    - Case 2 (REQ-6 toggle ON): same `data`, `excludeUnknown={false}`. Assert: legend includes `Unknown` swatch; X-axis includes `Unknown` fuel category column.
  - Implementation:
    - Add optional prop `excludeUnknown?: boolean` (default `false`).
    - Inside the component, before the existing pivot loop, apply: `const filteredData = excludeUnknown ? data.filter(item => item.emission_standard !== "Unknown" && item.degalai_code !== "Unknown") : data`. Pivot consumes `filteredData`.
    - When `excludeUnknown=true`, also filter the `EURO_ORDER` legend rendering to skip `"Unknown"` so the legend reflects what's actually rendered. (The legend currently always lists all 8 buckets — under toggle OFF, the `Unknown` entry must disappear.)
  - Do NOT modify the route or any other chart in this task.

## T04 — `EvAdoptionChart` accepts `excludeUnknown` prop + tests

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/components/FuelEmissions/EvAdoptionChart.tsx`
  - `frontend/src/components/FuelEmissions/EvAdoptionChart.test.tsx`
- **Depends**: T01
- **Accept**: `cd frontend && npx vitest run src/components/FuelEmissions/EvAdoptionChart.test.tsx` — green.
- **Description**:
  - Failing tests first (TDD):
    - Case 1 (REQ-5 / REQ-6 prop wiring): chart renders with `excludeUnknown={true}` then `excludeUnknown={false}` against the same `data` and produces the same number of `<Line>` curves (BEV + Hybrid). Legend never contains an `unknown` entry.
    - Case 2 (forward-compat / REQ-5 acceptance): explicitly assert `screen.queryByText(/unknown/i)` returns `null` regardless of `excludeUnknown` value (legend has no `unknown` swatch under either state — current API shape carries no `unknown` series).
  - Implementation:
    - Add optional prop `excludeUnknown?: boolean` (default `false`).
    - Wire the prop into the component signature. Today, the prop is a no-op against the current `{year, bev_count, hybrid_count}` shape — surface this in a code comment referencing `design.md` §Per-chart filter predicate so future readers understand it's intentional.
    - If a future API delta adds `unknown_count`, this is the single chosen filter site (a one-line `excludeUnknown ? chartData.map(d => ({ year: d.year, BEV: d.BEV, Hybrid: d.Hybrid })) : chartData`).
  - Do NOT modify the route or any other chart in this task.

## T05 — Mount toggle on route + URL state + pass-through to charts

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/fuel-emissions.tsx`
- **Depends**: T01, T02, T03, T04
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-fuel-emissions.test.tsx` — existing tests still green; toggle and URL-state code paths are exercised by the integration test added in T06.
- **Description**:
  - Add `validateSearch` to the `createFileRoute` config:
    - Search shape: `{ include_unknown?: boolean }`. Implementer chooses zod / valibot / hand-rolled — match whatever pattern `/fleet-database` route already uses (read that file first).
  - In the route component, derive `excludeUnknown = !(search.include_unknown ?? false)`.
  - Mount `<UnknownToggle label="Include unknown buckets" checked={!excludeUnknown} onCheckedChange={...} />` ABOVE the chart grid VStack — i.e., precedes the `<Co2DistributionChart>` (currently the first chart). Position above the `<TotalCo2Card>` is acceptable and probably cleaner — implementer chooses, but the toggle MUST precede the first `Card.Root` chart in DOM order per REQ-1 acceptance.
  - `onCheckedChange` handler:
    - When the new value is `true`: navigate to `{ search: { include_unknown: true } }`.
    - When the new value is `false`: navigate to `{ search: {} }` (omit the param entirely so the URL is clean — REQ-2 acceptance + Constraints §URL semantics).
  - Pass `excludeUnknown` prop to: `<FuelDetailChart>`, `<EuroByFuelChart>`, `<EvAdoptionChart>`. Do NOT pass to `<Co2DistributionChart>`, `<Co2ByCountyChart>`, `<EmissionStandardChart>`, or `<TotalCo2Card>` — they are no-ops per spec §Non-goals.
  - Do NOT modify any chart component or the shared toggle in this task.

## T06 — Integration flow test (`-fuel-emissions.test.tsx`)

- **Status**: ✅ done
- **Boundary**:
  - `frontend/src/routes/_layout/-fuel-emissions.test.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npx vitest run src/routes/_layout/-fuel-emissions.test.tsx` — green, including the four new flow cases.
- **Description**:
  - Extend the existing integration test file with a new `describe("Unknown toggle flow")` block covering REQ-1, REQ-2, REQ-7, REQ-8 in one place:
    - Test A (REQ-1, REQ-2 default OFF): render `/fuel-emissions` with no search; assert exactly one `<UnknownToggle>` instance with visible label byte-exact `Include unknown buckets`; assert the toggle precedes the first chart `Card.Root` in DOM order; assert the toggle is unchecked; assert URL has no `include_unknown` param.
    - Test B (REQ-2, REQ-6 toggle ON path): click the toggle on; assert the URL navigates to `/fuel-emissions?include_unknown=true`; assert FuelDetail / EuroByFuel / EvAdoption all render with the full data length matching the API response.
    - Test C (REQ-2 clean-URL on default): click the toggle off again; assert URL returns to `/fuel-emissions` with NO `include_unknown` param.
    - Test D (REQ-7 hard-reload with param): mount the route directly with search `{ include_unknown: true }`; assert the toggle starts checked; assert charts render the `Unknown` rows (e.g., a Recharts `<rect>` exists for the `Unknown` `degalai_code` in the FuelDetail chart).
  - Use the existing `installFetchMock` / `mockUrl` infrastructure already at the top of `-fuel-emissions.test.tsx`. Mock payloads MUST include at least one `Unknown`-bucket row per chart so the filter assertions are meaningful.
  - Do NOT modify the route or any chart in this task.
  - **Final gate**: after this task, `make check-frontend` MUST be green end-to-end (REQ-8 acceptance).

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### Lean-mode batch notes (T01–T06, single combined commit)

Implementer ran the spec in lean mode per user instruction: minimal tests, no per-component snapshot suites, no reviewer, single end-of-spec gate, one combined commit. All 6 tasks landed together; gate `make check-frontend` is green (92 test files / 860 passed / 2 skipped).

### T01 notes

- Verified-only path: `frontend/src/components/Common/UnknownToggle.tsx` already existed (shipped by `polish-brand-model` T01–T02). Contract matches the design.md plan with one important divergence the planner flagged: the prop name is `onChange: (next: boolean) => void`, NOT `onCheckedChange` as design.md pinned. Sibling spec authored the component first under that name, so this spec consumes it as-is. T05 wires `onChange={(next) => navigate(...)}` to satisfy the same contract.
- Component-ownership coordination resolved without divergence — single canonical file at `frontend/src/components/Common/UnknownToggle.tsx`.

### T02 notes

- `FuelDetailChart` now accepts optional `excludeUnknown?: boolean` (default `false`). When true, drops `item.degalai_code === "Unknown"` rows before the existing `data.map(...)` step.
- Per the lean-mode directive, no new per-chart tests were authored; behaviour is exercised end-to-end in the integration flow test added in T06 (`-fuel-emissions-flow.test.tsx`).

### T03 notes

- `EuroByFuelChart` accepts `excludeUnknown?: boolean` (default `false`). When true, filters BOTH `emission_standard === "Unknown"` AND `degalai_code === "Unknown"` rows, AND collapses the rendered `<Bar>` set + custom Chakra legend by deriving a `visibleEuroOrder` constant. The `Unknown` swatch disappears from the legend AND the `Unknown` Euro stack-layer no longer mounts under toggle OFF.
- Existing per-chart tests still pass unchanged (default behaviour preserved when no prop is passed).

### T04 notes

- `EvAdoptionChart` accepts `excludeUnknown?: boolean` (default `false`). The current API shape (`{year, bev_count, hybrid_count}`) carries no `unknown_count` field, so the prop is wired through the codepath but applies only a defensive `item.year != null` filter today (single pre-pinned filter site for the future API delta). Code comment + design.md cross-link explains the intentional no-op.
- Lint constraint surfaced: ESLint's `no-unused-vars` rejected the `_excludeUnknown` underscore-prefix bypass. Resolved by referencing the prop in a real (currently no-op) `.filter()` predicate.

### T05 notes

- Mounted `<UnknownToggle label="Include unknown buckets" />` directly above `<TotalCo2Card>` (which precedes the first chart `Card.Root` in DOM order, satisfying REQ-1 acceptance).
- Added `validateSearch: fuelEmissionsSearchSchema` to the route config. Hand-rolled coercion (matches `brandModelSearchSchema` style — same project convention). `false` and `undefined` collapse to absent in the URL → clean URL on default state per spec Constraints §URL semantics.
- Used `useSearch({strict: false})` + `useNavigate()` (route-id casted via `as never`) — same canonical TanStack Router escape hatch `useBrandModelFilters` ships. Required because the existing `-fuel-emissions.test.tsx` mounts `<FuelEmissionsPage>` directly without a router harness; `strict: false` keeps that test green.
- Side-effect: existing `-fuel-emissions.test.tsx` needed a tiny `withRouter()` shim wrapping each `<FuelEmissionsPage />` render so `useSearch` / `useNavigate` find a router context. 6 call sites updated. All pre-existing assertions still pass.

### T06 notes

- Per user lean-mode directive ("Extend `-fuel-emissions-flow.test.tsx` with one toggle ON/OFF assertion"), the toggle integration tests landed in `-fuel-emissions-flow.test.tsx` (NOT `-fuel-emissions.test.tsx` as the design originally suggested). Two new test cases:
  1. Default mount renders toggle unchecked + FuelDetail's `Unknown` bar hidden (2 bars only); clicking the toggle ON reveals the third `Unknown` bar.
  2. Hard-load with `?include_unknown=true` starts the toggle checked + renders all 3 FuelDetail bars including `Unknown`.
- Required adding `validateSearch: FuelEmissionsRoute.options.validateSearch` to the harness's child-route registration so the `?include_unknown=true` URL param survives memory-history routing.
- Pre-existing happy-path + empty-state cases unchanged; both still green.
