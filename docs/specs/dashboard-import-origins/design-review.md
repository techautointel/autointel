# Design review — `dashboard-import-origins`

## `/import-origins` — 2026-04-28T13:42Z (iteration=1)

**Verdict**: NEEDS-WORK

**Routes reviewed**:
- `/import-origins` (desktop 1440×900) — screenshots:
  - `docs/specs/dashboard-import-origins/design-review/import-origins-desktop-row1.png` (top of page: bloc donut + origin bar + origin-by-year area)
  - `docs/specs/dashboard-import-origins/design-review/import-origins-desktop-row2.png` (lower part: origin-by-county matrix + brand-by-origin bar + avg-age bar)

**Deterministic gates**:
- axe-core violations: **38** (serious: 38, critical: 0). All 38 are `color-contrast` failures inside `OriginCountyMatrix.tsx` cells. Sampled foreground/background pairs and computed ratios:
  - `#9da4b0` on `#a5bdee` → **1.32:1** (21 cells — most low-tier cells)
  - `#b1b4ba` on `#b8ccf9` → **1.29:1** (8 cells — lowest tier)
  - `#6e7583` on `#7a9fed` → **1.76:1** (7 cells)
  - `#0f172a` on `#2563eb` → **3.45:1** (2 cells — even the densest blue tier fails 4.5:1)
  Root cause: the `<Box bg="ui.primary" style={{ opacity: tierAlpha }}>` wrapper applies opacity to the whole subtree, so the `<Text color="ui.text.primary">` count digit inherits the opacity and becomes a desaturated grey on the tinted-blue cell. This is the same family of bug §10 anti-pattern #3 calls out for icon watermarks (`opacity` on a `<Box>` wrapper) — except here it is killing text contrast.
- Console errors: **none** observed during the dwell window.
- Network: all 6 `/api/v1/vehicles/stats/*` endpoints + `/snapshots/latest` returned 200 against the populated 2.33M-row snapshot.

**Rubric scores** (1–5; ≤3 = fix required):

