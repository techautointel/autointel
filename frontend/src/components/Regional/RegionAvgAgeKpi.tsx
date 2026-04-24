// RegionAvgAgeKpi — REQ-5 widget side. Single-figure KPI tile wrapped
// in `Card.Root` (per REQ-14 — uniform VStack inside the panel).

import { Card, Text, VStack } from "@chakra-ui/react"

import type { StatsRegionAvgAge } from "@/lib/regional"

export const REGION_AVG_AGE_LABEL = "Average vehicle age (years)"

const ageFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 })
const numberFormatter = new Intl.NumberFormat("en-US")

interface RegionAvgAgeKpiProps {
  data: StatsRegionAvgAge
}

export function RegionAvgAgeKpi({ data }: RegionAvgAgeKpiProps) {
  const valueDisplay = data.avg_age_years === null ? "—" : ageFormatter.format(data.avg_age_years)
  const captionDisplay = `${numberFormatter.format(data.count)} vehicles`

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-region-avg-age-kpi"
      role="region"
      aria-label={REGION_AVG_AGE_LABEL}
    >
      <Card.Body p={6}>
        <VStack align="start" gap={2}>
          <Text fontSize="sm" color="ui.text.primary" fontWeight="medium">
            {REGION_AVG_AGE_LABEL}
          </Text>
          <Text
            fontSize="4xl"
            fontWeight="bold"
            color="ui.text.primary"
            style={{ fontVariantNumeric: "tabular-nums" }}
            data-testid="region-avg-age-value"
          >
            {valueDisplay}
          </Text>
          <Text
            fontSize="sm"
            color="ui.text.secondary"
            style={{ fontVariantNumeric: "tabular-nums" }}
          >
            {captionDisplay}
          </Text>
        </VStack>
      </Card.Body>
    </Card.Root>
  )
}
