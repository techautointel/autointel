// AvgMileageByAgeLine — line chart of average mileage (`avg_rida_km`) per
// age bucket (REQ-6). Backend emits 7 items in the FIXED `AGE_BUCKETS_ORDER`
// sequence, including zero-count buckets (`avg_rida_km=null`). The chart
// MUST preserve insertion order — do NOT sort.

import { Card } from "@chakra-ui/react"
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import type { StatsAvgMileageByAge } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_STROKE = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

const formatYAxisTick = (v: number): string => {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

const formatTooltipValue = (
  value: number | string | ReadonlyArray<number | string> | undefined,
): string => {
  if (typeof value === "number") return `${numberFormatter.format(Math.round(value))} km`
  if (typeof value === "string") {
    const n = Number(value)
    return Number.isFinite(n) ? `${numberFormatter.format(Math.round(n))} km` : value
  }
  return String(value ?? "")
}

interface AvgMileageByAgeLineProps {
  data: StatsAvgMileageByAge
}

export function AvgMileageByAgeLine({ data }: AvgMileageByAgeLineProps) {
  // Backend mandates `AGE_BUCKETS_ORDER` insertion (REQ-6). Preserve it.
  // `avg_rida_km` is `null` for zero-count buckets — Recharts' `<Line>`
  // honours `null` as a missing-point gap (per its `connectNulls=false`
  // default).
  const chartData = data.items.map((item) => ({
    name: item.age_bucket,
    value: item.avg_rida_km,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="avg-mileage-line"
      role="region"
      aria-label="Average mileage by age bucket"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Average mileage by age
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 8 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis
              dataKey="name"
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
              dataKey="value"
              stroke={PRIMARY_STROKE}
              strokeWidth={2}
              dot
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
