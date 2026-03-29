// FuelChart — bar chart of all fuel-type buckets (`DEGALAI`).
//
// Renders the `/api/v1/vehicles/stats/by-fuel` payload as bars sorted desc
// by count (sort comes from the backend per REQ-3; the chart preserves
// insertion order). No top-N slicing — REQ-10 says "by-fuel (bar, all)".

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { FuelStatItem } from "@/lib/dashboard"

const BAR_COLOR = "#38a169"

interface FuelChartProps {
  data: FuelStatItem[]
}

export function FuelChart({ data }: FuelChartProps) {
  const chartData = data.map((item) => ({
    name: item.degalai_description_en ?? item.degalai_code,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      data-testid="chart-fuel"
    >
      <Card.Header>
        <Card.Title fontSize="md" color="ui.text.primary">
          Fuel types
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
