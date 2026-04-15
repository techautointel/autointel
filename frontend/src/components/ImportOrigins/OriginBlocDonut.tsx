// OriginBlocDonut — fixed 4-bucket donut breakdown (REQ-6).
//
// Renders `StatsOriginBlocBreakdown.items` as a 4-slice `<PieChart>` in
// the FIXED insertion order `Domestic` -> `EU` -> `Non-EU` -> `Unknown`.
// The backend ALWAYS emits exactly 4 entries in that order (zero-count
// buckets included) so the chart preserves insertion order verbatim — do
// NOT sort. Slice labels are byte-exact (asserted by the unit test) and
// surface via the `<Legend>` below the pie, mirroring the
// `UrbanRuralDonut` precedent.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` wrappers with `cursor="default"`.
//   - Slice fills come from theme tokens via `system.token.var(...)` —
//     NO hex literals.

import { Box, Card, HStack, Text, VStack } from "@chakra-ui/react"
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"

import type { BlocBreakdownItem, StatsOriginBlocBreakdown } from "@/lib/importOrigins"
import { system } from "@/theme"

// One token per bloc — picked from the curated `ui.*` palette so the
// donut keeps a deterministic, theme-driven 4-tone identity. `Unknown`
// uses `ui.text.muted` (the rubric §11 #4 non-focal gray, permitted
// for non-text decorative use) so it reads as the "missing data"
// bucket without competing with the named blocs.
const FILL_BY_BLOC: Record<BlocBreakdownItem["bloc"], string> = {
  Domestic: system.token.var("colors.ui.primary"),
  EU: system.token.var("colors.ui.secondary"),
  "Non-EU": system.token.var("colors.gray.500"),
  Unknown: system.token.var("colors.ui.text.muted"),
}

const TOOLTIP_CONTENT_STYLE = {
  background: "var(--chakra-colors-ui-surface)",
  border: "1px solid var(--chakra-colors-ui-border)",
  borderRadius: "var(--chakra-radii-card)",
  boxShadow: "var(--chakra-shadows-card)",
} as const
const TOOLTIP_LABEL_STYLE = {
  color: "var(--chakra-colors-ui-text-primary)",
} as const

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

interface OriginBlocDonutProps {
  data: StatsOriginBlocBreakdown
}

export function OriginBlocDonut({ data }: OriginBlocDonutProps) {
  // Preserve insertion order verbatim — the backend already emits the
  // 4 buckets in the fixed Domestic / EU / Non-EU / Unknown sequence.
  const chartData = data.items.map((item) => ({
    name: item.bloc,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="origin-bloc-donut"
      role="region"
      aria-label="Origin bloc breakdown"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Origin bloc breakdown
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <VStack align="stretch" gap={3}>
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie
                data={chartData}
                dataKey="value"
                nameKey="name"
                outerRadius={90}
                innerRadius={50}
                isAnimationActive={false}
              >
                {chartData.map((entry) => (
                  <Cell
                    key={entry.name}
                    fill={FILL_BY_BLOC[entry.name as BlocBreakdownItem["bloc"]]}
                  />
                ))}
              </Pie>
              <Tooltip
                formatter={formatTooltipValue}
                contentStyle={TOOLTIP_CONTENT_STYLE}
                labelStyle={TOOLTIP_LABEL_STYLE}
              />
            </PieChart>
          </ResponsiveContainer>
          {/* Chakra-side legend showing per-bloc counts inline so the
           * user gets the breakdown at-a-glance instead of having to
           * hover (cleanup pass — design-review iter 1 fix #7). */}
          <HStack gap={4} flexWrap="wrap" justify="center" aria-label="Bloc legend" role="list">
            {chartData.map((entry) => (
              <HStack key={entry.name} gap={2} role="listitem">
                <Box
                  w={3}
                  h={3}
                  borderRadius="2px"
                  style={{
                    backgroundColor: FILL_BY_BLOC[entry.name as BlocBreakdownItem["bloc"]],
                  }}
                  aria-hidden="true"
                />
                <Text fontSize="xs" color="ui.text.primary">
                  {entry.name}
                </Text>
                <Text
                  fontSize="xs"
                  color="ui.text.secondary"
                  style={{ fontVariantNumeric: "tabular-nums" }}
                >
                  {numberFormatter.format(entry.value)}
                </Text>
              </HStack>
            ))}
          </HStack>
        </VStack>
      </Card.Body>
    </Card.Root>
  )
}
