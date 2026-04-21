# Notes: Polish — Age & Mileage dashboard (Wave 2)

Implementer + debugger working notes. One section per task.

### T01 notes

- Replaced inner `SimpleGrid columns={{base:1,lg:2}}` with a flat `VStack align="stretch" gap={4}` containing all 7 widgets (the outer `widgets-grid` was already a VStack). Dropped the now-unused `SimpleGrid` import.
- Vertical order preserved: ProductionYear → FirstLtRegYear → Mileage → BodyType → AvgMileageByAge → AgeMileageMatrix → HighMileageSegmentsTable (matches REQ-1 + T01 description verbatim).
- TDD-red probe surprise: tested how `<SimpleGrid>` renders in jsdom — Chakra v3 emits `display: grid` via Emotion-injected CSS class, and `window.getComputedStyle(el).display` returns `"grid"` reliably. So the assertion path is `getComputedStyle(...).display === "grid"` walked along the ancestors of each widget testid, not over every descendant of `widgets-grid` (the AgeMileageMatrix legitimately uses `<Grid>` internally below its `data-testid`).
- Added a SimpleGrid-absence assertion + 7-widget vertical-order assertion + REQ-4/REQ-5 title/subtitle assertions to `-age-mileage-flow.test.tsx`. The SimpleGrid-absence + ordering assertions now pass post-fix; the title/subtitle assertions stay red until T05.

