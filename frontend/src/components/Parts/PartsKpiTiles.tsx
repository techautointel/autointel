// 4-tile KPI row for the Parts Forecast dashboard (REQ-12 acceptance).
//
// The KPI row is the lone multi-column section permitted by ADR-0027 (KPI
// exemption #1). All other rows are full-width single-column charts.
//
// Frozen labels (REQ-12 acceptance + the route-level integration test):
//   - "Total fleet"
//   - "Vehicles overdue"
//   - "Top demand part"
//   - "Top demand region"
// Numeric values use `Intl.NumberFormat("en-US")` + `tabular-nums` per
// CLAUDE.md hard rules.

import { Card, SimpleGrid, Text } from "@chakra-ui/react"

import type { DemandSummaryResponse } from "@/lib/parts"

const numberFormatter = new Intl.NumberFormat("en-US")

export const KPI_LABEL_TOTAL_FLEET = "Total fleet"
export const KPI_LABEL_VEHICLES_OVERDUE = "Vehicles overdue"
export const KPI_LABEL_TOP_PART = "Top demand part"
export const KPI_LABEL_TOP_REGION = "Top demand region"

interface KpiTileProps {
  label: string
  value: string
  caption?: string
  testId: string
}

function KpiTile({ label, value, caption, testId }: KpiTileProps) {
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid={testId}
    >
      <Card.Body p={4}>
        <Text fontSize="sm" color="ui.text.secondary" mb={2}>
          {label}
        </Text>
        <Text
          fontSize="2xl"
          fontWeight="semibold"
          color="ui.text.primary"
          style={{ fontVariantNumeric: "tabular-nums" }}
        >
          {value}
        </Text>
        {caption !== undefined && (
          <Text fontSize="xs" color="ui.text.secondary" mt={1}>
            {caption}
          </Text>
        )}
      </Card.Body>
    </Card.Root>
  )
}

interface PartsKpiTilesProps {
  summary: DemandSummaryResponse
}

export function PartsKpiTiles({ summary }: PartsKpiTilesProps) {
  return (
    <SimpleGrid columns={{ base: 1, md: 2, lg: 4 }} gap={4}>
      <KpiTile
        label={KPI_LABEL_TOTAL_FLEET}
        value={numberFormatter.format(summary.total_fleet_count)}
        testId="kpi-total-fleet"
      />
      <KpiTile
        label={KPI_LABEL_VEHICLES_OVERDUE}
        value={numberFormatter.format(summary.total_vehicles_overdue)}
        testId="kpi-vehicles-overdue"
      />
      <KpiTile
        label={KPI_LABEL_TOP_PART}
        value={summary.top_part?.name_en ?? "—"}
        caption={
          summary.top_part !== null
            ? `${numberFormatter.format(summary.top_part.count)} eligible`
            : undefined
        }
        testId="kpi-top-part"
      />
      <KpiTile
        label={KPI_LABEL_TOP_REGION}
        value={summary.top_region?.region_name ?? summary.top_region?.region_code ?? "—"}
        caption={
          summary.top_region !== null
            ? `${numberFormatter.format(summary.top_region.count)} eligible`
            : undefined
        }
        testId="kpi-top-region"
      />
    </SimpleGrid>
  )
}
