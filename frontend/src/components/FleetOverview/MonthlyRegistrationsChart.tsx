// MonthlyRegistrationsChart — full-width trailing-24-month line chart of
// new LT first-registrations (feature-fleet-overview-trends REQ-4).
//
// Renders the `/api/v1/vehicles/stats/registrations-by-month` payload as
// a Recharts `<LineChart>` (one line, 24 monthly points). Card-wrapped
// with `cursor="default"` (charts are non-clickable per CLAUDE.md hard
// rules). X-axis labels formatted as `MMM YYYY` via
// `Intl.DateTimeFormat("en-US", ...)` so 24 months remain legible at
// full-width per ADR-0027.
//
// Theme-token discipline: `system.token.var("colors.ui.primary")` for
// the line stroke; no hex literals; numeric outputs run through
// `Intl.NumberFormat("en-US")` with `style={{ fontVariantNumeric:
// "tabular-nums" }}` per CLAUDE.md (b).

import { Box, Card, Text } from "@chakra-ui/react"
import type { ReactElement } from "react"
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import type { MonthlyRegistrationItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_STROKE = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")
const TOOLTIP_BG = system.token.var("colors.ui.surface")
const TOOLTIP_BORDER = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

// `MMM YYYY` (en-US): `Apr 2024`. Hand-rolled formatter — input is the
// `YYYY-MM` zero-padded string the backend emits, so we parse via
// `Date.UTC(...)` and feed `Intl.DateTimeFormat`. UTC keeps the parse
// timezone-independent; the formatter renders the same MMM YYYY pair
// regardless of the user's local timezone.
const monthLabelFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
})

function formatMonthLabel(yyyyMm: string): string {
  // `2024-02` → `Feb 2024`. Hand-rolled to avoid the `new Date("2024-02")`
  // browser-quirk path (Safari parses without a day differently).
  const [yearStr, monthStr] = yyyyMm.split("-")
  const year = Number(yearStr)
  const month = Number(monthStr)
  if (!Number.isFinite(year) || !Number.isFinite(month)) {
    return yyyyMm
  }
  // Date.UTC takes (year, monthIndex) — monthIndex is 0-based.
  const utcMs = Date.UTC(year, month - 1, 1)
  return monthLabelFormatter.format(new Date(utcMs))
}

const formatYAxisTick = (v: number): string => {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

// ---------------------------------------------------------------------------
// Custom tooltip — `<formatted month> · <count> new registrations`.
// ---------------------------------------------------------------------------

interface TooltipPayloadEntry {
  payload?: { month?: string; count?: number }
}

interface CustomTooltipProps {
  active?: boolean
  payload?: ReadonlyArray<TooltipPayloadEntry>
}

function CustomTooltip(props: CustomTooltipProps): ReactElement | null {
  if (!props.active || !props.payload || props.payload.length === 0) return null
  const first = props.payload[0]
  const monthRaw = first?.payload?.month ?? ""
  const count = first?.payload?.count ?? 0
  const formattedMonth = monthRaw ? formatMonthLabel(monthRaw) : ""
  const formattedCount = numberFormatter.format(count)
  return (
    <Box
      bg={TOOLTIP_BG}
      borderWidth="1px"
      borderColor={TOOLTIP_BORDER}
      borderRadius="md"
      px={3}
      py={2}
      boxShadow="sm"
    >
      <Text fontSize="sm" color="ui.text.primary" style={{ fontVariantNumeric: "tabular-nums" }}>
        {formattedMonth} · {formattedCount} new registrations
      </Text>
    </Box>
  )
}

// ---------------------------------------------------------------------------

interface MonthlyRegistrationsChartProps {
  data: MonthlyRegistrationItem[]
}

export function MonthlyRegistrationsChart({ data }: MonthlyRegistrationsChartProps) {
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-monthly-registrations"
      role="region"
      aria-label="Monthly new registrations (trailing 24 months)"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Monthly new registrations
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={data} margin={{ top: 8, right: 24, left: 8, bottom: 24 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis
              dataKey="month"
              tickFormatter={formatMonthLabel}
              interval="preserveStartEnd"
              tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              allowDecimals={false}
              tickFormatter={formatYAxisTick}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip content={<CustomTooltip />} />
            <Line
              type="monotone"
              dataKey="count"
              stroke={PRIMARY_STROKE}
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
