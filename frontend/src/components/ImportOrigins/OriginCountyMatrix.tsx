// OriginCountyMatrix — Chakra-Grid heatmap rendering the top-10 origins x
// up to 10 counties = up to 100-cell projection of `StatsOriginByCounty`
// (REQ-3). The backend may OMIT zero-count `(county, origin)` tuples
// from `items`; this component performs a defensive zero-fill so the
// rectangular grid always covers `counties.length x top_origins.length`
// (and absent tuples render as `0`).
//
// Per-cell intensity uses a single-hue ramp bucketed into N=5 tiers
// (0..4) keyed off the response's max `count`. The tier integer is
// exposed as `data-color-tier` for tests — jsdom does NOT compute
// reliable CSS colors so asserting the actual rendered fill is not
// feasible (CLAUDE.md hard rule).
//
// Color encoding (cleanup pass — fixes design-review iter 1 fix #1, the
// 38 axe-core contrast violations):
//   - Tiers 0..4 use a precomputed `blue.{50,100,200,400}` + `ui.primary`
//     ramp on the cell BACKGROUND only — never `style={{ opacity }}` on
//     the wrapper, which would inherit down to the digit and desaturate
//     it (the original bug — text dropped to 1.29:1 against the tinted
//     blue background, well below AA).
//   - Digit color flips from `ui.text.primary` (dark) to `white` once
//     the background gets dark enough (tiers 3..4) so contrast stays
//     ≥4.5:1 on every tier.
//
// Mirrors the styling pattern of `AgeMileage/AgeMileageMatrix.tsx` with
// the axis orientation flipped: counties down the rows, origins across
// the columns. NOT Recharts — Chakra `<Grid>` only.

import { Box, Card, Grid, Text } from "@chakra-ui/react"

import type { StatsOriginByCounty } from "@/lib/importOrigins"

const TIER_COUNT = 5 // 0..4 single-hue ramp tiers
const NUMBER_FORMATTER = new Intl.NumberFormat("en-US")

// Per-tier (background, digit-color) pair. Both halves use Chakra
// theme tokens — no hex literals. The light tiers (0..2) keep
// `ui.text.primary` (dark digit on light bg ≥7:1); the dark tiers
// (3..4) flip the digit to white so contrast holds against the
// saturated blues. `ui.primary` is the project's blue.500 alias.
const TIER_BG = ["blue.50", "blue.100", "blue.200", "blue.400", "ui.primary"] as const
const TIER_FG = ["ui.text.primary", "ui.text.primary", "ui.text.primary", "white", "white"] as const

interface OriginCountyMatrixProps {
  data: StatsOriginByCounty
}

function computeTier(count: number, max: number): number {
  if (max <= 0 || count <= 0) {
    return 0
  }
  const ratio = count / max
  const tier = Math.ceil(ratio * (TIER_COUNT - 1))
  return Math.min(Math.max(tier, 0), TIER_COUNT - 1)
}

export function OriginCountyMatrix({ data }: OriginCountyMatrixProps) {
  const { top_origins: origins, items } = data

  // Drop publisher-junk codes (`- B`, `- Č`, `- J`, `- K`, `- L`) before
  // rendering rows — same rubric §11 #10 fix family as the regional
  // dashboard. Keeps `Unknown` because the matrix is matched against
  // `top_origins`, not regions, and the Unknown bucket is a separate
  // bloc-level concept (the route's KPI tiles surface it instead).
  const counties = data.counties.filter((c) => !c.apskritis_code.startsWith("- "))

  // Build a lookup keyed by `${countyCode}|${originCode}` so absent cells
  // collapse to 0 (REQ-3 zero-omission contract).
  const lookup = new Map<string, number>()
  for (const item of items) {
    lookup.set(`${item.apskritis_code}|${item.kilmes_salis_code}`, item.count)
  }

  let maxCount = 0
  for (const county of counties) {
    for (const origin of origins) {
      const c = lookup.get(`${county.apskritis_code}|${origin}`) ?? 0
      if (c > maxCount) {
        maxCount = c
      }
    }
  }

  // Grid layout: 1 leading column for county labels + N origin columns.
  const templateColumns = `minmax(120px, max-content) repeat(${origins.length}, minmax(64px, 1fr))`

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      role="region"
      aria-label="Vehicle origin by county matrix"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Origin by county
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <Grid
          data-testid="origin-county-matrix"
          templateColumns={templateColumns}
          gap="2px"
          bg="ui.border"
          p="2px"
          borderRadius="sm"
        >
          {/* Header row: empty corner + N origin column labels. */}
          <Box bg="ui.surface" px={2} py={1} />
          {origins.map((origin) => (
            <Box key={`col-${origin}`} bg="ui.surface" px={2} py={1}>
              <Text fontSize="xs" color="ui.text.primary" textAlign="center">
                {origin}
              </Text>
            </Box>
          ))}
          {/* Body rows: county label + N cells. */}
          {counties.map((county) => (
            <Box key={`row-${county.apskritis_code}`} display="contents">
              <Box bg="ui.surface" px={2} py={1} display="flex" alignItems="center">
                <Text fontSize="xs" color="ui.text.primary">
                  {county.apskritis_description_en ?? county.apskritis_code}
                </Text>
              </Box>
              {origins.map((origin) => {
                const count = lookup.get(`${county.apskritis_code}|${origin}`) ?? 0
                const tier = computeTier(count, maxCount)
                return (
                  <Box
                    key={`cell-${county.apskritis_code}-${origin}`}
                    data-testid={`cell-${county.apskritis_code}-${origin}`}
                    data-county-code={county.apskritis_code}
                    data-origin-code={origin}
                    data-color-tier={tier}
                    bg={TIER_BG[tier]}
                    px={2}
                    py={2}
                    display="flex"
                    alignItems="center"
                    justifyContent="center"
                  >
                    <Text
                      fontSize="xs"
                      color={TIER_FG[tier]}
                      style={{ fontVariantNumeric: "tabular-nums" }}
                    >
                      {NUMBER_FORMATTER.format(count)}
                    </Text>
                  </Box>
                )
              })}
            </Box>
          ))}
        </Grid>
      </Card.Body>
    </Card.Root>
  )
}
