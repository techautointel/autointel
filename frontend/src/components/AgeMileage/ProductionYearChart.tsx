// ProductionYearChart — bar chart of the 33-bucket production-year histogram
// (`GAMYBOS_METAI`).
//
// REQ-1 acceptance: backend emits a stable 33-label sequence (31 in-window
// years, oldest first; then `">30 yrs"`; then `"Unknown"`) including
// zero-count buckets — the chart MUST preserve insertion order
// (do NOT sort by count). Mirrors `components/FleetOverview/AgeChart.tsx`.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsByProductionYear } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

interface ProductionYearChartProps {
  data: StatsByProductionYear
}

export function ProductionYearChart({ data }: ProductionYearChartProps) {
  // Preserve backend ordering — REQ-1 mandates the fixed 33-label sequence
  // including zero-count buckets. No client-side sort.
  const chartData = data.items.map((item) => ({
    name: item.bucket,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="prod-year-chart"
      role="region"
      aria-label="Vehicles by production year"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Production year
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={360}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis
              dataKey="name"
              interval={0}
              angle={-45}
              textAnchor="end"
              height={60}
              tick={{ fontSize: 12 }}
            />
            <YAxis tickFormatter={formatTick} />
            <Tooltip />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
