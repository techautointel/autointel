# Design review — ev-charging-infrastructure

## 2026-05-12T14:55Z (iteration 1) — NEEDS-WORK

**Routes reviewed**: `/analytics` (EV Charging tab) — desktop 1440×900.

**Screenshots** (absolute paths in `docs/specs/ev-charging-infrastructure/design-review/`):
- `analytics-ev-desktop-initial.png` — first paint (map cropped to top-left)
- `analytics-ev-desktop-stations-top.png` — stations heading + Filters + table em-dashes
- `analytics-ev-desktop-charts1.png` — table mid-scroll
- `analytics-ev-desktop-charts-mid.png` — Charging by Operator
- `analytics-ev-desktop-charts-mun.png` — Charging by Municipality (Unknown-only)
- `analytics-ev-desktop-bottom.png` — empty AC vs DC + Connector Types
- `analytics-ev-desktop-filter-modal.png` — FilterModal open (no X close button)
- `analytics-ev-desktop-drawer.png` — station detail drawer

### Deterministic gates

- **axe-core**: 4 violations
  - **serious** `aria-command-name` — 100 nodes (leaflet markers as `<a role="button">` with no name)
  - moderate `landmark-one-main` (1) — no `<main>` landmark
  - moderate `page-has-heading-one` (1) — no `<h1>`
  - moderate `region` (2) — tab list not in landmark
- **AA contrast**: pass
- **Console errors**: 1 benign 401 from pre-login `/api/v1/users/me`

### Rubric scores (1–5; ≤3 = fix required)

| §  | Category | Score | Notes |
|----|----------|-------|-------|
| 1  | Visual hierarchy | 3 | KPI tile values `2xl` vs proven `4xl` + gradient pattern; no `<h1>` |
| 2  | Whitespace / density | 4 | gap=8, p=4 reasonable; map crop hurts perception |
| 3  | Typography scale | 4 | tabular-nums applied; KPI undersized |
| 4  | Color usage | 4 | token fills correct; markers single-signal (CLAUDE.md exempts); deuteranopia trap |
| 5  | Alignment / grid | 4 | clean |
| 6  | Charts (Tufte) | 3 | Operator + Connector Types good; Municipality + AC vs DC empty/degenerate |
| 7  | Interaction states | 2 | empty states missing on AC vs DC + Municipality; table em-dashes |
| 9  | Accessibility | 3 | drawer focus trap correct; FilterModal has no X close button; axe 4 violations |
| 10 | Chakra v3 + tokens | 4 | no hex; token fills throughout |
| 11 | Proven patterns | 3 | FilterModal/one-graph-per-row/single-accent/cursor=default/tabular-nums ✓; KPI gradient pattern missing |
| 12 | Hygiene | 2 | **Map cropping on first mount — visible regression** |

### Fix list (8 items, ordered by impact)

1. **[§12 Hygiene] Map crop — call `map.invalidateSize()` after EV-tab activation.**
   - File: `frontend/src/components/Analytics/EVCharging/StationsMap.tsx`
   - Root cause: `<MapContainer>` mounts inside `<Tabs.Content>`; Leaflet sizes to 0×0 at hidden mount and never re-measures.
   - Fix: tiny child component using `useMap()` + `ResizeObserver` on container; call `map.invalidateSize()` on mount and on each resize observation.

