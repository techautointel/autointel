// `<AgeMileageHeatmapPerBrand>` — REQ-4a widget for polish-brand-model.
//
// 7 age × 6 mileage cell heatmap, quintile-tiered `ui.primary` opacity.
// Per-cell `aria-label` so the data is dual-encoded (color + text).
// Empty `items` → renders the byte-exact D3 empty-state copy.

import { Box, Card, Grid, Text } from "@chakra-ui/react"

import type { StatsAgeMileageHeatmapPerBrand } from "@/lib/brand-model"
import { system } from "@/theme"

export const EMPTY_COPY = "No data matches the selected filters."

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const SURFACE_FILL = system.token.var("colors.ui.surface")

const numberFormatter = new Intl.NumberFormat("en-US")

// 7 age × 6 mileage axis labels (mirrors backend order).
const AGE_AXIS = ["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"] as const
const MILEAGE_AXIS = ["<50k", "50-100k", "100-200k", "200-300k", "300-500k", ">500k"] as const

// Quintile opacity stops per design.md D1.
const OPACITY_STOPS = [0.1, 0.3, 0.5, 0.7, 0.95] as const

/**
 * Compute quintile thresholds across non-zero counts so the lightest
 * tier maps to the smallest values and the darkest to the largest.
 */
function quintileTier(value: number, sortedNonZero: readonly number[]): number {
  if (value === 0 || sortedNonZero.length === 0) return -1
  const n = sortedNonZero.length
  // Q20/Q40/Q60/Q80 cut points.
  const cuts = [0.2, 0.4, 0.6, 0.8].map((q) => sortedNonZero[Math.floor(q * (n - 1))]!)
  for (let i = 0; i < cuts.length; i++) {
    if (value <= cuts[i]!) return i
  }
  return 4 // top quintile
}

interface AgeMileageHeatmapPerBrandProps {
  data: StatsAgeMileageHeatmapPerBrand
}

export function AgeMileageHeatmapPerBrand({ data }: AgeMileageHeatmapPerBrandProps) {
  const items = data.items
  const nonZero = items
    .map((item) => item.count)
    .filter((c) => c > 0)
    .sort((a, b) => a - b)

  if (items.length === 0) {
    return (
      <Card.Root
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.border"
        borderRadius="card"
        cursor="default"
        data-testid="widget-age-mileage-heatmap"
        role="region"
        aria-label="Age × Mileage heatmap"
      >
        <Card.Header>
          <Card.Title as="h2" fontSize="md" color="ui.text.primary">
            Age × Mileage heatmap
          </Card.Title>
        </Card.Header>
        <Card.Body p={4}>
          <Text color="ui.text.secondary">{EMPTY_COPY}</Text>
        </Card.Body>
      </Card.Root>
    )
  }

  // Build a lookup so we render in fixed AGE_AXIS × MILEAGE_AXIS order.
  const byKey = new Map<string, number>()
  for (const item of items) {
    byKey.set(`${item.age_bucket}|${item.mileage_bucket}`, item.count)
  }

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-age-mileage-heatmap"
      role="region"
      aria-label="Age × Mileage heatmap"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Age × Mileage heatmap{data.brand ? ` — ${data.brand}` : ""}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <Grid templateColumns={`120px repeat(${MILEAGE_AXIS.length}, 1fr)`} gap={1}>
          {/* Header row — mileage axis labels */}
          <Box />
          {MILEAGE_AXIS.map((m) => (
            <Box key={`mh-${m}`} fontSize="xs" color="ui.text.secondary" textAlign="center" py={1}>
              {m}
            </Box>
          ))}
          {/* Data rows */}
          {AGE_AXIS.map((age) => (
            <>
              <Box
                key={`age-${age}`}
                fontSize="xs"
                color="ui.text.secondary"
                py={2}
                pr={2}
                textAlign="right"
              >
                {age}
              </Box>
              {MILEAGE_AXIS.map((mileage) => {
                const count = byKey.get(`${age}|${mileage}`) ?? 0
                const tier = quintileTier(count, nonZero)
                const opacity = tier >= 0 ? OPACITY_STOPS[tier] : 0
                return (
                  <Box
                    key={`cell-${age}-${mileage}`}
                    bg={count > 0 ? PRIMARY_FILL : SURFACE_FILL}
                    style={{ opacity: count > 0 ? opacity : 1 }}
                    borderWidth="1px"
                    borderColor="ui.border"
                    borderRadius="sm"
                    py={3}
                    textAlign="center"
                    aria-label={`${age}, ${mileage}: ${numberFormatter.format(count)} vehicles`}
                  >
                    <Text
                      fontSize="sm"
                      color="ui.text.primary"
                      style={{ fontVariantNumeric: "tabular-nums" }}
                    >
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
