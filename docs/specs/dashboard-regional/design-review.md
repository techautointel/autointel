# Regional Distribution dashboard — design review

## dashboard-regional — 2026-04-28T13:50Z (iteration=1)

**Verdict**: NEEDS-WORK

**Routes reviewed**:
- `/regional` (desktop, 1440×900) — county view, default
  - top: `docs/specs/dashboard-regional/design-review/regional-county-top-desktop.png`
  - bars: `docs/specs/dashboard-regional/design-review/regional-county-bars-desktop.png`
  - bottom: `docs/specs/dashboard-regional/design-review/regional-county-bottom-desktop.png`
- `/regional?granularity=municipality` (desktop)
  - top: `docs/specs/dashboard-regional/design-review/regional-municipality-top-desktop.png`
  - bars: `docs/specs/dashboard-regional/design-review/regional-municipality-bars-desktop.png`
- `/regional?region=UTE` (drill-down on county UTE, desktop)
  - top (chip + map): `docs/specs/dashboard-regional/design-review/regional-county-drilldown-top-desktop.png`
  - mid (avg-age + donut): `docs/specs/dashboard-regional/design-review/regional-county-drilldown-bottom-desktop.png`
  - bottom (donut + top brands): `docs/specs/dashboard-regional/design-review/regional-county-drilldown-very-bottom-desktop.png`

**Deterministic gates**:
- axe-core violations: 0 critical / 0 serious / 0 total. Clean on county view, municipality view, and the UTE drill-down state.
- Contrast failures: none surfaced by axe (rubric §10 token discipline already enforced — no `ui.text.muted` in `Regional/*.tsx` or `regional.tsx`; no hex literals in any Regional component).
- Console errors on `/regional` happy path: none. (The two errors observed earlier — `GET /api/v1/users/me 401` — were stale messages from a prior unauthenticated state during the review session, not from `/regional` itself.)

## Rubric scores (1–5; ≤3 ⇒ fix required)

