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

import { Card } from "@chakra-ui/react"
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"

import type { BlocBreakdownItem, StatsOriginBlocBreakdown } from "@/lib/importOrigins"
import { system } from "@/theme"

// One token per bloc — picked from the curated `ui.*` palette so the
// donut keeps a deterministic, theme-driven 4-tone identity. `Unknown`
// uses `ui.text.secondary` (a low-emphasis slate) so it reads as the
// "missing data" bucket without dropping below AA contrast.
const FILL_BY_BLOC: Record<BlocBreakdownItem["bloc"], string> = {
  Domestic: system.token.var("colors.ui.primary"),
  EU: system.token.var("colors.ui.secondary"),
  "Non-EU": system.token.var("colors.ui.warning"),
  Unknown: system.token.var("colors.ui.text.secondary"),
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
        <ResponsiveContainer width="100%" height={300}>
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
            <Tooltip formatter={formatTooltipValue} />
            <Legend verticalAlign="bottom" height={32} />
          </PieChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
