// RegionOriginMixDonut — REQ-6 widget side. 4-slice Recharts PieChart
// in fixed Domestic / EU / Non-EU / Unknown order. Backend zero-fills
// missing buckets so the donut always renders 4 slices.
//
// Token discipline: slice colors come from theme tokens (no hex).

import { Card } from "@chakra-ui/react"
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"

import type { StatsRegionOriginMix } from "@/lib/regional"
import { system } from "@/theme"

export const REGION_ORIGIN_MIX_TITLE = "Origin mix"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const SECONDARY_FILL = system.token.var("colors.ui.secondary")
const WARNING_FILL = system.token.var("colors.ui.warning")
const MUTED_FILL = system.token.var("colors.ui.text.muted")
const LEGEND_TEXT_COLOR = system.token.var("colors.ui.text.primary")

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

const SLICE_COLORS: Record<string, string> = {
  Domestic: PRIMARY_FILL,
  EU: SECONDARY_FILL,
  "Non-EU": WARNING_FILL,
  Unknown: MUTED_FILL,
}

interface RegionOriginMixDonutProps {
  data: StatsRegionOriginMix
}

export function RegionOriginMixDonut({ data }: RegionOriginMixDonutProps) {
  const chartData = data.items.map((item) => ({
    name: item.bucket,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-region-origin-mix"
      role="region"
      aria-label={REGION_ORIGIN_MIX_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {REGION_ORIGIN_MIX_TITLE}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={320}>
          <PieChart>
            <Pie
              data={chartData}
              dataKey="value"
              nameKey="name"
              outerRadius={100}
              innerRadius={60}
              isAnimationActive={false}
            >
              {chartData.map((entry) => (
                <Cell key={entry.name} fill={SLICE_COLORS[entry.name] ?? MUTED_FILL} />
              ))}
            </Pie>
            <Tooltip formatter={formatTooltipValue} />
            <Legend
              verticalAlign="bottom"
              height={32}
              formatter={(value: string) => (
                <span style={{ color: LEGEND_TEXT_COLOR }}>{value}</span>
              )}
            />
          </PieChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
