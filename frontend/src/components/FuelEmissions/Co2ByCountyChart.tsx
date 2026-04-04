// Co2ByCountyChart — horizontal bar chart of mean CO₂ per county
// (REQ-4 widget #5). `<BarChart layout="vertical">` so the categorical
// axis is the county code on the Y axis, the numeric axis is the
// `avg_co2_g_per_km` value on the X axis (the visual "horizontal bars"
// orientation in Recharts).
//
// Filters out rows with `null` `avg_co2_g_per_km` (counties with zero
// covered rows) — the backend sorts those last but they have no
// meaningful visual footprint and would produce empty bars. Backend
// `vehicle_count` already excludes Unknown-CO₂ rows.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { Co2ByCountyItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

const formatTooltipValue = (
  value: number | string | ReadonlyArray<number | string> | undefined,
): string => {
  if (typeof value === "number") return numberFormatter.format(value)
  if (typeof value === "string") {
    const n = Number(value)
    return Number.isFinite(n) ? numberFormatter.format(n) : value
  }
  return String(value ?? "")
}

interface Co2ByCountyChartProps {
  data: Co2ByCountyItem[]
}

export function Co2ByCountyChart({ data }: Co2ByCountyChartProps) {
  const chartData = data
    .filter(
      (item): item is Co2ByCountyItem & { avg_co2_g_per_km: number } =>
        item.avg_co2_g_per_km !== null,
    )
    .map((item) => ({
      name: item.apskritis_description_en ?? item.apskritis_code,
      value: item.avg_co2_g_per_km,
    }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-co2-by-county"
      role="region"
      aria-label="Average CO₂ by county"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Average CO₂ by county
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={360}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 16, bottom: 8 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis type="number" allowDecimals={false} />
            <YAxis type="category" dataKey="name" width={120} tick={{ fontSize: 12 }} />
            <Tooltip formatter={formatTooltipValue} />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} minPointSize={1} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
