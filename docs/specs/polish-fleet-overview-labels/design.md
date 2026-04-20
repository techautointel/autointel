# Design: Polish Fleet Overview Category Labels

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Introduce a small frontend-owned constant module `categoryLabels.ts` co-located with `CategoryChart.tsx` that exports a frozen `Record<string, string>` mapping each of the 18 known EU vehicle classification codes to a short EN label (byte-stable, sourced from the spec's canonical table). Update `<CategoryChart>` to (a) thread both `code` and `count` through `chartData` instead of pre-flattening to `{name, value}`, (b) format axis ticks via a custom `<XAxis tick={...}>` render prop that emits `{Code} — {Label}` (em-dash U+2014) for known codes and the bare `{Code}` for unknown ones, and (c) wire a custom `<Tooltip content={...}>` component that emits `{Label} ({Code}): {count_formatted}` for known codes and `{Code}: {count_formatted}` for unknown ones, with `count_formatted = new Intl.NumberFormat("en-US").format(count)`. The backend wire format and `CategoryStatItem.kategorija_klase_description_en` field are unchanged — this spec deliberately ignores the backend description in favor of a frontend-owned, byte-pinned EN table (the backend description is Lithuanian-derived and not aligned with the spec's canonical strings). No new shared lib, no theme-token changes, no chart geometry/sort/palette changes.

## Architecture

```mermaid
flowchart LR
    A[CategoryStatItem fixture] --> B[CategoryChart]
    B --> C[categoryLabels lookup]
    C -->|known code| D[Code — Label tick / Label Code count tooltip]
    C -->|unknown code| E[raw Code tick / Code count tooltip]
```

## File plan

Files this feature will create or modify.

### Create
- `frontend/src/components/FleetOverview/categoryLabels.ts` — frozen 18-key `CATEGORY_LABELS_EN` map + `formatCategoryTick(code)` + `formatCategoryTooltip(code, count)` pure helpers (the helpers keep the em-dash + `Intl.NumberFormat` formatting in one place so tests can assert byte-exact output without going through Recharts).
- `frontend/src/components/FleetOverview/categoryLabels.test.ts` — pure-function unit tests for the lookup table (REQ-3) and the two formatter helpers (REQ-1 known-code path + REQ-2 unknown-code fallback + U+2014 code-point assertion).
- `frontend/src/components/FleetOverview/CategoryChart.test.tsx` — component-level vitest covering REQ-1 + REQ-2 against rendered axis tick / tooltip DOM (renders the chart inside the project's test wrapper, asserts tick text via the SVG `<text>` content, asserts tooltip text by activating Recharts' tooltip with a payload).

### Modify
- `frontend/src/components/FleetOverview/CategoryChart.tsx` — preserve `code` alongside `count` in `chartData`, replace `<XAxis dataKey="name" />` with a `tickFormatter` (or `tick` render prop) wired to `formatCategoryTick`, replace bare `<Tooltip />` with `<Tooltip content={CategoryTooltip} />` where `CategoryTooltip` is a small in-file component that delegates to `formatCategoryTooltip`. Top-N slice, Card.Root chrome, theme tokens, palette, and animation flag stay byte-identical.

## Data model

Frontend-only TypeScript constant; no DB, no Pydantic, no OpenAPI delta.

```ts
// categoryLabels.ts (sketch — not authoritative; spec table is)
export const CATEGORY_LABELS_EN: Readonly<Record<string, string>> = Object.freeze({
  M1: "Passenger car (≤8 seats)",
  // ...18 entries total, byte-exact per spec.md "Label table (canonical)"
})

export function formatCategoryTick(code: string): string
export function formatCategoryTooltip(code: string, count: number): string
```

Code points to preserve byte-exact (assert in tests):
- `—` U+2014 EM DASH (separator between code and label in tick)
- `≤` U+2264, `≥` U+2265 (range bounds in labels)
- `–` U+2013 EN DASH (numeric range separator inside labels, e.g. `3.5–12t`)
- `³` U+00B3 (in `cm³`)

## API contract