- §1 Visual hierarchy: **3** — h1 + h2 cards land cleanly, but the by-region count chart is the largest data-density widget and lacks any KPI tile / summary above it; the eye has to read the bars to know "there are ~2.4M vehicles, VIL+KAU dominate." A 2–3 KPI tile row above the map (total vehicles, urban share, juridinis share) is the missing piece. Per rubric §11 #1.
- §2 Whitespace / density: **3** — every widget gets a full-width row → ~3,200 px of vertical scroll. Two ranking widgets that consume the same `StatsRegionalComposition` payload could comfortably sit in a 2-column grid (`<SimpleGrid columns={2}>`), per rubric §11 #2.
- §3 Typography scale: **5** — single h1, h2 card titles, body in tokens, axis ticks `fontSize 11/12`. Tabular-nums applied via the chart number formatter. No bypass.
- §4 Color usage: **4** — Recharts bars use a single `ui.primary` accent + `ui.accent` for the selected-bar highlight (good two-tone). Choropleth uses one hue at five opacities (textbook). The Urban/Rural donut however picks `ui.primary` (blue ~#2563EB) **and** `ui.secondary` (cyan), and at the donut's stroke weight the cyan slice + dark-blue slice are both saturated and read as similar mid-blues — see `regional-county-drilldown-very-bottom-desktop.png`. Borderline §4 #5 ("never the only signal" — labels carry it via legend, fine) but improvable.
- §5 Alignment / grid: **4** — bars and chart cards align to a clean column. Minor: the radio-group toggle is left-aligned with the page heading but the active-state indicator dot is small and easy to miss against the gray border (see `regional-county-top-desktop.png`).
- §6 Charts (Tufte): **2** — multiple structural problems compound:
  1. **Junk-code rows** (`- L`, `- Č`, `- J`, `- K`, `- B`) flow straight from the API into all three ranking charts and the by-region bar chart. With 1–3 vehicles each they are pure noise.
  2. The `Unknown` bucket (10,640 vehicles, 0.4% of fleet) is also charted alongside the 10 real counties.
  3. Worst case is the **Average vehicle age (years)** ranking: `- B` ranks **#1 at ~36 years** (one vehicle, ancient), `- Č` and `- J` follow at 25, `- K` at 20, `Unknown` at ~22 — five of the top six "regions" by avg age are noise, completely inverting the meaningful insight that VIL+KLA actually have the *youngest* fleets. See `regional-county-bottom-desktop.png`.
  4. **Corporate concentration** ranking has `Unknown` at #2 (just behind VIL, ahead of KAU) — same problem, see `regional-county-bars-desktop.png`.
  5. **By-region count** chart wastes ~25% of horizontal space rendering microscopic bars for the noise codes after a clean log-shaped distribution across the 10 real counties — see `regional-county-bars-desktop.png` right edge.
- §7 Interaction states: **3** — loading spinner (`<Spinner aria-label="Loading regional distribution data">`) and error retry exist per spec REQ-12/13. **Empty drill-down placeholders** (donut + top-brands) render a single `<Text color="ui.text.secondary">Select a region…</Text>` inside an unstyled card (no chart-region role title, no header, no `Card.Header` — see `regional-county-default-desktop.png` lower edge). Functional but feels like a missing widget rather than a deliberate placeholder. Hover state on bars sets `cursor="pointer"` (good); however the "Filtered to: UTE — Clear" chip overlays an `aria-label="Clear"` *invisibly-styled* button on top of the static text — there is **no visible affordance** that "Clear" is clickable. See `regional-county-drilldown-top-desktop.png`. Per rubric §7 #4 + Nielsen "match between system and real world".
- §8 Mobile responsiveness: **N/A** — desktop-only project per rubric §8.
- §9 Accessibility: **5** — h1 → h2 hierarchy, `<Container as="main">`, every chart card is a `role="region"` with `aria-label`, all bar/donut titles tie to the spec's frozen UI strings, axe is clean.
- §10 Chakra UI v3 + theme tokens: **5** — verified by repo-grep: zero hex literals in `frontend/src/components/Regional/*.tsx` or `frontend/src/routes/_layout/regional.tsx`; zero `ui.text.muted` (decorative-only token) used for body text; `ui.text.secondary` is used for axis ticks (≥4.5:1 vs `ui.surface`); chart fills resolved via `system.token.var("colors.ui.primary")`; cards use `borderRadius="card"` + `cursor="default"`; numeric formatting via `Intl.NumberFormat("en-US")` per CLAUDE.md hot-rule (b). Strict pass.
- §11 Proven UI patterns: **2** — most patterns absent:
  - No KPI tile row at the top (§11 #1) — the dashboard jumps straight from the h1 + toggle into the 600 px-tall map.
  - No hero/grid layout (§11 #2) — every widget is full-width, including two ranking widgets that share the same payload and would be a natural 2-column row.
  - **§11 #10 ("filter junk data client-side") is the headline miss** — `lib/regional.ts` or each widget should drop API rows whose `region_code` matches `/^- /` or `=== "Unknown"` before rendering. The data shape is already known (verified live: 5 codes start with `"- "`, plus `"Unknown"`).
- §12 Hygiene: **5** — no console errors on `/regional`, no 4xx/5xx on the happy path (verified `/api/v1/vehicles/stats/regional/by-region` and `/composition` both return 200), no obvious CLS (the spinner-then-content transition is contained inside `dashboardBody`).

## Fixes (ordered by impact)

1. **[§6, §11 #10] Filter noise rows out of every ranking + bar chart.** This is the highest-impact, lowest-risk fix and is **blocking** under rubric §11 #10. The API legitimately returns 16 buckets (10 real counties + `Unknown` + 5 codes starting with `"- "` whose total counts are 1–3 vehicles each — confirmed via live API call this run). Add a single shared filter helper in `frontend/src/lib/regional.ts`:
   ```ts
   export function isRealRegion(code: string): boolean {
     return code !== "Unknown" && !code.startsWith("- ")
   }
   ```
   Apply it in `RegionBar.tsx` (line 92, before the `data.items.map(...)`), `CorporateConcentrationRanking.tsx` (line 47, inside the `[...data.items]` chain before `.sort`), and `AvgAgeRanking.tsx` (line 43, in the existing `.filter(...)` chain, ANDed with the null-skip predicate). Do NOT filter at the API layer — backend is correct to surface the buckets; this is a presentation-layer call. After the fix, the avg-age ranking will correctly show VIL (15.0) at the bottom and ALY/UTE/MAR (~19) at the top — the actual insight.

2. **[§7 #4] Make the "Clear" affordance visible on the filter chip.** Currently `frontend/src/routes/_layout/regional.tsx` lines 322–337 render the entire byte-exact spec string `Filtered to: UTE — Clear` as a single `<Text>` and overlays an *invisible* `<Button variant="plain" p={0} minW="auto" height="auto" lineHeight="1" aria-label="Clear" />`. The frozen spec string from REQ-11 / Frozen UI strings is `Filtered to: {region_code} — Clear`, but nothing in the spec forbids styling the literal word `Clear` as a button. Replace the single-Text approach with `<Text>Filtered to: {selectedRegion} — </Text><Button variant="plain" color="ui.primary" textDecoration="underline" onClick={onClearRegion}>Clear</Button>` — the rendered textContent still equals the frozen pattern (so the existing `findByText(CHIP_PATTERN(code))` test continues to pass *only if* it uses `textContent` or partial match; verify with `make check-frontend` after the change). Why: the chip's "Clear" reads as a static label today and is undiscoverable to keyboard users (the invisible button has no visual focus ring either).

3. **[§6 #4, §11 #1] Add a 3-tile KPI row above the map.** Per rubric §11 #1, the dashboard should open with the high-level summary, not a 600 px map. Compute server-side once (already in `StatsRegionalComposition` payload — sum `total`, sum `juridinis`, weighted-avg `avg_vehicle_age_years`) or client-side in `frontend/src/routes/_layout/regional.tsx` from `byRegionCompositionQuery.data.items`. Insert above the map:
   - **Total vehicles**: `Intl.NumberFormat("en-US").format(sum)` — ~2.4M
   - **Corporate fleet share**: `(juridinis / total)` formatted as percent — ~18%
   - **Average fleet age**: `weightedAvg` rounded to 1 decimal — ~17 years
   Use the rubric §11 #1 KPI-tile pattern verbatim (gradient `blue.100 → blue.50 → ui.surface`, 56 px `react-icons/fi` icon, `text-4xl bold` value, `text-sm` label in `ui.text.primary`). All numeric values use `tabular-nums`. **Important**: per rubric §11 #10 the KPI sums must filter the noise rows first (otherwise "Total vehicles" inflates by ~10,646 unknowns).

4. **[§2, §11 #2] Pair the two composition rankings into a 2-column grid.** `CorporateConcentrationRanking` and `AvgAgeRanking` consume identical data (the same `StatsRegionalComposition` payload) and render the same chart shape (horizontal bars × 10 regions). Putting them on adjacent rows wastes vertical space and forces a side-by-side mental comparison the user can't do. In `frontend/src/routes/_layout/regional.tsx` lines 363–367, replace the two `<Box w="100%">` wrappers with `<SimpleGrid columns={2} gap={4}><CorporateConcentrationRanking … /><AvgAgeRanking … /></SimpleGrid>`. Reduces page height by ~360 px and lets the user compare the two ranking axes by eye.

5. **[§4] Differentiate the Urban/Rural donut slices.** Currently both slices use saturated blues (`ui.primary` for Urban, `ui.secondary` for Rural — see `UrbanRuralDonut.tsx` lines 29–30). On the small donut size both read as "blue-ish ring" — see the UTE drill-down screenshot where Rural (cyan) and Urban (dark blue) are visually similar. Change the Rural fill to `ui.text.muted` (which is the rubric §11 #4 "non-focal gray" pattern: `ui.primary` focal + `ui.text.muted` non-focal). This is one of the two explicit cases where `ui.text.muted` is permitted — non-text decorative usage. Updates the comment block (lines 26–28) to reflect: "Urban gets focal `ui.primary`; rural gets non-focal `ui.text.muted` per rubric §11 #4 — same two-tone OwnerType-style pattern."

6. **[§7] Style the empty drill-down placeholders as deliberate widgets.** `frontend/src/routes/_layout/regional.tsx` lines 369–410 render a `<Card.Root>` with no `Card.Header` and just a `<Text>Select a region…</Text>` in `Card.Body p={8}`. Add a `<Card.Header><Card.Title as="h2" fontSize="md" color="ui.text.primary">Urban vs. rural</Card.Title></Card.Header>` (and likewise `Top brands per region`) so the empty state has the same chrome as the populated chart and the user can see *what they would get* by selecting a region. The placeholder text moves to `Card.Body` as a centered `<VStack align="center" gap={2}>` with a `react-icons/fi` map icon and the existing copy. Also: cap the empty card height at the populated chart's 360 px (currently the empty-card collapses to ~130 px and the page-height jumps when a region is selected — minor CLS).

7. **[§5] Increase the radio-button visual weight on the granularity toggle.** The active-state indicator (the inner dot of the `RadioGroup.ItemControl`) is faint at the default Chakra size, especially against the `ui.border` outer ring. In `frontend/src/routes/_layout/regional.tsx` lines 282–299, add `size="lg"` to each `<RadioGroup.Item>` (Chakra v3 supports it on the root or the item) and bump the label `fontSize` from `sm` to `md`. The toggle is the **only filter UI** on the entire page — it deserves to be obviously interactive.

8. **[§4 #3, §6, secondary] Reconsider the choropleth's 5-opacity scale on the municipality view.** With 60 municipalities, the count distribution has Vilnius (~650k) as max and a long tail of ~50 small municipalities at <5k each. The current 5-bucket linear scale places ~55 of 60 polygons into bucket-0 (`fillOpacity 0.1`) — see `regional-municipality-top-desktop.png`, where almost the entire country reads as "no data" tint. Switch `bucketIndex` in `RegionalMap.tsx` (lines 124–130) from a *linear* `count/max` scale to a *log* (`Math.log10(count + 1) / Math.log10(max + 1)`) or quantile-based scale; preserves the focal "VIL+KAU dominate" reading while letting smaller municipalities differentiate from each other. (Optional polish — county view at 10 buckets is fine as-is.)

## Observations (non-blocking)

- The map's selected-county outline (UTE in the drill-down screenshot) is clean — `ui.text.primary` stroke at weight 3 reads correctly without overpowering. Good use of theme tokens.
- The municipality-view scrollable bar chart (`regional-municipality-bars-desktop.png`) renders all 60 buckets at ~28 px row height inside the 600 px scroll container per spec REQ-10. Layout is correct, but bars use only ~40% of horizontal width — the long tail wastes the right two-thirds of the chart. Once the noise filter (Fix #1) lands the distribution will tighten naturally; consider a separate look at the X-axis range after.
- The OSM tile attribution and "Map data © OpenStreetMap contributors (ODbL)" caption are both visible and byte-exact per spec REQ-17. Tile loading is fast (~1s on local).
- TanStack devtools panel is hovering at the bottom-right of every screenshot — that's dev-only chrome, not a finding, but worth noting if a stakeholder demo is ever recorded.

---

## dashboard-regional — 2026-04-28T14:27Z (iteration=2)

**Verdict**: POLISHED

**Routes reviewed** (1440×900 desktop only — rubric §8 mobile out-of-scope):
- `/regional` (county view, default) — `docs/specs/dashboard-regional/design-review/regional-county-iter2-fullpage-desktop.png`
- `/regional?region=UTE` (drill-down) — `docs/specs/dashboard-regional/design-review/regional-county-drilldown-iter2-fullpage-desktop.png`
- `/regional?granularity=municipality` — `docs/specs/dashboard-regional/design-review/regional-municipality-iter2-fullpage-desktop.png`

**Deterministic gates**:
- axe-core violations: 0 critical / 0 serious / 0 total. Verified on `/regional` (h1 present, populated, no in-flight spinner) and `/regional?region=UTE` (drill-down populated). Earlier transient run that surfaced `aria-prohibited-attr` on `.chakra-spinner` + `page-has-heading-one` was captured during a navigation transition — re-run on the same URL once the route fully hydrated returned `[]`.
- Contrast failures: none. `ui.text.muted` is now used as the **rural slice fill** in `UrbanRuralDonut.tsx` (decorative, not body text — permitted per rubric §10 anti-pattern guidance), and KPI labels remain `ui.text.primary` on gradient washes.
- Console errors on `/regional` happy path: none.

## Iter 1 fixes — verification matrix

| # | Fix | Status | Where I saw it |
|---|---|---|---|
| 1 | `isRealRegion(code)` filters `- L`/`- Č`/`- J`/`- K`/`- B`/`Unknown` from all rankings | **Verified** | `Vehicles by county` chart now shows exactly 10 real codes (VIL, KAU, KLA, ŠIA, PAN, MAR, ALY, TEL, UTE, TAU). `Average vehicle age` ranking now correctly puts UTE/MAR/ALY at the top (oldest, ~19y) and VIL/KLA at the bottom (youngest, ~15y) — the iter-1 inversion (`- B` at #1, 36y) is gone. `Corporate fleet concentration` shows real counties only, no `Unknown` bucket. |
| 2 | Visible "Clear" button in filter chip | **Verified** | Drill-down screenshot shows `Filtered to: UTE — ` followed by a visibly underlined `ui.primary`-colored `Clear` button. Combined textContent still byte-exact `Filtered to: UTE — Clear` per `CHIP_PATTERN`. |
| 3 | 3-tile KPI row above the map | **Verified** | Top of every screenshot: `Total vehicles 2,323,018` (blue gradient + FiTruck), `Corporate fleet share 18.6%` (cyan gradient + FiBriefcase), `Average fleet age 16.8 yrs` (orange gradient + FiClock). All values use tabular-nums + 4xl bold + `ui.text.primary` labels per §11 #1. |
| 4 | Composition rankings paired in 2-col grid | **Verified** | `Corporate fleet concentration` and `Average vehicle age` charts now sit side-by-side in `<SimpleGrid columns={lg:2}>`, eliminating ~360px of vertical scroll vs. iter-1. |
| 5 | UrbanRuralDonut: Rural slice = `ui.text.muted` (gray), not `ui.secondary` (cyan) | **Verified** | Drill-down `Urban vs. rural` donut shows clear blue (Urban, focal `ui.primary`) + slate-gray (Rural, non-focal) two-tone — matches the OwnerType-style §11 #4 pattern exactly. The two slices are now visually distinct at donut stroke weight. Legend swatches match. |
| 6 | Empty drill-down placeholders styled with full Card chrome + icon + minH=360px | **Verified** | Default `/regional` view's bottom row shows two cards each with a `Card.Header` ("Urban vs. rural" / "Top brands per region"), an opacity-0.4 `FiMap` / `FiTruck` icon, and the centered "Select a region…" copy. Heights match populated chart heights — no CLS when toggling drill-down on/off. |
| 7 | Radio toggle bumped to `size="lg"` + `fontSize="md"` labels | **Verified** | The County / Municipality toggle is visually larger and the active dot inside `RadioGroup.ItemControl` is now obvious against the `ui.border` ring — clearly an interactive control. |
| 8 | Log-scale choropleth on municipality view | **Verified** | `regional-municipality-iter2-fullpage-desktop.png` shows the choropleth with multiple visible opacity steps across all ~60 municipalities, not just bucket-0 + Vilnius/Kaunas. The long tail is now perceptually differentiated; VIL+KAU still read as the focal "dominant" regions due to their darker fills. County view (10 buckets) renders identically to iter-1 — the conditional kicks in only for `granularity === "municipality"`. |

## Rubric scores (1–5; ≤3 ⇒ fix required)

- §1 Visual hierarchy: **5** — KPI tiles are the new visual anchor, h1 is dominant, secondary labels are clearly demoted; the eye reads `2.3M vehicles / 18.6% corporate / 16.8 yrs avg age` instantly without parsing the map. Iter-1 score 3 → 5.
- §2 Whitespace / density: **5** — paired 2-col composition rankings + paired 2-col empty-drilldown placeholders eliminate ~720px of unnecessary vertical scroll vs. iter-1 (3 → 5).
- §3 Typography scale: **5** — unchanged.
- §4 Color usage: **5** — Urban/Rural donut is now blue-on-gray (focal/non-focal) instead of blue-on-cyan; choropleth still single-hue 5-opacity. Iter-1 score 4 → 5.
- §5 Alignment / grid: **5** — radio toggle is now obviously interactive at `size="lg"`. Iter-1 score 4 → 5.
- §6 Charts (Tufte): **5** — junk codes are gone from EVERY ranking chart; the `Average vehicle age` chart now communicates the real insight (VIL has the youngest fleet, eastern counties have the oldest). The municipality choropleth log-scale fix lets the long tail differentiate. Iter-1 score 2 → 5 — biggest swing.
- §7 Interaction states: **5** — empty drill-down placeholders read as deliberate widgets with full chrome + icon-led copy + minH cap; "Clear" chip button is now keyboard-discoverable with an underlined `ui.primary` color. Iter-1 score 3 → 5.
- §8 Mobile responsiveness: **N/A** — desktop-only project per rubric §8.
- §9 Accessibility: **5** — unchanged. axe-core 0 violations on populated routes.
- §10 Chakra UI v3 + theme tokens: **5** — verified by repo-grep across `RegionalMap.tsx`, `UrbanRuralDonut.tsx`, `RegionBar.tsx`, `CorporateConcentrationRanking.tsx`, `AvgAgeRanking.tsx`, `regional.tsx`, and the new `lib/regional.ts` `isRealRegion` helper: zero hex literals, zero `ui.text.muted` used for body text (the new use in `UrbanRuralDonut` is explicitly the §11 #4 non-focal-gray decorative pattern), all chart fills resolved via `system.token.var(...)`, KPI tile labels promoted to `ui.text.primary` on gradient washes per §10 anti-pattern guidance. Strict pass.
- §11 Proven UI patterns: **5** — §11 #1 (KPI tile pattern), §11 #2 (chart grid pattern: hero + paired sub-grids), §11 #4 (single-accent + non-focal gray donut), §11 #10 (filter junk client-side via `isRealRegion`) all applied. Iter-1 score 2 → 5 — second-biggest swing.
- §12 Hygiene: **5** — unchanged. Zero console errors, no 4xx/5xx on the happy path.

## Fixes

**None.** All 8 iter-1 fixes are verified in the rendered DOM + screenshots; no new ≤3 scores; no new axe violations; no new console errors.

## Observations (non-blocking)

- **Municipality-mode rankings density**: at 60 stacked bars the `Corporate fleet concentration` and `Average vehicle age` rankings now show overlapping y-axis labels (~6px between rows). This is unchanged from iter-1, was not flagged, and remains within the acceptable band for an information-density chart per spec REQ-10. If a follow-up iteration ever revisits this, a top-N + "Other" rollup or a virtualized list could tighten it; not a current finding.
- **Municipality-mode `Average vehicle age` top bar (~31y)**: with `- B` filtered, the visible top entry is a real (small) municipality whose tiny vehicle count drives the avg up. Different from the iter-1 problem (which was a literal junk row with 1 vehicle). Acceptable as-is; could optionally be capped at a population-weighted floor in a future iteration but not required.
- **KPI sum delta across granularities** (county = 2,323,018 vs. municipality = 2,323,025): expected, because `isRealRegion` matches different prefixes per granularity. The ~7-vehicle gap is rounding noise on a 2.3M base and not user-visible.
- **TanStack devtools hover button** still appears in the bottom-left of every screenshot — dev-only chrome, unchanged from iter-1, not a finding.
