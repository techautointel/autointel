# Design review — fleet-overview-emissions-widgets

## Iteration 1 — 2026-04-27T10:18Z

**Verdict**: NEEDS-WORK

**Routes reviewed**:
- `/` (desktop 1440×900) — populated against `sample-emissions.csv` (14 rows, snapshot 2026-01-01)
  - Full page screenshot: `docs/specs/fleet-overview-emissions-widgets/design-review/index-desktop-fixture.png`
  - Charts row 2 close-up: `docs/specs/fleet-overview-emissions-widgets/design-review/charts-row-2-fixture.png`
- `/` (desktop 1440×900) — populated against the 2.3M-row publisher CSV: reused qa-engineer Pass 1 captures
  - Powertrain donut: `.playwright-mcp/T08-pass1-powertrain.png`
  - Emission-standard bar chart: `.playwright-mcp/T08-pass1-emissions.png`

**Deterministic gates**:
- axe-core violations: 0 (no critical / no serious)
- Contrast failures: none on rendered text (BG `ui.surface` #FFFFFF, titles `ui.text.primary` slate-900, axis labels Recharts default ~slate-700 — all ≥7:1)
- Console errors after login: 0 (the `/api/v1/users/me` 401 on the pre-login probe is the standard auth-guard signal, not a JS error)
- HTTP responses on the happy path: all 200 (`/snapshots/latest`, `/stats/by-powertrain`, `/stats/by-emission-standard`, plus the 6 inherited stats endpoints)

**Rubric scores** (1–5; ≤3 = fix required)

| § | Item | Score | Reason |
|---|---|---|---|
| §1 | Visual hierarchy | **3** | Powertrain donut puts the *single accent color* on the wrong slice — `index === 0` in the data array means the **first-listed** bucket (BEV) wears `ui.primary`. In production this is a 1% sliver while the dominant 55% Unknown wedge is muted gray. The accent should follow data importance, not insertion order. |
| §2 | Whitespace / density | 4 | Card padding `p={4}` is consistent with the other 5 charts; ResponsiveContainer height 300 matches. The donut and bar chart both have appropriate breathing room inside the 534×386 card. |
| §3 | Typography scale | 4 | Card title `fontSize="md"` matches the existing 5 charts. Y/X-axis ticks use Recharts defaults (small slate). No rogue inline sizes. Minor: numeric tick text doesn't carry `tabular-nums`, shared with the rest of the chart family — out of scope for this iteration. |
| §4 | Color usage | **3** | `ui.text.muted` (#94A3B8) is being used as a chart-data fill on the donut. Per CLAUDE.md `## Stack` Frontend UI section + Rubric §10's "anti-patterns" list, this token is decorative-only at 2.45:1 on white — it's a *foreground-text-secondary* token, not a chart-series color. The OwnerType-style two-slice pattern that PowertrainChart copied works for binary categories but degrades to "three indistinguishable grays" with 4 slices. |
| §5 | Alignment / grid | 4 | Both new charts tile cleanly inside `<SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>` next to AgeChart / OwnerTypeChart. No misalignment. |
| §6 | Charts (Tufte / Cleveland) | **2** | Two issues: (a) `<YAxis>` lacks `allowDecimals={false}`, so with small fixtures Recharts renders fractional integer-count ticks (`0, 0.75, 1.5, 2.25, 3` for an 8-bar count chart — see `charts-row-2-fixture.png`). Vehicle counts cannot be 0.75. (b) `<XAxis interval={0}>` forces all 8 labels but at the lg-2-col card width (~534px), labels collide in production renders — see `T08-pass1-emissions.png` where `Euro 1Euro 2Euro 3Euro 4Euro 5Euro 6OtherUnknown` runs together with no whitespace. Both are concrete chartjunk / chrome-that-lies issues. |
| §7 | Interaction states | 4 | Loading state participates in the existing single-spinner branch (verified via T07 vitest tests). Error state renders the byte-exact `Failed to load dashboard data.` alert + Retry. Empty state already verified via qa-engineer Pass 2. Tooltips render on hover. Hover/focus visible. |
| §8 | Mobile / responsive | N/A | Out of scope per rubric §8 (desktop-only project). |
| §9 | Accessibility (rubric items not covered by axe) | 4 | Both charts have `role="region"` + descriptive `aria-label`. Card titles use `as="h2"` so the heading order h1→h2 is contiguous. No keyboard traps observed. |
| §10 | Chakra v3 + theme tokens | **3** | Card chrome (bg / border / radius) and primary fill all use theme tokens — no hex literals. **But** `ui.text.muted` is being used as a chart-data fill on the donut, which CLAUDE.md just tightened against in `## Stack`: "no hardcoded hex colors, no inline pixel values that bypass the theme" plus the rubric §10 anti-pattern bullet "ui.text.muted is not a body-text token … Use it only for non-text decorative elements". A chart series fill is not decorative — it carries data. |
| §11 | Proven UI patterns | 4 | Card chrome, `cursor="default"`, single-accent intent, ResponsiveContainer height 300 — all match the existing pattern. The single-accent intent is undermined by the index-zero accent assignment (see §1). |
| §12 | Hygiene | 5 | Zero console errors after login. Zero JSON-as-HTML responses. No layout shift after initial paint. All happy-path responses 200. |

**Fixes** (ordered by impact; each names a specific file and a specific change)

1. **[§1, §11 #4 — Powertrain donut accent goes to the wrong slice]**
   - **File**: `frontend/src/components/FleetOverview/PowertrainChart.tsx`
   - **Currently** (line 71–73):
     ```tsx
     {chartData.map((entry, index) => (
       <Cell key={entry.name} fill={index === 0 ? PRIMARY_FILL : MUTED_FILL} />
     ))}
     ```
   - **Change**: compute the index of the largest non-zero slice once, then apply `PRIMARY_FILL` to that index. Keep `chartData` insertion order intact (the spec mandates the fixed `BEV → Hybrid → ICE → Unknown` order from the backend; only the *visual accent target* changes):
     ```tsx
     const focalIndex = chartData.reduce(
       (best, item, idx, arr) => (item.value > arr[best].value ? idx : best),
       0,
     )
     // …
     {chartData.map((entry, index) => (
       <Cell key={entry.name} fill={index === focalIndex ? PRIMARY_FILL : MUTED_FILL} />
     ))}
     ```
   - **Why**: with the production fleet (Unknown ≈ 55%, ICE ≈ 39%, Hybrid ≈ 5%, BEV ≈ 1%) the current code paints BEV blue and the dominant 55% wedge gray — the eye is drawn to a near-invisible sliver. The OwnerTypeChart docstring (line 8) and rubric §11 #4 both spell out the convention: focal/largest = `ui.primary`, non-focal = gray.

2. **[§4 #3, §6 #4, §10 anti-pattern — `ui.text.muted` as a chart-data fill]**
   - **File**: `frontend/src/components/FleetOverview/PowertrainChart.tsx`
   - **Currently** (line 24): `const MUTED_FILL = system.token.var("colors.ui.text.muted")`
   - **Change**: `ui.text.muted` is a foreground-text-decorative-only token (rubric §10 explicit). For non-focal donut slices use a proper neutral gray scale that doesn't get reused for low-contrast metadata text. With 4 buckets and 3 non-focal slices being indistinguishable from one another (all painted #94A3B8), introduce a 3-tone graded scale for non-focal sectors so that each non-focal wedge is visually distinct without competing with the accent. Concretely:
     ```tsx
     // Replace the single MUTED_FILL constant with a graded non-focal palette.
     // ui.text.muted is reserved for decorative non-text elements (rubric §10).
     const NON_FOCAL_FILLS = [
       system.token.var("colors.gray.500"),
       system.token.var("colors.gray.400"),
       system.token.var("colors.gray.300"),
     ]
     // …inside the .map((entry, index) => …) iteration, walk a separate
     // counter for non-focal slices so their grays grade darkest → lightest:
     let nonFocalSeen = 0
     // …
     {chartData.map((entry, index) => {
       if (index === focalIndex) {
         return <Cell key={entry.name} fill={PRIMARY_FILL} />
       }
       const grayFill = NON_FOCAL_FILLS[Math.min(nonFocalSeen, NON_FOCAL_FILLS.length - 1)]
       nonFocalSeen += 1
       return <Cell key={entry.name} fill={grayFill} />
     })}
     ```
     Use Chakra's built-in `gray.300/400/500` palette tokens (these are already in the v3 theme; rubric §10 #2 only forbids them as `color=` for **text/icons** — they're acceptable as chart-data fills, same as the gradient washes on KPI tiles use `blue.50/100`).
   - **Why**: clears the rubric §10 anti-pattern about `ui.text.muted` and gives the eye three distinguishable grays across the 3 non-focal wedges so the donut reads as 4 distinct categories instead of "one blue sliver + one big gray blob".

3. **[§6 #1, §6 #3 — Y-axis fractional ticks for integer counts]**
   - **File**: `frontend/src/components/FleetOverview/EmissionStandardChart.tsx`
   - **Currently** (line 64): `<YAxis tickFormatter={formatTick} />`
   - **Change**: `<YAxis allowDecimals={false} tickFormatter={formatTick} />`
   - **Why**: with a 14-row fixture (max=3) Recharts auto-scales ticks to `0, 0.75, 1.5, 2.25, 3` — a count chart should never show fractional ticks. `allowDecimals={false}` forces integer-only ticks. (Note: `AgeChart.tsx` has the same latent issue; this fix is scoped to the new chart, but consider mirroring the change in AgeChart in a follow-up.)

4. **[§6 #5, §5 #1 — Emission Standard X-axis label collision at 2-col card width]**
   - **File**: `frontend/src/components/FleetOverview/EmissionStandardChart.tsx`
   - **Currently** (line 63): `<XAxis dataKey="name" interval={0} />`
   - **Change**: rotate the X-axis labels 30° clockwise so they don't kiss each other at the 534-px-wide lg-2-col card:
     ```tsx
     <XAxis
       dataKey="name"
       interval={0}
       angle={-30}
       textAnchor="end"
       height={50}
       tick={{ fontSize: 12 }}
     />
     ```
     and bump the BarChart `margin.bottom` from `0` to `8` (line 61) so the rotated labels don't clip the card border.
   - **Why**: see `.playwright-mcp/T08-pass1-emissions.png` — at 2.3M-row production data the labels render as `Euro 1Euro 2Euro 3Euro 4Euro 5Euro 6OtherUnknown` with zero whitespace between any of them. The 8 fixed buckets won't fit horizontally at lg-2-col card widths (each label gets ~60px column band, but `Euro N` + 8px gutter is ~58px before text-anchor adjustments — collision is inevitable). Rotation is the conservative fix; it preserves the byte-exact 8 frozen labels (no abbreviation), keeps the chart axis legible, and matches the convention used by other dashboards in the rubric §6 column-label set.

5. **[§11 #3 — Tooltip numeric formatting]**
   - **Files**:
     - `frontend/src/components/FleetOverview/PowertrainChart.tsx`
     - `frontend/src/components/FleetOverview/EmissionStandardChart.tsx`
   - **Currently**: `<Tooltip />` (default — emits raw numbers like `1279221`)
   - **Change** (apply identically to both files; consider hoisting the formatter to a shared module helper):
     ```tsx
     const numberFormatter = new Intl.NumberFormat("en-US")
     // …
     <Tooltip formatter={(value: number) => numberFormatter.format(value)} />
     ```
   - **Why**: production donut tooltip currently renders `Unknown : 1279221` instead of `Unknown : 1,279,221`. Rubric §11 #3 + the freshly tightened CLAUDE.md `## Stack` Frontend UI rule on `Intl.NumberFormat` for any count >999.

**Observations** (not blocking)

- Both charts correctly carry `cursor="default"` on `Card.Root` (rubric §11 #5) — chart cards aren't clickable, so the default cursor is correct.
- The `minPointSize={1}` on the EmissionStandard `<Bar>` (T05 finding) is load-bearing for the production case — without it the four near-zero Euro 1–4 bars would have zero DOM presence at 2.3M-row data and the "8 stable bars" invariant would silently fail. Keep this.
- The card titles `Powertrain mix` and `Emission standards` (Frozen UI strings) match byte-exact and are appropriately understated in the `<Card.Header>` `fontSize="md"` slot.
- axe-core, console hygiene, and HTTP gates are all clean — these are not blockers.

**Summary**

The two new charts are structurally correct, theme-token-clean for chrome, and meet the spec's data-shape contracts. The four blocking fixes (above) are all in the visual-encoding layer and concentrated in two files (`PowertrainChart.tsx`, `EmissionStandardChart.tsx`). After they land, the dashboard's environmental story (a 1% BEV adoption against ~99% legacy ICE/Unknown, and a Euro-6-and-Unknown-dominated emission distribution) will read at a glance instead of requiring the user to hover for ground truth.

