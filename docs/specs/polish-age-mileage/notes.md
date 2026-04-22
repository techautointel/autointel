# Notes: Polish — Age & Mileage dashboard (Wave 2)

Implementer + debugger working notes. One section per task.

### T01 notes

- Replaced inner `SimpleGrid columns={{base:1,lg:2}}` with a flat `VStack align="stretch" gap={4}` containing all 7 widgets (the outer `widgets-grid` was already a VStack). Dropped the now-unused `SimpleGrid` import.
- Vertical order preserved: ProductionYear → FirstLtRegYear → Mileage → BodyType → AvgMileageByAge → AgeMileageMatrix → HighMileageSegmentsTable (matches REQ-1 + T01 description verbatim).
- TDD-red probe surprise: tested how `<SimpleGrid>` renders in jsdom — Chakra v3 emits `display: grid` via Emotion-injected CSS class, and `window.getComputedStyle(el).display` returns `"grid"` reliably. So the assertion path is `getComputedStyle(...).display === "grid"` walked along the ancestors of each widget testid, not over every descendant of `widgets-grid` (the AgeMileageMatrix legitimately uses `<Grid>` internally below its `data-testid`).
- Added a SimpleGrid-absence assertion + 7-widget vertical-order assertion + REQ-4/REQ-5 title/subtitle assertions to `-age-mileage-flow.test.tsx`. The SimpleGrid-absence + ordering assertions now pass post-fix; the title/subtitle assertions stay red until T05.

### T02 notes

- Wired `<XAxis>` with `angle={-45}`, `textAnchor="end"`, `interval={0}`, `height={60}` and added `tick={{ fontSize: 12 }}` (consistency with the EmissionStandardChart precedent). Bumped `<ResponsiveContainer height>` 300 → 360 and `BarChart` margin.bottom 0 → 8 so the rotated labels would not clip in a real browser.
- jsdom + Recharts 3.8.1 surprise: with 33 ticks at -45° the default Recharts tick renderer SKIPS the per-tick `<text>` emission (it computes the rotated labels would overlap on a polyfilled 400×300 canvas). Tick groups + `<line>` elements DO render reliably. CategoryChart's solution is a custom `tick={CategoryTick}` renderer; that's overkill for this rotation-only fix.
- TDD-resilient assertion: query the per-tick `<line>` elements and assert their `angle="-45"` + `text-anchor="end"` SVG attributes (these mirror the XAxis props directly), plus `height="60"` on the axis line. 33 `recharts-cartesian-axis-tick` groups proves `interval={0}` is wired. This is the same surface the design-reviewer's puppeteer screenshot exercises in real Chromium where labels DO render.

### T03 notes

- Mirror of T02 against the sibling `FirstLtRegYearChart.tsx`/`.test.tsx`. Same `<XAxis>` props (`angle={-45}`, `textAnchor="end"`, `interval={0}`, `height={60}`, `tick={{ fontSize: 12 }}`), same container-height bump (300 → 360), same margin tweak (bottom 0 → 8). Two charts now read as a matched pair.
- Per design.md note: "do NOT factor a shared helper — Recharts axis props inline at call sites are the established pattern across the project". Honored.

### T04 notes

- Switched `<BarChart>` to `layout="vertical"` (Recharts terminology — "vertical" layout = horizontal bars). Moved `dataKey="name"` from `<XAxis>` to `<YAxis>` and the numeric `tickFormatter` from `<YAxis>` to `<XAxis type="number">`. `<YAxis type="category" dataKey="name" width={160}>` accommodates the longest realistic Lithuanian body-type label ("Lengvasis automobilis" — 21 chars at 12px ≈ 150px width plus padding).
- `CartesianGrid` flipped: `horizontal={false} vertical`. Container `height` bumped 300 → 360 to give 8–10 horizontal bars vertical breathing room. `margin.bottom` 0 → 8 (consistency with T02/T03).
- Test asserts Y-axis tick `<text>` content includes the longest LT label (no truncation) and X-axis ticks contain none of the body-type strings. Y-axis category-tick text DOES emit reliably in jsdom for Recharts 3.x (unlike the 33-bucket X-axis case in T02/T03).
- Insertion order preserved (backend orders top-8 by count desc; no client-side sort added).

### T05 notes

- Hoisted `HIGH_MILEAGE_SEGMENTS_TITLE` + `HIGH_MILEAGE_SEGMENTS_SUBTITLE` as module-level `export const`s so source + test + flow file all share the same canonical bytes. Em-dash `—` (U+2014) preserved verbatim.
- Title swapped inside the existing `<Card.Title>`. New `<Text fontSize="sm" color="ui.text.secondary">` added inside `<Card.Header>` directly after the title — `ui.text.secondary` per CLAUDE.md hot rule (a), NOT `ui.text.muted` (fails AA contrast).
- Three new unit-test cases: (i) constants byte-match, (ii) title rendered, (iii) subtitle rendered against the spec's regex. The integration flow file's REQ-4/REQ-5 assertions (added in T01) also now pass.
- Table body, columns, and number formatting untouched — REQ-4/REQ-5 are header-only.

### T06 notes

- Coverage already added during T01 inside the same happy-path `it(...)` block (so the SimpleGrid-absence + REQ-7 vertical-order assertions live in the post-success branch alongside the new REQ-4/REQ-5 title + subtitle assertions). Confirmed: 4 T06-required end-to-end checks present — REQ-4 title, REQ-5 subtitle (regex with em-dash), SimpleGrid-absence (T01 assertion still holds), 7-widget vertical order via `compareDocumentPosition`.
- Empty-path branch in the second `it(...)` block (pointer-404) is untouched, as mandated.
- Ran `make check-frontend` from repo root: exit 0 — eslint clean, prettier clean (after auto-formatting 3 modified files: `HighMileageSegmentsTable.{tsx,test.tsx}` + `age-mileage.tsx`), tsc clean, knip clean, vitest 85/85 passed.

### T07 notes

- Wave 1 `polish-data-quality` is shipped (10/10 ✅) so REQ-6 verification is unblocked. Hit `GET /api/v1/vehicles/stats/by-production-year` against the local dev backend (running via `make backend-dev`, snapshot_date `2026-04-28`) after authenticating via `POST /api/v1/auth/login` with the seed admin.
- **Numbers** (2026-04-28 snapshot, 2,333,665 total rows, 33 buckets):
  - Unknown count: **9,189**
  - Total: **2,333,665**
  - Unknown percentage: **0.39%** (well below the ≤~3% threshold per spec § REQ-6)
  - Largest bucket: 2007 at 133,544 rows; `Unknown` is ~14.5× smaller than the largest year bucket — NOT the tallest bar AND well outside an order of magnitude from the largest year bucket per the spec's manual-verification bullet.
- ProductionYearChart code path untouched per REQ-6 acceptance bullet 1 (response shape stable across Wave 1; no chart-component change required).
- Visual confirmation deferred to the design-reviewer post-merge — they screenshot `/age-mileage` as part of `/loop` step 7.5. The 0.39% number locks in the success criterion either way.

