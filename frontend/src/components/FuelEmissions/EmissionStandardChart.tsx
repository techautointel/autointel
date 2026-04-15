// EmissionStandardChart (FuelEmissions widget #3 — REQ-11).
//
// Per spec REQ-11: this widget MUST consume the sibling-owned
// `/api/v1/vehicles/stats/by-emission-standard` endpoint via the shared
// `dashboardStatsByEmissionStandardQueryOptions` factory imported from
// `@/lib/dashboard`. NO new fetcher, NO new query-options factory may be
// introduced under `components/FuelEmissions/` — the unit test grep-checks
// for any literal `fetch(.*by-emission-standard)` under this folder and
// fails the gate if a duplicate is introduced.
//
// The component takes NO data prop — it self-fetches via `useQuery` so the
// route shell (T09) can simply mount it without prop-drilling. The retry
// button on the route still works because the cache key starts with
// `dashboardStatsQueryKeyPrefix` (sibling-owned factory honours that
// invariant).

import { Card } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import { dashboardStatsByEmissionStandardQueryOptions } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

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

export function EmissionStandardChart() {
  const { data } = useQuery(dashboardStatsByEmissionStandardQueryOptions())

  // Preserve the backend-fixed 8-bucket sibling order
  // (`Euro 1`..`Euro 6`, `Other`, `Unknown`) — including zero-count
  // buckets — so the chart renders 8 stable bars on every snapshot.
  const chartData = (data?.items ?? []).map((item) => ({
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
      aria-label="Emission standard distribution"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Emission standard distribution
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 8 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            {/*
              Cleanup-pass: bump rotation from -30° to -45° + height
              from 50 to 64 so "Other" and "Unknown" no longer overlap
              by ~10px at lg-2 column width. The 8 frozen Euro labels
              are the longest of any chart in this dashboard ("Unknown"
              + 7 char "Other" + Euro 1..6) and the steeper angle gives
              each tick a wider horizontal slot before the next collides.
            */}
            <XAxis
              dataKey="name"
              interval={0}
              angle={-45}
              textAnchor="end"
              height={64}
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
            <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} minPointSize={1} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
