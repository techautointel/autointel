// AgeChart — bar chart of the 7 fixed age buckets (`vehicle_age_years`).
//
// REQ-10 acceptance: "by-age (bar, 7 fixed buckets in REQ-6 order)". The
// backend (REQ-6) already returns the items list in the FIXED order
// `["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]` —
// including zero-count buckets — so the chart MUST preserve insertion
// order (do NOT sort by count). Recharts renders bars in input order by
// default, so a vanilla `.map(...)` does the right thing.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { AgeStatItem } from "@/lib/dashboard"

const BAR_COLOR = "#d69e2e"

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
      data-testid="chart-age"
    >
      <Card.Header>
        <Card.Title fontSize="md" color="ui.text.primary">
          Vehicle age
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="name" interval={0} />
            <YAxis />
            <Tooltip />
            <Bar dataKey="value" fill={BAR_COLOR} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
