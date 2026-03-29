// CountyChart — bar chart of all 10 LT counties (`APSKRITIS`).
//
// REQ-10 acceptance: "by-county (bar, all 10 counties)". Renders the
// `/api/v1/vehicles/stats/by-county` payload as bars sorted desc by count
// (sort comes from the backend per REQ-5). Optional Unknown bucket
// (NULL apskritis_id) is included unchanged.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { CountyStatItem } from "@/lib/dashboard"

const BAR_COLOR = "#805ad5"

interface CountyChartProps {
  data: CountyStatItem[]
}

export function CountyChart({ data }: CountyChartProps) {
  const chartData = data.map((item) => ({
    name: item.apskritis_description_en ?? item.apskritis_code,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      data-testid="chart-county"
    >
      <Card.Header>
        <Card.Title fontSize="md" color="ui.text.primary">
          Counties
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
