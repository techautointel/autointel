# Tasks: Polish Fleet Overview Category Labels

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Scaffold `categoryLabels.ts` + failing pure-function tests (REQ-1 happy path, REQ-2 fallback, REQ-3 table)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/FleetOverview/categoryLabels.ts`, `frontend/src/components/FleetOverview/categoryLabels.test.ts`
- **Depends**: —
- **Accept**: `cd frontend && npx vitest run src/components/FleetOverview/categoryLabels.test.ts` — all green
- **Description**:
  - Write the test file FIRST (TDD; tests must fail before implementation lands):
    - REQ-3: `Object.keys(CATEGORY_LABELS_EN).sort()` set-equals the 18 spec codes (`M1, M2, M3, N1, N2, N3, O1, O2, O3, O4, L1, L2, L3, L4, L5, L6, L7, T`); each value byte-equals the spec table string (inline per-row assertions, not snapshot).
    - REQ-1: `formatCategoryTick("M1")` returns exactly `"M1 — Passenger car (≤8 seats)"`; assert the separator code-point is U+2014 (e.g. `result.charCodeAt(3) === 0x2014`); assert one `≤`-bearing label (`L1`) preserves U+2264.
    - REQ-1: `formatCategoryTooltip("M1", 1234)` returns exactly `"Passenger car (≤8 seats) (M1): 1,234"` (comma grouping via `Intl.NumberFormat("en-US")`).
    - REQ-2: `formatCategoryTick("Z9")` returns `"Z9"` (no em-dash, no spaces); `formatCategoryTooltip("Z9", 42)` returns `"Z9: 42"`.
  - Implement `categoryLabels.ts`: frozen `CATEGORY_LABELS_EN` map (18 entries, byte-exact per spec table), `formatCategoryTick(code)`, `formatCategoryTooltip(code, count)`. Pure functions; no React, no Recharts imports.
  - Do NOT touch `CategoryChart.tsx` in this task.

## T02 — Wire `<CategoryChart>` to use the lookup + add component test (REQ-1 + REQ-2 end-to-end render)

- **Status**: ⬜ pending
- **Boundary**: `frontend/src/components/FleetOverview/CategoryChart.tsx`, `frontend/src/components/FleetOverview/CategoryChart.test.tsx`
- **Depends**: T01
- **Accept**: `cd frontend && npx vitest run src/components/FleetOverview/CategoryChart.test.tsx` — all green; AND `make check-frontend` from repo root — all green
- **Description**:
  - Write the component test FIRST (TDD):
    - Known-code render (REQ-1): mount `<CategoryChart data={[{kategorija_klase_code: "M1", kategorija_klase_description_en: null, count: 1234}]} />` inside the project's Chakra test wrapper; query the rendered SVG and assert at least one `<text>` element's `textContent === "M1 — Passenger car (≤8 seats)"`. Activate the tooltip (either render `<CategoryTooltip>` directly with a synthetic `{active: true, payload: [{payload: {code: "M1", count: 1234}}]}` prop, or fire a `mouseover` on the `<Bar>`); assert the tooltip DOM contains `Passenger car (≤8 seats) (M1): 1,234` byte-exact.
    - Unknown-code render (REQ-2): mount with `kategorija_klase_code: "Z9"`; assert SVG `<text>` content equals `"Z9"` (no em-dash); assert tooltip text equals `"Z9: 42"` byte-exact. Spy on `console.warn` + `console.error` and assert neither was called.
  - Modify `CategoryChart.tsx`:
    - Change `chartData` mapping to preserve `code` + `count` (e.g. `{code, count}`) instead of pre-flattening to `{name, value}`.
    - Set `<XAxis dataKey="code" tickFormatter={formatCategoryTick} ... />`. If labels overflow at 1280px, add tick rotation (e.g. `tick={{angle: -20, textAnchor: "end"}}` + `height` bump) — implementer's choice per spec Constraints; do NOT change palette, sort order, top-N slice, or `Card.Root` chrome.
    - Update `<Bar dataKey="value" />` → `<Bar dataKey="count" />` to match the new key.
    - Replace bare `<Tooltip />` with `<Tooltip content={CategoryTooltip} />` where `CategoryTooltip` is a small in-file functional component that reads `payload[0].payload.code` + `.count` and delegates to `formatCategoryTooltip`.
    - Add a one-line top-of-file comment noting that the EN labels are frontend-owned (per `polish-fleet-overview-labels` spec) and the backend's `kategorija_klase_description_en` is intentionally ignored.
  - Do NOT touch `categoryLabels.ts` (locked by T01); do NOT touch any sibling chart, the route file, or theme.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty — to be filled by implementer after first attempt)
