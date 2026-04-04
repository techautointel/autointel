// FuelChart — bar chart of all 8 derived fuel-category buckets.
//
// Renders the `/api/v1/vehicles/stats/by-fuel` payload as bars in the
// backend's fixed 8-bucket order (no_engine / electric / hybrid / diesel
// / petrol / petrol_gas / ice_unspecified / unknown). Backend always
// returns 8 items per fuel-category-derivation REQ-5; the chart preserves
// that insertion order so bar positions stay stable across snapshots.
// Axis labels read from the backend-canonical
// `fuel_category_description_en` (non-nullable per REQ-5).

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { FuelStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

interface FuelChartProps {
  data: FuelStatItem[]
}

export function FuelChart({ data }: FuelChartProps) {
  const chartData = data.map((item) => ({
    name: item.fuel_category_description_en,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-fuel"
      role="region"
      aria-label="Fuel type distribution"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Fuel types
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis dataKey="name" />
            <YAxis tickFormatter={formatTick} />
            <Tooltip />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
