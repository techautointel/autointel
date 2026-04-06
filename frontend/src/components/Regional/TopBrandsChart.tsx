// TopBrandsChart — top-10 `MARKE` counts within the selected region
// (REQ-11).
//
// Renders the `StatsRegionBrands` payload as a horizontal bar chart
// (`marke` × `count`). The 10-row dataset reads cleaner with horizontal
// bars (long brand names clip on a vertical layout's X-axis); this
// matches the precedent set by `BrandModel/BrandsChart.tsx`.
//
// Title is byte-exact `Top 10 brands in {regionCode}` per REQ-11. The
// title pattern is hoisted as an exported function const for
// drift-protection — the unit test imports it directly so a future
// rename trips the gate.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` wrappers with `cursor="default"`.
//   - Bar fills + chart chrome come from theme tokens — NO hex literals.
//   - `AXIS_TICK_FILL` + `AXIS_LINE_STROKE` hoisted per-file.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsRegionBrands } from "@/lib/regional"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

const formatNumericTick = (v: number): string => {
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

// Frozen UI string — byte-exact title pattern per REQ-11. Exported so
// the unit test can import + assert it; a future rename trips the gate.
export const TOP_BRANDS_TITLE = (regionCode: string): string => `Top 10 brands in ${regionCode}`

interface TopBrandsChartProps {
  data: StatsRegionBrands
  regionCode: string
}

export function TopBrandsChart({ data, regionCode }: TopBrandsChartProps) {
  const chartData = data.items.map((item) => ({
    name: item.marke,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-top-brands-region"
      role="region"
      aria-label={TOP_BRANDS_TITLE(regionCode)}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {TOP_BRANDS_TITLE(regionCode)}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={360}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 16, bottom: 12 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis
              type="number"
              allowDecimals={false}
              tickFormatter={formatNumericTick}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              type="category"
              dataKey="name"
              interval={0}
              width={120}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip formatter={formatTooltipValue} />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} minPointSize={1} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
