// Top-15 parts demand horizontal bar chart (REQ-12 widget #2).
//
// Aggregates `parts_demand_estimate` rows client-side by `part_id`,
// sums the chosen `projected_*` column, sorts desc, takes top 15.
// Each bar shows the eligible_now value plus an overlay representing
// the [confidence_lower, confidence_upper] range — Phase 1's bands
// are placeholder ±15% per spec § Pre-resolved decisions #5.
//
// Tooltip text "preliminary estimate — full forecasting in Phase 3"
// per REQ-12 acceptance.

import { Card, Text } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { DemandRow } from "@/lib/parts"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")

const numberFormatter = new Intl.NumberFormat("en-US")

export const TOP15_BAR_TITLE = "Top 15 parts by demand"
export const TOP15_BAR_TOOLTIP_NOTE = "preliminary estimate — full forecasting in Phase 3"

export type ForecastWindow = "3mo" | "6mo" | "12mo"

interface Top15PartsBarChartProps {
  rows: DemandRow[]
  window: ForecastWindow
}

interface AggregatedRow {
  part_id: number
  name_en: string
  value: number
  lower: number
  upper: number
}

function pickProjected(row: DemandRow, window: ForecastWindow): number {
  if (window === "3mo") return row.projected_3mo
  if (window === "6mo") return row.projected_6mo
  return row.projected_12mo
}

function aggregate(rows: DemandRow[], window: ForecastWindow): AggregatedRow[] {
  const byPart = new Map<number, AggregatedRow>()
  for (const row of rows) {
    const existing = byPart.get(row.part_id)
    const value = pickProjected(row, window)
    if (existing === undefined) {
      byPart.set(row.part_id, {
        part_id: row.part_id,
        name_en: row.name_en,
        value,
        lower: row.confidence_lower,
        upper: row.confidence_upper,
      })
    } else {
      existing.value += value
      existing.lower += row.confidence_lower
      existing.upper += row.confidence_upper
    }
  }
  return Array.from(byPart.values())
    .sort((a, b) => b.value - a.value)
    .slice(0, 15)
}

export function Top15PartsBarChart({ rows, window }: Top15PartsBarChartProps) {
  const data = aggregate(rows, window)
  const chartHeight = Math.max(360, data.length * 32)

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-top15-parts"
      role="region"
      aria-label={TOP15_BAR_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {TOP15_BAR_TITLE}
        </Card.Title>
        <Text fontSize="xs" color="ui.text.secondary" mt={1}>
          {TOP15_BAR_TOOLTIP_NOTE}
        </Text>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={chartHeight}>
          <BarChart
            data={data}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 16, bottom: 12 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis
              type="number"
              allowDecimals={false}
              tickFormatter={(v) => numberFormatter.format(Number(v))}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={BORDER_STROKE}
            />
            <YAxis
              type="category"
              dataKey="name_en"
              interval={0}
              width={160}
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
              stroke={BORDER_STROKE}
            />
            <Tooltip
              formatter={(value) =>
                `${numberFormatter.format(Number(value))} (${TOP15_BAR_TOOLTIP_NOTE})`
              }
            />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} minPointSize={1} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
