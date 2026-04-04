// OwnerTypeChart — pie chart of the Fizinis vs Juridinis split (`VALD_TIPAS`).
//
// REQ-10 acceptance: "by-owner-type (pie, 2 slices)". Renders the
// `/api/v1/vehicles/stats/by-owner-type` payload as a 2-slice donut. The
// largest slice gets `ui.primary`; smaller slices get `ui.text.muted` so a
// single accent draws the eye to the dominant category. Identity comes
// from the `<Legend>` below the pie — labels are not painted on slices,
// which prevents the long "Juridinis: 81%" text from clipping the card.

import { Card } from "@chakra-ui/react"
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"

import type { OwnerTypeStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const MUTED_FILL = system.token.var("colors.ui.text.muted")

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
      cursor="default"
      data-testid="chart-owner-type"
      role="region"
      aria-label="Vehicle distribution by owner type"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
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
              outerRadius={90}
              isAnimationActive={false}
            >
              {chartData.map((entry, index) => (
                <Cell key={entry.name} fill={index === 0 ? PRIMARY_FILL : MUTED_FILL} />
              ))}
            </Pie>
            <Tooltip />
            <Legend verticalAlign="bottom" height={32} />
          </PieChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
