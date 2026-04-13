// OriginByYearArea — 21-year stacked-area series keyed by the 5 globally
// top origins + the literal `Other` rollup (REQ-2).
//
// Renders `StatsOriginByYear.items` as a Recharts `<AreaChart>` with one
// `<Area stackId="origins">` per stack key. The backend ALWAYS emits 21
// years (zero-count years included) and a stable 6-key `counts` map
// (`top_origins[5]` + `"Other"`) so the chart can render a deterministic
// stacked surface — do NOT sort, do NOT inject extra keys.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` with `cursor="default"`.
//   - 6-color palette pulled from theme tokens via `system.token.var(...)` —
//     NO hex literals. The trailing `Other` series uses a low-emphasis
//     `ui.text.secondary` slate so it visually subordinates to the named
//     origins.
//   - Numeric tick formatter uses compact `k`/`M` suffixes; Tooltip values
//     use `Intl.NumberFormat("en-US")` for thousands separators.

import { Box, Card, HStack, Text } from "@chakra-ui/react"
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

// Legend is rendered as a Chakra `<HStack>` BELOW the chart (not as a
// Recharts `<Legend>` child). In jsdom the Recharts Legend forces a
// 0-height plot rect because XAxis tick measurement is unstable, which
// produced a degenerate chart in tests. A Chakra-native legend bypasses
// the recharts layout reservation entirely and keeps the byte-exact
// origin labels (incl. `Other`) accessible in the DOM tree.

import type { StatsOriginByYear } from "@/lib/importOrigins"
import { system } from "@/theme"

// 6-color palette (5 named origins + `Other`). Pulled in deterministic
// order from the curated `ui.*` tokens — `Other` is intentionally last so
// the index-by-position assignment maps `top_origins[i]` -> palette[i] and
// `Other` -> palette[5].
const PALETTE = [
  system.token.var("colors.ui.primary"),
  system.token.var("colors.ui.secondary"),
  system.token.var("colors.ui.success"),
  system.token.var("colors.ui.warning"),
  system.token.var("colors.ui.error"),
  system.token.var("colors.ui.text.secondary"),
] as const

const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const formatYAxisTick = (v: number): string => {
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

interface OriginByYearAreaProps {
  data: StatsOriginByYear
}

export function OriginByYearArea({ data }: OriginByYearAreaProps) {
  // 6 stack keys: 5 globally top origins (insertion order from backend) +
  // the literal `Other` trailing rollup. Stable across all 21 years.
  const stackKeys = [...data.top_origins, "Other"]

  // Single `.map(...)` flattens the {year, counts:{...}} rows into the
  // {year, DEU, USA, ...} flat shape Recharts wants.
  const chartData = data.items.map((item) => {
    const flat: Record<string, number> = { year: item.year }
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
      data-testid="origin-by-year-area"
      role="region"
      aria-label="Origin by year"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Origin by year
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={320}>
          <AreaChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 8 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis
              dataKey="year"
              interval={0}
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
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
            {stackKeys.map((key, i) => (
              <Area
                key={key}
                type="monotone"
                dataKey={key}
                stackId="origins"
                stroke={PALETTE[i]}
                fill={PALETTE[i]}
                isAnimationActive={false}
              />
            ))}
          </AreaChart>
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
