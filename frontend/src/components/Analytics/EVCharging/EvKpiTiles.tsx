// T12: 5-tile KPI row for the EV Charging dashboard (REQ-11 acceptance).
//
// The KPI row is the only multi-column layout permitted by ADR-0027 in the
// EV panel (KPI exemption). 5 tiles fit horizontally at desktop width so
// we use an `<HStack>` rather than `SimpleGrid` per the task spec.
//
// Frozen labels (REQ-11 + spec § "Frozen UI strings"):
//   Total Stations · Total Connectors · Available Now · AC / DC Mix · Fastest Charger
// All labels MUST come from `./strings` (never inlined).
//
// Numeric formatting (CLAUDE.md hard rules):
//   - `Intl.NumberFormat("en-US")` for every integer count.
//   - inline `style={{ fontVariantNumeric: "tabular-nums" }}` on every
//     numeric value so column edges align between tiles.
//   - `pct_available` carries one decimal place + a percent sign.
//   - `fastest_charger_kw === null` collapses to U+2014 em-dash.
//
// All colors / radii via theme tokens (`ui.surface`, `ui.border`,
// `ui.text.primary`, `ui.text.secondary`, `radii.card`). NO hex literals.

import { Card, HStack, Text } from "@chakra-ui/react"

import type { EvStatsSummary } from "@/lib/evCharging"

import {
  KPI_LABEL_AC_DC_MIX,
  KPI_LABEL_AVAILABLE_NOW,
  KPI_LABEL_FASTEST_CHARGER,
  KPI_LABEL_TOTAL_CONNECTORS,
  KPI_LABEL_TOTAL_STATIONS,
} from "./strings"

const integerFormatter = new Intl.NumberFormat("en-US")
const percentFormatter = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
})

const TABULAR_NUMS_STYLE = { fontVariantNumeric: "tabular-nums" as const }

interface KpiTileProps {
  label: string
  /** Pre-formatted display value. Children are responsible for tabular-nums. */
  children: React.ReactNode
  testId: string
}

function KpiTile({ label, children, testId }: KpiTileProps) {
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      flex="1"
      minW="0"
      data-testid={testId}
    >
      <Card.Body p={4}>
        <Text fontSize="sm" color="ui.text.secondary" mb={2}>
          {label}
        </Text>
        {children}
      </Card.Body>
    </Card.Root>
  )
}

interface EvKpiTilesProps {
  data: EvStatsSummary
}

export function EvKpiTiles({ data }: EvKpiTilesProps) {
  const fastestChargerText =
    data.fastest_charger_kw === null
      ? "—"
      : `${integerFormatter.format(data.fastest_charger_kw)} kW`

  return (
    <HStack gap={4} align="stretch">
      <KpiTile label={KPI_LABEL_TOTAL_STATIONS} testId="ev-kpi-tile-total-stations">
        <Text
          fontSize="2xl"
          fontWeight="semibold"
          color="ui.text.primary"
          style={TABULAR_NUMS_STYLE}
        >
          {integerFormatter.format(data.station_count)}
        </Text>
      </KpiTile>

      <KpiTile label={KPI_LABEL_TOTAL_CONNECTORS} testId="ev-kpi-tile-total-connectors">
        <Text
          fontSize="2xl"
          fontWeight="semibold"
          color="ui.text.primary"
          style={TABULAR_NUMS_STYLE}
        >
          {integerFormatter.format(data.connector_count)}
        </Text>
      </KpiTile>

      <KpiTile label={KPI_LABEL_AVAILABLE_NOW} testId="ev-kpi-tile-available-now">
        <Text
          fontSize="2xl"
          fontWeight="semibold"
          color="ui.text.primary"
          style={TABULAR_NUMS_STYLE}
        >
          {`${percentFormatter.format(data.pct_available)}%`}
        </Text>
      </KpiTile>

      <KpiTile label={KPI_LABEL_AC_DC_MIX} testId="ev-kpi-tile-ac-dc-mix">
        <Text
          fontSize="2xl"
          fontWeight="semibold"
          color="ui.text.primary"
          style={TABULAR_NUMS_STYLE}
          data-testid="ev-kpi-tile-ac-dc-mix-value"
        >
          {`AC ${integerFormatter.format(data.ac_count)} / DC ${integerFormatter.format(data.dc_count)}`}
        </Text>
      </KpiTile>

      <KpiTile label={KPI_LABEL_FASTEST_CHARGER} testId="ev-kpi-tile-fastest-charger">
        <Text
          fontSize="2xl"
          fontWeight="semibold"
          color="ui.text.primary"
          style={TABULAR_NUMS_STYLE}
        >
          {fastestChargerText}
        </Text>
      </KpiTile>
    </HStack>
  )
}
