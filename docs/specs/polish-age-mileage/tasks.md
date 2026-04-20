# Tasks: Polish — Age & Mileage dashboard (Wave 2)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Layout collapse to single-column VStack (REQ-1)

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/routes/_layout/age-mileage.tsx`
  - `frontend/src/routes/_layout/-age-mileage-flow.test.tsx`
- **Depends**: —
- **Accept**: `cd frontend && npm test -- -t "age-mileage" --run` — all green; new failing assertion added in step 1 below now passes.
- **Description**:
  - **TDD step 1 (failing test first)**: in `-age-mileage-flow.test.tsx`, add an assertion in the existing happy-path flow that asserts the `data-testid="widgets-grid"` container has NO descendant whose computed `display` is `grid` (or, equivalently, no descendant element whose Chakra-emitted class corresponds to `SimpleGrid`). Watch it fail against the current 2-column layout.
  - Replace the inner `SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}` (the wrapper around the first 5 charts) with a `VStack align="stretch" gap={4}` containing all 5 charts in their existing vertical order, then continue with `<AgeMileageMatrix>` and `<HighMileageSegmentsTable>` below.
  - Drop the now-unused `SimpleGrid` import. (`knip` will flag it if missed.)
  - Vertical order across all 7 widgets MUST remain: ProductionYear → FirstLtRegYear → Mileage → BodyType → AvgMileageByAge → AgeMileageMatrix → HighMileageSegmentsTable.
  - Do NOT touch any chart component file in this task — pure layout edit + test.

## T02 — ProductionYearChart: rotate X-axis ticks -45° (REQ-2)

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/AgeMileage/ProductionYearChart.tsx`
  - `frontend/src/components/AgeMileage/ProductionYearChart.test.tsx`
- **Depends**: —
- **Accept**: `cd frontend && npm test -- ProductionYearChart --run` — all green.
- **Description**:
  - **TDD step 1 (failing test first)**: in `ProductionYearChart.test.tsx`, render the chart against a 33-bucket fixture and assert (a) the rendered SVG contains exactly 33 distinct tick `<text>` nodes whose text content matches the 33 bucket labels, AND (b) at least one of those tick nodes carries a `transform` attribute containing `rotate(-45`. Watch both assertions fail.
  - Update `<XAxis>` to pass `angle={-45}`, `textAnchor="end"`, `interval={0}`, and `height={60}` (or whatever bumped value keeps rotated labels un-clipped — verify against rendered output, not by guessing).
  - Bump `<ResponsiveContainer height>` from 300 → 360 (or the matching bumped value) so the plot area stays readable after the X-axis grows.
  - Do NOT touch the FirstLtRegYearChart, BodyTypeChart, or route file in this task.
  - Re-run `npm run lint` locally before flipping ✅; the existing chart-component lint rules apply.

## T03 — FirstLtRegYearChart: rotate X-axis ticks -45° (REQ-2)

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/AgeMileage/FirstLtRegYearChart.tsx`
  - `frontend/src/components/AgeMileage/FirstLtRegYearChart.test.tsx`
- **Depends**: —
- **Accept**: `cd frontend && npm test -- FirstLtRegYearChart --run` — all green.
- **Description**:
  - **TDD step 1 (failing test first)**: same shape as T02 — assert 33 tick text nodes present AND at least one carries `transform="rotate(-45 …)"`. Watch it fail.
  - Apply the same `<XAxis>` props (`angle={-45}`, `textAnchor="end"`, `interval={0}`, bumped `height`) and the same `ResponsiveContainer` height bump as T02 so the two charts read as a matched pair.
  - This task is intentionally a near-clone of T02 against the sibling component to keep diffs file-scoped and reviewable. Do NOT factor a shared helper — Recharts axis props inline at call sites are the established pattern across the project.

## T04 — BodyTypeChart: switch to horizontal bar layout (REQ-3)

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/AgeMileage/BodyTypeChart.tsx`
  - `frontend/src/components/AgeMileage/BodyTypeChart.test.tsx`
- **Depends**: —
- **Accept**: `cd frontend && npm test -- BodyTypeChart --run` — all green.
- **Description**:
  - **TDD step 1 (failing test first)**: in `BodyTypeChart.test.tsx`, render with a fixture containing the longest realistic body-type label (e.g. `"Lengvasis automobilis"`) and assert (a) the rendered SVG contains a `<g class="recharts-yAxis">` whose tick `<text>` nodes contain that exact string, AND (b) the `<g class="recharts-xAxis">` ticks are numeric (i.e. NOT containing the body-type label strings). Watch both fail against the current vertical-bar implementation.
  - Switch `<BarChart>` to `layout="vertical"`. Move `dataKey="name"` from `<XAxis>` to `<YAxis>`. Set `<XAxis type="number" tickFormatter={formatTick}>` and `<YAxis type="category" dataKey="name" width={…}>` — set `width` (e.g. 160) wide enough to fit the longest expected Lithuanian body-type label without truncation.
  - Preserve insertion order (backend orders top-8 by count desc; do NOT add a client-side sort).
  - Do NOT touch the production-year or first-LT-reg charts.

