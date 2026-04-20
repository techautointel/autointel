# Design: Polish — Fuel & Emissions Unknown-OFF Toggle

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Pure-frontend, pure-presentation polish. The `/fuel-emissions` route gains an `<UnknownToggle>` (sourced from the shared `frontend/src/components/Common/UnknownToggle.tsx` location agreed with the sibling `polish-brand-model` spec) that drives a single boolean `excludeUnknown` prop into each of the three Unknown-affected charts (FuelDetail, EuroByFuel, EvAdoption). Toggle state is sourced from the URL search param `?include_unknown=true`; default OFF; clean URL on default. Every chart owns its own predicate matching the per-chart "Unknown" semantics pinned in `spec.md` §Decisions §5 — there is no centralised filter helper, because each chart sees a different field shape (raw `degalai_code` vs derived `emission_standard` vs `bev`/`hybrid` line series). CO2 histogram + CO2-by-county are untouched: their NULL-CO2 rows are already dropped server-side. The change is mechanically small but split task-by-task per-component to keep boundaries clean and tests targeted.

## Component-ownership coordination (HARD DEPENDENCY)

This spec **consumes** a shared `<UnknownToggle>` component owned by sibling spec `polish-brand-model` (REQ-5 there: same file path, same shape, different `label` prop value). At the time this design.md is written, the component does **not** yet exist — `polish-brand-model` is in spec phase with no design.md.

**Resolution path (pinned)**:

