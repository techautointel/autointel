// YearChart — vertical bar chart of registrations per year bucket (REQ-5
// widget #3 of the Brand & Model dashboard chart grid).
//
// Spec: render the `StatsByYear` payload as a vertical `<BarChart>` with 31
// fixed bars — 30 individual years from `[snapshot_year-29 .. snapshot_year]`
// (most-recent first) plus a final `>30 yrs` catch-all. Zero-count buckets
// ARE included; the backend pads them in `stats_by_year` so the chart is a
// thin presentation wrapper.
//
// Token discipline: same as the sibling charts (see `BrandsChart` banner).

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsByYear } from "@/lib/brand-model"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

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

interface YearChartProps {
  data: StatsByYear
}

export function YearChart({ data }: YearChartProps) {
  const chartData = data.items.map((item) => ({
    name: item.year_bucket,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-by-year"
      role="region"
      aria-label="Registrations by year"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Registrations by year
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 12 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis
              dataKey="name"
              interval={0}
              angle={-60}
              textAnchor="end"
              height={70}
              tick={{ fontSize: 10, fill: AXIS_TICK_FILL }}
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
            {/*
              `minPointSize={1}` ensures zero-count year buckets still render
              a hairline bar so the 31-bucket axis stays fully populated even
              for sparse filter narrowings (REQ-5 acceptance pins the
              31-bucket invariant; without `minPointSize` Recharts skips
              zero-height rects entirely).
            */}
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} minPointSize={1} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