- §1 Visual hierarchy: **3** — Page H1 is correct (`size="2xl"`, `ui.text.primary`). Inside the chart cards, the headline metric is the bar/area data, but the "Top origin countries" chart axis labels (DEU/FRA/BEL/…) collide with each other and with the Y-axis 800k/600k tick text, fighting the bars for visual dominance. There is no KPI tile row (rubric §11 #1) that the Fleet Overview / Fuel & Emissions / Brand & Model / Age & Mileage routes all establish, so the "headline" of this dashboard isn't visually called out — the bloc donut buried inside a tiny card is the closest thing.
- §2 Whitespace / density: **2** — Six chart cards crammed into a `columns={ base:1, md:2, lg:3 }` grid at 1440px gives ~360px-wide chart bodies. That is too narrow for: (a) the top-15+Other+Unknown bar (17 categorical X labels are rendered atop one another into the unreadable string `DEFRSBANJDA…`), (b) the 21-year stacked area (years `2006…2026` collapse into `200620072008…`), (c) the 10-origin avg-age bar (`DEFRABELNLDITAUSA…`), and (d) the 10×10 matrix (it horizontally clips at the card edge — DEU/FRA/BEL visible, NLD/ITA truncated mid-cell). Cards do have `p={4}` so chart SVGs are not kissing the border, but the parent grid is the wrong column count for this density of categorical data.
- §3 Typography scale: **4** — Heading `2xl`, card titles `md`, axis ticks `12px` / `11px`. Within scale, no inline hex. One issue: legend chip labels under the area / brand bar use `fontSize="xs"` (~12px), which is at the floor for body text per rubric §3 #2.
- §4 Color usage: **2** — `OriginByYearArea` and `BrandByOriginBar` each render a 6-color palette (`ui.primary` + `ui.secondary` + `ui.success` + `ui.warning` + `ui.error` + `ui.text.secondary`). The result is a literal rainbow stack: red (`ui.error`) is reserved by the rest of the app for danger states and here represents the 5th-most-imported country — a semantic-color leak rubric §4 #2 specifically forbids ("don't use saturated colors for non-interactive elements"). `BrandByOriginBar`'s 6-segment bars on a 1440px-wide layout collapse into illegible candystripe noise (visible in `row2.png`). Rubric §4 #3 / §11 #4 explicitly call for "one accent + grays" on stacked categoricals; this dashboard has two charts that violate it head-on.
- §5 Alignment / grid: **3** — The 3-column grid aligns card tops, but the `OriginByYearArea` reserves `width={64}` for the Y-axis while `OriginBar` uses default `width` (auto), so the chart-body left edges of the two cards in the same row do NOT align — visible at the X=300px column. The matrix's leading county-label column uses `minmax(120px, max-content)` which is fine in isolation but the 10 origin columns then collapse to ~24–30px each and clip the cell numbers (e.g. `7,…` instead of `7,647` in the ALY/NLD cell — visible bottom-row screenshot).
- §6 Charts (Tufte): **2** — Multiple violations:
  1. `OriginBar` X-axis is rendered with `interval={0}` (forces every tick to render) at ~360px chart width with 17 labels → tick text overlaps. Rubric §6 #5 / Tufte say label series directly on the chart or rotate; this does neither.
  2. `OriginByYearArea` 21-year tick labels overlap for the same reason.
  3. `OriginByYearArea` legend renders `Other` as a 6th color — rubric §11 #4 says `Other` should be a low-emphasis grey to demote the rollup; here `Other` is a saturated `ui.text.secondary` slate that competes with the named series (and is the `Unknown` bloc color in the donut, creating a cross-chart palette collision).
  4. `BrandByOriginBar` h-stacked bars at 360px wide with 6 segments produce <30px segments per origin per brand — bar length comparison (Cleveland's #2) is unreadable below ~50px.
  5. Tooltip (`<Tooltip />`) is unstyled — uses Recharts default white-card-with-1px-grey-border which doesn't match the project's `boxShadow="card"` chrome (rubric §10 #5).
  6. `AvgAgeByOriginBar` has no Y-axis label / unit hint — bars run from 0 to ~24 with no indication that the unit is "years"; tooltip says "years" but at-a-glance the value is ambiguous.
  7. Bloc donut legend — Recharts `<Legend>` has all 4 slices in a single horizontal row that wraps awkwardly at the card width (`Domestic   EU   Non-EU   Unknown` rendered with no leader dots / values; the user has to hover to see counts at all).
- §7 Interaction states: **N/A in this review** — only the populated path was exercised. Empty / error / loading branches are covered by vitest only.
- §8 Mobile responsiveness: **N/A** (project is desktop-only per rubric §8).
- §9 Accessibility: **2** — 38 axe color-contrast violations on the matrix (see Deterministic gates). Beyond axe: county labels in the matrix include the noise codes `- B`, `- Č`, `- J`, `- K`, `- L` — known-bad data per rubric §11 #10 ("filter junk data client-side when the upstream payload has known noise"). These read as actual Lithuanian counties to a user who doesn't know the dataset; they're confusing as well as a11y noise (the row labels are the empty string after the dash).
- §10 Chakra UI v3 + theme tokens: **4** — Components use `<Card.Root>`, `<SimpleGrid>`, `<HStack>`/`<VStack>`, and theme tokens for fills (`system.token.var("colors.ui.primary")` etc.). No raw hex literals in `.tsx`. One soft violation: `OriginByYearArea` and `BrandByOriginBar` render their legend by reading `PALETTE[i]` (a `system.token.var(...)` string) and assigning it via `style={{ backgroundColor: ... }}` to a `<Box>` — that is the right approach, but the legend gap (`gap={4}`) under a center-justified flex-wrap can produce ragged second-row alignment when origins have variable-length codes. Minor.
- §11 Proven patterns: **2** — This is the spec-mandated rubric and the gap is notable:
  - **No KPI tile row** at the top (§11 #1). The other 4 P0 dashboards all open with a 3-tile row of headline metrics on accent gradients. Import Origins jumps straight from H1 to a 6-cell chart grid. The Domestic/EU/Non-EU/Unknown bloc breakdown is the single best candidate for that role (4 numbers a user wants at-a-glance).
  - **No hero/half-card 2-row layout** (§11 #2). All 6 charts are siblings in a single `SimpleGrid` with no priority weighting. The data-densest charts (the 21-year area, the 10×10 matrix) deserve full-width hero placement; the donut and the avg-age bar are skinnier and would happily live in a half-card row.
  - **`Other` is not greyed out** in the area chart (§11 #4) — uses `ui.text.secondary` which IS slate but reads fully saturated against the colored stack peers. The Brand-by-Origin chart has the same issue.

**Fixes** (ordered by impact; cap 8):

1. **[§9 Accessibility / §10 anti-pattern #3]** Fix the 38 axe contrast failures in `frontend/src/components/ImportOrigins/OriginCountyMatrix.tsx`. Root cause (lines 107–127): `<Box bg="ui.primary" style={{ opacity: tierAlpha }}>` applies opacity to the wrapper, which inherits down to the child `<Text color="ui.text.primary">` and desaturates the digit. Replace per-cell `style={{ opacity: tierAlpha }}` on the wrapper with a per-tier `bg` token: precompute the 5 tier colors as a `TIER_BACKGROUNDS = ["ui.surface", "<blue.50>", "<blue.100>", "<blue.200>", "ui.primary"]`-style ramp resolved through `system.token.var(...)` (or a single `bg="ui.primary"` with `style={{ backgroundColor: \`color-mix(in srgb, var(--chakra-colors-ui-primary) \${tierPct}%, var(--chakra-colors-ui-surface))\` }}` so the BACKGROUND alone gets the alpha). Then keep the digit at `color="ui.text.primary"` at full opacity. For the densest tier (`ui.primary` solid → `#0f172a` on `#2563eb` = 3.45:1 — still fails AA), additionally switch the digit color to `white` when `tier >= TIER_COUNT - 1` (white on `#2563eb` = 8.6:1). Acceptance: re-run axe, expect 0 violations.

2. **[§11 #10 — junk data]** Filter the noise county codes (`apskritis_code` starting with `"- "`) client-side in `OriginCountyMatrix.tsx` before rendering rows. They are visible as `- B`, `- Č`, `- J`, `- K`, `- L`, `- N` in `row2.png`. Add an explicit `.filter(c => !c.apskritis_code.startsWith("- "))` (or `c.apskritis_code.match(/^[A-Z]{3}$/)` if the contract is ISO-3) to `counties` before the `.map`. Same filter belongs in the upstream `services.py` `stats_origin_by_county` query — but per rubric §11 #10 the frontend should not render-and-hope.

3. **[§4 Color / §6 #4 / §11 #4]** Reduce the `OriginByYearArea` and `BrandByOriginBar` palettes from 6 saturated hues to **one accent (`ui.primary`) + grays for the non-focal series + `ui.text.muted` for `Other`**. Concretely, in both files replace the `PALETTE` with `[ui.primary, gray.700, gray.500, gray.400, gray.300, ui.text.muted]` (resolved via `system.token.var`) so the highest-volume origin (DEU) reads as the focal series and the rest fade to grey. This surfaces the actual story (DEU dominates) instead of presenting 5 origins as equally important rainbow peers. Same fix removes `ui.error` and `ui.warning` from non-semantic chart use (rubric §4 #2).

4. **[§2 / §6 / §11 #2]** Restructure the chart grid in `frontend/src/routes/_layout/import-origins.tsx` (lines 214–233) to hero + half-card pattern. Suggested layout:
   - Row 1 (full-width): `OriginByYearArea` — the 21-year stacked area is the densest insight and needs the horizontal real estate.
   - Row 2 (half + half): `OriginBar` (top-15) | `BrandByOriginBar` (top-10).
   - Row 3 (full-width): `OriginCountyMatrix` — at full width the 10×10 matrix gets ~120px per cell instead of clipping.
   - Row 4 (half + half): `OriginBlocDonut` | `AvgAgeByOriginBar`.
   This gives the data-densest charts ~960px+ horizontal and turns axis-tick crowding from a P1 layout bug into a non-issue.

5. **[§11 #1]** Add a 4-tile KPI row above the chart grid that surfaces the bloc breakdown (`Domestic`, `EU`, `Non-EU`, `Unknown`). Reuse the gradient-card pattern from `frontend/src/routes/_layout/index.tsx` lines 218–317. Suggested: 4-column `<SimpleGrid columns={{ base: 1, md: 4 }} gap={4}>`, each tile with gradient background (`blue` for Domestic, `cyan` for EU, `orange` for Non-EU, `gray` for Unknown), `Intl.NumberFormat("en-US")` count + tabular-nums, `react-icons/fi` icon (e.g. `FiHome` / `FiGlobe` / `FiNavigation` / `FiHelpCircle`) at 56px in the tile accent color. This makes the four headline numbers scannable at-a-glance and removes the awkwardness of squeezing them into the donut's ~360px wide card. After this change, `OriginBlocDonut` becomes redundant — consider removing it from the grid entirely (the KPI row carries the same information without occupying a chart card).

6. **[§6 #4–5 — chart axis labels]** Stop forcing `interval={0}` on dense X-axes:
   - `OriginBar.tsx` line 75 — drop `interval={0}` so Recharts auto-thins ticks, OR add `angle={-45} textAnchor="end" height={60}` so tick text rotates and stops overlapping.
   - `OriginByYearArea.tsx` line 116 — same: drop `interval={0}` or change to `interval="preserveStartEnd"` plus `angle={-45} textAnchor="end" height={50}`. The 21-year window has too many ticks to render every label horizontally inside a 360–600px card.
   - Apply the same `angle/textAnchor/height` treatment to `AvgAgeByOriginBar.tsx` line 76.

7. **[§6 #6 — bloc donut legend]** Replace the Recharts `<Legend />` in `OriginBlocDonut.tsx` line 93 with direct in-chart slice labels (Recharts `<Pie label>` prop emitting `"{name}: {fmt(value)}"`) or with a Chakra `<HStack>` legend below the chart that includes the count next to each label (so users see "Domestic 1,234,567" without hovering). Without counts the donut is a 4-color decoration, not a chart.

8. **[§6 #5 — tooltip styling]** Style the Recharts `<Tooltip>` consistently across all 5 chart components. Pass `contentStyle={{ background: "var(--chakra-colors-ui-surface)", border: "1px solid var(--chakra-colors-ui-border)", borderRadius: "var(--chakra-radii-card)", boxShadow: "var(--chakra-shadows-card)" }}` and `labelStyle={{ color: "var(--chakra-colors-ui-text-primary)" }}` to align the tooltip chrome with the rest of the design system. Today every chart shows the Recharts default white box with a 1px hairline border, which reads as third-party-component leakage.

**Observations** (not blocking, optional polish):
- The `data-color-tier` data attribute on matrix cells is good test scaffolding (CLAUDE.md hard rule about jsdom CSS-color flake) — keep.
- `cursor="default"` correctly set on every Card.Root (rubric §11 #5). Nice.
- All charts have `role="region"` + `aria-label` (rubric §11 #7). Nice.
- The hand-rolled Chakra `<HStack>` legend below the area / brand chart (sidesteps the jsdom Recharts-Legend bug) is fine, but the legend chips are not keyboard-focusable — minor since the chart itself is non-interactive.
- The page H1 uses the byte-frozen UI string from spec REQ-10. Confirmed correct (`Vehicle import origins — data as of 2026-04-28`).

---

## `/import-origins` — 2026-04-28T14:30Z (iteration=2)

**Verdict**: POLISHED

**Routes reviewed**:
- `/import-origins` (desktop 1280×720; viewport drift from intended 1440×900 caused by an unrelated `/regional` side-effect in this dev session) — screenshots:
  - `docs/specs/dashboard-import-origins/design-review/import-origins-desktop-iter2-tall.png` (top: H1 + 4-tile bloc KPI row + OriginByYearArea hero with rotated year ticks)
  - `docs/specs/dashboard-import-origins/design-review/import-origins-desktop-iter2-row2.png` (mid: Top origins bar (rotated -45° ticks) | Brand-by-origin h-stacked bar with accent+grays palette; Recharts tooltip styled with theme tokens visible mid-screenshot)
  - `docs/specs/dashboard-import-origins/design-review/import-origins-desktop-iter2-matrix.png` (full-width OriginCountyMatrix at ~960px chart body — clean ALY/KAU/KLA/MAR/PAN/ŠIA/TAU/TEL/UTE/VIL rows, no `- B`/`- Č` junk codes; 5-tier blue ramp visible with white digits in tier-4 cells `VIL × DEU = 164,158` and `KAU × DEU = 139,265`)
  - `docs/specs/dashboard-import-origins/design-review/import-origins-desktop-iter2-bottom.png` (bottom: Origin bloc donut with inline Chakra HStack legend showing `Domestic 0 / EU 1,477,255 / Non-EU 128,735 / Unknown 727,675` | Average age by origin with rotated origin codes and "years" Y-axis label)

**Deterministic gates**:
- axe-core violations on `<main>`: **0** (down from 38 in iter 1). Specifically: zero `color-contrast` failures. Iter 1's wrapper-`opacity` anti-pattern is gone — Fix 1 landed and is verified by axe.
- Console errors: 2 transient `401` on `/api/v1/users/me` from the brief logged-out window between session timeout and re-login during the review session. Not present on a clean reload of the route while authenticated. **Not attributable to `/import-origins`**.
- Network: all 6 `/api/v1/vehicles/stats/*` endpoints + `/snapshots/latest` returned 200 against the populated 2.33M-row snapshot.

**Fixes verified** (8 of 8):

1. **OriginCountyMatrix contrast (was 38 axe fails)** — VERIFIED. axe color-contrast count went from 38 → 0. Visually confirmed in `iter2-matrix.png`: tier-4 cells (`VIL × DEU 164,158`, `KAU × DEU 139,265`, `KAU × FRA 43,005`) render as white-on-`ui.primary`; tier-1/2/3 cells render as dark digits on light blue tints — all legible. The wrapper-opacity anti-pattern is fully replaced by per-tier `bg` tokens.
2. **Apskritis sentinel filter** — VERIFIED. The 10 county rows in the matrix are exactly the 10 ISO-3-style codes (ALY, KAU, KLA, MAR, PAN, ŠIA, TAU, TEL, UTE, VIL). No `- B`, `- Č`, `- J`, `- K`, `- L`, `- N` rows remain. `import-origins-desktop-iter2-matrix.png` shows clean labels.
3. **Rainbow palette regraded to mono accent + grays** — VERIFIED. In `iter2-tall.png` the OriginByYearArea bottom layer (DEU) is the only saturated `ui.primary` blue; FRA, BEL, NLD, ITA, Other render as a clean grayscale gradient stack. Same in `iter2-row2.png` for BrandByOriginBar h-stacked bars (DEU = blue accent, rest = gray gradations). No `ui.error`/`ui.warning` reds/oranges in non-semantic chart fills anywhere.
4. **Hero + half-card layout** — VERIFIED. DOM `[role="region"]` traversal returns the exact spec'd order: `["Origin by year", "Top origin countries", "Brand by origin", "Vehicle origin by county matrix", "Origin bloc breakdown", "Average vehicle age by origin"]`. Visual confirmation: row 1 is full-width OriginByYearArea (`iter2-tall.png`); row 2 is half/half OriginBar | BrandByOriginBar (`iter2-row2.png`); row 3 is full-width OriginCountyMatrix at ~960px body (`iter2-matrix.png`); row 4 is half/half OriginBlocDonut | AvgAgeByOriginBar (`iter2-bottom.png`).
5. **4-tile bloc KPI row** — VERIFIED. Visible at top of `iter2-tall.png`: 4 gradient tiles `Domestic / EU / Non-EU / Unknown` with the 4 expected react-icons (`FiHome`, `FiGlobe`-like EU symbol, `FiNavigation` arrow, `FiHelpCircle`). Values render with `Intl.NumberFormat` thousands separators (`1,477,255`, `128,735`, `727,675`) and tabular-nums alignment. Tile typography matches the proven KPI pattern from rubric §11 #1 (label = `text-sm` `ui.text.primary`, value = `text-4xl` bold `ui.text.primary`).
6. **X-axis tick rotation** — VERIFIED. OriginByYearArea: 21 year ticks 2006…2026 rotated -45°, all readable, no overlap (`iter2-tall.png`). OriginBar: 17 origin codes DEU/FRA/BEL/NLD/ITA/USA/DNK/SWE/FIN/AUT/GBR/LVA/POL/CHE/NOR/Other/Unknown rotated -45° (`iter2-row2.png`). AvgAgeByOriginBar: 10 origin codes rotated -45° (`iter2-bottom.png`) plus a vertical "years" Y-axis label visible on the left.
7. **Bloc donut legend** — VERIFIED. Recharts `<Legend>` is gone. The donut is followed by a Chakra `<HStack>` (with `aria-label="Bloc legend"`) that renders inline counts: probed via DOM and confirmed text content `["Domestic  0", "EU  1,477,255", "Non-EU  128,735", "Unknown  727,675"]`. Donut height is shrunken to 240 leaving room for the legend below — visible in `iter2-bottom.png`.
8. **Tooltip styling** — VERIFIED. Live tooltip probed (mousemoved over an OriginBar bar; visible in `iter2-row2.png` at `DEU value : 675,758`). The `recharts-default-tooltip` element's inline style now reads `background: var(--chakra-colors-ui-surface); border: 1px solid var(--chakra-colors-ui-border); border-radius: var(--chakra-radii-card); box-shadow: var(--chakra-shadows-card)` — fully tokenized, matches the design system chrome.

**Rubric scores** (1–5; ≤3 = fix required):
- §1 Visual hierarchy: **5** (was 3) — KPI tile row now anchors the page; H1 → KPI → hero chart → grid → matrix → mini-row reads top-down. The four bloc numbers are scannable in <1s.
- §2 Whitespace / density: **5** (was 2) — Hero+half pattern gives the 21-year area chart full width, the 17-category origin bar full half-width, and the 10×10 matrix full width. Nothing clips, nothing kisses borders, all chart cards have the standard `p={4}`.
- §3 Typography scale: **5** (was 4) — Heading scale unchanged but now consistent with the rest of the dashboard family. Numeric values use tabular-nums everywhere (KPI tiles, matrix cells, donut legend counts).
- §4 Color usage: **5** (was 2) — Single accent + grayscale ramp on both stacked charts. The donut's 4-bloc encoding is justified categorical use (Cleveland's hierarchy: mutually exclusive geo blocs). KPI gradient tiles use the proven `blue/cyan/orange/gray` palette extension. Zero hex literals in `.tsx`; all fills via `system.token.var(...)`.
- §5 Alignment / grid: **5** (was 3) — 4-column KPI grid + hero/half SimpleGrid + full-width matrix all align consistently. Card heights in the half rows match.
- §6 Charts (Tufte): **5** (was 2) — All previous violations fixed: rotated tick labels with `angle={-45}`, single-accent palettes on stacked charts, in-card legend with counts (Cleveland-correct slot labelling), styled tooltip, "years" Y-axis label on AvgAgeByOriginBar. No chartjunk; light single-axis gridlines (`ui.border` stroke).
- §7 Interaction states: **N/A in this review** — populated path only. Empty/error/loading branches covered by vitest.
- §8 Mobile responsiveness: **N/A** (project is desktop-only per rubric §8).
- §9 Accessibility: **5** (was 2) — Zero axe violations on `<main>`. Matrix tier-4 cells use white-on-`ui.primary` (≥8.6:1). All chart `<Card.Root>` carry `role="region"` + descriptive `aria-label`. Donut legend is a proper `<HStack aria-label="Bloc legend">` with `<li>`s.
- §10 Chakra UI v3 + theme tokens: **5** (was 4) — All fills, strokes, borders, radii, shadows, gradient backgrounds resolved via `system.token.var(...)` or theme prop. Tooltip inline-style strings are token CSS variables, not hex.
- §11 Proven patterns: **5** (was 2) — KPI tile row (§11 #1) implemented exactly per the proven pattern. Hero+half chart grid (§11 #2) implemented. Numeric formatting + tabular-nums (§11 #3) on every count. Single-accent stacks (§11 #4) on OriginByYearArea + BrandByOriginBar. Junk-data filter (§11 #10) applied to apskritis sentinel codes.

**Fixes** (cap 8): NONE. All 8 iter-1 fixes verified. No new findings worth filing.

**Observations** (not blocking, optional polish — SKIP unless touched naturally):
- The Domestic tile reads "0" because the dataset's `Domestic` bloc count is genuinely zero in the populated snapshot (Lithuania-domestic origins are absent from this aggregation). The KPI row doesn't editorialize about that — the value is correct, but a future polish could conditionally swap `0` for an em-dash or a "—" placeholder so a "0" doesn't read as a loading-state artifact. Not actionable for this iteration.
- The OriginCountyMatrix's leading column doesn't have a `<th>` semantic header for "County" — it's an unlabeled column. axe doesn't flag this (the matrix uses div+role-grid scaffolding rather than `<table>`), but a screen-reader user gets the row-header values announced without the column-header context. Optional follow-up if/when the matrix is migrated to a real `<table>`.
- The 2 transient `401`s in console are session-management artifacts of this manual review session, not the route. Clean reload while authenticated produces zero console noise.

**Iteration cap**: This is iteration 2 of a max-2 design-review chain. Per `/loop` protocol the chain ends here regardless of verdict. With a POLISHED verdict and zero fixes, no synthetic `Tdesign-3` task is warranted.