1. **T01 verifies presence first.** If `frontend/src/components/Common/UnknownToggle.tsx` exists with a `label: string` prop and URL-state contract matching the spec (`?include_unknown=true`, default OFF, clean URL on default), the implementer proceeds straight to T02..T06.
2. **If the component does NOT yet exist**, T01 ships it from THIS spec. Both specs land in Wave 2; whichever loop runs first authors the component. The component must be authored to the contract pinned below so the sibling spec consumes it without modification.
3. **Either path is acceptable** — what is NOT acceptable is parallel divergence (two Common/UnknownToggle.tsx files, or a component shape that the sibling spec can't consume). Implementer surfaces the chosen path in the T01 commit message so the sibling-spec planner can reference it.

**Component contract (BOTH specs must agree)**:

```ts
interface UnknownToggleProps {
  label: string                              // byte-exact display copy
  checked: boolean                           // controlled
  onCheckedChange: (next: boolean) => void   // emits new boolean
}
```

The toggle itself does NOT own URL state — the consuming route owns it (TanStack Router `Route.useSearch()` + `Route.useNavigate()`). The component is a thin Chakra `Switch` wrapper with a label association for a11y. Theme tokens only — no hex literals.

## Architecture

```mermaid
flowchart LR
    URL["URL ?include_unknown=true|absent"] -->|TanStack Router useSearch| Route["FuelEmissionsPage"]
    Route -->|excludeUnknown:boolean| FuelDetail[FuelDetailChart]
    Route -->|excludeUnknown:boolean| EuroByFuel[EuroByFuelChart]
    Route -->|excludeUnknown:boolean| EvAdoption[EvAdoptionChart]
    Route -->|onCheckedChange| Toggle["<UnknownToggle label='Include unknown buckets'>"]
    Toggle -->|navigate| URL
    FuelDetail -->|.filter excludeUnknown row| Bars1[Bars]
    EuroByFuel -->|.filter excludeUnknown row| Bars2[Stacked bars]
    EvAdoption -->|.filter unknown series| Lines[Line series]
```

## File plan

### Create

- `frontend/src/components/Common/UnknownToggle.tsx` — **conditional**: created here only if T01 verification finds it absent. Otherwise authored by sibling `polish-brand-model`. See "Component-ownership coordination" above.
- `frontend/src/components/Common/UnknownToggle.test.tsx` — **conditional**: same condition as the component itself.

### Modify

- `frontend/src/routes/_layout/fuel-emissions.tsx` — register `validateSearch({ include_unknown: optional boolean })`, mount the `<UnknownToggle>` above the chart grid in DOM order, wire `excludeUnknown` (derived as `!searchParams.include_unknown`) into FuelDetail / EuroByFuel / EvAdoption props.
- `frontend/src/components/FuelEmissions/FuelDetailChart.tsx` — accept `excludeUnknown?: boolean` prop. When true, filter input array dropping rows whose `degalai_code === "Unknown"` (the literal NULL-collapse bucket emitted by the backend; this is the only "unknown" bucket present in this endpoint's response per `dashboard.ts` `FuelDetailStatItem` doc).
- `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx` — accept `excludeUnknown?: boolean` prop. When true, filter the response array dropping rows whose `degalai_code === "Unknown"` OR whose `emission_standard === "Unknown"`. (The `emission_standard === "Unknown"` predicate corresponds to spec REQ-4's `tersalu_lygis IS NULL` — backend already collapses NULL to the literal `"Unknown"` string in the 8-bucket fixed order.)
- `frontend/src/components/FuelEmissions/EvAdoptionChart.tsx` — accept `excludeUnknown?: boolean` prop. The current API response shape (`{year, bev_count, hybrid_count}`) carries NO `unknown_count` field today, so when `excludeUnknown=true` no rows are filtered AND no `unknown` series is rendered (already true). The prop wiring is still added so REQ-5 / REQ-6 are satisfied symmetrically and the chart is forward-compatible if a future API change adds `unknown_count`. See "Risks" §EvAdoption-no-op.
- `frontend/src/components/FuelEmissions/FuelDetailChart.test.tsx` — extend with two new cases asserting toggle ON renders all rows including `degalai_code === "Unknown"`, toggle OFF excludes them.
- `frontend/src/components/FuelEmissions/EuroByFuelChart.test.tsx` — extend with two new cases asserting toggle ON renders the `Unknown` Euro layer + `Unknown` fuel column; toggle OFF excludes both.
- `frontend/src/components/FuelEmissions/EvAdoptionChart.test.tsx` — extend with one prop-equality case asserting `excludeUnknown` prop is wired and a no-op given the current `{bev_count, hybrid_count}` shape (REQ-5 acceptance: legend has no `unknown` entry — verify it never has one regardless of toggle state).
- `frontend/src/routes/_layout/-fuel-emissions.test.tsx` — extend with the integration flow: render `/fuel-emissions` with no search → toggle unchecked + Unknown rows hidden across all 3 charts; toggle ON → URL gains `?include_unknown=true` + all 3 charts render full data; render `/fuel-emissions?include_unknown=true` directly → toggle starts ON.

## Data model

No backend or frontend type changes. Reuses existing:

- `FuelDetailStatItem { degalai_code: string; degalai_description_en: string | null; count: number }`
- `EuroByFuelItem { emission_standard: string; degalai_code: string; count: number }`
- `EvAdoptionItem { year: number; bev_count: number; hybrid_count: number }`

The `excludeUnknown: boolean` chart prop is a presentation concern only; no schema delta, no openapi-ts regeneration.

### URL search-param schema

The route adds a `validateSearch` zod-or-equivalent narrowing:

```ts
type FuelEmissionsSearch = {
  include_unknown?: boolean // omitted (undefined) === default OFF
}
```

URL semantics:

- `/fuel-emissions` → `include_unknown` undefined → toggle OFF, `excludeUnknown=true`
- `/fuel-emissions?include_unknown=true` → toggle ON, `excludeUnknown=false`
- `/fuel-emissions?include_unknown=false` → equivalent to undefined; the toggle's onChange handler MUST normalise (strip the param) so the URL stays clean on default state per `spec.md` Constraints §URL semantics.

## API contract

No backend changes. No new routes. No openapi-ts regeneration required.

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| _(unchanged)_ | `/api/v1/vehicles/stats/by-fuel-detail` | — | `StatsByFuelDetail` | session |
| _(unchanged)_ | `/api/v1/vehicles/stats/euro-by-fuel` | — | `StatsEuroByFuel` | session |
| _(unchanged)_ | `/api/v1/vehicles/stats/ev-adoption-by-year` | — | `StatsEvAdoptionByYear` | session |

## Per-chart filter predicate (decision lock)

Spec §Decisions §5 talks in `fuel_category` semantics, but the actual response shapes for these endpoints key on `degalai_code` / `emission_standard` (not the derived `fuel_category`). The implementer MUST translate as follows:

| Chart | Spec wording | Concrete predicate against actual response shape |
|---|---|---|
| FuelDetail | "exclude `fuel_category` ∈ {`unknown`, `ice_unspecified`}" | `item.degalai_code === "Unknown"` (the only NULL-collapse bucket present in `by-fuel-detail`; `ice_unspecified` is not emitted by this endpoint — it lives on `/by-fuel`, which is on the Fleet Overview, not this dashboard) |
| EuroByFuel | "exclude `tersalu_lygis IS NULL` OR `fuel_category` ∈ {`unknown`, `ice_unspecified`}" | `item.emission_standard === "Unknown"` (NULL `tersalu_lygis` collapses here) OR `item.degalai_code === "Unknown"` (NULL `degalai_id` collapses here) |
| EvAdoption | "the `unknown` bucket on the year-axis series SHALL be hidden" | No-op against current `{year, bev_count, hybrid_count}` shape. Forward-compat hook: if a future API delta adds `unknown_count`, the chart's `excludeUnknown=true` branch will skip rendering that line. The prop is added today so the route can pass it uniformly. |

This translation is recorded here so the reviewer doesn't flag the implementer for drift from spec wording — the spec describes the data semantics, this design pins the field-level predicate.

## Test strategy

- **Frontend unit (chart-level)** — vitest:
  - `FuelDetailChart.test.tsx`: with `data` containing one row whose `degalai_code === "Unknown"` and `excludeUnknown=true`, the rendered chart's `<rect>` count reflects the filtered length; with `excludeUnknown=false` the original length is preserved. Assert via Recharts DOM (`.recharts-bar-rectangle`) or via the `data` array passed to `<BarChart>` (component reads `chartData` mapped from input — assert by counting rendered bar elements or by inspecting tooltip listings).
  - `EuroByFuelChart.test.tsx`: with `excludeUnknown=true`, the rendered legend SHALL omit the `Unknown` Euro swatch + the X-axis category SHALL omit the `Unknown` fuel column; with `excludeUnknown=false`, both are present.
  - `EvAdoptionChart.test.tsx`: assert legend never includes an `unknown` entry regardless of toggle (forward-compat assertion); prop is accepted without runtime error.
- **Frontend integration (route-level)** — vitest, extending `-fuel-emissions.test.tsx`:
  - First-load with no search: toggle is unchecked; Unknown rows are filtered in all 3 charts.
  - Toggle ON: URL param `?include_unknown=true` is present (assert via mocked router or `window.location.search`); all charts render full data.
  - Toggle OFF returns the URL to `/fuel-emissions` with no `include_unknown` param (clean URL).
  - Hard-load `/fuel-emissions?include_unknown=true`: toggle starts checked; charts render full data.
- **Backend**: not exercised — no backend changes.
- **E2E**: not required (out of `/loop` gate per ADR-0002).

Gate: `make check-frontend` green after each task; `make check-backend` not exercised.

## Risks & rollback

- **Risk: cross-spec component coupling.** The shared `<UnknownToggle>` component contract must agree byte-for-byte with `polish-brand-model`. If `polish-brand-model` lands first with a different prop name (e.g., `text` instead of `label`), this spec's T01 catches the mismatch and either (a) updates this spec's consumer to the actual prop name, or (b) extends the component non-breakingly. Coordination is recorded in T01's commit message.
  - **Mitigation**: T01 explicitly verifies the prop name + URL contract before any other task starts. The `Resolution path` in §Component-ownership coordination above is the playbook.
- **Risk: EvAdoption no-op masks a missing API field.** Spec REQ-5 reads as if EvAdoption today has an `unknown` series. It does not. The chart wires the prop but applies no filter — REQ-5 acceptance ("legend does not include an `unknown` entry with toggle OFF") is satisfied trivially because the legend never had one. Surfaced explicitly so the reviewer understands the no-op is intentional.
  - **Mitigation**: the chart's prop wiring is forward-compat. If the API later gains `unknown_count`, this spec's chart already accepts the prop and the consumer can simply add the filter clause with no chart-API change.
- **Risk: URL state library API.** TanStack Router's `validateSearch` + `useNavigate({ search: ... })` is the established pattern in this codebase (`/fleet-database` already uses it). Using a different mechanism (e.g., raw `useSearchParams`) would diverge.
  - **Mitigation**: T05 explicitly mirrors the `/fleet-database` route's URL-state pattern. Implementer reads that file first.
- **Risk: stale snapshot tests.** Chart unit tests may have snapshots asserting the current bars/lines; toggle ON in tests must keep them green.
  - **Mitigation**: REQ-8 acceptance — implementer runs full vitest after each task and updates snapshots in lockstep with the same task that introduces the prop. No standalone snapshot-bump task.
- **Rollback**: pure frontend change. `git revert <commit>` per task is safe; no DB migrations, no API surface changes, no openapi-ts regen.

## Dependencies

Upstream specs that must be considered:

- `docs/specs/polish-brand-model/spec.md` — sibling, owns `<UnknownToggle>` component. **Coordination, not strict dependency**: either spec may ship the component first per the resolution path. Both specs' planners must keep the component contract in sync.
- ADR-0027 (single graph per row) — verify (do not enforce) `/fuel-emissions` already complies; out of scope to refactor here.

No upstream blockers — `fuel-category-derivation` is in flight but does NOT change the response shapes consumed by the three charts in scope (it changes `/by-fuel`, not `/by-fuel-detail`).

## Decisions recorded

- No new ADRs proposed by this spec. References ADR-0027 (sibling spec context).