## T05 — HighMileageSegmentsTable: byte-exact title + subtitle (REQ-4 + REQ-5)

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/AgeMileage/HighMileageSegmentsTable.tsx`
  - `frontend/src/components/AgeMileage/HighMileageSegmentsTable.test.tsx`
- **Depends**: —
- **Accept**: `cd frontend && npm test -- HighMileageSegmentsTable --run` — all green.
- **Description**:
  - **TDD step 1 (failing test first)**: in `HighMileageSegmentsTable.test.tsx`, add two new assertions: (i) `screen.getByText("Most common high-mileage models (RIDA > 200,000 km)")` resolves; (ii) `screen.getByText(/Top 20 \(make, model\) combinations by count.*parts-trader segment identification\./)` resolves AND its computed text matches the byte-exact REQ-5 string with the em-dash `—` (U+2014). Watch both fail against the current title `"High-mileage segments (mileage greater than 200,000 km)"`.
  - Hoist the two strings into module-level constants at the top of `HighMileageSegmentsTable.tsx` (mirrors the `HEADER_PATTERN` precedent at `routes/_layout/age-mileage.tsx`):
    - `const TITLE = "Most common high-mileage models (RIDA > 200,000 km)"`
    - `const SUBTITLE = "Top 20 (make, model) combinations by count among vehicles with mileage over 200,000 km — useful for parts-trader segment identification."`
  - Render `TITLE` inside the existing `<Card.Title>` slot. Add a Chakra `<Text>` element inside `<Card.Header>` directly after `<Card.Title>` containing `SUBTITLE`. The `<Text>` MUST use `color="ui.text.secondary"` (not `ui.text.muted` — fails AA per CLAUDE.md hot rule (a)). Use a `fontSize` token consistent with caption text used elsewhere in the project (e.g. `fontSize="sm"`).
  - Do NOT change the table body, columns, or number formatting — REQ-4/5 are header-only.

## T06 — Integration flow test: layout + title + subtitle end-to-end (REQ-7)

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/routes/_layout/-age-mileage-flow.test.tsx`
- **Depends**: T01, T02, T03, T04, T05
- **Accept**: `cd frontend && npm test -- -age-mileage-flow --run` — all green; `make check-frontend` from repo root green.
- **Description**:
  - Extend the existing happy-path flow in `-age-mileage-flow.test.tsx` to assert the post-polish DOM end-to-end:
    - The new high-mileage table title (REQ-4) renders.
    - The new high-mileage table subtitle (REQ-5) renders with the em-dash byte-exact (use the exact regex from REQ-5).
    - The widgets-grid container does NOT contain a Chakra `SimpleGrid` (assertion from T01 should still hold — keep it).
    - Each of the 7 widget `data-testid`s is still present, in the spec'd vertical order.
  - Empty-path branch is unchanged — do not touch the pointer-404 assertion block.
  - This is the integration-coverage task that prevents regressions from sliding back in via cross-component edits in future polish waves.

## T07 — REQ-6 verification (post-Wave-1 Unknown bucket sanity-check)

- **Status**: ⬜ pending
- **Boundary**:
  - `docs/specs/polish-age-mileage/notes.md` (notes-only; no code edits)
- **Depends**: T01, T02, T03, T04, T05, T06, AND Wave 1 `polish-data-quality` ✅
- **Accept**: a notes.md entry recording (a) the Unknown bucket count from `GET /api/v1/vehicles/stats/by-production-year` against the dev DB after Wave 1 lands, (b) the total-row count from the same response, (c) the percentage = Unknown / total, and (d) confirmation it is ≤ ~3% per the spec § REQ-6 acceptance bullet 2.
- **Description**:
  - This task is **verification-only** — no code or test changes. Per spec § REQ-6 acceptance bullet 3, if Wave 1 has not landed when the rest of this spec is implementer-complete, leave T07 `⬜ pending` and flip the spec's overall status to "ships REQ-1..REQ-5 + REQ-7; REQ-6 deferred".
  - When Wave 1 has landed, manually hit `GET /api/v1/vehicles/stats/by-production-year` against the dev DB (via the running `make backend-dev` server) and inspect the `"Unknown"` bucket's count vs. the total. Record the percentages in `notes.md`.
  - Visually confirm against `/age-mileage` that the `"Unknown"` bar in the Production Year chart is no longer the tallest and is not within an order of magnitude of the largest year bucket. Screenshot optional but recommended; the `design-reviewer` step of `/loop` already screenshots this route.
  - Flip ✅ only when both checks confirm. Do NOT modify `ProductionYearChart.tsx` — REQ-6 explicitly mandates no chart-component change.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty — verification entry to be filled when Wave 1 lands)
