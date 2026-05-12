// T15 chart #3 — `AcVsDcChart` (REQ-14).
//
// Recharts `<PieChart>` (donut) reading from `EvStatsSummary.ac_count`
// / `dc_count`. 2-slice fixed-order pie.
//
// Token discipline (CLAUDE.md hard rules):
//   - `Card.Root` wrapper with `cursor="default"`.
//   - AC slice fill: `system.token.var("colors.ui.primary")` — NO hex.
//   - DC slice fill: `system.token.var("colors.ui.secondary")` —
//     theme-token, NOT hex.
//   - Tooltip + legend values via `Intl.NumberFormat("en-US")`.
//
// Layout: one chart per row at full container width per ADR-0027.

import { Card, Flex, Text } from "@chakra-ui/react"
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"

import type { EvStatsSummary } from "@/lib/evCharging"
import { system } from "@/theme"

import { SECTION_AC_VS_DC } from "../strings"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const SECONDARY_FILL = system.token.var("colors.ui.secondary")
const LEGEND_TEXT_COLOR = system.token.var("colors.ui.text.primary")

const numberFormatter = new Intl.NumberFormat("en-US")

const SLICE_COLORS: Record<string, string> = {
  AC: PRIMARY_FILL,
  DC: SECONDARY_FILL,
}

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

interface AcVsDcChartProps {
  data: EvStatsSummary
}

export function AcVsDcChart({ data }: AcVsDcChartProps) {
  // Fixed AC-then-DC order so the legend / slice colours are stable
  // across renders.
  const chartData = [
    { name: "AC", value: data.ac_count },
    { name: "DC", value: data.dc_count },
  ]

  // Tdesign-1 Fix 2 — empty-state copy when both counts are zero.
  // Prevents an empty PieChart from rendering as a confused blank circle.
  const total = data.ac_count + data.dc_count

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="ev-chart-ac-vs-dc"
      role="region"
      aria-label={SECTION_AC_VS_DC}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {SECTION_AC_VS_DC}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        {total === 0 ? (
          <Flex
            align="center"
            justify="center"
            height="320px"
            data-testid="ev-chart-ac-vs-dc-empty"
          >
            <Text color="ui.text.secondary">No AC/DC connector data available yet.</Text>
          </Flex>
        ) : (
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
                  <Cell key={entry.name} fill={SLICE_COLORS[entry.name] ?? PRIMARY_FILL} />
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
        )}
      </Card.Body>
    </Card.Root>
  )
}
