// ModelsChart — vertical bar chart of top (brand, model) pairs (REQ-4
// widget #2 of the Brand & Model dashboard chart grid).
//
// Spec: render the `StatsTopModels` payload as a horizontal `<BarChart>`
// (Tdesign-1 Fix 3 layout flip — categorical axis on Y, numeric `count` on
// X — labels stay legible at lg-2 column width). Backend caps the response
// at 16 entries — top-15 + an optional `Other` rollup row. When present the
// `Other` bar gets a greyer fill (`ui.text.muted` token per Tdesign-1
// Fix 4) and the tooltip shows `Other ({n} vehicles combined)` (Tdesign-1
// Fix 6 wording — backend ships vehicle count, not distinct-value count).
//
// Token discipline: same as `BrandsChart` (see that file's banner) —
// `Card.Root` + theme tokens + per-file hoist of axis fills.

import { Card } from "@chakra-ui/react"
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import type { StatsTopModels } from "@/lib/brand-model"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const OTHER_FILL = system.token.var("colors.ui.text.muted")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

// Same `Other` tooltip pattern as `BrandsChart` — duplicated by design (the
// boundary excludes a shared helper file; see user-task instruction).
// Exported so the test file can pin the byte-exact frozen-string contract
// per Tdesign-1 Fix 6.
export const OTHER_TOOLTIP_PATTERN = (n: number): string =>
  `Other (${numberFormatter.format(n)} vehicles combined)`
const OTHER_LABEL = "Other"

const formatYAxisTick = (v: number): string => {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

const formatTooltipValue = (
  value: number | string | ReadonlyArray<number | string> | undefined,
  _name: unknown,
  entry: { payload?: { name?: string; value?: number } } | undefined,
): [string, string] => {
  const numeric =
    typeof value === "number"
      ? numberFormatter.format(value)
      : typeof value === "string"
        ? (() => {
            const n = Number(value)
            return Number.isFinite(n) ? numberFormatter.format(n) : value
          })()
        : String(value ?? "")
  const rowName = entry?.payload?.name
  // The synthesised display name for the `Other` row is the literal `Other`
  // string (see `chartData` mapping below — `marke === "Other"` becomes a
  // single `name = "Other"` row).
  if (rowName === OTHER_LABEL) {
    const rolled = entry?.payload?.value ?? 0
    return [numeric, OTHER_TOOLTIP_PATTERN(rolled)]
  }
  return [numeric, String(rowName ?? "")]
}

interface ModelsChartProps {
  data: StatsTopModels
}

export function ModelsChart({ data }: ModelsChartProps) {
  // Display-name strategy: the (brand, model) pair is concatenated as
  // "BRAND MODEL" so each Y-axis tick is a unique label. Two
  // normalisations applied (cleanup-pass — design-review iter 2 §11
  // follow-up #6):
  //   1. The rolled-up `Other` row carries `brand="Other"` AND
  //      `model="Other"` (per T04 backend notes); collapse to a single
  //      literal `Other`.
  //   2. When the model name already starts with the brand (or the
  //      anonymized "Nuasmeninta Nuasmeninta" case where they're equal),
  //      drop the brand prefix — otherwise the Y-axis surfaces redundant
  //      labels like "VOLKSWAGEN. VW PASSAT" or "Nuasmeninta Nuasmeninta".
  const chartData = data.items.map((item) => {
    if (item.brand === OTHER_LABEL && item.model === OTHER_LABEL) {
      return { name: OTHER_LABEL, value: item.count }
    }
    const name =
      item.model === item.brand || item.model.startsWith(item.brand)
        ? item.model
        : `${item.brand} ${item.model}`
    return { name, value: item.count }
  })

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-top-models"
      role="region"
      aria-label="Top models"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Top models
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={480}>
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
              width={140}
              interval={0}
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip formatter={formatTooltipValue} />
            <Bar dataKey="value" isAnimationActive={false}>
              {chartData.map((row, idx) => (
                <Cell
                  key={`cell-${idx}`}
                  fill={row.name === OTHER_LABEL ? OTHER_FILL : PRIMARY_FILL}
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
