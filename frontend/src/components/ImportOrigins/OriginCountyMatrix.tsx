// OriginCountyMatrix — Chakra-Grid heatmap rendering the top-10 origins x
// up to 10 counties = up to 100-cell projection of `StatsOriginByCounty`
// (REQ-3). The backend may OMIT zero-count `(county, origin)` tuples
// from `items`; this component performs a defensive zero-fill so the
// rectangular grid always covers `counties.length x top_origins.length`
// (and absent tuples render as `0`).
//
// Per-cell intensity uses a single-hue ramp (`ui.primary` with varying
// alpha) bucketed into N=5 tiers (0..4) keyed off the response's max
// `count`. The tier integer is exposed as `data-color-tier` for tests —
// jsdom does NOT compute reliable CSS colors so asserting the actual
// rendered fill is not feasible (CLAUDE.md hard rule).
//
// Mirrors the styling pattern of `AgeMileage/AgeMileageMatrix.tsx` with
// the axis orientation flipped: counties down the rows, origins across
// the columns. NOT Recharts — Chakra `<Grid>` only.

import { Box, Card, Grid, Text } from "@chakra-ui/react"

import type { StatsOriginByCounty } from "@/lib/importOrigins"

const TIER_COUNT = 5 // 0..4 single-hue ramp tiers
const NUMBER_FORMATTER = new Intl.NumberFormat("en-US")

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
  const { top_origins: origins, counties, items } = data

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
                const tierAlpha = 0.1 + (tier / (TIER_COUNT - 1)) * 0.9
                return (
                  <Box
                    key={`cell-${county.apskritis_code}-${origin}`}
                    data-testid={`cell-${county.apskritis_code}-${origin}`}
                    data-county-code={county.apskritis_code}
                    data-origin-code={origin}
                    data-color-tier={tier}
                    bg="ui.primary"
                    style={{ opacity: tierAlpha }}
                    px={2}
                    py={2}
                    display="flex"
                    alignItems="center"
                    justifyContent="center"
                  >
                    <Text
                      fontSize="xs"
                      color="ui.text.primary"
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
