// AvgAgeByOriginBar — top-10 origins by row count with mean fleet age
// per origin (REQ-5).
//
// Renders `StatsAvgAgeByOrigin.items` as a single-series Recharts
// `<BarChart>` plotting `avg_age_years` against `kilmes_salis_code`.
// Backend emits ≤10 origin rows sorted by `count` desc, with NULL/empty
// `KILMES_SALIS` excluded entirely. `avg_age_years` may be `null` when
// every contributing row has a missing age — those bars render as
// missing-value gaps.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` with `cursor="default"`.
//   - Bar fill from `system.token.var("colors.ui.primary")` — NO hex
//     literals.
//   - Tooltip values use `Intl.NumberFormat("en-US")` and a `years`
//     suffix.

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { StatsAvgAgeByOrigin } from "@/lib/importOrigins"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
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

const numberFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 })

const formatTooltipValue = (
  value: number | string | ReadonlyArray<number | string> | undefined,
): string => {
  if (typeof value === "number") return `${numberFormatter.format(value)} years`
  if (typeof value === "string") {
    const n = Number(value)
    return Number.isFinite(n) ? `${numberFormatter.format(n)} years` : value
  }
  return String(value ?? "")
}

interface AvgAgeByOriginBarProps {
  data: StatsAvgAgeByOrigin
}

export function AvgAgeByOriginBar({ data }: AvgAgeByOriginBarProps) {
  // Single `.map(...)` flattens to the {name, value} shape Recharts wants;
  // `null` `avg_age_years` is forwarded verbatim and Recharts honours it
  // as a missing point.
  const chartData = data.items.map((item) => ({
    name: item.kilmes_salis_code,
    value: item.avg_age_years,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="avg-age-by-origin-bar"
      role="region"
      aria-label="Average vehicle age by origin"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Average age by origin
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 12 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            {/*
              Cleanup pass — design-review iter 1 fix #6: rotate -45°
              + height bump so the 10 ISO-3 origin codes don't
              overlap when rendered in a half-card grid slot.
            */}
            <XAxis
              dataKey="name"
              interval={0}
              angle={-45}
              textAnchor="end"
              height={56}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              width={56}
              label={{
                value: "years",
                angle: -90,
                position: "insideLeft",
                style: { textAnchor: "middle", fontSize: 11, fill: AXIS_TICK_FILL },
              }}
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
