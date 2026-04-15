// RegionChart — vertical bar chart of registrations per region (county)
// (REQ-6 widget #4 of the Brand & Model dashboard chart grid).
//
// Spec: render the `StatsByRegion` payload as a vertical `<BarChart>`. The
// row carries the lookup-FK shape (`apskritis_code` +
// `apskritis_description_en` + `count`); the chart prefers the English
// description when available, falling back to the bare code.
//
// Token discipline: same as the sibling charts (see `BrandsChart` banner).

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsByRegion } from "@/lib/brand-model"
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

interface RegionChartProps {
  data: StatsByRegion
}

export function RegionChart({ data }: RegionChartProps) {
  // Cleanup-pass (design-review iter 2 §11 follow-up #5): the publisher
  // emits a handful of single-letter sentinel codes (`- L`, `- Č`,
  // `- J`, `- K`, `- B`) that aren't real counties. Drop them from the
  // chart payload so they stop appearing as zero-meaning rows.
  const chartData = data.items
    .filter((item) => !item.apskritis_code.startsWith("- "))
    .map((item) => ({
      name: item.apskritis_description_en ?? item.apskritis_code,
      value: item.count,
    }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-by-region"
      role="region"
      aria-label="Registrations by region"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Registrations by region
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={360}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 12, bottom: 12 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis
              type="number"
              allowDecimals={false}
              tickFormatter={formatYAxisTick}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              type="category"
              dataKey="name"
              width={120}
              interval={0}
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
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
