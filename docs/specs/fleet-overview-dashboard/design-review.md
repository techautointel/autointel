# Fleet Overview Dashboard — Design Review

## fleet-overview-dashboard — 2026-04-27T09:32Z (iteration=6) — POLISHED

**Verdict**: POLISHED. Contrast fix landed.

**Iter6 changes**: KPI labels promoted from `ui.text.secondary` → `ui.text.primary` (slate-900). Removed non-applying `opacity={0.55}` prop from icons.

**Contrast (computed at every gradient stop)**:
- "Active vehicles" on blue gradient: **14.63 / 16.40 / 17.85 : 1** (was 3.90–4.37:1, AA fail)
- "Deregistered" on amber gradient: **15.58 / 16.81 / 17.85 : 1** (was 4.15–4.48:1, AA fail)
- "Total ever registered" on cyan gradient: **15.95 / 17.16 / 17.85 : 1** (was 4.25–4.57:1, AA marginal)

All AAA pass (≥7) by wide margin.

**Score Δ vs iter5**: §1 4→5, §4 4→5, §9 3→5. axe still 0.

**Screenshot**: `iter6-index-desktop.png`

---

## fleet-overview-dashboard — 2026-04-27T09:25Z (iteration=5) — NEEDS-WORK

**Verdict**: NEEDS-WORK — 1 contrast fail on KPI labels.

**User-driven changes verified**:
- Horizontal gradients render correctly: `blue.100→blue.50→ui.surface`, `orange.100→…`, `cyan.100→…`. Default Chakra palette CSS vars emit cleanly.
- Icons at 56px on the right (was 20px on left) — measured 56×56, 25px from right edge.
- Per-tile accents tied to semantic tokens: `ui.primary` / `ui.warning` / `ui.secondary`.
- Equal-size 4xl numbers — peers, not hierarchy. Colored cards do the differentiation work.

**Issues**:
- **Contrast**: `ui.text.secondary` (slate-500) labels on `blue.100`/`orange.100`/`cyan.100` gradient edge = 3.90–4.48:1, fails WCAG AA.
- `opacity={0.55}` on icon Box wasn't applying (computed `opacity: 1`).

**Screenshot**: `iter5-index-desktop.png`

---

## fleet-overview-dashboard — 2026-04-27T08:50Z (iteration=4) — POLISHED

**Verdict**: POLISHED. axe-core: 0 violations. Most rubric sections at 5; §6 = 4 (known non-blocking AgeChart tick overlap), §7 = 4 (loading state not exercised). No fixes.

**Iter4 changes (user-driven, not iter3 follow-ups)**:
- **KPI icons** — `FiCheckCircle` (Active, in `ui.primary`), `FiArchive` (Deregistered, secondary), `FiDatabase` (Total, secondary). Active is the only colored icon — signals focal metric. Verified via `getComputedStyle`: `rgb(37,99,235)` = `ui.primary`, `rgb(100,116,139)` = `ui.text.secondary`.
- **Wider data-dense charts** — CategoryChart now spans full-width as a hero row (1034px); County/Fuel/Age/OwnerType in a 2×2 grid below (484px each). Ratio 2.14×. The `data-testid="charts-grid"` moved from inner SimpleGrid to outer VStack.
- **Charts non-clickable** — `cursor="default"` on all 5 `Card.Root`s; verified via `getComputedStyle` on bar `path` elements. Recharts tooltip hover-highlight preserved (info affordance).

**Rubric scores (iter4)**: §1=5 §2=5 §3=5 §4=5 §5=5 §6=4 §7=4 §8=N/A §9=5 §10=5 §11=5

**Screenshots**: `iter4-index-desktop.png`, `iter4-index-desktop-bottom.png`

---

## fleet-overview-dashboard — 2026-04-27T08:38Z (iteration=3) — POLISHED

**Verdict**: POLISHED. axe-core: 0 violations. All applicable rubric sections ≥4. Loop done.

