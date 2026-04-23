// `<BrandFuelMixOverTimeArea>` — REQ-4d widget for polish-brand-model.
//
// Recharts <AreaChart stackOffset="expand"> per design.md D2: each
// year's fuel slices sum to 1.0 (server-computed). Y-axis renders 0..100%.

import { Card, Text } from "@chakra-ui/react"
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import type { StatsBrandFuelMixOverTime } from "@/lib/brand-model"
import { system } from "@/theme"

export const EMPTY_COPY = "No data matches the selected filters."

const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")

const percentFormatter = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: 0,
})
const numberFormatter = new Intl.NumberFormat("en-US")

// Theme-token-derived palette for 8 fuel categories. Uses semantic /
// emphasis tokens from `ui.*` (no raw hex).
const FUEL_PALETTE: Record<string, string> = {
  petrol: system.token.var("colors.ui.warning"),
  diesel: system.token.var("colors.ui.text.muted"),
  hybrid_petrol: system.token.var("colors.ui.success"),
  hybrid: system.token.var("colors.ui.success"),
  petrol_gas: system.token.var("colors.ui.secondary"),
  electric: system.token.var("colors.ui.primary"),
  no_engine: system.token.var("colors.ui.border"),
  ice_unspecified: system.token.var("colors.ui.text.secondary"),
  unknown: system.token.var("colors.ui.text.muted"),
}

interface BrandFuelMixOverTimeAreaProps {
  data: StatsBrandFuelMixOverTime
}

export function BrandFuelMixOverTimeArea({ data }: BrandFuelMixOverTimeAreaProps) {
  const items = data.items
  if (items.length === 0) {
    return (
      <Card.Root
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.border"
        borderRadius="card"
        cursor="default"
        data-testid="widget-brand-fuel-mix-over-time"
        role="region"
        aria-label="Brand fuel mix over time"
      >
        <Card.Header>
          <Card.Title as="h2" fontSize="md" color="ui.text.primary">
            Brand fuel mix over time
          </Card.Title>
        </Card.Header>
        <Card.Body p={4}>
          <Text color="ui.text.secondary">{EMPTY_COPY}</Text>
        </Card.Body>
      </Card.Root>
    )
  }

  // Pivot: rows keyed by year, columns by fuel_category, value = share.
  const yearSet = new Set<number>()
  const fuelSet = new Set<string>()
  for (const item of items) {
    yearSet.add(item.year)
    fuelSet.add(item.fuel_category)
  }
  const years = Array.from(yearSet).sort((a, b) => a - b)
  const fuels = Array.from(fuelSet).sort()
  const byCell = new Map<string, { share: number; count: number }>()
  for (const item of items) {
    byCell.set(`${item.year}|${item.fuel_category}`, {
      share: item.share,
      count: item.count,
    })
  }

  const chartData = years.map((year) => {
    const row: Record<string, number | string> = { year }
    for (const fuel of fuels) {
      const cell = byCell.get(`${year}|${fuel}`)
      row[fuel] = cell?.share ?? 0
      row[`${fuel}__count`] = cell?.count ?? 0
    }
    return row
  })

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-brand-fuel-mix-over-time"
      role="region"
      aria-label="Brand fuel mix over time"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Brand fuel mix over time{data.brand ? ` — ${data.brand}` : ""}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={360}>
          <AreaChart
            data={chartData}
            stackOffset="expand"
            margin={{ top: 8, right: 16, left: 16, bottom: 12 }}
          >
            <CartesianGrid stroke={BORDER_STROKE} />
            <XAxis dataKey="year" tick={{ fontSize: 12, fill: AXIS_TICK_FILL }} />
            <YAxis
              tickFormatter={(v: number) => percentFormatter.format(v)}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
            />
            <Tooltip
              formatter={(value, name) => {
                const v = typeof value === "number" ? value : Number(value ?? 0)
                return [
                  `${percentFormatter.format(v)} (${numberFormatter.format(0)})`,
                  String(name),
                ] as [string, string]
              }}
            />
            <Legend />
            {fuels.map((fuel) => (
              <Area
                key={fuel}
                type="monotone"
                dataKey={fuel}
                stackId="1"
                stroke={FUEL_PALETTE[fuel] ?? AXIS_TICK_FILL}
                fill={FUEL_PALETTE[fuel] ?? AXIS_TICK_FILL}
                fillOpacity={0.7}
                isAnimationActive={false}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
