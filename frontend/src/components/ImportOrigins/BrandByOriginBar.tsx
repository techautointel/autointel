// BrandByOriginBar — vertical stacked-bar of top-10 brands segmented by
// the 5 globally top origins + the literal `Other` rollup (REQ-4).
//
// Renders `StatsBrandByOrigin.items` as a Recharts `<BarChart
// layout="vertical">` with one `<Bar stackId="origins">` per stack key.
// Backend emits ≤10 brand rows sorted by `total` desc (MARKE asc tiebreak)
// with a stable 6-key `counts` map (`top_origins[5]` + `"Other"`). Insertion
// order MUST be preserved — do NOT re-sort.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` with `cursor="default"`.
//   - 6-color palette pulled from theme tokens via `system.token.var(...)`
//     in the SAME order as `OriginByYearArea` so the visual mapping is
//     consistent across the dashboard surface.
//   - Tooltip values use `Intl.NumberFormat("en-US")` for thousands
//     separators.

import { Box, Card, HStack, Text } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

// Legend rendered as a Chakra `<HStack>` BELOW the chart (not as a Recharts
// `<Legend>` child) — same rationale as `OriginByYearArea`. The Recharts
// Legend collapses cartesian plot height to 0 in jsdom because XAxis tick
// measurement is unstable; a Chakra-native legend bypasses that flow and
// keeps the byte-exact origin labels (incl. `Other`) in the DOM tree.

import type { StatsBrandByOrigin } from "@/lib/importOrigins"
import { system } from "@/theme"

// Same 6-color palette as `OriginByYearArea` — keeps origin-color
// identity consistent across both charts. Cleanup pass — re-graded
// per design-review iter 1 fix #3 / rubric §11 #4 (one accent + grays).
const PALETTE = [
  system.token.var("colors.ui.primary"),
  system.token.var("colors.gray.700"),
  system.token.var("colors.gray.500"),
  system.token.var("colors.gray.400"),
  system.token.var("colors.gray.300"),
  system.token.var("colors.ui.text.muted"),
] as const

const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const TOOLTIP_CONTENT_STYLE = {
  background: "var(--chakra-colors-ui-surface)",
  border: "1px solid var(--chakra-colors-ui-border)",
  borderRadius: "var(--chakra-radii-card)",
  boxShadow: "var(--chakra-shadows-card)",
} as const
const TOOLTIP_LABEL_STYLE = {
  color: "var(--chakra-colors-ui-text-primary)",
} as const

const formatXAxisTick = (v: number): string => {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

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

interface BrandByOriginBarProps {
  data: StatsBrandByOrigin
}

export function BrandByOriginBar({ data }: BrandByOriginBarProps) {
  const stackKeys = [...data.top_origins, "Other"]

  // Single `.map(...)` flattens the {marke_code, counts:{...}} rows into
  // the {brand, DEU, USA, ...} flat shape Recharts wants.
  const chartData = data.items.map((item) => {
    const flat: Record<string, number | string> = { brand: item.marke_code }
    for (const k of stackKeys) {
      flat[k] = item.counts[k] ?? 0
    }
    return flat
  })

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="brand-by-origin-bar"
      role="region"
      aria-label="Brand by origin"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Brand by origin
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={420}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 16, bottom: 8 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis
              type="number"
              tickFormatter={formatXAxisTick}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              type="category"
              dataKey="brand"
              width={120}
              interval={0}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip
              formatter={formatTooltipValue}
              contentStyle={TOOLTIP_CONTENT_STYLE}
              labelStyle={TOOLTIP_LABEL_STYLE}
            />
            {stackKeys.map((key, i) => (
              <Bar
                key={key}
                dataKey={key}
                stackId="origins"
                fill={PALETTE[i]}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
        <HStack
          gap={4}
          flexWrap="wrap"
          justify="center"
          mt={3}
          aria-label="Origin legend"
          role="list"
        >
          {stackKeys.map((key, i) => (
            <HStack key={key} gap={2} role="listitem">
              <Box
                w={3}
                h={3}
                borderRadius="2px"
                style={{ backgroundColor: PALETTE[i] }}
                aria-hidden="true"
              />
              <Text fontSize="xs" color="ui.text.primary">
                {key}
              </Text>
            </HStack>
          ))}
        </HStack>
      </Card.Body>
    </Card.Root>
  )
}
