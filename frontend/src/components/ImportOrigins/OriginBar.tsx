// OriginBar — top-15 origins + Other + Unknown rank bar chart (REQ-1).
//
// Renders `StatsByOrigin.items` as a Recharts `<BarChart>`. The backend
// emits up to 15 real ISO-3 codes sorted by count desc, optionally
// followed by an `Other` rollup (everything past the top-15) and a
// trailing `Unknown` bucket (NULL/empty `KILMES_SALIS`). The chart MUST
// preserve insertion order — do NOT sort by count.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` with `cursor="default"`.
//   - Bar fill + grid stroke come from `system.token.var(...)` — NO hex
//     literals.
//   - Numeric tick formatter uses compact `k` / `M` suffixes; Tooltip
//     values use `Intl.NumberFormat("en-US")` for thousands separators.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsByOrigin } from "@/lib/importOrigins"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

// Chart-tooltip chrome — styled to match the project Card chrome
// instead of leaving Recharts' default white-card-with-1px-grey-border
// (cleanup pass — design-review iter 1 fix #8 / rubric §10 #5).
const TOOLTIP_CONTENT_STYLE = {
  background: "var(--chakra-colors-ui-surface)",
  border: "1px solid var(--chakra-colors-ui-border)",
  borderRadius: "var(--chakra-radii-card)",
  boxShadow: "var(--chakra-shadows-card)",
} as const
const TOOLTIP_LABEL_STYLE = {
  color: "var(--chakra-colors-ui-text-primary)",
} as const

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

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

interface OriginBarProps {
  data: StatsByOrigin
}

export function OriginBar({ data }: OriginBarProps) {
  const chartData = data.items.map((item) => ({
    name: item.kilmes_salis_code,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="origin-bar"
      role="region"
      aria-label="Top origin countries"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Top origin countries
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 12 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            {/*
              Cleanup pass — design-review iter 1 fix #6: rotate axis
              ticks -45° + bump XAxis height so the 17 categorical
              labels (15 origins + Other + Unknown) stop overlapping
              when the card is rendered in a half-card grid slot.
            */}
            <XAxis
              dataKey="name"
              interval={0}
              angle={-45}
              textAnchor="end"
              height={60}
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              tickFormatter={formatTick}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip
              formatter={formatTooltipValue}
              contentStyle={TOOLTIP_CONTENT_STYLE}
              labelStyle={TOOLTIP_LABEL_STYLE}
            />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
