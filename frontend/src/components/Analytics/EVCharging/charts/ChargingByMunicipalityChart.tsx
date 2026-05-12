// T15 chart #2 — `ChargingByMunicipalityChart` (REQ-14).
//
// Recharts `<BarChart>` from `/api/v1/ev/stats/by-municipality`.
// Spec leaves a choropleth as an alternative; v1 ships a bar chart
// because it fits the same one-graph-per-row layout (ADR-0027) and
// avoids an additional Leaflet dep on this surface.
//
// Backend returns rows sorted by `connector_count desc`; we fold the
// long tail beyond top-15 into a single "Other" rollup.
//
// Token discipline + layout: same as the sibling `ChargingByOperatorChart`.

import { Card, Flex, Text } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { EvMunicipalityBucketResponse } from "@/lib/evCharging"
import { system } from "@/theme"

import { SECTION_CHARGING_BY_MUNICIPALITY } from "../strings"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const TOP_N = 15
const OTHER_LABEL = "Other"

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

// Inlined per-chart top-N+Other fold (Boundary excludes a shared helper).
function foldTopN(
  rows: ReadonlyArray<{ name: string; value: number }>,
): Array<{ name: string; value: number }> {
  if (rows.length <= TOP_N) return [...rows]
  const top = rows.slice(0, TOP_N)
  const tail = rows.slice(TOP_N)
  const otherValue = tail.reduce((sum, row) => sum + row.value, 0)
  return [...top, { name: OTHER_LABEL, value: otherValue }]
}

interface ChargingByMunicipalityChartProps {
  data: EvMunicipalityBucketResponse
}

export function ChargingByMunicipalityChart({ data }: ChargingByMunicipalityChartProps) {
  const allRows = data.items.map((item) => ({
    name: item.municipality,
    value: item.connector_count,
  }))
  // Tdesign-1 Fix 3 — empty-state when the only municipality rows are
  // falsy / "Unknown". Avoids rendering a single-bar chart whose only
  // axis label reads "Unknown" — which carries no breakdown signal.
  const meaningfulRows = allRows.filter((r) => r.name && r.name !== "Unknown")
  const chartData = foldTopN(allRows)

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="ev-chart-by-municipality"
      role="region"
      aria-label={SECTION_CHARGING_BY_MUNICIPALITY}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {SECTION_CHARGING_BY_MUNICIPALITY}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        {meaningfulRows.length === 0 ? (
          <Flex
            align="center"
            justify="center"
            height="520px"
            data-testid="ev-chart-by-municipality-empty"
          >
            <Text color="ui.text.secondary">
              Municipality breakdown unavailable in the current data feed.
            </Text>
          </Flex>
        ) : (
          <ResponsiveContainer width="100%" height={520}>
            <BarChart
              data={chartData}
              layout="vertical"
              margin={{ top: 8, right: 16, left: 16, bottom: 12 }}
            >
              <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
              <XAxis
                type="number"
                allowDecimals={false}
                tickFormatter={(v: number) => numberFormatter.format(v)}
                tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
                stroke={AXIS_LINE_STROKE}
              />
              <YAxis
                type="category"
                dataKey="name"
                interval={0}
                width={160}
                tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
                stroke={AXIS_LINE_STROKE}
              />
              <Tooltip formatter={formatTooltipValue} />
              <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} barSize={20} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </Card.Body>
    </Card.Root>
  )
}
