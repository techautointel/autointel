// T15 chart #4 — `ConnectorTypesChart` (REQ-14).
//
// Recharts `<BarChart>` from `/api/v1/ev/stats/by-connector-type`.
// Vertical bars with `connector_type` on the categorical axis and
// `connector_count` on the numeric axis.
//
// Token discipline (CLAUDE.md hard rules):
//   - `Card.Root` wrapper with `cursor="default"` (charts are
//     non-clickable per CLAUDE.md hot-rule (d)).
//   - Bar fills via `system.token.var("colors.ui.primary")` — NO hex.
//   - Axis tick / line / grid via theme tokens.
//   - Numeric tooltip / axis values use `Intl.NumberFormat("en-US")`.
//
// Layout: one chart per row at full container width per ADR-0027 —
// rendered as a single `Card.Root` (the panel never wraps these in
// `SimpleGrid columns`).

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { EvConnectorTypeBucketResponse } from "@/lib/evCharging"
import { system } from "@/theme"

import { SECTION_CONNECTOR_TYPES } from "../strings"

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

interface ConnectorTypesChartProps {
  data: EvConnectorTypeBucketResponse
}

export function ConnectorTypesChart({ data }: ConnectorTypesChartProps) {
  const chartData = data.items.map((item) => ({
    name: item.connector_type,
    value: item.connector_count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="ev-chart-connector-types"
      role="region"
      aria-label={SECTION_CONNECTOR_TYPES}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {SECTION_CONNECTOR_TYPES}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 16, bottom: 12 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis
              type="category"
              dataKey="name"
              interval={0}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              type="number"
              allowDecimals={false}
              tickFormatter={(v: number) => numberFormatter.format(v)}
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
