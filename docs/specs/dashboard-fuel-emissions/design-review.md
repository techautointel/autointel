# Design review — dashboard-fuel-emissions

## Iteration 1 — 2026-04-27T14:05Z

**Verdict**: NEEDS-WORK

**Routes reviewed**:
- `/fuel-emissions` (desktop 1440×900) — populated against the 2.4M-row production dev DB (snapshot `2026-01-01`)
  - Top-of-page screenshot: `docs/specs/dashboard-fuel-emissions/design-review/fuel-emissions-desktop-iter1.png`
  - Second-row charts (after scroll): `docs/specs/dashboard-fuel-emissions/design-review/fuel-emissions-row2-iter1.png`

**Deterministic gates**:
- axe-core violations: **0** (no critical / no serious) — verified via in-page `axe.run()` on the populated render.
- Console errors: **0** (the `users/me` 401 is the standard pre-login auth-guard signal from the prior `/login` mount; not a JS error on `/fuel-emissions`).
- HTTP responses on the happy path: all 200 across the 7 stats fetches + `/snapshots/latest` (already verified by qa-engineer T12 — see `notes.md` lines 1012–1014).
- Contrast on rendered text: page header (`ui.text.primary` slate-900) and "Welcome, …" subhead (`ui.text.secondary` slate-500 = 4.55:1 on white) both pass AA. Recharts axis ticks render at default `fill="#666"` — passes contrast at 5.74:1 but is a hex literal in chart chrome (see Fix 6).

**Rubric scores** (1–5; ≤3 = fix required)

| § | Item | Score | Reason |
|---|---|---|---|
| §1 | Visual hierarchy | 4 | Headline (`168.67 t/km`, `fontSize="3xl"`) is dominant; chart cards uniform; sidebar de-emphasised. Fine. |
| §2 | Whitespace / density | **3** | Card body `p={4}` is correct, but at the lg-3 column width (~426px per card) **every Y-axis tick label clips against the card's left edge** because `BarChart margin.left=0` on five of six charts. The `1` in `1,200,000` and the `2` in `2,200,000` are visually amputated — the user reads `200000` instead of `1200000`. See Fix 1. |
| §3 | Typography scale | 4 | Card titles `fontSize="md"` consistent with sibling charts; tabular-nums applied on TotalCo2Card. Recharts axis tick text doesn't carry `tabular-nums` but that's chart-internal and shared with the other dashboard. |
| §4 | Color usage | **3** | Single-accent (`ui.primary`) is followed correctly on 5 of 6 charts. **Euro × Fuel** uses 8 colors (primary, secondary, gray.700/500/400/300/200, ui.warning) — the `ui.warning` orange for `Unknown` is the *largest* stack across nearly every fuel column in production data, so the chart visually reads as "everything is orange" with the brand-blue Euro 1 a one-pixel sliver at the bottom. Anti-pattern: warning-orange should not carry the dominant data category. See Fix 4. |
| §5 | Alignment / grid | 4 | `SimpleGrid columns={{ base: 1, md: 2, lg: 3 }} gap={4}` — three columns at 1440px, even card heights, no orphan rows. Fine. |
| §6 | Charts (Tufte / Cleveland) | **2** | Three concrete chartjunk / chrome-that-lies issues at production scale: (a) Y-axis labels clipped by left edge of card on every count chart with 7-digit totals — see Fix 1; (b) **FuelDetailChart and EuroByFuelChart X-axis labels overlap catastrophically** — 15/17 and 16/17 consecutive labels overlap respectively at the 426-px lg-3 card width with `interval={0}` and no rotation; the Lithuanian fuel-name strings ("Benzinas / Suskystintos_dujos", 195px wide) collide on top of each other into illegible mush — see Fix 2; (c) **Co2ByCountyChart silently drops 6 of 13 categorical Y-axis labels** (Recharts auto-skip at `height=360` for 13 ticks); user sees 7 county bars and no indication that another 6 exist below the rendered ones — see Fix 3. |
| §7 | Interaction states | 4 | Loading branch verified via T11 vitest; Empty branch verified via T11; Error branch + Retry button verified via T11 + T12. Tooltip-on-hover renders. Hover/focus states OK. Not exercised live in this review. |
| §8 | Mobile / responsive | N/A | Out of scope per rubric §8 (desktop-only project). |
| §9 | Accessibility (rubric items not covered by axe) | 4 | All 7 chart cards carry `role="region"` + descriptive `aria-label` (verified in DOM). Card titles use `as="h2"` so heading order is contiguous (h1=header strip, h2=card title). Custom legends below EvAdoption + EuroByFuel charts are keyboard-traversable. axe-core: 0 violations. |
| §10 | Chakra v3 + theme tokens | **3** | Card chrome (bg / border / radius / cursor) uses tokens; chart fills use `system.token.var(...)`. **But** Recharts axis tick text renders at default hex `fill="#666"` (verified live: every `.recharts-text` element has `fill="#666"`) — anti-pattern bullet "no hex literals in chart chrome" applies. The fix is to set `tick={{ fill: ... }}` from a theme-token CSS variable on every `<XAxis>` / `<YAxis>`. See Fix 6. Also: TotalCo2Card disclaimer + coverage subtext use `ui.text.secondary` on plain `ui.surface` (white) — that's 4.55:1 = AA-pass; ok. |
| §11 | Proven UI patterns | **3** | Single-accent rule honoured on 5/6 charts (good). Hero chart pattern (full-width row 1) NOT used — the spec lays out 6 charts in `columns={1, 2, 3}` and the result is the most data-dense charts (`FuelDetailChart` with 17 categories, `EuroByFuelChart` with 17×8 = 136 cells, `Co2DistributionChart` with 22 bins) get *less* horizontal real estate than they need (~426px each at lg) and consequently produce the X-axis collisions in Fix 2 and the Y-axis tick clipping in Fix 1. The data-dense charts deserve a hero/full-width slot or a 2-col layout. See Fix 5. |
| §12 | Hygiene | 5 | Zero console errors after login. Zero JSON-as-HTML responses on `/fuel-emissions` fetches. No layout shift after initial paint. |

