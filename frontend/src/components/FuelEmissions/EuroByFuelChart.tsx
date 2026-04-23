// EuroByFuelChart — stacked bar chart of Euro × Fuel counts (REQ-5 /
// widget #6). One stack layer per Euro bucket (8 in fixed sibling-owned
// order: `Euro 1`..`Euro 6`, `Other`, `Unknown`). X-axis category is the
// fuel code; layers are stacked via shared `stackId="euro"`.
//
// Backend mandates that EVERY fuel emits ALL 8 Euro buckets — including
// zero-count cells — so the rendered chart has 8 stable stack keys per
// fuel, byte-exact in the fixed order. We pivot the row-major
// `EuroByFuelItem[]` payload (`{emission_standard, degalai_code, count}`)
// into a column-major `[{ name: fuel, "Euro 1": n, "Euro 2": n, ... }]`
// shape via a Map-based pivot inside the component.
//
// jsdom-compat note: same as EvAdoptionChart — we render a custom
// Chakra-side legend below the chart (NOT Recharts' built-in `<Legend>`)
// so the cartesian chart's plot area renders correctly under jsdom.
// Bonus: gives us full theme-token control over the swatches.

import { Box, Card, Flex, Text } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { EuroByFuelItem } from "@/lib/dashboard"
import { system } from "@/theme"

const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

// Fixed sibling-owned 8-bucket Euro order — byte-exact per spec
// Pre-resolved decision §14 / REQ-5. Insertion order is also the
// rendering order of the `<Bar>` instances, which determines both the
// stack-layer order AND the legend-swatch order.
const EURO_ORDER = [
  "Euro 1",
  "Euro 2",
  "Euro 3",
  "Euro 4",
  "Euro 5",
  "Euro 6",
  "Other",
  "Unknown",
] as const

// Per-Euro stack-layer fills. Gray ladder grades dark (Euro 1) -> light
// (Unknown) so the dominant `Unknown` layer reads as background, NOT a
// warning. The brand-blue `ui.primary` is reserved for the focal Euro 6
// bucket — the cleanest emission standard, which is the storyline this
// chart tells: "what fraction of the fleet has met the modern standard?"
// (design-review iter 1, fix #4 / rubric §4 #2 + §11 #4).
const STACK_FILLS: Record<(typeof EURO_ORDER)[number], string> = {
  "Euro 1": system.token.var("colors.gray.700"),
  "Euro 2": system.token.var("colors.gray.600"),
  "Euro 3": system.token.var("colors.gray.500"),
  "Euro 4": system.token.var("colors.gray.400"),
  "Euro 5": system.token.var("colors.gray.300"),
  "Euro 6": system.token.var("colors.ui.primary"), // focal: cleanest standard
  Other: system.token.var("colors.gray.200"),
  Unknown: system.token.var("colors.gray.300"),
}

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

interface EuroByFuelChartProps {
  data: EuroByFuelItem[]
  /**
   * polish-fuel-emissions REQ-4: when true (toggle OFF / default), drop
   * rows whose `emission_standard === "Unknown"` (corresponds to
   * `tersalu_lygis IS NULL` collapsed server-side) OR
   * `degalai_code === "Unknown"`. Also drops the `Unknown` Euro layer from
   * the rendered legend so it reflects what's actually drawn. See
   * `docs/specs/polish-fuel-emissions/design.md` § Per-chart filter
   * predicate.
   */
  excludeUnknown?: boolean
}

// Publisher missing-value sentinel for fuel code — surfaces from the
// vehicle registry as a literal "--" string. Filtered here so the chart
// only renders meaningful fuel categories.
const FUEL_CODE_SENTINELS = new Set(["--", "", "Nuasmeninta"])

export function EuroByFuelChart({ data, excludeUnknown = false }: EuroByFuelChartProps) {
  // polish-fuel-emissions REQ-4: drop both Unknown-axis rows when toggle
  // is OFF (default). NULL `tersalu_lygis` rows surface as
  // `emission_standard === "Unknown"` post-server-collapse; NULL
  // `degalai_id` rows surface as `degalai_code === "Unknown"`.
  const filteredData = excludeUnknown
    ? data.filter((item) => item.emission_standard !== "Unknown" && item.degalai_code !== "Unknown")
    : data

  // Pivot row-major -> column-major. Use a Map keyed on fuel code to
  // preserve first-seen order (stable across re-renders) and seed every
  // bucket to 0 so empty stacks remain present at the data layer.
  const pivot = new Map<string, Record<string, number | string>>()
  // When excludeUnknown is true, omit the `Unknown` Euro layer from both
  // the pivot seed AND the rendered Bar/legend layers so the chart
  // visualises only the buckets that survived the filter.
  const visibleEuroOrder = excludeUnknown
    ? EURO_ORDER.filter((euro) => euro !== "Unknown")
    : EURO_ORDER
  for (const item of filteredData) {
    if (FUEL_CODE_SENTINELS.has(item.degalai_code)) continue
    let row = pivot.get(item.degalai_code)
    if (!row) {
      row = { name: item.degalai_code }
      for (const euro of visibleEuroOrder) row[euro] = 0
      pivot.set(item.degalai_code, row)
    }
    row[item.emission_standard] = item.count
  }
  const chartData = Array.from(pivot.values())

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-euro-by-fuel"
      role="region"
      aria-label="Euro standard by fuel type"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Euro standard by fuel type
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 12 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            {/*
              Cleanup-pass: bump rotation -30° → -45° + height 90 → 104
              to match `FuelDetailChart` so the longer fuel-code labels
              stop overlapping at lg-2 column width.
            */}
            <XAxis
              dataKey="name"
              interval={0}
              angle={-45}
              textAnchor="end"
              height={104}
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
            {visibleEuroOrder.map((euro) => (
              <Bar
                key={euro}
                dataKey={euro}
                stackId="euro"
                fill={STACK_FILLS[euro]}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
        <Flex gap={3} pt={3} flexWrap="wrap" justify="center" data-testid="euro-by-fuel-legend">
          {visibleEuroOrder.map((euro) => (
            <Flex key={euro} align="center" gap={2}>
              <Box w={3} h={3} borderRadius="sm" bg={STACK_FILLS[euro]} />
              <Text fontSize="xs" color="ui.text.primary">
                {euro}
              </Text>
            </Flex>
          ))}
        </Flex>
      </Card.Body>
    </Card.Root>
  )
}
