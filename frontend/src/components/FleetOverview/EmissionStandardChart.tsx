// EmissionStandardChart — bar chart of the 8 fixed Euro-level emission
// buckets (`tersalu_lygis`).
//
// Spec acceptance: render the FIXED 8-bucket order
// `["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5", "Euro 6", "Other",
// "Unknown"]`. The backend (`stats_by_emission_standard`) already returns
// the items in this order — including zero-count buckets — so the chart
// MUST preserve insertion order (do NOT re-sort by count).
//
// Mirrors AgeChart's skeleton (Card.Root + ResponsiveContainer + BarChart
// with `<XAxis dataKey="name" interval={0}>` so all 8 labels render even
// on narrow screens).

import { Card } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { EmissionStandardStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

const numberFormatter = new Intl.NumberFormat("en-US")

// Recharts' Tooltip `formatter` is typed as `(value: ValueType | undefined, …)`
// where `ValueType = number | string | ReadonlyArray<number | string>`. The
// chart only emits integer counts, so coerce-and-format defensively for the
// (un-reached at runtime) string / array branches.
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

interface EmissionStandardChartProps {
  data: EmissionStandardStatItem[]
}

export function EmissionStandardChart({ data }: EmissionStandardChartProps) {
  // Preserve insertion order from the backend — `stats_by_emission_standard`
  // mandates the fixed 8-bucket order including zero-count entries. No
  // client-side sort.
  const chartData = data.map((item) => ({
    name: item.emission_standard,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-emission-standard"
      role="region"
      aria-label="Vehicle emission-standard distribution"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Emission standards
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            {/*
              X-axis labels rotated -30° (design-review iteration 1 fix #4)
              so the 8 fixed Euro-level labels don't collide at the lg-2-col
              card width (~534px). `height={50}` reserves room for the
              rotated text below the axis line so the rotated labels don't
              clip the card border. `textAnchor="end"` anchors the rotated
              text at its right end (visually flush under each tick).
            */}
            <XAxis
              dataKey="name"
              interval={0}
              angle={-30}
              textAnchor="end"
              height={50}
              tick={{ fontSize: 12 }}
            />
            {/*
              `allowDecimals={false}` (design-review iteration 1 fix #3)
              forces integer-only ticks — vehicle counts are always whole
              numbers; without this, small fixtures render fractional ticks
              like `0, 0.75, 1.5, 2.25, 3`.
            */}
            <YAxis allowDecimals={false} tickFormatter={formatTick} />
            <Tooltip formatter={formatTooltipValue} />
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} minPointSize={1} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