No API changes. The existing `GET /api/v1/vehicles/stats/by-category` endpoint already returns `{kategorija_klase_code, kategorija_klase_description_en, count}[]`; this spec uses only `kategorija_klase_code` and `count` and ignores the backend's `_description_en` (frontend owns the EN copy per spec). No `make generate-client` regen needed.

## Test strategy

- **Unit (vitest, `categoryLabels.test.ts`)**:
  - `CATEGORY_LABELS_EN` has exactly the 18 spec keys (set equality on `Object.keys`).
  - Each value matches the byte-stable spec string (inline assertion per row, not snapshot — keeps diffs explicit).
  - `formatCategoryTick("M1") === "M1 — Passenger car (≤8 seats)"`; em-dash is U+2014 (assert `tick.includes("—")` and `tick.charCodeAt(2) === 0x2014` for one fixture).
  - `formatCategoryTick("Z9") === "Z9"` (REQ-2 unknown-code fallback; no em-dash).
  - `formatCategoryTooltip("M1", 1234) === "Passenger car (≤8 seats) (M1): 1,234"` (REQ-1 known-code; comma-grouped via `Intl.NumberFormat("en-US")`).
  - `formatCategoryTooltip("Z9", 42) === "Z9: 42"` (REQ-2 unknown-code).
- **Component (vitest + RTL, `CategoryChart.test.tsx`)**:
  - Render `<CategoryChart data={[{kategorija_klase_code: "M1", kategorija_klase_description_en: null, count: 1234}]} />` inside the project's Chakra test wrapper; assert at least one SVG `<text>` element exists whose textContent equals `M1 — Passenger car (≤8 seats)`.
  - Render an unknown-code fixture (`Z9`); assert SVG `<text>` content equals `Z9` (no em-dash). Spy on `console.warn`/`console.error` to confirm REQ-2 emits no console output.
  - Tooltip text: render a fixture, dispatch a Recharts mouse-over (or render `<CategoryTooltip>` directly with a synthetic `payload`), assert tooltip DOM contains the expected `Label (Code): count` / `Code: count` strings byte-exact.
- **No backend tests** (no backend changes).
- **No e2e**; design-reviewer can manually verify on `/` route post-implementation.

Test runner: `npx vitest run frontend/src/components/FleetOverview/CategoryChart.test.tsx frontend/src/components/FleetOverview/categoryLabels.test.ts` from the `frontend/` directory; `make check-frontend` is the gate.

## Risks & rollback

- **Risk**: Recharts axis-tick width at 1280px viewport may overflow when `M3 — Bus (>5t)`-style strings replace bare `M3`. Spec allows tick rotation or abbreviation as implementer choice.
  - **Mitigation**: Implementer can add `<XAxis interval={0} tick={{angle: -20, textAnchor: "end"}} height={64}>` or similar; design-reviewer verifies no clipping/overlap at 1280px on `/`.
- **Risk**: Spec's label strings contain non-ASCII glyphs (`≤`, `–`, `³`) — editor/save round-trips can silently normalize these.
  - **Mitigation**: Code-point assertion in `categoryLabels.test.ts` for at least the em-dash (REQ-1 acceptance) and one `≤`-bearing label catches normalization regressions.
- **Risk**: Backend `kategorija_klase_description_en` drift — backend currently returns a Lithuanian-derived EN string; this spec deliberately ignores it. Future backend changes to that field have no effect on the chart.
  - **Mitigation**: None needed; spec explicitly scopes the rename frontend-only. Documented in this design doc + the component's top-of-file comment (implementer should add a one-liner).
- **Rollback**: Pure additive (one new module + one component edit); `git revert <commit>` is safe. No migration, no API, no theme.

## Dependencies

Upstream specs that must be done first:
- `docs/specs/polish-fleet-overview-labels/spec.md` (this feature)
- `docs/specs/fleet-overview-dashboard/` is already shipped — `<CategoryChart>` exists and is wired into the `/` route.

## Decisions recorded

- `docs/decisions/0021-*.md` — Chakra UI v3 + theme tokens (no raw hex, no inline pixel bypass). This spec preserves the existing `Card.Root` chrome and `system.token.var(...)` color references untouched; the change is text-only.
