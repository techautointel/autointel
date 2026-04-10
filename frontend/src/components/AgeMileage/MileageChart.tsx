// MileageChart — bar chart of the 7 fixed mileage buckets (REQ-3). The
// backend emits items in the FIXED `MILEAGE_BUCKETS_ORDER` sequence
// (`<50k`, `50-100k`, `100-200k`, `200-300k`, `300-500k`, `>500k`,
// `Unknown`), including zero-count buckets. The chart MUST preserve
// insertion order — do NOT sort by count.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsByMileage } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

interface MileageChartProps {
  data: StatsByMileage
}

export function MileageChart({ data }: MileageChartProps) {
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
      data-testid="mileage-chart"
      role="region"
      aria-label="Vehicles by mileage bucket"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Mileage distribution
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis dataKey="name" interval={0} />
            <YAxis tickFormatter={formatTick} />
            <Tooltip />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
