// AgeMileageMatrix — Chakra-Grid heatmap rendering the 7 age × 6 mileage
// = 42-cell projection of `StatsAgeMileageMatrix` (REQ-4). The backend
// emits a 7×7 wire shape (the trailing `Unknown` mileage column included);
// per the spec's explicit `7 × 6 = 42` wording the visible grid drops the
// `Unknown` mileage column but keeps the `unknown` age row so the
// rectangular grid is preserved.
//
// Per-cell intensity uses a single-hue ramp (`ui.primary` with varying
// alpha) bucketed into N=5 tiers (0..4) keyed off the response's max
// `count`. The tier integer is exposed as `data-color-tier` for tests —
// jsdom does NOT compute reliable CSS colors so asserting the actual
// rendered fill is not feasible (CLAUDE.md hard rule).

import { Box, Card, Grid, Text } from "@chakra-ui/react"

import type { StatsAgeMileageMatrix } from "@/lib/dashboard"

// Mirror backend `AGE_BUCKETS_ORDER` — 7 labels including `unknown`.
const AGE_BUCKETS_ORDER = [
  "<3 yrs",
  "3-5",
  "6-10",
  "11-15",
  "16-20",
  ">20",
  "unknown",
] as const

// Mirror backend `MILEAGE_BUCKETS_ORDER` minus the trailing `Unknown` —
// 6 labels for the visible grid columns per REQ-4 (`7 × 6 = 42`).
const MILEAGE_BUCKETS_VISIBLE = [
  "<50k",
  "50-100k",
  "100-200k",
  "200-300k",
  "300-500k",
  ">500k",
] as const

const TIER_COUNT = 5 // 0..4 single-hue ramp tiers
const NUMBER_FORMATTER = new Intl.NumberFormat("en-US")

interface AgeMileageMatrixProps {
  data: StatsAgeMileageMatrix
}

function computeTier(count: number, max: number): number {
  if (max <= 0 || count <= 0) {
    return 0
  }
  // Equal-width buckets across (0, max]; clamp to TIER_COUNT - 1.
  const ratio = count / max
  const tier = Math.ceil(ratio * (TIER_COUNT - 1))
  return Math.min(Math.max(tier, 0), TIER_COUNT - 1)
}

export function AgeMileageMatrix({ data }: AgeMileageMatrixProps) {
  // Defensively zero-fill the 7×6 grid in case a cell is absent on the
  // wire — the backend guarantees rectangularity, but the spec calls out
  // the defensive fill so a future backend regression does not crash the
  // UI.
  const lookup = new Map<string, number>()
  for (const item of data.items) {
    lookup.set(`${item.age_bucket}|${item.mileage_bucket}`, item.count)
  }

  let maxCount = 0
  for (const age of AGE_BUCKETS_ORDER) {
    for (const mileage of MILEAGE_BUCKETS_VISIBLE) {
      const c = lookup.get(`${age}|${mileage}`) ?? 0
      if (c > maxCount) {
        maxCount = c
      }
    }
  }

  // Grid layout: leading column for age-row labels + 6 mileage columns.
  const templateColumns = `minmax(96px, max-content) repeat(${MILEAGE_BUCKETS_VISIBLE.length}, minmax(72px, 1fr))`

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      role="region"
      aria-label="Vehicle age vs mileage matrix"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Age vs mileage matrix
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <Grid
          data-testid="age-mileage-matrix"
          templateColumns={templateColumns}
          gap="2px"
          bg="ui.border"
          p="2px"
          borderRadius="sm"
        >
          {/* Header row: empty corner + 6 mileage column labels. */}
          <Box bg="ui.surface" px={2} py={1} />
          {MILEAGE_BUCKETS_VISIBLE.map((mileage) => (
            <Box key={`col-${mileage}`} bg="ui.surface" px={2} py={1}>
              <Text fontSize="xs" color="ui.text.primary" textAlign="center">
                {mileage}
              </Text>
            </Box>
          ))}
          {/* Body rows: age label + 6 cells. */}
          {AGE_BUCKETS_ORDER.map((age) => (
            <Box key={`row-${age}`} display="contents">
              <Box bg="ui.surface" px={2} py={1} display="flex" alignItems="center">
                <Text fontSize="xs" color="ui.text.primary">
                  {age}
                </Text>
              </Box>
              {MILEAGE_BUCKETS_VISIBLE.map((mileage) => {
                const count = lookup.get(`${age}|${mileage}`) ?? 0
                const tier = computeTier(count, maxCount)
                // Single-hue ramp: opacity from 0.10 (tier 0) → 1.00
                // (tier 4) over the `ui.primary` background. Using inline
                // `style` opacity is reliable in jsdom for backgrounds
                // (CLAUDE.md note about Box-wrapped icons does not apply
                // here).
                const tierAlpha = 0.1 + (tier / (TIER_COUNT - 1)) * 0.9
                return (
                  <Box
                    key={`cell-${age}-${mileage}`}
                    data-age-bucket={age}
                    data-mileage-bucket={mileage}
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
