# Implementation notes — polish-fleet-overview-labels

One section per task. Append-only.

## T01 notes

- Attempt 1: green on first run. Wrote test file referencing `./categoryLabels`
  → vitest failed at import resolution (RED confirmed) → wrote
  `categoryLabels.ts` with frozen 18-entry map + two formatters → 10/10 tests
  green.
- Decision: kept `Intl.NumberFormat("en-US")` instance at module scope (one
  formatter constructed per process, reused across calls) — matches the
  CLAUDE.md "use `Intl.NumberFormat('en-US')` for numeric UI values" rule and
  avoids re-allocating a formatter per render.
- Sanity-checked the L1 string carries two `≤` glyphs (one before `50 cm³`,
  one before `45 km/h`) — both U+2264 — to guard against editor/save round-trip
  normalisation regressions.
- Em-dash codepoint check pinned at index 3 of `formatCategoryTick("M1")`:
  layout is `M`(0) `1`(1) ` `(2) `—`(3) ` `(4) `P`(5) … which matches the spec
  description.

## T02 notes

- Attempt 1: 2 tooltip tests + 1 axis-tick test failed (RED). Tooltip text
  comparison was scoped to `container.textContent`, which under
  `renderWithProviders` includes the Chakra/next-themes inline `<script>`
  body (a giant minified theme-class init script) — `textContent` of the
  whole render container therefore returns `<script>…</script>Tooltip text`.
  Wrapped the tooltip in a `<div data-testid="tooltip-host">` and asserted
  on the host's `textContent`, which excludes the unrelated provider
  output.
- Attempt 1 axis-tick failure root cause: Recharts default tick renderer
  word-wraps long strings into multiple `<tspan>` children inside one
  `<text>` (debug dump showed 7 `<tspan>` for one M1 tick — `M1`, `—`,
  `Passenger`, `car`, `(≤8`, `seats)` plus the YAxis `1k`). This breaks
  `textContent` byte-equality because tspans concatenate without
  inter-word whitespace. Fix: switch from `tickFormatter`+style-`tick` to a
  custom `<CategoryTick>` component (a small SVG renderer that emits a
  single `<text>` with the full formatted string and applies the −20°
  rotation in the same node). Single `<text>` element per tick → stable
  `textContent` for tests.
- Attempt 2 (after axis fix): 7/7 component tests + 10/10 unit tests green.
- Prettier-formatted both new test files post-implementation; no logic
  changed.
- `make check-frontend` end-to-end: lint + prettier + tsc + knip + vitest
  (85 test files, all passing). No coverage regression (CategoryChart was
  the only file touched besides the new label module).
- Decision: kept `<CategoryTick>` private (file-local) since the boundary
  forbids touching sibling charts; if other charts (e.g. FuelChart, etc.)
  later need similar tick rotation, that becomes a follow-up refactor task,
  not part of this spec.
- Tooltip is wrapped in `Card.Root` with `style={{ fontVariantNumeric:
  "tabular-nums" }}` per the CLAUDE.md numeric-display rule and the
  decorative-context rule about `cursor="default"` is preserved on the
  outer chart card.
