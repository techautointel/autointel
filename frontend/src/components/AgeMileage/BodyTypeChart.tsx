// BodyTypeChart — bar chart of the up-to-10 body-type buckets (REQ-5).
// Backend emits the top 8 `KEB_PAVADINIMAS` values by count, an `"Other"`
// rollup of the remaining body types, and an `"Unknown"` bucket for NULL
// `keb_pavadinimas_id` (only when its count > 0). The chart MUST preserve
// insertion order — backend orders the top-8 by count desc.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsByBodyType } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

interface BodyTypeChartProps {
  data: StatsByBodyType
}

export function BodyTypeChart({ data }: BodyTypeChartProps) {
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
      data-testid="body-type-chart"
      role="region"
      aria-label="Vehicles by body type"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Body type
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={360}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 0, bottom: 8 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis type="number" tickFormatter={formatTick} />
            <YAxis
              type="category"
              dataKey="name"
              width={160}
              interval={0}
              tick={{ fontSize: 12 }}
            />
            <Tooltip />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
