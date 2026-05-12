// T12: 5-tile KPI row for the EV Charging dashboard (REQ-11 acceptance).
//
// The KPI row is the only multi-column layout permitted by ADR-0027 in the
// EV panel (KPI exemption).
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
// `ui.text.primary`, `radii.card`). NO hex literals.
//
// Tdesign-1 Fix 8 — promote the tiles to the proven gradient pattern
// (rubric §11 #1). Each tile carries:
//   - 4xl bold value (was 2xl semibold)
//   - label promoted to `ui.text.primary` (was `ui.text.secondary`) so it
//     reads on the colored gradient background (CLAUDE.md hard rule (a))
//   - per-tile horizontal `bgGradient` cycling
//       blue → orange → cyan → blue → orange across 5 tiles
//     (matches the home-dashboard's KPI rhythm; all stops use Chakra's
//     stock palette tokens via the CSS-var resolver)
//   - 56px right-aligned `react-icons/fi` icon
//     (Total Stations → FiZap, Total Connectors → FiBatteryCharging,
//     Available Now → FiCheckCircle, AC / DC Mix → FiActivity,
//     Fastest Charger → FiTrendingUp)
//
// Tdesign-2 — 3+2 stacked layout (no-wrap regression fix).
// Iteration-2 design-review found that the 5-up `<HStack>` at 1440px gives
// each tile ~204px and after the 56px icon + padding leaves ~100px for the
// 4xl value, causing `AC 1,234 / DC 567` and `350 kW` to wrap onto 2-3
// lines. We split the row into a 3-up lead row (`Total Stations`,
// `Total Connectors`, `Available Now`) and a 2-up secondary row
// (`AC / DC Mix`, `Fastest Charger`). Each lead tile now gets ~440px and
// each secondary tile ~660px — every 4xl value fits on a single line. We
// also belt-and-braces every value Text with `whiteSpace: "nowrap"`
// inline so future layout changes cannot regress the wrap.

import { Box, Card, HStack, Text, VStack } from "@chakra-ui/react"
import { FiActivity, FiBatteryCharging, FiCheckCircle, FiTrendingUp, FiZap } from "react-icons/fi"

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

const TABULAR_NUMS_STYLE = {
  fontVariantNumeric: "tabular-nums" as const,
  whiteSpace: "nowrap" as const,
}

// Per-tile horizontal gradient — endpoints from Chakra's stock palette so
// the labels (promoted to `ui.text.primary`) keep AA contrast on the
// faded mid-stop. All values are CSS-var references — no hex literals.
const GRADIENT_BLUE =
  "linear-gradient(to right, var(--chakra-colors-blue-100) 0%, var(--chakra-colors-blue-50) 35%, var(--chakra-colors-ui-surface) 75%)"
const GRADIENT_ORANGE =
  "linear-gradient(to right, var(--chakra-colors-orange-100) 0%, var(--chakra-colors-orange-50) 35%, var(--chakra-colors-ui-surface) 75%)"
const GRADIENT_CYAN =
  "linear-gradient(to right, var(--chakra-colors-cyan-100) 0%, var(--chakra-colors-cyan-50) 35%, var(--chakra-colors-ui-surface) 75%)"

interface KpiTileProps {
  label: string
  /** Pre-formatted display value. Children are responsible for tabular-nums. */
  children: React.ReactNode
  testId: string
  gradient: string
  iconColor: string
  icon: React.ReactNode
}

function KpiTile({ label, children, testId, gradient, iconColor, icon }: KpiTileProps) {
  return (
    <Card.Root
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      flex="1"
      minW="0"
      position="relative"
      overflow="hidden"
      style={{ background: gradient }}
      data-testid={testId}
    >
      <Card.Body p={4}>
        <HStack justify="space-between" align="center" gap={4}>
          <VStack align="start" gap={2}>
            <Text fontSize="sm" color="ui.text.primary" fontWeight="medium">
              {label}
            </Text>
            {children}
          </VStack>
          <Box color={iconColor} display="flex" alignItems="center" aria-hidden>
            {icon}
          </Box>
        </HStack>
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
    <VStack gap={6} align="stretch">
      {/* Lead row: 3 primary KPIs — Total Stations, Total Connectors, Available Now. */}
      <HStack gap={6} align="stretch" data-testid="ev-kpi-row-lead">
        <KpiTile
          label={KPI_LABEL_TOTAL_STATIONS}
          testId="ev-kpi-tile-total-stations"
          gradient={GRADIENT_BLUE}
          iconColor="ui.primary"
          icon={<FiZap size={56} aria-hidden data-testid="ev-kpi-icon-total-stations" />}
        >
          <Text fontSize="4xl" fontWeight="bold" color="ui.text.primary" style={TABULAR_NUMS_STYLE}>
            {integerFormatter.format(data.station_count)}
          </Text>
        </KpiTile>

        <KpiTile
          label={KPI_LABEL_TOTAL_CONNECTORS}
          testId="ev-kpi-tile-total-connectors"
          gradient={GRADIENT_ORANGE}
          iconColor="ui.warning"
          icon={
            <FiBatteryCharging size={56} aria-hidden data-testid="ev-kpi-icon-total-connectors" />
          }
        >
          <Text fontSize="4xl" fontWeight="bold" color="ui.text.primary" style={TABULAR_NUMS_STYLE}>
            {integerFormatter.format(data.connector_count)}
          </Text>
        </KpiTile>

        <KpiTile
          label={KPI_LABEL_AVAILABLE_NOW}
          testId="ev-kpi-tile-available-now"
          gradient={GRADIENT_CYAN}
          iconColor="ui.success"
          icon={<FiCheckCircle size={56} aria-hidden data-testid="ev-kpi-icon-available-now" />}
        >
          <Text fontSize="4xl" fontWeight="bold" color="ui.text.primary" style={TABULAR_NUMS_STYLE}>
            {`${percentFormatter.format(data.pct_available)}%`}
          </Text>
        </KpiTile>
      </HStack>

      {/* Secondary row: 2 supporting KPIs — AC / DC Mix, Fastest Charger.
          Wider per-tile budget (~660px @ 1440px desktop) so the longer
          formatted strings render on a single line. */}
      <HStack gap={6} align="stretch" data-testid="ev-kpi-row-secondary">
        <KpiTile
          label={KPI_LABEL_AC_DC_MIX}
          testId="ev-kpi-tile-ac-dc-mix"
          gradient={GRADIENT_BLUE}
          iconColor="ui.primary"
          icon={<FiActivity size={56} aria-hidden data-testid="ev-kpi-icon-ac-dc-mix" />}
        >
          <Text
            fontSize="4xl"
            fontWeight="bold"
            color="ui.text.primary"
            style={TABULAR_NUMS_STYLE}
            data-testid="ev-kpi-tile-ac-dc-mix-value"
          >
            {`AC ${integerFormatter.format(data.ac_count)} / DC ${integerFormatter.format(data.dc_count)}`}
          </Text>
        </KpiTile>

        <KpiTile
          label={KPI_LABEL_FASTEST_CHARGER}
          testId="ev-kpi-tile-fastest-charger"
          gradient={GRADIENT_ORANGE}
          iconColor="ui.warning"
          icon={<FiTrendingUp size={56} aria-hidden data-testid="ev-kpi-icon-fastest-charger" />}
        >
          <Text fontSize="4xl" fontWeight="bold" color="ui.text.primary" style={TABULAR_NUMS_STYLE}>
            {fastestChargerText}
          </Text>
        </KpiTile>
      </HStack>
    </VStack>
  )
}
