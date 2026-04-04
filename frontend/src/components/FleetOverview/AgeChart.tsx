// AgeChart — bar chart of the 7 fixed age buckets (`vehicle_age_years`).
//
// REQ-10 acceptance: "by-age (bar, 7 fixed buckets in REQ-6 order)". The
// backend (REQ-6) already returns the items list in the FIXED order
// `["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]` —
// including zero-count buckets — so the chart MUST preserve insertion
// order (do NOT sort by count).

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { AgeStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

interface AgeChartProps {
  data: AgeStatItem[]
}

export function AgeChart({ data }: AgeChartProps) {
  // Preserve insertion order from the backend — REQ-6 mandates the fixed
  // 7-bucket order including zero-count entries. No client-side sort.
  const chartData = data.map((item) => ({
    name: item.age_bucket,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-age"
      role="region"
      aria-label="Vehicle age distribution"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Vehicle age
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
