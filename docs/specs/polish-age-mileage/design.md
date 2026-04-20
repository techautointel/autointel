# Design: Polish — Age & Mileage dashboard (Wave 2)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Pure frontend polish on the existing `dashboard-age-mileage` shell. Five
small, file-scoped edits realize REQ-1..REQ-5; no new components, no new
hooks, no new theme tokens. Each chart's visual fix is its own task to
keep diffs small and reviewable. Layout collapses from
`SimpleGrid columns={{base: 1, lg: 2}}` to a single-column `VStack` per
ADR-0027 (one task, one file). The two histogram charts (Production
Year and First LT Reg Year) gain `angle={-45}`, `textAnchor="end"`,
`interval={0}`, plus a bumped `XAxis height` and chart container
`minHeight` so rotated labels are not clipped (separate task per chart
file). The Body Type chart switches to Recharts' "vertical" layout
(horizontal bars) so multi-word Lithuanian labels render along the Y
axis without rotation. The high-mileage segments table receives a
byte-exact title swap and a new subtitle `Text` element styled with
`ui.text.secondary` (NOT `ui.text.muted` — fails AA per CLAUDE.md hot
rule (a)). REQ-6 is verification-only against the post-Wave-1 dev DB and
is captured as a notes-only task; the response shape from the
production-year endpoint is stable across Wave 1 so no chart code
changes. REQ-7 is satisfied as a side-effect of updating each
component's existing vitest file in lockstep with its code change.

## Architecture

```mermaid
flowchart LR
    R["/age-mileage route<br/>(VStack single-column)"] --> P[ProductionYearChart<br/>XAxis -45° interval=0]
    R --> F[FirstLtRegYearChart<br/>XAxis -45° interval=0]
    R --> M[MileageChart<br/>unchanged]
    R --> B[BodyTypeChart<br/>BarChart layout=vertical]
    R --> A[AvgMileageByAgeLine<br/>unchanged]
    R --> X[AgeMileageMatrix<br/>unchanged]
    R --> H[HighMileageSegmentsTable<br/>new title + subtitle]
```

No backend code path changes. The 7 React-Query fan-out fetches in
`age-mileage.tsx` (pointer + 7 stats) are untouched.

## File plan

### Create

(none)

### Modify

- `frontend/src/routes/_layout/age-mileage.tsx` — replace the inner
  `SimpleGrid columns={{base: 1, lg: 2}}` wrapper with a `VStack
  align="stretch" gap={4}`. Drop the `SimpleGrid` import. Vertical
  order of the 7 widgets preserved 1:1.
- `frontend/src/components/AgeMileage/ProductionYearChart.tsx` — add
  `angle={-45}`, `textAnchor="end"`, `height={…}` to `<XAxis>`; bump
  `<ResponsiveContainer height>` (or wrapper `<Box minH>`) so rotated
  tick labels are not clipped.
- `frontend/src/components/AgeMileage/ProductionYearChart.test.tsx` —
  update / extend assertions to verify the rotation props are applied
  and all 33 ticks are present in the SVG.
- `frontend/src/components/AgeMileage/FirstLtRegYearChart.tsx` — same
  edits as ProductionYearChart.
- `frontend/src/components/AgeMileage/FirstLtRegYearChart.test.tsx` —
  same assertion updates.
- `frontend/src/components/AgeMileage/BodyTypeChart.tsx` — switch to
  `<BarChart layout="vertical">`, swap the `XAxis`/`YAxis`
  `type`/`dataKey` axes, give the Y axis enough `width` to fit the
  longest Lithuanian body-type label without truncation.
- `frontend/src/components/AgeMileage/BodyTypeChart.test.tsx` — assert
  `layout="vertical"`, `<XAxis type="number">`, and
  `<YAxis type="category" dataKey="name">` are present; assert label
  text is rendered (no rotation).
- `frontend/src/components/AgeMileage/HighMileageSegmentsTable.tsx` —
  replace `Card.Title` text with the byte-exact REQ-4 string; add a
  `Text` subtitle (REQ-5 byte-exact, em-dash `—`,
  `color="ui.text.secondary"`) inside `Card.Header` directly above the
  table body.
- `frontend/src/components/AgeMileage/HighMileageSegmentsTable.test.tsx`
  — assert both byte-exact strings via
  `screen.getByText("Most common high-mileage models (RIDA > 200,000 km)")`
  and the regex from REQ-5.
- `frontend/src/routes/_layout/-age-mileage-flow.test.tsx` — extend the
  existing happy-path flow test to (a) assert the new title +
  subtitle copy renders end-to-end, (b) assert no `SimpleGrid` wrapper
  is present (or assert the widgets-grid has `flex-direction: column`
  / Chakra VStack class). No new flow file; we extend the existing
  one in lockstep.

## Data model

No type changes. The TypeScript shapes
(`StatsByProductionYear`, `StatsByFirstLtRegYear`, `StatsByBodyType`,
`StatsHighMileageSegments`) at `frontend/src/lib/dashboard.ts` are
already byte-stable across Wave 1 (the Wave 1 backend rework keeps the
same response shape for `/api/v1/vehicles/stats/by-production-year`).

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| (none added) | — | — | — | — |

No `make generate-client` regeneration needed. The 7 stats endpoints
plus the snapshot pointer endpoint already exist and are unchanged by
this spec.

## Test strategy

