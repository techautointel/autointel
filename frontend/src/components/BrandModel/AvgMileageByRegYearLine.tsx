// `<AvgMileageByRegYearLine>` — REQ-4c widget for polish-brand-model.
//
// Recharts <LineChart> inside Card.Root with cursor="default". X axis =
// reg_year (30 ticks); Y axis = avg_rida_km formatted via Intl.
// Null-`avg_rida_km` years render as gaps (Recharts connectNulls=false).

import { Box, Card, Text } from "@chakra-ui/react"
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import type { StatsAvgMileageByRegYear } from "@/lib/brand-model"
import { system } from "@/theme"

export const EMPTY_COPY = "No data matches the selected filters."

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")

const numberFormatter = new Intl.NumberFormat("en-US")
const formatTick = (v: number): string => numberFormatter.format(Math.round(v))

interface AvgMileageByRegYearLineProps {
  data: StatsAvgMileageByRegYear
}

export function AvgMileageByRegYearLine({ data }: AvgMileageByRegYearLineProps) {
  const items = data.items
  if (items.length === 0) {
    return (
      <Card.Root
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.border"
        borderRadius="card"
        cursor="default"
        data-testid="widget-avg-mileage-by-reg-year"
        role="region"
        aria-label="Average mileage by registration year"
      >
        <Card.Header>
          <Card.Title as="h2" fontSize="md" color="ui.text.primary">
            Average mileage by registration year
          </Card.Title>
        </Card.Header>
        <Card.Body p={4}>
          <Text color="ui.text.secondary">{EMPTY_COPY}</Text>
        </Card.Body>
      </Card.Root>
    )
  }

  const chartData = items.map((item) => ({
    reg_year: item.reg_year,
    avg_rida_km: item.avg_rida_km,
    count_with_rida: item.count_with_rida,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-avg-mileage-by-reg-year"
      role="region"
      aria-label="Average mileage by registration year"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Average mileage by registration year
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <Box style={{ fontVariantNumeric: "tabular-nums" }}>
          <ResponsiveContainer width="100%" height={320}>
            <LineChart data={chartData} margin={{ top: 8, right: 16, left: 16, bottom: 12 }}>
              <CartesianGrid stroke={BORDER_STROKE} />
              <XAxis dataKey="reg_year" tick={{ fontSize: 12, fill: AXIS_TICK_FILL }} />
              <YAxis tickFormatter={formatTick} tick={{ fontSize: 12, fill: AXIS_TICK_FILL }} />
              <Tooltip
                formatter={(value) => {
                  const v = typeof value === "number" ? value : Number(value ?? 0)
                  return numberFormatter.format(Math.round(v))
                }}
              />
              <Line
                type="monotone"
                dataKey="avg_rida_km"
                stroke={PRIMARY_FILL}
                strokeWidth={2}
                dot={{ r: 3 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </Box>
      </Card.Body>
    </Card.Root>
  )
}
