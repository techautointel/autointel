// RegionAgeMileageHeatmap — region-scoped 7×6 age × mileage heatmap.
//
// REQ-1 widget side. Distinct from `<AgeMileageHeatmapPerBrand>` (which
// has a brand axis). Cells colored by `count` via `ui.primary` opacity
// scaling; missing cells render as 0 (frontend zero-fills the matrix
// since the backend omits zero-count cells per REQ-1 acceptance).
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` with `cursor="default"`.
//   - Cells colored via theme tokens — no hex literals.
//   - Numeric values use `Intl.NumberFormat("en-US")` + `tabular-nums`.

import { Box, Card, Grid, Text } from "@chakra-ui/react"

import type { StatsRegionAgeMileage } from "@/lib/regional"
import { system } from "@/theme"

export const REGION_AGE_MILEAGE_TITLE = "Age × mileage"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const numberFormatter = new Intl.NumberFormat("en-US")

const AGE_AXIS = ["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"] as const
const MILEAGE_AXIS = [
  "<50k",
  "50-100k",
  "100-200k",
  "200-300k",
  "300-500k",
  ">500k",
  "Unknown",
] as const

interface RegionAgeMileageHeatmapProps {
  data: StatsRegionAgeMileage
}

export function RegionAgeMileageHeatmap({ data }: RegionAgeMileageHeatmapProps) {
  // Build a `(age, mileage) -> count` lookup; missing cells default to 0.
  const byKey = new Map<string, number>()
  for (const item of data.items) {
    byKey.set(`${item.age_bucket}|${item.mileage_bucket}`, item.count)
  }

  const allCounts = data.items.map((item) => item.count).filter((c) => c > 0)
  const maxCount = allCounts.length > 0 ? Math.max(...allCounts) : 0

  function cellOpacity(count: number): number {
    if (count === 0 || maxCount === 0) return 0
    // Scale opacity in 5 tiers from 0.15 to 0.95 so smaller cells stay
    // visible against the surface and the largest reads as the focal
    // value. Quintile tiers via simple linear ratio (the matrix is small
    // enough that quintile-by-rank vs linear doesn't move the needle).
    const ratio = count / maxCount
    return 0.15 + ratio * 0.8
  }

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-region-age-mileage-heatmap"
      role="region"
      aria-label={REGION_AGE_MILEAGE_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {REGION_AGE_MILEAGE_TITLE}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <Grid
          templateColumns={`120px repeat(${MILEAGE_AXIS.length}, 1fr)`}
          gap={1}
          data-testid="region-age-mileage-grid"
        >
          {/* Header row: blank corner + mileage labels. */}
          <Box />
          {MILEAGE_AXIS.map((mileage) => (
            <Box key={`hdr-${mileage}`} p={1}>
              <Text fontSize="xs" color="ui.text.secondary" textAlign="center">
                {mileage}
              </Text>
            </Box>
          ))}
          {/* Data rows: age label + 7 cells. */}
          {AGE_AXIS.map((age) => (
            <>
              <Box key={`label-${age}`} p={1}>
                <Text fontSize="xs" color="ui.text.primary">
                  {age}
                </Text>
              </Box>
              {MILEAGE_AXIS.map((mileage) => {
                const count = byKey.get(`${age}|${mileage}`) ?? 0
                const opacity = cellOpacity(count)
                return (
                  <Box
                    key={`cell-${age}-${mileage}`}
                    p={2}
                    borderRadius="sm"
                    style={{
                      backgroundColor: PRIMARY_FILL,
                      opacity: opacity || 0.05,
                      fontVariantNumeric: "tabular-nums",
                    }}
                    aria-label={`${age}, ${mileage}: ${numberFormatter.format(count)}`}
                  >
                    <Text fontSize="xs" color="ui.text.primary" textAlign="center">
                      {numberFormatter.format(count)}
                    </Text>
                  </Box>
                )
              })}
            </>
          ))}
        </Grid>
      </Card.Body>
    </Card.Root>
  )
}
