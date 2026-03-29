// OwnerTypeChart — pie chart of the Fizinis vs Juridinis split (`VALD_TIPAS`).
//
// REQ-10 acceptance: "by-owner-type (pie, 2 slices)". Renders the
// `/api/v1/vehicles/stats/by-owner-type` payload as a 2-slice donut. Uses
// `<Cell>` per slice to assign distinct colours so the legend / tooltip is
// readable; otherwise Recharts paints both slices in the same default colour.

import { Card } from "@chakra-ui/react"
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"

import type { OwnerTypeStatItem } from "@/lib/dashboard"

// Distinct slice colours so Fizinis / Juridinis are visually separable. Any
// extra Unknown bucket cycles back to the first colour — fine for v1 since
// the contract guarantees ≤3 slices.
const SLICE_COLORS = ["#3182ce", "#dd6b20", "#718096"]

interface OwnerTypeChartProps {
  data: OwnerTypeStatItem[]
}

export function OwnerTypeChart({ data }: OwnerTypeChartProps) {
  const chartData = data.map((item) => ({
    name: item.vald_tipas_code,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      data-testid="chart-owner-type"
    >
      <Card.Header>
        <Card.Title fontSize="md" color="ui.text.primary">
          Owner type
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <PieChart>
            <Pie
              data={chartData}
              dataKey="value"
              nameKey="name"
              outerRadius={100}
              label
              isAnimationActive={false}
            >
              {chartData.map((entry, index) => (
                <Cell key={entry.name} fill={SLICE_COLORS[index % SLICE_COLORS.length]} />
              ))}
            </Pie>
            <Tooltip />
          </PieChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
