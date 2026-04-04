// CategoryChart — bar chart of the top-10 vehicle categories
// (`KATEGORIJA_KLASE`) by row count. Renders the
// `/api/v1/vehicles/stats/by-category` payload sliced to its 10 largest
// buckets per REQ-10 ("by-category (bar, top 10)").

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { CategoryStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const TOP_N = 10

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

interface CategoryChartProps {
  data: CategoryStatItem[]
}

export function CategoryChart({ data }: CategoryChartProps) {
  const chartData = data
    .map((item) => ({
      name: item.kategorija_klase_description_en ?? item.kategorija_klase_code,
      value: item.count,
    }))
    .slice(0, TOP_N)

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-category"
      role="region"
      aria-label="Top vehicle categories"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Top categories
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