- **Unit (vitest)**: each chart component test file gets the new
  assertions colocated next to existing ones. Pattern follows the
  existing `ProductionYearChart.test.tsx` ResizeObserver +
  `getBoundingClientRect` polyfill setup so Recharts renders inside
  jsdom.
  - `ProductionYearChart.test.tsx`: assert the SVG contains all 33
    expected tick `<text>` elements; assert the XAxis-emitted `<text>`
    nodes carry `transform="rotate(-45 …)"` (Recharts emits
    rotation as an SVG transform on the tick text node) OR assert the
    component-prop wiring via a snapshot of the React tree's `XAxis`
    element. Prefer asserting on the rendered SVG attribute since the
    spec acceptance is "labels rotated -45°" not "the prop is wired".
  - `FirstLtRegYearChart.test.tsx`: same shape.
  - `BodyTypeChart.test.tsx`: assert `<XAxis type="number">` and
    `<YAxis type="category">` orientation by inspecting the rendered
    SVG axis groups (Recharts assigns `class="recharts-xAxis"` /
    `class="recharts-yAxis"`, and category axes render `<text>` ticks
    with the bucket strings). Assert the longest bucket label string
    is fully present (no truncation ellipsis) in the DOM.
  - `HighMileageSegmentsTable.test.tsx`: assert the two byte-exact
    strings from REQ-4 and REQ-5; assert the subtitle's computed
    `color` token is `ui.text.secondary` (or via inline style /
    Chakra-emitted className — match the precedent used in
    `MileageChart.test.tsx` if any subtitle-color assertions exist).
- **Integration (vitest)**:
  `frontend/src/routes/_layout/-age-mileage-flow.test.tsx` extended.
  Assert the new title + subtitle render in the happy-path flow.
  Assert there is no `SimpleGrid`-emitted CSS grid wrapper inside the
  `widgets-grid` container (the post-fix tree is pure VStack).
- **E2E**: not in scope. `/loop` invokes `design-reviewer` post-impl,
  which screenshots `/age-mileage` and runs axe-core — that is the
  visual verification gate for the rotated-tick overlap risk on a
  1280px viewport.
- **Gate**: `make check-frontend` (eslint + prettier --check + tsc +
  knip + vitest). Backend gate untouched but should remain green.

## Risks & rollback

- **Risk**: `interval={0}` with 33 ticks at -45° rotation may still
  overlap on a sub-1280px container. Recharts does not guarantee
  collision-free placement when ticks are forced.
  - **Mitigation**: bump `XAxis height` (≥60px so rotated labels have
    vertical room) and `ResponsiveContainer height` (≥360px to keep
    the plot area readable after the X-axis grows). Final visual
    check happens in the `design-reviewer` step of `/loop`. If that
    step flags overlap on 1280px, append a `Tdesign-N` task to widen
    the chart container or skip every other tick (acceptance allows
    deferring the "no overlap" sub-criterion if a follow-up is
    explicitly noted in `notes.md`).
- **Risk**: Recharts' `layout="vertical"` for the body-type chart
  inverts the axis-prop semantics (X becomes the value axis, Y becomes
  the category axis). Easy to typo; existing `XAxis dataKey="name"`
  must move to `YAxis dataKey="name"` and the `tickFormatter` for `k`
  / `M` formatting must move from `YAxis` to `XAxis`.
  - **Mitigation**: TDD — write the failing assertion against
    `<XAxis type="number">` and `<YAxis type="category" dataKey="name">`
    BEFORE the implementation flip. A search of the rendered SVG for
    the longest bucket string ("Lengvasis automobilis" or similar)
    catches truncation visually as well.
- **Risk**: The high-mileage subtitle uses an em-dash (U+2014). A
  copy-paste through a tool that normalizes to `--` or hyphen-minus
  would silently fail the regex assertion.
  - **Mitigation**: Hoist the subtitle string to a module-level
    `const` (mirrors the `HEADER_PATTERN` precedent at
    `age-mileage.tsx:72`) so the test file imports the same
    constant; this guarantees byte parity between source and
    assertion. The test ALSO asserts the literal regex from the spec
    so a constant drift trips the gate.
- **Risk**: Wave 1 (`polish-data-quality`) has not landed yet. REQ-6
  cannot be flipped to ✅ without Wave 1's derived production-year
  rollout reducing the Unknown bucket to ~3%.
  - **Mitigation**: REQ-6 is verification-only. The corresponding
    task (T07) is gated on Wave 1 ✅ and is allowed to remain
    `⬜ pending` if Wave 1 is incomplete. Per spec § REQ-6 acceptance
    bullet 3, the REQ is deferred (not blocking) when the dependency
    is unmet. Spec REQ-1..REQ-5 + REQ-7 are unblocked and ship now.
- **Rollback**: `git revert <commit>` per task. No DB / migration / API
  changes — pure frontend revert is safe and complete.

## Dependencies

Upstream specs:
- `docs/specs/polish-data-quality/spec.md` — Wave 1 sequential blocker
  (gates REQ-6 verification only; REQ-1..REQ-5 + REQ-7 are
  independent).
- `docs/specs/dashboard-age-mileage/spec.md` — original dashboard
  shipping spec; this polish operates on its outputs.

## Decisions recorded

- ADR-0027 — single graph per row (drives REQ-1's layout collapse).
- ADR-0028 — derived production-year + asterisk provenance (Wave 1;
  drives REQ-6 verification only).