**Fixes** (ordered by impact; each names a specific file and a specific change)

1. **[§2 #1, §6 #1, §6 #3 — Y-axis tick labels clipped by the card's left edge]**
   - **Files**:
     - `frontend/src/components/FuelEmissions/FuelDetailChart.tsx`
     - `frontend/src/components/FuelEmissions/EvAdoptionChart.tsx`
     - `frontend/src/components/FuelEmissions/EmissionStandardChart.tsx`
     - `frontend/src/components/FuelEmissions/Co2DistributionChart.tsx`
     - `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx`
   - **Currently** (each chart): `<BarChart … margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>` (the values vary per chart but all use `left: 0`). With `<YAxis>` having no explicit `width`, Recharts allocates ~60px from `x=0` to `x=60` for tick labels with `text-anchor="end"` placed at `x=52`. Verified live via DOM inspection: `1600000` text in FuelDetailChart sits at SVG x=52 with bbox.left=319 vs card.left=308, leaving only 11px clearance — but the card has `p={4}` (16px padding) plus a 1px border, so the leftmost digit visually overlaps the card's left padding edge and gets clipped against the card-body content box. This is why the Emission standard chart visually reads `200000 / 650000 / 100000 / 550000 / 0` even though the real values are `2200000 / 1650000 / 1100000 / 550000 / 0`.
   - **Change** (apply identically to all 5 charts above):
     ```tsx
     <BarChart
       data={chartData}
       margin={{ top: 8, right: 16, left: 12, bottom: 8 }}
     >
       …
       <YAxis allowDecimals={false} width={64} tickFormatter={formatYAxisTick} />
     ```
     and add a shared compact-number formatter at module scope (matches rubric §11 #3 / proven Fleet-Overview pattern):
     ```tsx
     const formatYAxisTick = (v: number): string => {
       if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
       if (v >= 1_000) return `${Math.round(v / 1_000)}k`
       return `${v}`
     }
     ```
     For `Co2ByCountyChart.tsx` (which is `layout="vertical"` — Y-axis is categorical, X-axis is numeric), apply the same `tickFormatter` to the **`<XAxis type="number">`** instead and bump `margin.bottom` to `12` for tick clearance.
   - **Why**: collapses every numeric tick to ≤4 chars (`1.2M`, `550k`, `2.2M`, `0`) so the labels fit comfortably in the existing 60px gutter without any clipping, AND removes the cognitive load of counting digits to interpret the chart. This is the dominant visual fix on the page — it resolves the `§2`, `§6 #1`, and `§6 #3` rubric findings in one change.

2. **[§5 #1, §6 #5, §6 #7 — FuelDetailChart and EuroByFuelChart X-axis labels overlap catastrophically]**
   - **Files**:
     - `frontend/src/components/FuelEmissions/FuelDetailChart.tsx` (line 61)
     - `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx` (line 110)
   - **Currently**: `<XAxis dataKey="name" interval={0} tick={{ fontSize: 12 }} />`
   - **Empirical evidence**: live DOM inspection: FuelDetailChart has 17 categorical X-axis labels; **15 consecutive label pairs overlap** by 8 to 194 px (e.g., `Benzinas / Suskystintos_dujos` overlaps `Benzinas / Dujos` by 194px). EuroByFuelChart: 17 labels, **16 of 17 pairs overlap** — the labels render as a single horizontal blob of unreadable text under the bar columns.
   - **Change** (mirror the EmissionStandardChart pattern that Fix #4 from `fleet-overview-emissions-widgets/design-review.md` already established for this codebase):
     ```tsx
     <XAxis
       dataKey="name"
       interval={0}
       angle={-30}
       textAnchor="end"
       height={90}
       tick={{ fontSize: 11 }}
     />
     ```
     and bump `margin.bottom` to `12` so the rotated labels don't clip the card border. Note `height={90}` (not `50` as in the sibling spec) because Lithuanian fuel names like `Benzinas / Suskystintos_dujos` (195px wide) need more vertical clearance when rotated 30°.
   - **Why**: 30° rotation pulls each label into its own slot below the X-axis line. Verified pattern from the sibling chart (`EmissionStandardChart.tsx`, lines 71–78) — same Recharts version, same Card.Body width band, no jsdom fallout.

3. **[§6 #1, §11 #10 — Co2ByCountyChart silently drops 6 of 13 Y-axis labels]**
   - **File**: `frontend/src/components/FuelEmissions/Co2ByCountyChart.tsx`
   - **Currently** (line 74): `<YAxis type="category" dataKey="name" width={120} tick={{ fontSize: 12 }} />` and (line 66) `ResponsiveContainer width="100%" height={360}`.
   - **Empirical evidence**: live DOM inspection of the rendered chart shows only 7 Y-axis labels (`- Č`, `Unknown`, `TEL`, `MAR`, `TAU`, `KLA`, `VIL`) — the other 6 counties from the API response (10 LT counties + 2 dirty `- Č` / `- L` sentinels + `Unknown` = 13 rows after filtering for non-null `avg_co2_g_per_km`) have their bar rectangles drawn but their county-name labels skipped due to Recharts' default `interval` heuristic. The user sees 7 bars in a chart that actually contains 13 — they will assume those are the 7 counties of Lithuania, which is materially incorrect.
   - **Change**:
     - Force every tick to render: add `interval={0}` to the `<YAxis>`.
     - Filter out the dirty data sentinels client-side per rubric §11 #10 ("filter junk data client-side when the upstream payload has known noise"). The qa-engineer notes (lines 1059–1063) explicitly call out `apskritis_code` values starting with `"- "` (`- Č`, `- L`) as upstream-CSV data-quality artefacts — single-row counties that shouldn't be on the chart at all. Tighten the existing `.filter(...)` at line 39:
       ```tsx
       const chartData = data
         .filter(
           (item): item is Co2ByCountyItem & { avg_co2_g_per_km: number } =>
             item.avg_co2_g_per_km !== null &&
             !item.apskritis_code.startsWith("- ") &&
             item.vehicle_count >= 100, // suppress single-row dirty counties
         )
         .map((item) => ({
           name: item.apskritis_description_en ?? item.apskritis_code,
           value: item.avg_co2_g_per_km,
         }))
       ```
     - Bump `ResponsiveContainer height={360}` to `420` so the 11 remaining categories (10 LT counties + `Unknown`) all fit with `interval={0}` at fontSize 12 (~32px per row).
   - **Why**: removes the silent-data-loss problem (rubric §6 #1: data-ink — every data point should have visible chrome). The `- Č` / `- L` sentinels are not data; they are dirty-CSV artefacts that take up a slot at the top of the sort and push out a real Lithuanian county. After this change the chart shows all 10 LT counties + `Unknown`, all labelled, in a height that fits the lg-3 column.

4. **[§4 #2, §11 #4 — EuroByFuelChart `ui.warning` orange dominates the data ink]**
   - **File**: `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx` (lines 46–55)
   - **Currently**:
     ```tsx
     const STACK_FILLS = {
       "Euro 1": system.token.var("colors.ui.primary"),
       "Euro 2": system.token.var("colors.ui.secondary"),
       "Euro 3": system.token.var("colors.gray.700"),
       "Euro 4": system.token.var("colors.gray.500"),
       "Euro 5": system.token.var("colors.gray.400"),
       "Euro 6": system.token.var("colors.gray.300"),
       Other: system.token.var("colors.gray.200"),
       Unknown: system.token.var("colors.ui.warning"),
     }
     ```
   - **Why this is broken in production**: per the qa-engineer's notes (line 1042) and the screenshot (second-row capture), `Unknown` fuel-`Unknown` Euro is the *single largest* (Euro × Fuel) cell in the entire dataset. With `ui.warning` (orange) painted on `Unknown` at the top of the stack, the chart visually reads as "Lithuania's fleet runs on … warning?". The semantic-warning token signals "user attention required" — a data category as background-of-the-fleet is the opposite of a warning. Rubric §4 #2: "Don't use saturated colors for non-interactive elements. Saturated = call-to-action or focus only." Rubric §11 #4: single-accent on focal categories; gray for non-focal. `Unknown` is the largest non-focal category — it should be the *most muted* gray, not the *most saturated* color on the chart.
   - **Change**: replace the orange `Unknown` and the brand-secondary cyan `Euro 2` with a graded gray ladder so the stack reads dark→light as Euro 1→Unknown, with the brand-blue `ui.primary` reserved for the focal Euro 6 bucket (the cleanest emission standard, which is the storyline this chart tells: "what fraction of the fleet has met the modern standard?").
     ```tsx
     const STACK_FILLS: Record<(typeof EURO_ORDER)[number], string> = {
       "Euro 1": system.token.var("colors.gray.700"),
       "Euro 2": system.token.var("colors.gray.600"),
       "Euro 3": system.token.var("colors.gray.500"),
       "Euro 4": system.token.var("colors.gray.400"),
       "Euro 5": system.token.var("colors.gray.300"),
       "Euro 6": system.token.var("colors.ui.primary"), // focal: cleanest standard
       Other: system.token.var("colors.gray.200"),
       Unknown: system.token.var("colors.gray.100"),
     }
     ```
     Update the matching legend swatches via the same `STACK_FILLS` lookup (no separate change needed — `STACK_FILLS[euro]` is reused on line 127).
   - **Why**: gives the chart a single semantic story (Euro 6 = the brand-blue focal accent vs. everything else as graded gray), removes the misleading saturated-warning-color signal on the dominant category, and respects the rubric's single-accent rule. This is the same pattern that Fix #2 from the sibling `fleet-overview-emissions-widgets/design-review.md` established for the powertrain donut.

5. **[§11 #2 — Hero/full-width pattern not used; data-dense charts cramped at lg-3 width]**
   - **File**: `frontend/src/routes/_layout/fuel-emissions.tsx` (lines 207–215)
   - **Currently**: `<SimpleGrid columns={{ base: 1, md: 2, lg: 3 }} gap={4}>` — six chart cards on a 3×2 grid at lg.
   - **Why this is broken**: at 1440px viewport with the sidebar at 260px and `Container` padding, each lg-column card is ~426px wide. That's enough for charts with ≤8 categories (`EmissionStandardChart`, `Co2DistributionChart` if rotated, `EvAdoptionChart`) but causes the X-axis collisions in Fix 2 for the 17-category `FuelDetailChart` and `EuroByFuelChart` even after rotation. Rubric §11 #2 explicitly recommends "Hero chart (the most data-dense / highest-priority insight) goes full-width as Row 1. Remaining charts go in `<SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>` below."
   - **Change**: split the chart grid into a 1+2-row hero layout (Co2DistributionChart as the hero — it carries 22 bins and tells the headline emissions-distribution story; ICE / petrol-heavy means right-skewed distribution. Or `EuroByFuelChart` as the hero since it has 17×8=136 cells.):
     ```tsx
     <VStack align="stretch" gap={4}>
       {/* Hero: most data-dense — full width */}
       <Co2DistributionChart data={statsCo2DistributionQuery.data?.items ?? []} />
       <SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>
         <FuelDetailChart data={statsByFuelDetailQuery.data?.items ?? []} />
         <EvAdoptionChart data={statsEvAdoptionQuery.data?.items ?? []} />
         <EmissionStandardChart />
         <Co2ByCountyChart data={statsCo2ByCountyQuery.data?.items ?? []} />
       </SimpleGrid>
       <EuroByFuelChart data={statsEuroByFuelQuery.data?.items ?? []} />
     </VStack>
     ```
     Two hero rows (Co2 distribution at top, EuroByFuel at bottom) because both have category counts (22, 17×8) that don't fit the 2-col card width either. The remaining 4 charts (≤17 cats but each rotation-tolerant or low-cat) tile cleanly in the lg-2 grid.
   - **Why**: gives the data-dense charts ~870px wide at lg instead of ~426px, halving the X-axis collision pressure and letting the rotated labels in Fix 2 actually fit. Matches the proven sibling-pattern called out in rubric §11 #2.

6. **[§10 anti-pattern — Recharts axis ticks render at hex `#666` instead of theme token]**
   - **Files** (all 6 chart components under `frontend/src/components/FuelEmissions/`):
     - `FuelDetailChart.tsx`, `EvAdoptionChart.tsx`, `EmissionStandardChart.tsx`, `Co2DistributionChart.tsx`, `Co2ByCountyChart.tsx`, `EuroByFuelChart.tsx`
   - **Currently**: every `<XAxis tick={{ fontSize: 12 }} />` / `<YAxis allowDecimals={false} />` lacks a `fill`/`stroke` color override, so Recharts renders the axis tick text at its default hex `#666` (verified live: `document.querySelector('.recharts-text').getAttribute('fill')` returns `#666` on every chart).
   - **Change**: hoist a shared `AXIS_TICK_FILL` and `AXIS_LINE_STROKE` constant (preferably to a tiny shared helper module like `frontend/src/components/FuelEmissions/_chartTokens.ts`) using the existing token-reader pattern, and pass into every axis:
     ```tsx
     // _chartTokens.ts
     import { system } from "@/theme"
     export const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
     export const AXIS_LINE_STROKE = system.token.var("colors.ui.border")
     export const BORDER_STROKE = system.token.var("colors.ui.border")

     // each chart:
     <XAxis
       dataKey="name"
       interval={0}
       angle={-30}
       textAnchor="end"
       height={90}
       tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
       stroke={AXIS_LINE_STROKE}
     />
     <YAxis
       allowDecimals={false}
       width={64}
       tickFormatter={formatYAxisTick}
       tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
       stroke={AXIS_LINE_STROKE}
     />
     ```
   - **Why**: removes the last hex literal from chart chrome on the route. Rubric §10 anti-pattern: "Chart fills come from `system.token.var(...)`. Gridlines: `<CartesianGrid horizontal vertical={false} stroke={system.token.var('colors.ui.border')} />`. Never `stroke="#E5E7EB"` or any hex." `#666` from Recharts default is in the same forbidden category. Side benefit: when the dark-mode flip ships, axis text will track `ui.text.secondary` automatically instead of stranding at gray-666 against a near-black background.

7. **[§6 #5, §11 #4 — EvAdoptionChart custom legend uses `ui.secondary` cyan for Hybrid which competes with `ui.primary` blue for BEV]**
   - **File**: `frontend/src/components/FuelEmissions/EvAdoptionChart.tsx` (lines 91–98 and 101–113)
   - **Currently**: BEV line uses `ui.primary` (slate-blue) and Hybrid line uses `ui.secondary` (cyan). Verified visually: in the screenshot the two lines are both blue-family hues at similar saturation, so the "BEV is the focal series, Hybrid is contextual" intent isn't carried by the color coding. Also, in production data the Hybrid line is *taller* (peaks at ~32k) while the BEV line is *shorter* (peaks at ~8k), so the cyan tracks higher than the brand-blue — visually inverting the intended "BEV is the focus" hierarchy.
   - **Change**: keep `ui.primary` for the focal BEV series; switch Hybrid to a neutral gray (e.g. `colors.gray.400`):
     ```tsx
     const SECONDARY_STROKE = system.token.var("colors.gray.400")
     ```
     Update the matching legend swatch too (line 109): `bg="gray.400"` instead of `bg="ui.secondary"`.
   - **Why**: rubric §11 #4 — single-accent for the focal category, gray for non-focal. BEV is the spec's hero series (the "are EVs taking off?" question); Hybrid is supporting context. Two saturated hues at the same lightness make the chart feel like a generic two-series graph; one accent + one gray keeps the eye on the BEV trajectory.

**Observations** (not blocking; nice-to-have polish)

- TotalCo2Card (REQ-6 / widget #1) is well-tuned: large numeric value (`168.67 t/km`), `Heading as="h2" fontSize="md"` title, slate-secondary disclaimer, `Intl.NumberFormat` + `tabular-nums` on the coverage subtext. No fixes needed. (Worth noting: the disclaimer's em-dash + subscript-₂ characters render correctly across Chrome — verified via accessibility snapshot from qa-engineer Pass 1.)
- The "Welcome, admin@example.com" subhead duplicates the topbar's email-display. Low-priority, but consider removing it from the route body — it doesn't carry information for an authenticated user beyond what the topbar already shows. (Same observation applies to the Fleet Overview route — out of scope for this fix list.)
- All 7 chart cards correctly carry `cursor="default"` (rubric §11 #5 — charts are non-clickable). Consistent with the sibling Fleet Overview cards.

**Summary**

Six fixes total; iteration scope all in `frontend/src/components/FuelEmissions/` plus `frontend/src/routes/_layout/fuel-emissions.tsx`. The two most impactful (Fix 1: Y-axis tick clipping; Fix 2: X-axis label overlap) together account for the dashboard's headline visual problem — at production scale (millions of vehicles per Euro bucket, 17 fuel codes), the current chart chrome is mechanically broken. Fix 3 closes a silent-data-loss bug. Fix 4 removes a misleading semantic-color signal. Fixes 5–7 polish remaining rubric items. After this iteration, the dashboard should read POLISHED.

**Boundary glob hint for orchestrator** (union of files referenced by fixes):
- `frontend/src/components/FuelEmissions/**/*.tsx`
- `frontend/src/routes/_layout/fuel-emissions.tsx`

---

## Iteration 2 (CAP) — 2026-04-27T18:30Z

**Verdict**: NEEDS-WORK CAPPED — substantial improvement over iter 1, but two real issues remain. Per loop protocol, this is the final automated pass; the remaining items become **HUMAN FOLLOW-UP**, not Tdesign-2.

**Routes reviewed**:
- `/fuel-emissions` (desktop 1440×900) — populated against the 2.4M-row production dev DB (snapshot `2026-01-01`). Same conditions as iter 1.
  - Top of page (hero + Co2 distribution): `docs/specs/dashboard-fuel-emissions/design-review/fuel-emissions-desktop-iter2.png`
  - Mid-page (2-col grid: FuelDetail / EvAdoption / EmissionStandard / Co2ByCounty): `docs/specs/dashboard-fuel-emissions/design-review/fuel-emissions-mid-iter2.png`
  - Bottom (Co2ByCounty tail + EuroByFuel hero): `docs/specs/dashboard-fuel-emissions/design-review/fuel-emissions-row2-iter2.png`
  - EuroByFuel zoomed: `docs/specs/dashboard-fuel-emissions/design-review/fuel-emissions-eurobyfuel-iter2.png`
  - FuelDetail-card zoom (label-overlap evidence): `docs/specs/dashboard-fuel-emissions/design-review/fuel-emissions-fuelDetail-zoom-iter2.png`

**Deterministic gates**:
- **axe-core violations**: `0` (verified via in-page `axe.run()` on the populated render — same as iter 1). No critical / no serious.
- **Console errors**: zero page-generated. The only error in the buffer is the standard pre-login `users/me` 401 (auth-guard signal) plus two 404s I generated myself by probing the wrong `/snapshots/latest` URL variant — the route's actual hook hits `/api/v1/vehicles/snapshots/latest` which returns 200.
- **HTTP responses** (verified via in-page `fetch()` on each endpoint, all 200 except the corrected snapshot path):
  - `/api/v1/vehicles/snapshots/latest` → **200** ✅
  - `/api/v1/vehicles/stats/by-fuel-detail` → 200 ✅
  - `/api/v1/vehicles/stats/ev-adoption-by-year` → 200 ✅
  - `/api/v1/vehicles/stats/by-emission-standard` → 200 ✅ (sibling-owned)
  - `/api/v1/vehicles/stats/co2-distribution` → 200 ✅
  - `/api/v1/vehicles/stats/co2-by-county` → 200 ✅
  - `/api/v1/vehicles/stats/euro-by-fuel` → 200 ✅
  - `/api/v1/vehicles/stats/co2-total` → 200 ✅
- **Contrast spot-check** on axis ticks: every `.recharts-text` element (120/120 across all 6 charts) renders `fill="var(--chakra-colors-ui-text-secondary)"` resolving to `rgb(100, 116, 139)` (slate-500). On `ui.surface` (#FFFFFF) that's **4.55:1 = AA pass**. No more `#666` literals on the route.

**Per-iteration-1-fix verification**

| Fix | Intent | Outcome | Notes |
|---|---|---|---|
| 1 | Y-axis ticks render `1.2M / 550k / 0` style; no clipping at the card's left edge | ✅ resolved | Co2 distribution shows `0 / 300k / 600k / 900k / 1.2M`; FuelDetail shows `0 / 400k / 800k / 1.2M / 1.6M`; EmissionStandard shows `0 / 550k / 1.1M / 1.6M / 2.2M`; EuroByFuel shows `0 / 400k / 800k / 1.2M / 1.6M`; EvAdoption shows `0 / 9k / 17k / 26k / 34k`. Compact formatter applied uniformly. No clipping. |
| 2 | FuelDetailChart and EuroByFuelChart X-axis labels rotated 30°, don't overlap | ⚠️ **partial** | Both charts now have `transform="rotate(-30, ...)"` and `text-anchor="end"` on every X-axis tick (verified live). However at lg-2 width (~534 px / ~440 px chart-area, 17 categories = 26 px per tick), labels still overlap empirically: **FuelDetail = 16/17 consecutive pairs overlap by 35–77 px** (e.g. "Benzinas / Suskystintos_dujos" ↔ "Benzinas / Etanolis / Dujos"); EuroByFuel (now full-width hero) = 14/17 pairs overlap by 3–51 px. CO₂ distribution (full-width, 22 bins) = 16/22 pairs overlap minimally (6–8 px — readable). EmissionStandard = 1/8 pairs overlap by 10 px (cosmetic). See **HUMAN FOLLOW-UP #1**. |
| 3 | Co2ByCountyChart shows all 10 LT counties + Unknown; every Y-tick labelled; no `- Č` / `- L` rows | ✅ resolved | Verified via DOM inspection: Y-axis labels are exactly `[Unknown, UTE, TEL, ALY, MAR, ŠIA, TAU, PAN, KLA, KAU, VIL]` — 11 categories, all rendered, all labelled. No sentinel rows. ResponsiveContainer height bumped to `420px` (verified via SVG `height` attribute). |
| 4 | EuroByFuelChart palette reads as a gray ladder with brand-blue Euro 6 as focal accent — no orange dominance | ✅ resolved (with caveat) | Legend swatches (verified via getComputedStyle on DOM elements) are exactly `Euro 1 = rgb(63,63,70) gray.700`, `Euro 2 = rgb(82,82,91) gray.600`, `Euro 3 = rgb(113,113,122) gray.500`, `Euro 4 = rgb(161,161,170) gray.400`, `Euro 5 = rgb(212,212,216) gray.300`, **Euro 6 = rgb(37,99,235) ui.primary**, `Other = rgb(228,228,231) gray.200`, `Unknown = rgb(244,244,245) gray.100`. The orange-warning anti-pattern is gone. **Caveat** (HUMAN FOLLOW-UP #2): with `Unknown = gray.100` (almost white) being the *largest* stack on every fuel column in production data, the bars now visually under-weight — the dominant Benzinas column appears to top out around 200 k when the actual height represents 1.4 M, because the gray.100 segment fades against the white surface. Trade-off: removed misleading orange, but new pale-gray-on-white reads as low data weight. |
| 5 | Hero/full-width layout with Co2Distribution full-width on top, 2-col grid in middle, EuroByFuel full-width on bottom | ✅ resolved | DOM order + bounding rects verified: TotalCo2Card 1084 px → Co2Distribution 1084 px → [FuelDetail 534 px, EvAdoption 534 px] → [EmissionStandard 534 px, Co2ByCounty 534 px] → EuroByFuel 1084 px. Matches iter-1 prescription byte-exact. |
| 6 | Axis tick text uses `--chakra-colors-ui-text-secondary` CSS variable, not hex `#666` | ✅ resolved | 120/120 `.recharts-text` elements use `fill="var(--chakra-colors-ui-text-secondary)"` (verified via `document.querySelectorAll('.recharts-text')` enumeration). Resolved color: `rgb(100, 116, 139)` slate-500. AXIS_LINE_STROKE also references `var(--chakra-colors-ui-border)` — confirmed in xAxis innerHTML inspection. |
| 7 | EvAdoptionChart Hybrid line is gray, BEV stays brand-blue | ✅ resolved | `recharts-line-curve` strokes verified: BEV = `var(--chakra-colors-ui-primary)` = rgb(37,99,235), Hybrid = `var(--chakra-colors-gray-400)` = rgb(161,161,170). Legend swatch BG matches. Hybrid still visually dominates by height (32 k vs 8 k peak) — that's accurate to the data, not a color-hierarchy issue. |

**Rubric scores** (1–5; ≤3 = fix required)

| § | Item | Iter 1 | Iter 2 | Reason |
|---|---|---|---|---|
| §1 | Visual hierarchy | 4 | **4** | Headline `168.67 t/km` dominant; 2 hero charts + 4 mid-grid + 1 hero-bottom layout reads cleanly; sidebar de-emphasised. Unchanged. |
| §2 | Whitespace / density | 3 | **5** | Y-axis tick clipping fully resolved across all 6 charts via `width={64}` + compact formatter. Card padding `p={4}`, no SVG-kiss-the-border issues. |
| §3 | Typography scale | 4 | **4** | Card titles `fontSize="md"`, headline `text-3xl`, axis ticks 11–12 px, tabular-nums on TotalCo2Card. Unchanged. |
| §4 | Color usage | 3 | **4** | EuroByFuel orange-on-Unknown anti-pattern removed; brand-blue reserved for focal Euro 6. Single-accent rule honoured on 6/6 charts. Down from 5 because the gray-ladder swung too pale on Unknown (gray.100 ≈ surface white) — see HUMAN FOLLOW-UP #2. |
| §5 | Alignment / grid | 4 | **5** | Hero/2-col/hero structure aligns clean. Card heights match within rows. Y-axis gutter (`width={64}`) is uniform. |
| §6 | Charts (Tufte / Cleveland) | 2 | **3** | Three iter-1 issues: (a) Y-axis clipping → fixed; (b) Co2ByCounty silent label-drop → fixed; (c) X-axis catastrophic overlap → only **partially** fixed for FuelDetail and EuroByFuel at their current widths. The overlap is now smaller but still 14–16/17 pairs collide on those two charts. Score lifts from 2 → 3 (functional but visibly rough). |
| §7 | Interaction states | 4 | **4** | Loading / Empty / Error / Retry / Tooltip-on-hover all verified by qa-engineer T11 + T12. Not re-exercised here. |
| §8 | Mobile / responsive | N/A | **N/A** | Desktop-only (rubric §8). |
| §9 | Accessibility (rubric items axe misses) | 4 | **4** | All 7 chart cards `role="region"` + descriptive `aria-label`. h1→h2 heading order. Legend swatches keyboard-traversable. axe = 0. |
| §10 | Chakra v3 + theme tokens | 3 | **5** | Last hex literal (`#666` on axis ticks) eliminated. 100% of chart text + strokes route through theme tokens. |
| §11 | Proven UI patterns | 3 | **4** | Hero pattern now applied (Co2Distribution top-hero, EuroByFuel bottom-hero). Single-accent on 6/6 charts. Filter-junk-data-client-side pattern applied (Co2ByCounty `- ` prefix + `vehicle_count >= 100` filter). Down from 5 because the data-density at lg-2 width still strangles two charts — see §6. |
| §12 | Hygiene | 5 | **5** | Zero console errors page-generated. All happy-path responses 200. No JSON-as-HTML. No layout shift. |

**Aggregate**: of 11 applicable rubric sections (§8 N/A), **9 score 4 or 5**, **2 score 3** (§6 and the residual borderline in §11). Iter 1 had 5 sections at ≤3; iter 2 has 1 hard ≤3 (§6) + 1 polishable ≤3 (none — §11 is at 4). Net: dramatic improvement.

**New findings (HUMAN FOLLOW-UP — not Tdesign-2)**

These do not warrant another automated iteration. Surface to the product owner for explicit triage.

1. **HUMAN FOLLOW-UP** — `frontend/src/components/FuelEmissions/FuelDetailChart.tsx` (and to a lesser extent `EuroByFuelChart.tsx`): X-axis labels still overlap at the lg-2 / lg-12 width.
   - **What**: 16/17 consecutive label pairs in FuelDetailChart overlap by 35–77 px; 14/17 in EuroByFuelChart overlap by 3–51 px (full-width hero). At 534 px column width the chart-area is ~440 px and 17 categories give 26 px per tick — labels rotated 30° project ~165 px horizontally, hence ~6–7× overlap on the worst labels.
   - **Why iter1's fix was insufficient**: rotation alone is not enough when the category count exceeds the chart-area-width / 50. The real fix is one of:
     - **(a) Truncate-and-tooltip**: cap the X-axis tick text at `tickFormatter` (e.g. truncate to 10 chars + ellipsis on the visible tick, full label appears in the existing `<Tooltip>` payload). Simple, no layout reshuffle.
     - **(b) Drop FuelDetail to top-N + Other**: render the top 8 fuel codes by count and roll the rest into `Other`. Loses the "all distinct codes" REQ-1 acceptance — would need a spec amendment.
     - **(c) Promote FuelDetailChart to a full-width hero too** (the page would have 3 hero charts + 2-col grid of 4). Most defensible; eats vertical screen budget.
     - **(d) Convert FuelDetail to horizontal `layout="vertical"`** (categorical Y, numeric X) like Co2ByCounty. Solves the label problem entirely. EuroByFuel less amenable because it's a stacked bar — but converting to a horizontal stacked bar is also valid and would match Co2ByCounty's pattern.
   - **Recommendation for the human**: option (d) for FuelDetailChart (horizontal bar) is the cleanest; option (a) for EuroByFuelChart (truncate-and-tooltip) keeps the stacked-bar layout. Spec impact: none (REQ-1 / REQ-5 don't pin the orientation).

2. **HUMAN FOLLOW-UP** — `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx` line 57: `Unknown = gray.100` (rgb(244,244,245)) is too pale to register against `ui.surface` white.
   - **What**: in production data, the `Unknown` Euro × `--`/`Unknown` fuel cell is the single largest data point on the chart (qa-engineer notes line 1042). With `gray.100` painted on it, that bar segment visually fades into the card background — the dominant Benzinas column at 1.4 M reads as if it tops out around 200 k because the gray.100 stack between 200 k and 1.4 M is barely visible. The iter-1 fix correctly removed the orange-on-Unknown anti-pattern but the replacement palette swings too pale.
   - **Why this isn't a regression**: it's an exact byte-for-byte execution of iter1's prescription. The iter1 fix didn't anticipate that "darkest gray for Euro 1, lightest gray for Unknown" would land Unknown at gray.100 ≈ white.
   - **Suggested fix** (for human triage): bump `Unknown` from `gray.100` to `gray.300` (rgb(212,212,216), 4.5:1 against white at 12pt — well above 3:1 UI-element threshold), and bump `Other` from `gray.200` to `gray.250` (or keep gray.200 — it's only 3 cells in the live data). Alternative: invert the focal logic and make `Euro 6 = ui.primary` darker than the entire gray ladder, so the eye locks onto the brand-blue regardless of Unknown's saturation.
   - **Rubric reference**: §11 #4 (single-accent / focal) is currently honoured but §6 #1 (data-ink ratio) is now under-weighted on the dominant data point.

3. **HUMAN FOLLOW-UP** (cosmetic) — `frontend/src/components/FuelEmissions/EmissionStandardChart.tsx`: `Other` and `Unknown` X-axis labels overlap by 10 px (1 of 8 pairs).
   - Why minor: EmissionStandard is the cleanest chart on the page (8 buckets, well-rotated, plenty of breathing room). 10 px overlap on the very rightmost pair is barely noticeable in the screenshot.
   - **Suggested fix**: bump `XAxis height` from current value to `100` to give 30°-rotated labels more vertical clearance; or shrink `tick fontSize` from 11 to 10 on this chart.
   - Defer or skip.

4. **HUMAN FOLLOW-UP** (cosmetic) — `frontend/src/routes/_layout/fuel-emissions.tsx`: the "Welcome, admin@example.com" subhead (rendered above the page `<Heading as="h1">`) duplicates the topbar's email-display.
   - Iter 1 noted this as Observation; remains unchanged. Out of scope for the design-review iteration but worth flagging for a future pass on the route file. Consider removing the line or replacing it with an empty-state-only context message.

5. **HUMAN FOLLOW-UP** (cosmetic) — `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx`: leftmost X-axis tick label (`--`) is partially clipped at the card's left edge in the bottom-hero capture.
   - Why minor: the `--` bucket is the dirty-CSV `--` fuel code (single-row sentinel) — same class of upstream-noise that Co2ByCounty filters out. Consider applying the same `vehicle_count >= 100` client-side filter to EuroByFuel's fuel-code axis. Would also drop `Gamtinės_dujos / Elektra` and one or two other near-empty rows, tightening the chart visibly.
   - **Spec impact**: REQ-5 acceptance says "every distinct fuel code … emits 8 entries" — that's a backend-response-shape contract. Filtering client-side at render time doesn't violate it. Safe.

**Summary**

Iteration 2 verifies the implementer landed all 7 iter-1 fixes — 5 of them ✅ resolved cleanly, 1 (Fix 2, X-axis rotation on data-dense charts) ⚠️ partially fixed at lg-2 width, and 1 (Fix 4, EuroByFuel palette) ✅ resolved with a follow-up trade-off (gray.100 too pale for the dominant data point). axe-core stays at 0 violations; no console errors page-generated; all 7 stats endpoints + `/snapshots/latest` return 200 on the populated dev DB. Aggregate rubric scores: 9 of 11 applicable sections at 4 or 5; only §6 (Tufte / chart chrome) sits at 3 due to the residual X-axis label overlap on FuelDetail and EuroByFuel. **Verdict: NEEDS-WORK CAPPED** — the route is a *significant* visual upgrade over iter 1 and is shippable, but two issues (label overlap on data-dense lg-2 charts; pale-gray dominance on EuroByFuel Unknown stack) warrant **HUMAN FOLLOW-UP** rather than another automated iteration. Per loop protocol cap, no Tdesign-2 task is appended.