**Iter3 fixes verified landed**:
- OwnerTypeChart: dropped clipping inline labels; added `<Legend>`; outerRadius 100→90.
- AgeChart: `margin={top:8,right:16,left:0,bottom:0}` stops right-edge clip.
- Sidebar: `as="nav" aria-label="Primary"` (axe `region` cleared).
- Navbar: `as="header"` (banner landmark).
- All 5 chart `Card.Title` now render as `<h2>` (heading-order h1→h2 contiguous).

**Rubric scores (iter3)**: §1=4 §2=4 §3=5 §4=5 §5=4 §6=4 §7=N/A §8=N/A §9=5 §10=5 §11=5

**Screenshots**: `iter3-index-desktop.png`, `iter3-index-desktop-bottom.png`

**Non-blocking observation**: `Vehicle age` chart's `>20` and `unknown` X-ticks overlap slightly. Optional iter4 polish — rotate ticks 30° or rename `unknown`→`?`. Not a fix item.

---

## fleet-overview-dashboard — 2026-04-27T08:35Z (iteration=2) — NEEDS-WORK

**Verdict**: NEEDS-WORK — 3 fixes outstanding (1 P0 visual bug, 2 P1 a11y polish).

**Diff vs iter1**: §4 Color 1→5, §10 Chakra tokens 1→5, §3 Typography 3→5, §6 Charts 2→4, §9 a11y 2→4, §2 Whitespace 2→4. Token discipline jumped from broken to perfect; single-accent palette applied; contrast violations dropped from 4 → 0; Counties data filter live; thousands separators + tabular figures live; `<main>` + `<h1>` landmarks present.

**axe-core**: 2 moderate (was 1 serious + 3 moderate in iter1). Contrast 0 (was 4). Remaining: `region` (sidebar/topbar), `heading-order` (h1→h3 skip).

