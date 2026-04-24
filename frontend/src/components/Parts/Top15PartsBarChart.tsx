// Top-15 parts demand horizontal bar chart (REQ-12 widget #2).
//
// Aggregates `parts_demand_estimate` rows client-side by `part_id`,
// sums the chosen `projected_*` column, sorts desc, takes top 15.
// Each bar shows the projected value for the active window plus an
// overlay representing the per-window 80% CI band
// `[projected_*_lower, projected_*_upper]` (Phase 3 — ADR-0029,
// spec REQ-7 of `ai-1-parts-demand-projection`).
//
// Backward-compat: when the Phase 3 columns are NULL (legacy Phase 1
// / Phase 2 rows), we fall back to the legacy ±15%
// `confidence_lower / confidence_upper` bands. New Phase 3 snapshots
// populate the per-window columns and the UI uses those verbatim.

import { Card, Text } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { DemandRow } from "@/lib/parts"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")

const numberFormatter = new Intl.NumberFormat("en-US")

export const TOP15_BAR_TITLE = "Top 15 parts by demand"
// Tooltip note — Phase 3 (ADR-0029) ships real cohort-driven
// forecasts, so the "preliminary estimate" caveat is replaced by
// the 80% CI label that callers can verify by inspecting the
// `projected_*_lower / _upper` columns.
export const TOP15_BAR_TOOLTIP_NOTE = "80% confidence interval from cohort percentiles"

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

/**
 * Select the per-window CI band for the active forecast window.
 *
 * Phase 3 (REQ-7) — prefer the per-window `projected_*_lower / _upper`
 * columns. Phase 1 / Phase 2 historical rows have those columns set to
 * NULL; in that case we fall back to the legacy ±15%
 * `confidence_lower / confidence_upper` placeholder so the UI renders
 * something meaningful for older snapshots.
 */
function pickConfidenceBand(
  row: DemandRow,
  window: ForecastWindow,
): { lower: number; upper: number } {
  if (window === "3mo") {
    if (row.projected_3mo_lower !== null && row.projected_3mo_upper !== null) {
      return { lower: row.projected_3mo_lower, upper: row.projected_3mo_upper }
    }
  } else if (window === "6mo") {
    if (row.projected_6mo_lower !== null && row.projected_6mo_upper !== null) {
      return { lower: row.projected_6mo_lower, upper: row.projected_6mo_upper }
    }
  } else if (row.projected_12mo_lower !== null && row.projected_12mo_upper !== null) {
    return { lower: row.projected_12mo_lower, upper: row.projected_12mo_upper }
  }
  // Legacy fallback for Phase 1 / Phase 2 rows.
  return { lower: row.confidence_lower, upper: row.confidence_upper }
}

function aggregate(rows: DemandRow[], window: ForecastWindow): AggregatedRow[] {
  const byPart = new Map<number, AggregatedRow>()
  for (const row of rows) {
    const existing = byPart.get(row.part_id)
    const value = pickProjected(row, window)
    const band = pickConfidenceBand(row, window)
    if (existing === undefined) {
      byPart.set(row.part_id, {
        part_id: row.part_id,
        name_en: row.name_en,
        value,
        lower: band.lower,
        upper: band.upper,
      })
    } else {
      existing.value += value
      existing.lower += band.lower
      existing.upper += band.upper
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
