// RegionEvAdoptionChart — REQ-3 widget side. Per-year EV-adoption %
// scoped to the selected region. Backend pads the 10-year window so the
// chart always has 10 ticks.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `cursor="default"`.
//   - Line stroke + axis colors via `system.token.var(...)` — no hex.
//   - Y-axis values formatted as percent.

import { Card } from "@chakra-ui/react"
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import type { StatsRegionEvAdoption } from "@/lib/regional"
import { system } from "@/theme"

export const REGION_EV_ADOPTION_TITLE = "EV adoption (last 10 years)"

const PRIMARY_STROKE = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const percentFormatter = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: 1,
})

const formatTooltipValue = (
  value: number | string | ReadonlyArray<number | string> | undefined,
): string => {
  if (typeof value === "number") return percentFormatter.format(value)
  if (typeof value === "string") {
    const n = Number(value)
    return Number.isFinite(n) ? percentFormatter.format(n) : value
  }
  return String(value ?? "")
}

interface RegionEvAdoptionChartProps {
  data: StatsRegionEvAdoption
}

export function RegionEvAdoptionChart({ data }: RegionEvAdoptionChartProps) {
  const chartData = data.items.map((item) => ({
    year: item.year,
    ev_pct: item.ev_pct,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-region-ev-adoption"
      role="region"
      aria-label={REGION_EV_ADOPTION_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {REGION_EV_ADOPTION_TITLE}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={320}>
          <LineChart data={chartData} margin={{ top: 8, right: 16, left: 8, bottom: 12 }}>
            <CartesianGrid stroke={BORDER_STROKE} vertical={false} />
            <XAxis
              dataKey="year"
              interval={0}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              tickFormatter={(v: number) => percentFormatter.format(v)}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip formatter={formatTooltipValue} />
            <Line
              type="monotone"
              dataKey="ev_pct"
              stroke={PRIMARY_STROKE}
              strokeWidth={2}
              dot={{ r: 3, fill: PRIMARY_STROKE }}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