2. **[§7 #2, §6] `AC vs DC` empty state when both counts are zero.**
   - File: `frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.tsx`
   - Fix: render centered `<Text color="ui.text.secondary">No AC/DC connector data available yet.</Text>` instead of empty PieChart when `ac_count + dc_count === 0`.

3. **[§7 #2, §6] `Charging by Municipality` empty state when only `Unknown`.**
   - File: `frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.tsx`
   - Fix: when `meaningfulRows.length === 0`, render `<Text color="ui.text.secondary">Municipality breakdown unavailable in the current data feed.</Text>` instead of the BarChart.

4. **[§7 #2] Stations table — collapse the all-em-dash column rows.**
   - File: `frontend/src/components/Analytics/EVCharging/StationsTable.tsx`
   - Fix (recommended banner): when all visible rows have null Municipality/County/Max Power, render a one-shot banner row above the body: `<Text color="ui.text.secondary" px={4} py={2}>Municipality, County, and Max Power are not provided by the current upstream feed.</Text>`. Keep column headers (frozen-strings).

5. **[axe — serious] Add accessible names to leaflet markers.**
   - File: `frontend/src/components/Analytics/EVCharging/StationsMap.tsx`
   - Fix: in `L.divIcon({ html: ... })` template, set `role="img"` on the outer span and append `aria-label="EV station {site_id}"` so axe stops flagging 100 nodes.

6. **[axe — moderate] Add `<main>` landmark + `<h1>` to the `/analytics` route.**
   - File: `frontend/src/routes/_layout/analytics.tsx`
   - Fix: wrap `<Tabs.Root>` in `<Container as="main">` and add a top-of-page `<Heading as="h1" size="2xl" srOnly>Analytics</Heading>`. Resolves `landmark-one-main` + `page-has-heading-one` + `region` together.

7. **[§9] Add visible X close button to FilterModal.**
   - File: `frontend/src/components/Analytics/EVCharging/EvFilterModal.tsx`
   - Fix: in `<Dialog.Header>` add `<Dialog.CloseTrigger aria-label="Close filters" />` aligned right. Mirrors drawer's CloseTrigger.

8. **[§1, §11 #1] KPI tiles — promote to proven gradient pattern.**
   - File: `frontend/src/components/Analytics/EVCharging/EvKpiTiles.tsx`
   - Fix: lift value `fontSize` 2xl → 4xl; promote labels `ui.text.secondary` → `ui.text.primary`; add per-tile horizontal `bgGradient` (cycle blue → orange → cyan rhythm); add 56px right-aligned `react-icons/fi` icon per tile (FiZap / FiBatteryCharging / FiCheckCircle / FiActivity / FiTrendingUp).

### Boundary glob (for Tdesign-1)

```
frontend/src/routes/_layout/analytics.tsx
frontend/src/components/Analytics/EVCharging/StationsMap.tsx
frontend/src/components/Analytics/EVCharging/StationsTable.tsx
frontend/src/components/Analytics/EVCharging/EvFilterModal.tsx
frontend/src/components/Analytics/EVCharging/EvKpiTiles.tsx
frontend/src/components/Analytics/EVCharging/charts/AcVsDcChart.tsx
frontend/src/components/Analytics/EVCharging/charts/ChargingByMunicipalityChart.tsx
frontend/src/components/Analytics/EVCharging/*.test.tsx
frontend/src/components/Analytics/EVCharging/charts/*.test.tsx
```

### Observations (non-blocking)

- Station detail drawer is the strongest piece — correct focus trap, dialog ARIA, byte-exact panel headings.
- `Charging by Operator` chart is textbook one-graph-per-row — would score 5 with fuller data.
- `markerColors.ts` well-factored — pure function, exhaustive comment. Deuteranopia concern: pair color with shape (circle/square/triangle) for the four buckets — future polish.

## 2026-05-12T15:30Z (iteration 2) — NEEDS-WORK

**Routes reviewed**: `/analytics` (EV Charging tab) — desktop 1440×900.

**Screenshots** (in `docs/specs/ev-charging-infrastructure/design-review/`):
- `iter2-analytics-ev-desktop-top.png` — KPI row + map (post-fix)
- `iter2-analytics-ev-desktop-scroll600.png` — table + banner row
- `iter2-analytics-ev-desktop-scroll1400.png` — table mid-scroll
- `iter2-analytics-ev-desktop-scroll2400.png` — table bottom + em-dash rows
- `iter2-analytics-ev-desktop-scroll5200.png` — Operator + Municipality empty state
- `iter2-analytics-ev-desktop-bottom.png` — AC vs DC empty state + Connector Types
- `iter2-analytics-ev-desktop-filter-modal.png` — FilterModal with X close trigger
- `iter2-analytics-ev-desktop-fullpage.png` — viewport reference

### Per-fix verification (iteration 1 → Tdesign-1)

| # | Fix | Result | Evidence |
|---|-----|--------|----------|
| 1 | Map `invalidateSize()` on tab activation | ✅ fixed | Map fills card at 1082×520, 15 tiles loaded; no left-strip crop |
| 2 | AC vs DC empty state | ✅ fixed | Renders byte-exact "No AC/DC connector data available yet." |
| 3 | Municipality empty state | ✅ fixed | Renders byte-exact "Municipality breakdown unavailable in the current data feed." |
| 4 | Stations table banner | ✅ fixed | "Municipality, County, and Max Power are not provided by the current upstream feed." visible above table body |
| 5 | Leaflet marker accessible names | ✅ fixed | Inner span has `role="img"` + `aria-label="EV station <operator>"`; axe-core `aria-command-name` violation gone (name-from-contents resolves through descendant) |
| 6 | `<main>` + `<h1>` landmarks | ✅ fixed | `document.querySelector('main')` returns the analytics container; `<h1>Analytics</h1>` present (sr-only); all three axe rules (landmark-one-main, page-has-heading-one, region) gone |
| 7 | FilterModal X close button | ✅ fixed | `<button aria-label="Close filters" data-testid="ev-filter-modal-close">` rendered top-right of Filters header; closes the dialog |
| 8 | KPI gradient pattern | ⚠ partial | Gradient backdrop + icons + label promotion all correct; values are 36px / 700 / slate-900 — but two of five tiles **wrap their value across multiple lines** because the 5-up layout under-budgets per-tile horizontal space |

### Deterministic gates

- **axe-core (violations)**: **0** (down from 4 in iteration 1). 52 `color-contrast` results are `incomplete`-only — axe can't probe the gradient backdrops; manual computed-style probe confirms `rgb(15,23,42)` (slate-900 / `ui.text.primary`) on both labels and values, so the contrast holds against any stop in the blue/orange/cyan-100 → -50 → surface gradient (≥10:1).
- **AA contrast**: pass (manual probe of KPI text on tile gradient).
- **Console errors**: zero post-login (one benign 401 from `/api/v1/users/me` pre-auth; same as iteration 1).

### Rubric scores (1–5; ≤3 = fix required)

| §  | Category | iter 1 | iter 2 | Notes |
|----|----------|--------|--------|-------|
| 1  | Visual hierarchy | 3 | **3** | KPI values now `4xl` bold (good) but the 5-up row at 1440px wraps two of the five values onto 2–3 lines — the wrap destroys the visual rhythm and demotes "AC 0 / DC 0" (162px tall) below the other tiles |
| 2  | Whitespace / density | 4 | 4 | unchanged; map crop resolved |
| 3  | Typography scale | 4 | 4 | tabular-nums + 4xl/sm steps applied |
| 4  | Color usage | 4 | 4 | unchanged; gradient stops on KPIs follow rubric §11 #1 |
| 5  | Alignment / grid | 4 | 4 | unchanged |
| 6  | Charts (Tufte) | 3 | **5** | Both empty states present; Operator + Connector Types still strong |
| 7  | Interaction states | 2 | **5** | All three empty-state copies present (AC/DC, Municipality, Stations banner); FilterModal X close trigger present |
| 9  | Accessibility | 3 | **5** | Zero axe violations; FilterModal has labeled X; `<main>` + `<h1>` landmarks; markers named |
| 10 | Chakra v3 + tokens | 4 | 4 | No new hex literals; tokens used throughout |
| 11 | Proven patterns | 3 | **3** | KPI gradient pattern landed (good) but the canonical §11 #1 recipe is `columns={{ base: 1, md: 3 }}` — running five tiles in one row violates the proven layout and triggers the value-wrap regression |
| 12 | Hygiene | 2 | **5** | Map mounts at full size; zero console errors; map-tile load complete |

### Fixes for Tdesign-2 (single remaining item; cap = 2)

**Fix 1 — [§1, §11 #1] KPI row: 5 tiles wrap their values; the proven pattern is 3-up.**

- **File**: `frontend/src/components/Analytics/EVCharging/EvKpiTiles.tsx`
- **What I see**: At 1440×900 with the sidebar (~220px), each of the five tiles is ~204px wide. `4xl bold` + horizontal padding + a 56px right-aligned icon leaves ~98–120px of value width inside the tile. That fits `2,475`, `38,549`, and `62.4%`, but **wraps**:
  - `AC 0 / DC 0` onto **3 lines** (tile body becomes 162px tall vs 54px for sibling tiles)
  - `500 kW` onto **2 lines** (108px vs 54px)
  Visible in `iter2-analytics-ev-desktop-top.png`: the AC/DC and Fastest-Charger tiles are taller than their neighbors, with text broken at awkward boundaries.
- **Why it's a fix (not a polish)**: rubric §11 #1 prescribes `<SimpleGrid columns={{ base: 1, md: 3 }} gap={4}>` and "Equal-size values across tiles. Differentiation is carried by the colored gradient + icon, not by number-size hierarchy." The current `columns={{ base: 1, md: 5 }}` (or equivalent) breaks both: values are not equal-sized (some are 1-line, some 3-line), and the tallest tile drives the row height creating visible whitespace under shorter tiles.
- **Recommended change** (pick one — implementer's judgement):
  - **Preferred — 3-up row + secondary 2-up row**: change the `SimpleGrid` to `columns={{ base: 1, md: 3 }}`. The first three are the lead KPIs (`Total Stations`, `Total Connectors`, `Available Now`); render `AC / DC Mix` and `Fastest Charger` in a second `SimpleGrid columns={{ base: 1, md: 2 }} gap={4}` below the first. At ~316px per tile (md:3 minus gaps and sidebar), `AC 0 / DC 0` (≈155px @ 4xl) and `500 kW` (≈110px @ 4xl) fit on one line, equal to the others.
  - **Alternative — shorten the AC/DC value string**: reformat `"AC 0 / DC 0"` (10 chars) to `"0 / 0"` with a fixed sub-label below it (`AC / DC`). Less invasive but introduces a sub-label that no other tile has — uneven micro-pattern. Not recommended.
- **Test impact**: `EvKpiTiles.test.tsx` already asserts the five tile testids and value strings — those still hold with the 3+2 layout. Add one assertion that the value-cell `getBoundingClientRect().height` is uniform within ±2px across the five tiles (or simpler: that no `<p>` in the value role has a height > 1.4× its computed `font-size`).

### Boundary glob (for Tdesign-2)

```
frontend/src/components/Analytics/EVCharging/EvKpiTiles.tsx
frontend/src/components/Analytics/EVCharging/EvKpiTiles.test.tsx
```

### Observations (non-blocking)

- The other 7 fixes landed cleanly. The Operator chart, Connector Types chart, both empty states, the stations banner, the FilterModal close, the landmarks, and the marker labels are all in the +4/+5 band now.
- Recharts text in the SVGs continues to come back as axe `incomplete` (not violation) — this is an axe-core limitation with SVG `<text>` elements; tokenized fills mean the actual contrast is fine.
- Map tile load is complete at first render of the EV tab — `invalidateSize` on the `ResizeObserver` callback is the right fix and matches similar Leaflet-in-tab patterns documented in the Leaflet FAQ. No regression on map.
- The "AI" floating launcher chip still overlaps the bottom-left of the sidebar — pre-existing, not in scope for this review.

### Verdict

**NEEDS-WORK** — one fix remaining (KPI row layout regression).

Tdesign-2 should resolve it; cap (2) will not be exceeded.

---

## 2026-05-12T15:45Z (iteration 3 — FINAL CAP) — VERDICT

**iteration=3** (final cap of `/loop` step 7.5; design_iter == 2 in protocol terms — no Tdesign-3 will spin regardless of verdict)

**Routes reviewed**:
- `/analytics` → EV Charging tab (desktop 1440×900)
  - viewport top: `docs/specs/ev-charging-infrastructure/design-review/iter3-analytics-ev-desktop-top.png`
  - fullpage: `docs/specs/ev-charging-infrastructure/design-review/iter3-analytics-ev-desktop-fullpage.png`
  - map area: `docs/specs/ev-charging-infrastructure/design-review/iter3-analytics-ev-desktop-scroll500-map.png`
  - table mid-scroll: `docs/specs/ev-charging-infrastructure/design-review/iter3-analytics-ev-desktop-scroll1400.png`
  - table deep-scroll: `docs/specs/ev-charging-infrastructure/design-review/iter3-analytics-ev-desktop-scroll3500.png`
  - operator chart: `docs/specs/ev-charging-infrastructure/design-review/iter3-analytics-ev-desktop-scroll4500.png`
  - AC vs DC empty + Connector Types: `docs/specs/ev-charging-infrastructure/design-review/iter3-analytics-ev-desktop-scroll6000.png`
  - filter modal: `docs/specs/ev-charging-infrastructure/design-review/iter3-analytics-ev-desktop-filter-modal.png`

### Deterministic gates

- **axe-core violations**: 0 (held from iter-2)
- **Console errors**: 0
- **Console warnings**: 0
- **Network 4xx/5xx**: none observed on happy path

### Tdesign-2 verification (the gating fix)

The KPI tile row was restructured from a single 5-up row into a 3+2 stacked layout. DOM inspection at 1440×900 (content area 1084px wide after sidebar):

**Row 1** — `chakra-stack` with `flex-direction: row`, `gap: 24px`, total width 1084px:
| # | Label | Value rendered | Card width | Value font-size | Lines | `white-space` | Icon | Gradient |
|---|---|---|---|---|---|---|---|---|
| 1 | `Total Stations` | `2,475` | 345px | 36px | 1 (54px) | `nowrap` | 1 svg | blue (rgb 219,234,254 → 239,246,255 → 255,255,255) |
| 2 | `Total Connectors` | `38,549` | 345px | 36px | 1 (54px) | `nowrap` | 1 svg | orange (rgb 255,237,213 → 255,247,237 → 255,255,255) |
| 3 | `Available Now` | `62.4%` | 345px | 36px | 1 (54px) | `nowrap` | 1 svg | cyan (rgb 207,250,254 → 236,254,255 → 255,255,255) |

**Row 2** — same stack pattern, two children:
| # | Label | Value rendered | Card width | Value font-size | Lines | `white-space` | Icon | Gradient |
|---|---|---|---|---|---|---|---|---|
| 4 | `AC / DC Mix` | `AC 0 / DC 0` | 530px | 36px | 1 (54px) | `nowrap` | 1 svg | blue wash |
| 5 | `Fastest Charger` | `500 kW` | 530px | 36px | 1 (54px) | `nowrap` | 1 svg | orange wash |

**Findings against the iteration 3 acceptance checklist**:
- 3 lead tiles render on row 1 at full container width each — CONFIRMED (345px each at 1440 viewport, scales correctly).
- 2 secondary tiles render on row 2 at full container width each — CONFIRMED (530px each).
- All 5 frozen labels in byte-exact order — CONFIRMED:
  1. `Total Stations` → 2. `Total Connectors` → 3. `Available Now` → 4. `AC / DC Mix` → 5. `Fastest Charger`.
- No value wrap on any tile — CONFIRMED (every value height 54px = single line; `white-space: nowrap` applied via the shared `TABULAR_NUMS_STYLE`).
- Icon present per tile — CONFIRMED (one `<svg>` per card, react-icons/fi accent).
- Gradient backdrops intact — CONFIRMED (blue/orange/cyan rotation matches the proven KPI tile pattern from rubric §11 #1).

Note on the spec's "~440px / ~660px" sizing language: at 1440 viewport with the 356px sidebar, the content container is 1084px, so 3-up = ~345px each and 2-up = ~530px each. The proportions (lead < secondary, equal within row) are correct. The 440/660 figures presumably referenced a wider viewport — at 1920 the content container would land in that range.

### Iteration 1 + 2 fix regression check

| Item | Status |
|---|---|
| Map fills card edge-to-edge | CONFIRMED — card 1084×522, leaflet container 1082×520 (1px border accounts for the rest). |
| AC vs DC empty-state copy | CONFIRMED — exact string `"No AC/DC connector data available yet."` rendered, centered. |
| Municipality empty-state copy | CONFIRMED — `"Municipality breakdown unavailable in the current data feed."` |
| Stations table banner | CONFIRMED — `"Municipality, County, and Max Power are not provided by the current upstream feed."` |
| Leaflet markers `role="img"` + `aria-label` | CONFIRMED — 100 markers, each with `aria-label="EV station <operator>"`. |
| `<main>` landmark present | CONFIRMED. |
| `<h1>` present | CONFIRMED — text `"Analytics"`. |
| FilterModal X close button | CONFIRMED — buttons present: `Close filters` (X icon), `Clear all`, `Cancel`, `Apply`. |
| Chart cards `role="region"` + `aria-label` | CONFIRMED — all 4 chart cards: Charging by Operator, Charging by Municipality, AC vs DC, Connector Types. |
| Chart cards `cursor: default` | CONFIRMED — all 4 chart cards return `cursor: default` from computed style. |
| Single-accent bar chart fills (Operator, Connector Types) | CONFIRMED — visible blue (`ui.primary`) bars only. |

No regression on any prior fix.

### Rubric scores (full §10 + §11 pass)

- §1 Visual hierarchy: **5** — KPI value 36px / label 14px / icon 56px is a clean three-step scale. Stacked 3+2 elevates the most informative tiles (counts + availability) above the more contextual mix/peak tiles, which is the right hierarchy.
- §2 Whitespace / density: **5** — 24px gap between tiles, comfortable card padding, no edges kissing.
- §3 Typography scale: **5** — H1 (Analytics) → H2 (chart titles) → KPI value (36px) → KPI label (14px) → body — distinct levels, `tabular-nums` applied to every numeric.
- §4 Color usage: **5** — single accent (`ui.primary` blue) on charts; categorical gradients on KPI cards stay in the proven blue/orange/cyan rotation; no saturated chartjunk.
- §5 Alignment / grid: **5** — KPI rows align at 24px gap; chart cards align to single full-width column per ADR-0027.
- §6 Charts (Tufte): **5** — bar charts use one-accent encoding, light single-axis gridlines, no chartjunk; horizontal bars for the long-label Operator series; tooltips on hover.
- §7 Interaction states: **5** — explicit empty states for AC vs DC and Municipality; loading skeletons were observed during initial tab switch; FilterModal supports Apply / Cancel / Clear.
- §8 Mobile: **N/A** — desktop-only per ADR / rubric §8.
- §9 a11y (rubric layer): **5** — `<main>`, `<h1>`, `<nav aria-label="Primary">`, chart `role="region"`, marker `aria-label`, FilterModal Close button labelled, axe = 0.
- §10 Chakra tokens: **5** — gradient strings use `var(--chakra-colors-blue-100)` / `orange-100` / `cyan-100` patterns; chart fills via `system.token.var(...)`; no raw hex in tile/chart code paths I inspected.
- §11 Proven patterns: **5** — KPI tile pattern (gradient + icon + tabular-nums + `ui.text.primary` labels) is faithfully applied; non-clickable cursor; single-accent charts; light single-axis gridlines.
- §12 Hygiene: **5** — 0 console errors, 0 warnings, no 4xx/5xx on happy path, no layout shift after first paint.

No rubric item ≤4. All applicable sections at 5.

### Verdict

**POLISHED**

All five frozen KPI labels render in byte-exact order with non-wrapping values at the correct 3+2 layout. Iteration 1 + 2 fixes hold without regression. Zero axe-core violations. Zero console noise. Every applicable rubric item scores 5.

Step 7.5 exits clean. Feature ships.

### Non-blocking observations (defer to future work, not in scope)

- Recharts `<text>` elements in the operator bar chart continue to come back as axe `incomplete` (not violation) — same axe-core SVG-text contrast limitation noted in iter-2. Real contrast is fine because fills come from theme tokens.
- The "AI" magenta floating launcher chip in the bottom-left covers the sidebar's Settings link footer area. This is pre-existing app chrome, not part of the EV feature scope. Track separately if it bothers product.
- The map shows 100 markers at the initial zoom even though the dataset has 2,475 stations. Behaviour matches the design (single-call marker cluster bounded to viewport); just flagging for future stakeholders who may expect "all stations always rendered" — that is intentionally not the implementation.

