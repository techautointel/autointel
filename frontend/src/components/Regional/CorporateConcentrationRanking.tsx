// CorporateConcentrationRanking — REQ-9 ranking pair (left half).
//
// Consumes `StatsRegionalComposition` (REQ-5; one query, two charts — no
// N+1; AvgAgeRanking is the right half). Sorts items by `juridinis_pct`
// desc client-side and renders a horizontal Recharts BarChart. Uses
// `Intl.NumberFormat("en-US", { style: "percent" })` for X-axis tick +
// tooltip formatting (juridinis_pct ships from backend in 0.0–1.0 range).
//
// Title is hoisted as a module-level const for drift-protection — the
// test re-imports the constant and asserts equality against the byte-exact
// spec string.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import { isRealRegion } from "@/lib/regional"
import type { StatsRegionalComposition } from "@/lib/regional"
import { system } from "@/theme"

export const CORPORATE_CONCENTRATION_TITLE = "Corporate fleet concentration (% legal-entity owners)"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const percentFormatter = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: 1,
})

const formatTooltipValue = (
  value: number | string | ReadonlyArray<number | string> | undefined,
): string => {
  if (typeof value === "number") return percentFormatter.format(value)
  if (typeof value === "string") {
    const n = Number(value)
    return Number.isFinite(n) ? percentFormatter.format(n) : value
  }
  return String(value ?? "")
}

interface CorporateConcentrationRankingProps {
  data: StatsRegionalComposition
}

export function CorporateConcentrationRanking({ data }: CorporateConcentrationRankingProps) {
  // Drop publisher-junk codes + Unknown rollup before ranking (rubric
  // §11 #10 / design-review iter 1 fix #1) — without this `Unknown`
  // ranks #2 by corporate concentration ahead of KAU.
  const chartData = data.items
    .filter((item) => isRealRegion(item.region_code))
    .sort((a, b) => b.juridinis_pct - a.juridinis_pct)
    .map((item) => ({
      name: item.region_description_en ?? item.region_code,
      value: item.juridinis_pct,
    }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-corporate-concentration"
      role="region"
      aria-label={CORPORATE_CONCENTRATION_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {CORPORATE_CONCENTRATION_TITLE}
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
              tickFormatter={(v: number) => percentFormatter.format(v)}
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
