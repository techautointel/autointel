// RegionFuelMixChart — REQ-2 widget side. Per-fuel-category bar chart
// scoped to the selected region. Shape mirrors the global by-fuel chart.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `cursor="default"`.
//   - Bar fills + axis colors via `system.token.var(...)` — no hex.
//   - Numeric tooltips via `Intl.NumberFormat("en-US")`.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsRegionFuelMix } from "@/lib/regional"
import { system } from "@/theme"

export const REGION_FUEL_MIX_TITLE = "Fuel category distribution"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

const formatTooltipValue = (
  value: number | string | ReadonlyArray<number | string> | undefined,
): string => {
  if (typeof value === "number") return numberFormatter.format(value)
  if (typeof value === "string") {
    const n = Number(value)
    return Number.isFinite(n) ? numberFormatter.format(n) : value
  }
  return String(value ?? "")
}

interface RegionFuelMixChartProps {
  data: StatsRegionFuelMix
}

export function RegionFuelMixChart({ data }: RegionFuelMixChartProps) {
  const chartData = data.items.map((item) => ({
    name: item.fuel_category,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-region-fuel-mix"
      role="region"
      aria-label={REGION_FUEL_MIX_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {REGION_FUEL_MIX_TITLE}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 8, bottom: 24 }}>
            <CartesianGrid stroke={BORDER_STROKE} vertical={false} />
            <XAxis
              dataKey="name"
              interval={0}
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              allowDecimals={false}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip formatter={formatTooltipValue} />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
