// TopBrandsKPI — full-width horizontal bar chart of the top-10 brands
// + optional `Other` rollup (feature-fleet-overview-trends REQ-4).
//
// Renders the `/api/v1/vehicles/stats/top-brands?limit=10` payload as a
// Recharts horizontal `<BarChart layout="vertical">` (Recharts'
// idiom for the "horizontal bars" orientation — categorical axis on
// the Y-axis). Mirrors the BrandModel/BrandsChart styling pattern:
// theme tokens only, no hex literals, `Intl.NumberFormat("en-US")`
// for counts, tabular-nums on count text. The `Other` bar (when
// present) gets a greyer fill (`ui.text.muted` token — same visual
// rule as BrandModel/BrandsChart's `Other` bar).
//
// Card-wrapped with `cursor="default"` (charts are non-clickable per
// CLAUDE.md hard rules).

import { Box, Card, Text } from "@chakra-ui/react"
import type { ReactElement } from "react"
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

import type { TopBrandItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const OTHER_FILL = system.token.var("colors.ui.text.muted")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")
const TOOLTIP_BG = system.token.var("colors.ui.surface")
const TOOLTIP_BORDER = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")
const OTHER_LABEL = "Other"

const formatXAxisTick = (v: number): string => {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

// ---------------------------------------------------------------------------
// Custom tooltip — `<brand>: <Intl-formatted count>` with thousands
// separators. EXPORTED so the unit test can assert byte-exact text
// without driving a synthetic mouse-over through Recharts.
// ---------------------------------------------------------------------------

interface TooltipPayloadEntry {
  payload?: { name?: string; value?: number }
}

interface CustomTooltipProps {
  active?: boolean
  payload?: ReadonlyArray<TooltipPayloadEntry>
}

export function TopBrandsKPITooltip(props: CustomTooltipProps): ReactElement | null {
  if (!props.active || !props.payload || props.payload.length === 0) return null
  const first = props.payload[0]
  const name = first?.payload?.name ?? ""
  const value = first?.payload?.value ?? 0
  const formatted = numberFormatter.format(value)
  const label = name === OTHER_LABEL ? `Other (${formatted} vehicles combined)` : name
  return (
    <Box
      bg={TOOLTIP_BG}
      borderWidth="1px"
      borderColor={TOOLTIP_BORDER}
      borderRadius="md"
      px={3}
      py={2}
      boxShadow="sm"
    >
      <Text fontSize="sm" color="ui.text.primary" style={{ fontVariantNumeric: "tabular-nums" }}>
        {label}: {formatted}
      </Text>
    </Box>
  )
}

interface TopBrandsKPIProps {
  data: TopBrandItem[]
}

export function TopBrandsKPI({ data }: TopBrandsKPIProps) {
  const chartData = data.map((item) => ({
    name: item.brand,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-top-brands-kpi"
      role="region"
      aria-label="Top 10 brands"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Top 10 brands
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={400}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 16, bottom: 12 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis
              type="number"
              allowDecimals={false}
              tickFormatter={formatXAxisTick}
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
            <Tooltip content={<TopBrandsKPITooltip />} />
            <Bar dataKey="value" isAnimationActive={false} minPointSize={1} barSize={24}>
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
