// EvAdoptionChart — multi-line chart of BEV + Hybrid registration counts
// per year (REQ-2 widget #2). Two `<Line>` series sharing the same
// numeric Y axis; X axis is the integer year extracted from
// `pirm_reg_data_lt`. Backend already pads the 15-year window in fixed
// chronological order and trims leading-zero years — this chart is a
// thin presentation wrapper.
//
// jsdom-compat note: Recharts 3.x's built-in `<Legend>` collapses the
// plot area to height=0 inside the cartesian-chart layout when used with
// `<XAxis>` + `<YAxis>` in jsdom (the per-line curves are not emitted).
// We render a custom Chakra-side legend below the chart instead — this
// also gives us proper theme-token control over the swatches and is the
// pattern recommended by the design rubric for cartesian charts that
// need a legend.

import { Box, Card, Flex, Text } from "@chakra-ui/react"
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import type { EvAdoptionItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_STROKE = system.token.var("colors.ui.primary")
// Hybrid is the supporting (non-focal) series — render in a neutral gray
// so the focal BEV (`ui.primary`) line carries the single-accent storyline
// (rubric §11 #4 / single-accent for focal categories).
const SECONDARY_STROKE = system.token.var("colors.gray.400")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

// Compact-number tickFormatter: `1.2M`, `550k`, `0`. Collapses 7-digit
// counts so they don't clip the card's left edge at lg-2 column width
// (rubric §2 / §6 #1).
const formatYAxisTick = (v: number): string => {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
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

interface EvAdoptionChartProps {
  data: EvAdoptionItem[]
  /**
   * polish-fuel-emissions REQ-5: when true (toggle OFF / default), the
   * chart hides the `unknown` year-axis bucket. The current API response
   * shape (`{year, bev_count, hybrid_count}`) carries no `unknown_count`
   * field, so the prop is wired but applies no filter today — kept here
   * so the route can pass it uniformly across all three Unknown-aware
   * charts and so a future API delta adding `unknown_count` has a single
   * pre-pinned filter site. See
   * `docs/specs/polish-fuel-emissions/design.md` § Per-chart filter
   * predicate.
   */
  excludeUnknown?: boolean
}

export function EvAdoptionChart({ data, excludeUnknown = false }: EvAdoptionChartProps) {
  // polish-fuel-emissions REQ-5 forward-compat hook: today's
  // `EvAdoptionItem` has no `unknown_count` field, so the toggle is a
  // semantic no-op against the current API shape. We deliberately filter
  // by a no-op predicate (so far-future items carrying a `year`
  // sentinel like `null` get dropped) so the `excludeUnknown` flag is
  // referenced exactly once at the single pre-pinned filter site. If a
  // later API delta adds `unknown_count`, this is the line to extend.
  const filteredData = excludeUnknown
    ? data.filter((item) => item.year !== null && item.year !== undefined)
    : data
  // Backend mandates the chronological year order (REQ-2). Preserve
  // insertion order — no client-side sort.
  const chartData = filteredData.map((item) => ({
    year: item.year,
    BEV: item.bev_count,
    Hybrid: item.hybrid_count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-ev-adoption"
      role="region"
      aria-label="EV and hybrid adoption by year"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          EV and hybrid adoption by year
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 8 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis
              dataKey="year"
              interval={0}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              allowDecimals={false}
              width={64}
              tickFormatter={formatYAxisTick}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip formatter={formatTooltipValue} />
            <Line
              type="monotone"
              dataKey="BEV"
              stroke={PRIMARY_STROKE}
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
            <Line
              type="monotone"
              dataKey="Hybrid"
              stroke={SECONDARY_STROKE}
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
        <Flex gap={4} pt={2} justify="center">
          <Flex align="center" gap={2}>
            <Box w={3} h={3} borderRadius="full" bg="ui.primary" />
            <Text fontSize="sm" color="ui.text.primary">
              BEV
            </Text>
          </Flex>
          <Flex align="center" gap={2}>
            <Box w={3} h={3} borderRadius="full" bg="gray.400" />
            <Text fontSize="sm" color="ui.text.primary">
              Hybrid
            </Text>
          </Flex>
        </Flex>
      </Card.Body>
    </Card.Root>
  )
}