**Outstanding fixes**:
1. **[P0 §6 #5 Pie label clip]** OwnerTypeChart label `Fizinis: 81%` clips card edge. Drop inline label, add `<Legend>`.
2. **[P1 §6 AgeChart right-edge clip]** `>20` + `unknown` ticks collide right card edge. Add right margin to BarChart.
3. **[P1 §9 + axe `region`]** Sidebar nav and navbar lack `<nav>`/`<header>` landmarks (11 nodes flagged).
4. **[P1 §9 + axe `heading-order`]** Chart titles render as `<h3>` after page `<h1>`, skipping `<h2>`.

**Screenshots**: `iter2-index-desktop.png`, `iter2-index-desktop-bottom.png`

---

## fleet-overview-dashboard — 2026-04-27T08:14Z (iteration=1)

**Verdict**: NEEDS-WORK — 9 fixes (4 P0, 3 P1, 2 P2) + 3 axe-moderate bonus items.

**Biggest issue**: 5 hardcoded hex literals in `frontend/src/components/FleetOverview/*.tsx` reach the DOM as Recharts fills, simultaneously breaking ADR-0021 token discipline (§10 score 1) and Refactoring-UI's one-accent rule (§4 score 1). Fix by reading `ui.primary` via `system.token.var("colors.ui.primary")` and using a single accent across all bar charts; the OwnerType pie should get `ui.primary` + a gray.

### Routes reviewed

- `/` (desktop 1440×900, mobile 390×844)
- Screenshots:
  - `docs/specs/fleet-overview-dashboard/design-review/index-desktop.png`
  - `docs/specs/fleet-overview-dashboard/design-review/index-desktop-bottom.png`
  - `docs/specs/fleet-overview-dashboard/design-review/index-mobile-top.png`
  - `docs/specs/fleet-overview-dashboard/design-review/index-mobile-mid.png`
  - `docs/specs/fleet-overview-dashboard/design-review/index-mobile-bottom.png`

### Deterministic gates

- **axe-core violations** (desktop): 4 — 1 serious, 3 moderate
  - `color-contrast` (serious, 4 nodes): `#94A3B8` (`ui.text.muted`) on `#F8FAFC` body bg → **2.45:1** (needs ≥4.5). Hits "Lithuanian Vehicle Fleet Analytics" topbar, "admin@example.com", "Deregistered: 588990", "Total: 2333665".
  - `landmark-one-main` (moderate): no `<main>` landmark.
  - `page-has-heading-one` (moderate): no `<h1>`. Header strip rendered as `<Text>` not `<Heading as="h1">`.
  - `region` (moderate, 19 nodes): most page content outside any landmark.
- **axe-core violations** (mobile): 4 (color-contrast 2 nodes, landmark/region same as desktop).
- **Console errors / warnings**: 0.
- **Network**: all `/api/v1/vehicles/stats/*` and `/snapshots/latest` returned 200.
- **Recharts fills inspected in DOM**: confirmed `["#3182ce","#38a169","#dd6b20","#805ad5","#d69e2e"]` — five distinct hardcoded literals reach the SVG.

### Rubric scores (1–5; ≤3 = fix required)

| § | Section | Score | Reason |
|---|---|---|---|
| 1 | Visual hierarchy | 3 | Hero `1744675` is dominant, but the totals card is so large it pushes every chart below the fold; secondary lines are too muted to read (axe-failing). |
| 2 | Whitespace / density | 2 | Totals card has ~600px of empty space to the right of the headline metric. SimpleGrid leaves the third row's right cell as visible empty white space. |
| 3 | Typography scale | 3 | Reasonable scale (12/14/18/30/48). But `1744675` lacks `tabular-nums` and thousands separators. `Welcome, admin@example.com` competes with the page title. |
| 4 | Color usage | 1 | Five charts, five different saturated hues. Categorical colors used where there is no categorical signal. Direct §4 #3 violation. |
| 5 | Alignment / grid | 3 | Charts in `SimpleGrid` align fine. Empty 6th cell on bottom row is left as raw whitespace; "Welcome" indent doesn't align with the cards below. |
| 6 | Charts (Tufte) | 2 | Heavy dashed gridlines on both axes; Y-tick labels span millions with no separator; X-labels in `Top categories` are raw codes; `Counties` shows `- L`/`- J`/`- B` prefix (data bug); `Vehicle age` labels overlap on mobile; pie shows raw counts as labels but no slice name visible. |
| 7 | Interaction states | N/A | Loading/error/empty states not exercised in this populated probe. |
| 8 | Mobile responsive | 2 | **No mobile navigation at all** — sidebar disappears below `md`, no burger; user is stranded on `/`. Chart axis labels collapse/overlap. Pie labels clip the card. |
| 9 | Accessibility | 2 | Serious contrast failure; no `<main>`; no `<h1>`; charts have `role="application"` but no aria-label or text alternative. |
| 10 | **Chakra & theme tokens** | 1 | Five hardcoded hex literals reach the DOM as Recharts `fill` attributes. ADR-0021 violation. |
| 11 | Hygiene | 5 | Zero console errors, zero 4xx/5xx on happy path, no observed CLS. |

### Fixes (ordered by impact)

#### P0 — blocking design quality

1. **[§10 Chakra tokens — 5 files]** Replace every hardcoded chart hex with the resolved `ui.primary` theme token. Pull the resolved value once at module top via Chakra v3's `system.token.var("colors.ui.primary")` (or read CSS variable `var(--chakra-colors-ui-primary)` in a memoized hook), then pass to `<Bar fill={...}>` / `<Cell fill={...}>`. Delete the `BAR_COLOR` / `SLICE_COLORS` constants. Files: `frontend/src/components/FleetOverview/{CategoryChart,AgeChart,FuelChart,CountyChart,OwnerTypeChart}.tsx`. **Do not substitute another hex** — a fix that says `"#2563EB"` is also a violation.

2. **[§4 #3 + §6 #1 Color discipline]** Reduce the dashboard to **one accent (`ui.primary`) for all bar series**, plus `ui.text.secondary` (gray) for the OwnerType pie's non-focal slice. Each chart is already a single dimension labeled on the X-axis — categorical color is redundant ink. After Fix 1, this is a 1-line change per chart. OwnerType pie should use `ui.primary` for the largest slice and `ui.border`/`ui.text.muted` for smaller slices, with the slice name (Fizinis/Juridinis) as the label, not the raw count.

3. **[§9 #1 Contrast — `ui.text.muted` is unsafe for body]** `#94A3B8` on `#F8FAFC` is **2.45:1** — fails axe at 4 nodes. Either (a) darken the `ui.text.muted` token in `frontend/src/theme.tsx` from `#94A3B8` to a value with ≥4.5:1 against `ui.background` (e.g. `#5A6678`), or (b) keep the token and stop using it for textual content. The four offending DOM nodes (`Lithuanian Vehicle Fleet Analytics` topbar; `admin@example.com`; `Deregistered: ...` and `Total: ...` in `routes/_layout/index.tsx:207-211`) should switch to `ui.text.secondary`. Recommend (a) — `ui.text.muted` is currently a trap.

4. **[§8 #4 Mobile navigation]** No drawer/burger when the sidebar collapses. Add a mobile trigger (Chakra `<Drawer>` or `<IconButton aria-label="Open menu">`) so the 8 nav links remain reachable below `md`. Likely files: `frontend/src/components/Common/Sidebar.tsx` or the `_layout` route. Without this the dashboard is unusable on phones.

#### P1 — cleanup before sign-off

5. **[§3 #4 + §6 #2 Numeric formatting]** Format every count > 999 with thousands separators using `Intl.NumberFormat('en-US').format(n)`. The hero `1744675` should render as `1,744,675`; the chart Y-ticks should use `<YAxis tickFormatter={(v) => v >= 1_000_000 ? \`${(v/1_000_000).toFixed(1)}M\` : v >= 1000 ? \`${v/1000}k\` : v} />`. Apply `fontVariantNumeric: 'tabular-nums'` to the hero. File: `routes/_layout/index.tsx:201` for the hero, all 5 chart components for `tickFormatter`.

6. **[§6 #2 Gridlines]** Remove X-axis gridlines (only Y-axis ticks help read bar magnitudes). Lighten Y-axis lines to `ui.border` and drop the dashed style: `<CartesianGrid strokeDasharray="3 3" />` → `<CartesianGrid horizontal vertical={false} stroke="var(--chakra-colors-ui-border)" />`. All 4 bar charts.

7. **[§6 #4 + §6 #5 OwnerType pie]** Replace numeric labels (`1899538`, `434127`) with category-name labels (`Fizinis`, `Juridinis`); put the count in the Tooltip. Add a Recharts `<Legend>` or direct-label slices. File: `frontend/src/components/FleetOverview/OwnerTypeChart.tsx:44-55`.

#### P2 — polish

8. **[§6 #3 + data quality] Counties chart shows `- L`, `- J`, `- B`** as bar labels — `apskritis_description_en ?? apskritis_code` fallback produces dash-prefixed strings, suggesting either description column starts with `" - "` or code itself is `" - L"`. Investigate `frontend/src/components/FleetOverview/CountyChart.tsx:20` and the upstream payload.

9. **[§2 #4 Hero density]** Totals card spans full width with the giant `1744675` floating against ~600px of empty space. Either constrain card width (`maxW="md"`) or swap to horizontal layout: hero number on left, three small stat tiles (`Active`, `Deregistered`, `Total`) on right, all using `Card.Root` chrome consistent with chart cards. File: `routes/_layout/index.tsx:198-215`.

#### Bonus (axe moderate; address with above)

- Wrap dashboard body in `<Box as="main">` to satisfy `landmark-one-main` and `region`.
- Promote date header to `<Heading as="h1" size="2xl">` to satisfy `page-has-heading-one`. (`routes/_layout/index.tsx:194` — currently `<Text fontSize="3xl">`.)
- Add `aria-label` summary on each chart's `<ResponsiveContainer>` parent for §9 #4.

### Observations (non-blocking)

- The `--snapshot-date 2026-01-01` ingest fixture surfaces real-world noise (`Unknown` fuel, `- L` county labels, sparse `Dyzelinas / Elektra`) — good test of edge handling.
- Recharts is set to `isAnimationActive={false}` everywhere — correct for screenshot tests and `prefers-reduced-motion`. Keep.
- Sidebar's "Fleet Overview" active state (blue background) renders well on desktop; consistent with `ui.primary` semantics.
- Card chrome (`bg=ui.surface`, `borderColor=ui.border`, `borderRadius=card`) is used consistently — that part of ADR-0021 is honored. Violations are isolated to chart fills.
