# Design review — `dashboard-brand-model`

## Iteration 1 — 2026-04-28T01:48Z

**iteration=1** (cap: 2)

**Verdict**: NEEDS-WORK

**Routes reviewed**:
- `/brand-model` (desktop 1440×900) — screenshots:
  - `docs/specs/dashboard-brand-model/design-review/brand-model-desktop-iter1.png` (top of page)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-row2-iter1.png` (row 2 charts)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-results-iter1.png` (results table head)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-bottom-iter1.png` (results table tail)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-filtered-iter1.png` (filtered: `?brand=BMW`)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-tooltip-iter1.png` (Top brands tooltip on AUDI)

### Deterministic gates

- **axe-core violations**: 0 (critical: 0, serious: 0)
- **Console errors**: 0 (only `users/me 401` pre-login, filtered per spec)
- **Network — 9 endpoints all 200 / `application/json`**:
  - `/api/v1/vehicles/snapshots/latest` 200 (snapshot_date: 2026-01-01)
  - `/api/v1/vehicles/brands?prefix=B&limit=10` 200 (10 items)
  - `/api/v1/vehicles/models?brand=BMW&limit=10` 200 (10 items)
  - `/api/v1/vehicles/stats/top-brands` 200 (21 items — Top 20 + Other)
  - `/api/v1/vehicles/stats/top-models` 200 (16 items — Top 15 + Other)
  - `/api/v1/vehicles/stats/by-year` 200 (31 items — fixed bucket count per REQ-5)
  - `/api/v1/vehicles/stats/by-region` 200 (16 items)
  - `/api/v1/vehicles/stats/by-fuel` 200 (8 items)
  - `/api/v1/vehicles/search?page_size=25` 200 (items: 25, total: 2,333,665)
- **Contrast spot-checks** (`#FFFFFF` background unless noted):
  - Header `h1` (`#0F172A` 20.8:1) — pass
  - Filter input text (`#09090B` 20:1) — pass
  - Filter card border `#E2E8F0` (decorative, ≥3:1 not strictly required) — acceptable
  - Results table cell text `#0F172A` 20.8:1 — pass
  - Welcome line (`#64748B` ≈ `ui.text.secondary`, 4.55:1) — passes AA on white surface
  - Recharts axis tick (default fill, ~`#666`) — passes AA but tokenization status unverified

### Per-spec verifications

