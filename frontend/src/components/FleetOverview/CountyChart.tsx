// CountyChart — bar chart of all 10 LT counties (`APSKRITIS`).
//
// REQ-10 acceptance: "by-county (bar, all 10 counties)". Renders the
// `/api/v1/vehicles/stats/by-county` payload as bars sorted desc by count
// (sort comes from the backend per REQ-5). Optional Unknown bucket
// (NULL apskritis_id) is included unchanged.
//
// Filters out malformed `apskritis_code` values that begin with "- " —
// these are upstream data noise (5 garbage codes, each with count ≤3) and
// would otherwise pollute the chart's tail with one-pixel bars.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { CountyStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

interface CountyChartProps {
  data: CountyStatItem[]
}

export function CountyChart({ data }: CountyChartProps) {
  const chartData = data
    .filter((item) => !item.apskritis_code.startsWith("- "))
    .map((item) => ({
      name: item.apskritis_description_en ?? item.apskritis_code,
      value: item.count,
    }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-county"
      role="region"
      aria-label="Vehicle distribution by county"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Counties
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
