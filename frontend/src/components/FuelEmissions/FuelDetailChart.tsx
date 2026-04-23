// FuelDetailChart — bar chart of all fuel codes (REQ-1 widget #1 of the
// Fuel & Emissions chart grid).
//
// Spec: render the full `/api/v1/vehicles/stats/by-fuel-detail` payload
// without any top-N truncation. Backend already sorts desc by count and
// collapses NULL `degalai_id` rows into a single `Unknown` bucket — this
// chart is a thin presentation wrapper.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { FuelDetailStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

// Compact-number tickFormatter: `1.2M`, `550k`, `0`. Collapses 7-digit
// counts so they don't clip the card's left edge at lg-2 column width
// (rubric §2 / §6 #1).
const formatYAxisTick = (v: number): string => {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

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

interface FuelDetailChartProps {
  data: FuelDetailStatItem[]
  /**
   * polish-fuel-emissions REQ-3: when true (toggle OFF / default), drop rows
   * whose `degalai_code === "Unknown"` from the chart input. The backend
   * collapses NULL `degalai_id` rows into the literal `"Unknown"` bucket;
   * this is the only "unknown" sentinel the `/by-fuel-detail` endpoint
   * surfaces (`ice_unspecified` lives on `/by-fuel`, a different endpoint).
   * See `docs/specs/polish-fuel-emissions/design.md` § Per-chart filter
   * predicate.
   */
  excludeUnknown?: boolean
}

export function FuelDetailChart({ data, excludeUnknown = false }: FuelDetailChartProps) {
  const filteredData = excludeUnknown
    ? data.filter((item) => item.degalai_code !== "Unknown")
    : data
  const chartData = filteredData.map((item) => ({
    name: item.degalai_description_en ?? item.degalai_code,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-fuel-detail"
      role="region"
      aria-label="Fuel type distribution"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Fuel type distribution
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 12 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            {/*
              Cleanup-pass: bump rotation -30° → -45° + height 90 → 104
              so long fuel-code descriptions (e.g. "Petrol/Liquefied
              petroleum gas (LPG)") stop overlapping at lg-2 column
              width. The steeper angle gives each tick a wider
              horizontal slot.
            */}
            <XAxis
              dataKey="name"
              interval={0}
              angle={-45}
              textAnchor="end"
              height={104}
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              allowDecimals={false}
              width={64}
              tickFormatter={formatYAxisTick}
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
