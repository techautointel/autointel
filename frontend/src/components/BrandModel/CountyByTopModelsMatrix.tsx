// `<CountyByTopModelsMatrix>` — REQ-4b widget for polish-brand-model.
//
// Top-10 models × all 15 county codes matrix. Quintile-tiered ui.primary
// opacity ramp; per-cell aria-label; D3 empty-state copy.

import { Box, Card, Grid, Text } from "@chakra-ui/react"

import type { StatsCountyByTopModels } from "@/lib/brand-model"
import { system } from "@/theme"

export const EMPTY_COPY = "No data matches the selected filters."

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const SURFACE_FILL = system.token.var("colors.ui.surface")
const numberFormatter = new Intl.NumberFormat("en-US")
const OPACITY_STOPS = [0.1, 0.3, 0.5, 0.7, 0.95] as const

function quintileTier(value: number, sortedNonZero: readonly number[]): number {
  if (value === 0 || sortedNonZero.length === 0) return -1
  const n = sortedNonZero.length
  const cuts = [0.2, 0.4, 0.6, 0.8].map((q) => sortedNonZero[Math.floor(q * (n - 1))]!)
  for (let i = 0; i < cuts.length; i++) {
    if (value <= cuts[i]!) return i
  }
  return 4
}

interface CountyByTopModelsMatrixProps {
  data: StatsCountyByTopModels
}

export function CountyByTopModelsMatrix({ data }: CountyByTopModelsMatrixProps) {
  const items = data.items

  if (items.length === 0) {
    return (
      <Card.Root
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.border"
        borderRadius="card"
        cursor="default"
        data-testid="widget-county-by-top-models"
        role="region"
        aria-label="County × Top models matrix"
      >
        <Card.Header>
          <Card.Title as="h2" fontSize="md" color="ui.text.primary">
            County × Top models
          </Card.Title>
        </Card.Header>
        <Card.Body p={4}>
          <Text color="ui.text.secondary">{EMPTY_COPY}</Text>
        </Card.Body>
      </Card.Root>
    )
  }

  // Compute distinct rows (top-10 models) + columns (county codes).
  const modelKeys: string[] = []
  const seenModels = new Set<string>()
  const counties: string[] = []
  const seenCounties = new Set<string>()
  const byCell = new Map<string, number>()

  for (const item of items) {
    const modelKey = `${item.marke} ${item.komercinis_pav}`
    if (!seenModels.has(modelKey)) {
      seenModels.add(modelKey)
      modelKeys.push(modelKey)
    }
    if (!seenCounties.has(item.apskritis_code)) {
      seenCounties.add(item.apskritis_code)
      counties.push(item.apskritis_code)
    }
    byCell.set(`${modelKey}|${item.apskritis_code}`, item.count)
  }
  counties.sort()

  const nonZero = items
    .map((i) => i.count)
    .filter((c) => c > 0)
    .sort((a, b) => a - b)

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-county-by-top-models"
      role="region"
      aria-label="County × Top models matrix"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          County × Top models
        </Card.Title>
      </Card.Header>
      <Card.Body p={4} overflowX="auto">
        <Grid templateColumns={`200px repeat(${counties.length}, 70px)`} gap={1}>
          <Box />
          {counties.map((c) => (
            <Box key={`hd-${c}`} fontSize="xs" color="ui.text.secondary" textAlign="center" py={1}>
              {c}
            </Box>
          ))}
          {modelKeys.map((modelKey) => (
            <>
              <Box
                key={`m-${modelKey}`}
                fontSize="xs"
                color="ui.text.secondary"
                py={2}
                pr={2}
                textAlign="right"
              >
                {modelKey}
              </Box>
              {counties.map((county) => {
                const count = byCell.get(`${modelKey}|${county}`) ?? 0
                const tier = quintileTier(count, nonZero)
                const opacity = tier >= 0 ? OPACITY_STOPS[tier] : 0
                return (
                  <Box
                    key={`cell-${modelKey}-${county}`}
                    bg={count > 0 ? PRIMARY_FILL : SURFACE_FILL}
                    style={{ opacity: count > 0 ? opacity : 1 }}
                    borderWidth="1px"
                    borderColor="ui.border"
                    borderRadius="sm"
                    py={3}
                    textAlign="center"
                    aria-label={`${modelKey}, ${county}: ${numberFormatter.format(count)} vehicles`}
                  >
                    <Text
                      fontSize="xs"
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