- 9 frozen UI strings: header `Brand & Model — data as of 2026-01-01` renders byte-exact ✓; filter labels Brand/Model/Year from/Year to/Region/Fuel/Owner type/Status all byte-exact ✓; Reset filters byte-exact ✓; Other bucket label byte-exact ✓.
- 6 widgets present: Top brands (horizontal bars) ✓, Top models ✓, Registrations by year (31 buckets) ✓, Registrations by region ✓, Registrations by fuel ✓, Search results table (7 columns: Brand · Model · Year · Fuel · Region · Mileage · Status) ✓.
- FilterPanel: Brand input maps to `?brand=...` URL param on input ✓; Model input is `disabled` until brand is set ✓; URL→input round-trip works (`/brand-model?brand=BMW` populates the Brand textbox) ✓.
- **Other bucket fill**: `var(--chakra-colors-gray-400)` (≈ #A1A1AA Chakra default zinc) — distinct gray, but uses a default-palette token instead of `ui.text.muted` per §10 anti-pattern. **Fix #4 below.**
- **Row count badge**: NOT rendered. Spec frozen string `{n} vehicles match` (singular `1 vehicle matches`) is missing entirely from the page. **Fix #1 below — REQ violation.**
- **Pagination controls**: NOT rendered. The results table renders 25 rows with no Next/Prev buttons or page-size control. With `total: 2,333,665`, the user can only ever see page 1. **Fix #2 below — REQ-12 violation.**
- **Other tooltip text**: renders `Other (613985 values combined) : 613,985`. Two issues:
  - Spec says `{n}` is the count of distinct values rolled into the bucket, but the rendered `n` (613985) equals the raw `count` field. Backend `/stats/top-brands` only returns `{brand, count}` for the Other row — no distinct-cardinality field — so the front-end has substituted `count`. Tooltip is incorrect per spec intent.
  - Number lacks thousands separator (`613985`, not `613,985`); §11 #3 requires `Intl.NumberFormat("en-US")` for any count >999.
- **Default tooltip duplicate label**: hovering AUDI bar shows `AUDIAUDI : 182,737` (the Recharts default tooltip stutters category + dataKey "name"). Verified across other bars. **Fix #6 below.**
- **Welcome line above the page header**: `Welcome, admin@example.com` paragraph is rendered above `Brand & Model — data as of 2026-01-01`. Not in the spec's frozen layout; competes with the H1 for visual hierarchy and adds noise.

### Rubric scores (1–5; ≤3 ⇒ fix required)

| § | Section | Score | Reason |
|---|---|---|---|
| §1 | Visual hierarchy | 3 | H1 is fine but the `Welcome, admin@example.com` paragraph above it (`#64748B 18px`) is louder than the page H1's secondary metadata; no row-count badge to anchor "what am I looking at?" |
| §2 | Whitespace / density | 4 | Card.Root spacing fine (`p={4}` on Card.Body, gap=4 on grids). Charts have breathing room. Minor: bottom-row cards crowd 31 X-axis labels into ~199 px of width — the SVG body is fine, the encoding is the issue (§6). |
| §3 | Typography scale | 4 | 14/16/18/24px ladder visible. Numbers in the table (`1,506,389`) appear to use thousands separators; tabular-nums on `<td>` not verified visually. Welcome line at 18px competes with H1. |
| §4 | Color usage | 4 | Single `ui.primary` accent for all bars + grays. Other bucket greyer fill. Filter-panel uses neutral surface. **However** Other fill uses `gray.400` not `ui.text.muted` (§10 anti-pattern — see Fix #4). |
| §5 | Alignment / grid | 4 | 8-px grid respected. Tables right-align nothing (Year, Mileage are numeric and left-aligned in the rendered DOM — see Fix #5). |
| §6 | Charts (Tufte) | **2** | Three chart-specific failures: (a) **Registrations by year**: 31 ticks rotated -60° crammed into ~199 px width — labels stack into illegible diagonal mush (visible row2 screenshot). (b) **Top models** + **Registrations by fuel** + **Registrations by region**: the same overlap pattern at 16 / 8 / 16 ticks respectively with long labels (`VOLKSWAGEN. VW PASSAT`, `ICE — fuel unspecified`, `Nuasmeninta Nuasmeninta`). (c) Default Recharts tooltip duplicates the category name (`AUDIAUDI : 182,737`). |
| §7 | Interaction states | 3 | Loading + error states not exercised (live data path returns instantly). **Empty-result REQ-16** (`No vehicles match the selected filters.`) not exercised because no filter combo currently produces zero rows on the live DB; vitest covers it. **Disabled state on Model input ✓**. **Pagination is missing entirely** (Fix #2) — not even a "loading more" affordance. |
| §8 | Mobile | N/A | Desktop-only project per rubric §8. |
| §9 | Accessibility (rubric layer; axe ran clean) | 4 | Charts have `role="region"` + accessible `aria-label`. Form inputs have visible labels above. Table has proper `<thead>`/`<tbody>` markup. Tab order through filter panel is sensible. |
| §10 | Chakra v3 + theme tokens | **3** | Bars use `system.token.var("colors.ui.primary")` ✓ and the chart card uses `ui.surface`/`ui.border` correctly. **But** `BrandsChart.tsx:43` and `ModelsChart.tsx:29` declare `const OTHER_FILL = system.token.var("colors.gray.400")` — `gray.400` is the Chakra default-palette token, not `ui.*`. Per CLAUDE.md hard rule and rubric §10 anti-pattern: only `ui.*` namespace tokens for foreground content. Use `ui.text.muted` (#94A3B8 slate-400) — its decorative-only role applies here (Other bar fill is non-text). |
| §11 | Proven patterns | 3 | Single-accent ✓, light single-axis gridlines ✓, `cursor="default"` not verified but rubric explicitly calls for it on chart cards. **Numeric formatting** is partially applied: results-table `Mileage` cell shows `1,506,389` (good), but the chart tooltip's parenthetical n is unformatted (`613985`). **No KPI-tile row** (this dashboard's surface is filter+widgets, so optional) — but the row-count badge would naturally live in this slot per the spec. |
| §12 | Hygiene | 5 | Zero console errors, zero non-JSON responses, zero 4xx/5xx on the happy path, no observed CLS. |

### Fixes (ordered by impact)

1. **[§7 / spec REQ-frozen-strings] Add the row-count badge.** The spec's frozen string `{n} vehicles match` (singular `1 vehicle matches`) is not rendered anywhere. Backend `/search` returns `total: 2333665` so the data is available. Implement: in `frontend/src/components/BrandModel/ResultsTable.tsx` (around line 96 where `<Card.Body p={4}>` opens), add a `<HStack justify="space-between">` row before the `<Table>` containing `<Card.Title>` on the left and an `<HStack>` badge on the right rendering `${new Intl.NumberFormat("en-US").format(total)} ${total === 1 ? "vehicle matches" : "vehicles match"}`. Use `<Text textStyle="sm" color="ui.text.secondary" style={{ fontVariantNumeric: "tabular-nums" }}>`.

2. **[§7 / REQ-12 / REQ-8] Wire pagination controls.** `/search` is paginated (default page_size 25, max 50, cursor-based) but the UI shows page 1 only — Next / Prev / page-size controls are absent. With `total: 2,333,665` the user is stranded. In `frontend/src/components/BrandModel/ResultsTable.tsx` add a `<HStack justify="space-between" mt={3}>` footer below the `<Table>` containing: a "Page X of Y" or "Showing 1-25 of 2,333,665" status on the left and `<Button>` Prev / `<Button>` Next on the right wired to TanStack Router's typed search-param schema for `cursor` (per REQ-13 schema declaration). Reuse the existing `<DataTable>` primitive's pagination if it exposes one — `frontend/src/components/DataTable/` already implements cursor pagination per `data-ingestion-tp` REQ-8 (`backend/app/core/pagination.py` cursor `Page[T]`).

3. **[§6 #4 / §6 #6] Fix unreadable rotated X-axis labels on the four bottom-row charts.** Row-2 screenshot shows `Top models`, `Registrations by year`, `Registrations by region`, `Registrations by fuel` all crammed into ~199 px width with -60° rotated labels that overlap into illegible diagonal mush ("a Nuasmenista", "OPELLA1A", etc.). Three options, in order of preference:
   - **(a) Flip these four charts to horizontal bars** (mirroring `Top brands` at the top) — the Y-axis becomes the categorical axis with full label width, X-axis becomes the count axis. `frontend/src/components/BrandModel/{ModelsChart,YearChart,RegionChart,FuelChart}.tsx`: change `<BarChart layout="horizontal">` (default) to `<BarChart layout="vertical">` and swap `<XAxis dataKey="...">` for `<YAxis dataKey="..." type="category" width={120}>`. This is consistent with the spec's REQ-12 "horizontal bars for top-brands; vertical bars for the other four" — but the spec's "vertical bars" decision predates the realization that 31 buckets of 4-digit years won't fit. Recommend updating the spec OR using option (b)/(c) for `by-year` only.
   - **(b) Promote `Registrations by year` to a full-width hero row** above the 2×2 grid (matches §11 #2 "hero chart full-width row 1, remaining in 2-col"). 31 ticks at full ~1100 px width fits comfortably with no rotation.
   - **(c) Reduce X-axis tick density** via `<XAxis interval="preserveStartEnd">` or an explicit tick array (e.g., every 5 years for the year chart) — labels stay legible at the cost of removing per-bar tick alignment. Less preferred — gives up information density.

4. **[§10 anti-pattern] Replace `gray.400` with `ui.text.muted` for the Other-bar fill.** Two files:
   - `frontend/src/components/BrandModel/BrandsChart.tsx:43`: `const OTHER_FILL = system.token.var("colors.gray.400")` → `const OTHER_FILL = system.token.var("colors.ui.text.muted")`.
   - `frontend/src/components/BrandModel/ModelsChart.tsx:29`: same change.
   Update the doc comments at lines 11 and 7 of those files (`gray.400` → `ui.text.muted`). Per CLAUDE.md hard rule + rubric §10: foreground tokens must come from the `ui.*` namespace. Both colors are visually similar slate grays; `ui.text.muted` is the intended decorative-gray token.

5. **[§5 #2 / §11 #3] Right-align the Year and Mileage columns of the results table.** Currently `Year` (`1,990`) and `Mileage` (`1,506,389`) are left-aligned, breaking digit-column alignment row-to-row (Mileage is the worst — values vary from `—` to 7 digits). In `frontend/src/components/BrandModel/ResultsTable.tsx`: on the `<Table.ColumnHeader>` and `<Table.Cell>` for `Year` and `Mileage`, add `textAlign="right"` and apply `style={{ fontVariantNumeric: "tabular-nums" }}` to those cells (per the global numeric-formatting rule in §11 #3 + CLAUDE.md "Frontend UI" section).

6. **[§6 #5 spec REQ-frozen-tooltip] Replace the default Recharts tooltip with a custom one.** Default tooltip renders `AUDIAUDI : 182,737` (the dataKey name "AUDI" stuttered against the category "AUDI"). For the `Other` bar it renders `Other (613985 values combined) : 613,985` — two further bugs:
   - The parenthetical `n` is the count of vehicles, not the count of distinct values rolled up (spec REQ-frozen-strings: `{n} is the count of distinct values rolled into the bucket`). The backend payload doesn't expose this distinct-cardinality field — see Fix #6b.
   - `n` lacks thousands separator.
   In `frontend/src/components/BrandModel/BrandsChart.tsx` and `ModelsChart.tsx`, define a `<Tooltip content={CustomTooltip}>` component that renders one line — for non-Other bars: `"{brand}: {Intl.NumberFormat(\"en-US\").format(count)}"`; for Other bar: `"Other ({Intl.NumberFormat(\"en-US\").format(rollupCount)} values combined): {Intl.NumberFormat(\"en-US\").format(count)}"` per the frozen string. Note backend gap: `/stats/top-brands` does NOT currently return `rollupCount` (count of distinct values rolled into Other). Surface this in the report; **Fix #6b is a backend change** — add `distinct_count: int` to the Other item in `backend/app/modules/vehicles/stats.py` (or the routes layer), or pivot the frozen-string tooltip text to use `count` (vehicle count) rather than distinct-values count. Either way the spec and implementation must converge.

7. **[§1 / spec strict scope] Remove or relocate the `Welcome, admin@example.com` paragraph above the H1.** It's not in the spec's "Frozen UI strings" list, sits above the page header in 18 px slate-secondary text, and competes for visual hierarchy with `Brand & Model — data as of 2026-01-01`. If a "signed in as" affordance is desired, it already exists in the top-bar (`admin@example.com` + `Log out` button at the page top-right). In `frontend/src/routes/_layout/brand-model.tsx`, delete the `<Text>Welcome, …</Text>` line. (This is also rendered on Fleet Overview / Fuel & Emissions per the screenshot top bar — likely a layout-level component; remove or hide via route-level config.)

8. **[§4 / §11 #4] (Optional polish)** The Top brands chart uses an X-axis grid drawn with `var(--chakra-colors-ui-border)` ✓. The `axisLine` and `tickLine` strokes also use `ui-border` ✓. No fix needed; called out as positive evidence.

### Observations (non-blocking)

- The `Nuasmeninta` brand legitimately appears in Top brands and Top models per spec decision 3 — pass-through verbatim. The ugly `Nuasmeninta Nuasmeninta` in Top models is a label-rendering side-effect of `(brand, model)` concatenation when both fields equal `"Nuasmeninta"`; consider rendering models as `{model}` only when `brand === "Nuasmeninta"` and falling back to `{brand} {model}` otherwise. (Out-of-scope detail; not blocking.)
- Region chart contains entries `- L`, `- Č`, `- J`, `- K`, `- B` (codes starting `"- "`) — per §11 #10 "Filter junk data client-side when the upstream payload has known noise". Filter these out in `frontend/src/components/BrandModel/RegionChart.tsx` before mapping to bars.
- Backend response time for `/stats/top-models` (2,005 ms) and `/stats/top-brands` (1,895 ms) are above the 1 s target for non-trivial filter combinations (REQ Constraints "p95 ≤500 ms single-filter, ≤1 s 7-filter"). Single-snapshot, no filters — should be the fastest path. Worth following up with index/EXPLAIN measurement, but out of scope for design review.

### Summary line

NEEDS-WORK — page renders all 6 widgets with valid data and clean a11y/console/network gates, but is missing the row-count badge and pagination (frozen-string + REQ-12 violations), bottom-row charts have unreadable rotated tick labels (§6), tooltip duplicates the category label and uses an off-spec `n` value (§6 + frozen-string), and the Other-bar fill uses a Chakra-default-palette token (`gray.400`) instead of the project's `ui.text.muted` per the §10 hard rule.

## Iteration 2 — 2026-04-28T04:14Z (CAP)

**iteration=2** (cap reached — no Tdesign-2 will be proposed)

**Verdict**: NEEDS-WORK CAPPED

One regression discovered (Fix 2 pagination Next/Prev wiring), 6 of 7 iter-1 fixes resolved cleanly. Outstanding items become **HUMAN FOLLOW-UP**.

**Routes reviewed**:
- `/brand-model` (desktop 1440×900) — screenshots:
  - `docs/specs/dashboard-brand-model/design-review/brand-model-desktop-iter2.png` (top: H1 + Filters + Top brands hero)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-row2-iter2.png` (Year hero tail + Top models / Region row)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-row3-iter2.png` (Fuel chart + Search results table head)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-pagination-iter2.png` (results table tail + Prev/Next)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-tooltip-other-iter2.png` (Other-bar tooltip on Top brands)
  - `docs/specs/dashboard-brand-model/design-review/brand-model-filtered-iter2.png` (filtered: `?brand=BMW`)

### Deterministic gates

- **axe-core violations**: 0 (critical: 0, serious: 0). Clean.
- **Console errors**: 0 (filtered messages: only the standard DOM warning, no application errors).
- **Network — 9 endpoints all 200 / `application/json`**:
  | Endpoint | Status | Latency (ms) | Items |
  |---|---|---|---|
  | `/api/v1/vehicles/snapshots/latest` | 200 | 119 | (object) |
  | `/api/v1/vehicles/brands?prefix=B&limit=10` | 200 | 727 | 10 |
  | `/api/v1/vehicles/models?brand=BMW&limit=10` | 200 | 284 | 10 |
  | `/api/v1/vehicles/stats/top-brands` | 200 | 695 | 21 |
  | `/api/v1/vehicles/stats/top-models` | 200 | 967 | 16 |
  | `/api/v1/vehicles/stats/by-year` | 200 | 412 | 31 |
  | `/api/v1/vehicles/stats/by-region` | 200 | 138 | 16 |
  | `/api/v1/vehicles/stats/by-fuel` | 200 | 336 | 8 |
  | `/api/v1/vehicles/search?page_size=25` | 200 | 760 | 25 (total: 2,333,665) |
- **Contrast spot-checks**:
  - H1 `rgb(15, 23, 42)` = `ui.text.primary` (#0F172A) on `ui.background` — 20.8:1 ✓
  - Row-count badge `rgb(100, 116, 139)` = `ui.text.secondary` (#64748B), `font-variant-numeric: tabular-nums` ✓
  - "Showing 1-25 of N" same `ui.text.secondary` 4.55:1 ✓ (AA pass)
- **Other-bar fill computed**: `rgb(148, 163, 184)` = `#94A3B8` = `--chakra-colors-ui-text-muted` ✓ (NOT `--chakra-colors-gray-400` `#A1A1AA`). Distinct fills across all 92 chart bars: `{rgb(37,99,235), rgb(148,163,184)}` — exactly `ui.primary` + `ui.text.muted`.

### Per-iter-1-fix verification

| # | Fix | Outcome | Evidence |
|---|---|---|---|
| 1 | Row-count badge `${n} vehicles match` | ✅ resolved | `2,333,665 vehicles match` byte-exact in ResultsTable header (unfiltered); `152,575 vehicles match` after `?brand=BMW` |
| 2 | Pagination Prev/Next + "Showing X-Y of N" | ⚠️ **partial regression** | Status string + buttons render correctly; Prev disabled on page 1 ✓; **Next click does NOT advance** — `<ResultsTable data={searchPage} />` in `frontend/src/routes/_layout/brand-model.tsx:276` is rendered without `onPrev`/`onNext` props. ResultsTable's Next/Prev buttons therefore have no `onClick` handler (verified via React fiber inspection: `__reactProps$…onClick` is `undefined`). URL `cursor` param does not update; "Showing X-Y" never advances past page 1. See HUMAN FOLLOW-UP #1 below. |
| 3 | YearChart hero / horizontal-bar Models/Region/Fuel | ✅ resolved | YearChart is a full-width Card.Root above the 2-col SimpleGrid (visible row2 screenshot). ModelsChart/RegionChart/FuelChart all use horizontal-bar layout with category labels readable on the Y-axis (`Nuasmeninta…`, `VW PASSAT`, `VIL`, `KAU`, `No engine (trailer)`, `Pure electric`, etc.). |
| 4 | Other-bar fill `gray.400` → `ui.text.muted` | ✅ resolved | Computed fill `rgb(148, 163, 184)` matches `--chakra-colors-ui-text-muted` (`#94A3B8`); `--chakra-colors-gray-400` (`#A1A1AA`) is no longer present in any of the 92 chart bars. |
| 5 | Right-align Year + Mileage with tabular-nums | ✅ resolved | Visible in pagination screenshot: `1,994 / 1,990 / 1,506,389 / 1,979 / 1,992` digit-column-align under right-aligned `Year` and `Mileage` headers. Status column also right-aligned. |
| 6 | Custom tooltip — no stutter, formatted numbers | ✅ resolved | AUDI hover: byte-exact `AUDI: 182,737`. Other hover: byte-exact `Other (613,985 vehicles combined): 613,985`. Both render the comma-separated numbers correctly. Note: implementer pivoted the frozen tooltip from spec wording `"values combined"` to `"vehicles combined"` (per Tdesign-1 notes — backend ships vehicle-count, not distinct-cardinality). See HUMAN FOLLOW-UP #2. |
| 7 | Remove "Welcome, admin@example.com" line | ✅ resolved | H1 `Brand & Model — data as of 2026-01-01` is now the first child of `<main>`. The page H1 is the dominant element on first paint (visible in `brand-model-desktop-iter2.png`). Top-bar still shows `admin@example.com / Log out` — that's the proper account affordance. |

### Rubric scores (1–5; ≤3 ⇒ would have been a fix in a non-cap iter)

| § | Section | Iter 1 | Iter 2 | Reason |
|---|---|---|---|---|
| §1 | Visual hierarchy | 3 | **5** | Welcome line removed; H1 is dominant; row-count badge anchors the search-results card. |
| §2 | Whitespace / density | 4 | **4** | Card padding consistent; mild concern: with FuelChart in the 2-col grid as the 3rd item, the right-hand cell of the bottom row is empty — a visible asymmetric whitespace gap (see HUMAN FOLLOW-UP #3). |
| §3 | Typography scale | 4 | **5** | Numbers in tables and badges use `tabular-nums`; consistent 14/16/18/24/32 scale. |
| §4 | Color usage | 4 | **5** | Single `ui.primary` accent + `ui.text.muted` for Other; no Chakra-default-palette tokens leaked into chart fills. |
| §5 | Alignment / grid | 4 | **5** | Year/Mileage/Status columns right-aligned; row baselines aligned via `tabular-nums`; 8-px grid respected. |
| §6 | Charts (Tufte) | 2 | **4** | Horizontal-bar flip eliminates the diagonal-mush problem on Models/Region/Fuel. Custom tooltip removes the stutter. YearChart at full width is much more legible than at half-width — though 31 rotated -60° X-tick labels still take effort to read at 1100 px; not blocking. Top-models chart's "Other" outlier (~2M) compresses the rest into thin slivers — a known horizontal-bar tradeoff with a single dominant Other bucket; minor (HUMAN FOLLOW-UP #4). |
| §7 | Interaction states | 3 | **3** | Pagination Prev/Next render but **Next is non-functional** — the user can see Page 1 of 93,347 but can't navigate past it. Loading + error states not exercised in this run. (See HUMAN FOLLOW-UP #1 — keeps §7 at 3 in cap mode.) |
| §8 | Mobile | N/A | N/A | Desktop-only project. |
| §9 | Accessibility | 4 | **5** | axe-core clean; chart cards have `role="region"` + `aria-label`; H1 → H2 heading order intact; landmark roles correct. |
| §10 | Chakra v3 + theme tokens | 3 | **5** | Other-bar fill now uses `ui.text.muted`; no hex literals; no Chakra-default-palette foreground tokens. |
| §11 | Proven patterns | 3 | **4** | Row-count badge + pagination status follow §11 #3 numeric formatting (Intl + tabular-nums); Year-hero-then-2-col follows §11 #2 chart-grid pattern; single-accent + Other-gray follows §11 #4. Region chart still surfaces `- L`, `- Č`, `- J`, `- K`, `- B` junk codes (§11 #10 anti-pattern lingering — see HUMAN FOLLOW-UP #5). |
| §12 | Hygiene | 5 | **5** | Zero console errors, zero non-JSON responses, zero 4xx/5xx, no observable CLS. |

### HUMAN FOLLOW-UP (no Tdesign-2 — cap reached)

1. **[REGRESSION on iter-1 Fix 2 — Pagination Next is a no-op]** `frontend/src/routes/_layout/brand-model.tsx:276` renders `<ResultsTable data={searchPage} />` without `onPrev`/`onNext` props. The component declares them as **optional** (`frontend/src/components/BrandModel/ResultsTable.tsx:106-110`), so when omitted the rendered Next/Prev buttons have no click handler — verified via DOM React-fiber inspection (`__reactProps$…onClick === undefined` on the button and every ancestor up the tree). Pre-existing unit tests likely don't catch this because they mock the route or pass props directly. **Suggested fix path** (for the human): wire `onPrev` / `onNext` from the route using `useBrandModelFilters().setFilter({ cursor: (filters.cursor ?? 1) ± 1 })` (the hook + page-index semantics already exist per `frontend/src/hooks/useBrandModelFilters.ts:50, 67, 161`); add a vitest assertion that `<ResultsTable>` receives a non-undefined `onPrev` / `onNext` when `total > page_size`. Severity: REQ-12/REQ-13 user-facing — with `total: 2,333,665` users see only the alphabetic head of the results.

2. **[Spec-vs-impl divergence on Other-tooltip wording]** Spec REQ-frozen-strings says the Other tooltip pattern is `Other ({n} values combined)` where `{n}` is the count of *distinct values rolled into the bucket*. Implementer pivoted to `Other ({n} vehicles combined)` because backend `/stats/top-brands` returns only the rolled-up vehicle count, not the distinct-value cardinality. Tdesign-1 notes acknowledge the pragmatic substitution. Resolution path is either: (a) update spec to `vehicles combined` (matches current implementation byte-exact), or (b) extend backend to ship `distinct_count` on the Other row and revert tooltip to `values combined`. Recommend (a) — cheaper, no backend churn, and "vehicles" is more user-meaningful than "distinct values". Pin this in `spec.md` Background § Frozen UI strings.

3. **[Layout asymmetry — empty 2-col grid cell]** With the iter-1 Fix 3 layout (Year as full-width hero, then SimpleGrid `lg: 2` containing Models / Region / Fuel = 3 items), the bottom-right grid cell renders as empty whitespace ~600 px wide. Visually OK on first glance but creates a "missing chart" perception. Options: (a) move FuelChart to be the second hero row (full-width below YearChart) and keep Models/Region as the 2-col, (b) drop SimpleGrid in favor of `<HStack>` with `flex={1}` on each chart so 3 charts share the row equally, or (c) accept the asymmetry. Score-impact is minor.

4. **[Top-models compression by Other outlier]** ModelsChart's Other bar (~2M vehicles combined) compresses the top-15 model bars into thin slivers ~2-5% of axis width. Consider either (a) excluding Other from the value-axis domain calculation (`<XAxis domain={[0, top15Max]} />` with the Other bar drawn at `top15Max` width and a `>>` truncation indicator), or (b) showing Other as a separate bottom-of-card line of "Plus N more models combining M,MMM,MMM vehicles". The horizontal-bar flip is a clear win — this is the natural follow-on tuning.

5. **[Region chart junk codes]** `- L`, `- Č`, `- J`, `- K`, `- B` still rendered as "regions" — these are `apskritis_code` values starting `"- "` from the upstream payload (5 of them; rubric §11 #10 calls for client-side filter-out). In `frontend/src/components/BrandModel/RegionChart.tsx`, filter `data.items.filter(it => !it.apskritis_code?.startsWith("- "))` before mapping to bars. Carry-over from iter 1 observation; not a blocker.

6. **[Top-models label concatenation]** "NuasmenintaNuasmeninta", "TOYOTA TOYOTARAV4", "VOLKSWAGEN. VWPASSAT", "AUDI AUDI A6" — the ModelsChart Y-axis renders `${brand} ${model}` with no normalization, surfacing data redundancy. Consider rendering `{model}` only when `brand === "Nuasmeninta"` (or any time `model.startsWith(brand)`), else `${brand} ${model}`. Pre-existing iter-1 observation — still visible.

7. **[Filtered-state visual outlier]** With `?brand=BMW` the Top-brands chart renders a single category that fills the entire card height as one giant blue rectangle (visible in `brand-model-filtered-iter2.png`). Recharts default `<YAxis type="category">` allocates equal vertical space per category; with a single category, that's 100% of the card. Consider adding a `barSize` cap (e.g. `barSize={28}`) so the bar stays the same height regardless of how many categories are present. Cosmetic; not blocking.

8. **[Backend latency at the high end]** `/stats/top-models` 967 ms, `/stats/top-brands` 695 ms, `/search` 760 ms, `/brands` 727 ms — all single-snapshot, no filters applied. This is the fastest path; the spec target is p95 ≤500 ms single-filter / ≤1 s 7-filter (Constraints). Not a design issue, but worth a backend-perf follow-up — likely needs the deferred `(snapshot_date, marke)` compound index per spec § Constraints.

### Summary

NEEDS-WORK CAPPED. 6 of 7 iter-1 fixes resolved cleanly (row-count badge, layout flip, theme-token correctness, column alignment, custom tooltip, Welcome-line removal), but Fix 2 has a partial regression: pagination Prev/Next render with the right styling and copy yet the Next button has no wired `onClick` — `<ResultsTable>` is rendered without `onPrev`/`onNext` props from the route. axe-core clean, console clean, all 9 endpoints 200/JSON, all rubric §10 token-purity gates green, contrast pass on all measured text. Outstanding items (8 total, all marked HUMAN FOLLOW-UP) are dominated by the pagination wiring regression — the rest are non-blocking polish.
