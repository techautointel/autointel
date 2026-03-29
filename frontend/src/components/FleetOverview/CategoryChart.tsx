// CategoryChart — bar chart of the top-10 vehicle categories
// (`KATEGORIJA_KLASE`) by row count. Renders the
// `/api/v1/vehicles/stats/by-category` payload sliced to its 10 largest
// buckets per REQ-10 ("by-category (bar, top 10)").
//
// Wrapped in a Chakra `Card.Root` (matching the totals card chrome from T05)
// with a `Card.Header` showing the chart title. The chart body uses Recharts'
// `<ResponsiveContainer width="100%" height={300}>` so the chart fluidly
// resizes with the surrounding `<SimpleGrid>` cells in `routes/_layout/index.tsx`.
//
// Data shape: each row in the API payload (`{kategorija_klase_code,
// kategorija_klase_description_en, count}`) is mapped to Recharts' canonical
// `{name, value}` shape via a single `.map(...)` call before being passed
// to `<BarChart>`. The `name` falls back to the code when the
// `description_en` is NULL (current state of all lookups — descriptions are
// backfilled by a future spec).
//
// Sorting / slicing: the backend already returns items sorted by `count`
// desc (REQ-2), so a `.slice(0, 10)` after the map keeps the top-10
// contract intact without re-sorting on the client.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { CategoryStatItem } from "@/lib/dashboard"

const BAR_COLOR = "#3182ce"
const TOP_N = 10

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
      data-testid="chart-category"
    >
      <Card.Header>
        <Card.Title fontSize="md" color="ui.text.primary">
          Top categories
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="name" />
            <YAxis />
            <Tooltip />
            <Bar dataKey="value" fill={BAR_COLOR} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
