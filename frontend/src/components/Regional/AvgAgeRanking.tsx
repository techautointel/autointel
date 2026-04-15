// AvgAgeRanking — REQ-9 ranking pair (right half).
//
// Consumes `StatsRegionalComposition` (REQ-5; same payload as
// CorporateConcentrationRanking — no N+1). Sorts items by
// `avg_vehicle_age_years` desc client-side, **skipping null entries**.
// Renders a horizontal Recharts BarChart with the age value on X.
//
// Title is hoisted as a module-level const for drift-protection.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import { isRealRegion } from "@/lib/regional"
import type { StatsRegionalComposition } from "@/lib/regional"
import { system } from "@/theme"

export const AVG_AGE_TITLE = "Average vehicle age (years)"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 1,
})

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

interface AvgAgeRankingProps {
  data: StatsRegionalComposition
}

export function AvgAgeRanking({ data }: AvgAgeRankingProps) {
  // Drop publisher-junk codes + Unknown rollup before ranking. Without
  // this `- B` (one ancient vehicle) ranks #1 at ~36 years and 5 of the
  // top-6 "regions" by avg age are noise — the actual insight (VIL+KLA
  // have the youngest fleets) is inverted (rubric §11 #10 / design-
  // review iter 1 fix #1).
  const chartData = data.items
    .filter((item) => isRealRegion(item.region_code))
    .filter(
      (item): item is typeof item & { avg_vehicle_age_years: number } =>
        item.avg_vehicle_age_years !== null,
    )
    .sort((a, b) => b.avg_vehicle_age_years - a.avg_vehicle_age_years)
    .map((item) => ({
      name: item.region_description_en ?? item.region_code,
      value: item.avg_vehicle_age_years,
    }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-avg-age-ranking"
      role="region"
      aria-label={AVG_AGE_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {AVG_AGE_TITLE}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={360}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 12, bottom: 12 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis
              type="number"
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              type="category"
              dataKey="name"
              width={140}
              interval={0}
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip formatter={formatTooltipValue} />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
