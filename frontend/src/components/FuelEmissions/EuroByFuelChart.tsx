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

// Per-Euro stack-layer fills. The brand primary anchors the lowest-class
// (Euro 1) layer; subsequent layers grade through `gray.{500..200}` so
// adjacent stacks remain distinguishable. The 8th layer (`Unknown`)
// resolves to the warning accent. All values come from theme tokens —
// no hex literals.
const STACK_FILLS: Record<(typeof EURO_ORDER)[number], string> = {
  "Euro 1": system.token.var("colors.ui.primary"),
  "Euro 2": system.token.var("colors.ui.secondary"),
  "Euro 3": system.token.var("colors.gray.700"),
  "Euro 4": system.token.var("colors.gray.500"),
  "Euro 5": system.token.var("colors.gray.400"),
  "Euro 6": system.token.var("colors.gray.300"),
  Other: system.token.var("colors.gray.200"),
  Unknown: system.token.var("colors.ui.warning"),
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

interface EuroByFuelChartProps {
  data: EuroByFuelItem[]
}

export function EuroByFuelChart({ data }: EuroByFuelChartProps) {
  // Pivot row-major -> column-major. Use a Map keyed on fuel code to
  // preserve first-seen order (stable across re-renders) and seed every
  // bucket to 0 so empty stacks remain present at the data layer.
  const pivot = new Map<string, Record<string, number | string>>()
  for (const item of data) {
    let row = pivot.get(item.degalai_code)
    if (!row) {
      row = { name: item.degalai_code }
      for (const euro of EURO_ORDER) row[euro] = 0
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
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis dataKey="name" interval={0} tick={{ fontSize: 12 }} />
            <YAxis allowDecimals={false} />
            <Tooltip formatter={formatTooltipValue} />
            {EURO_ORDER.map((euro) => (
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
          {EURO_ORDER.map((euro) => (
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
