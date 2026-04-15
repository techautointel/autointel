// RegionBar — per-region count bar chart (REQ-9 left column).
//
// Two layout modes driven by the `granularity` prop:
//   - "county": vertical `<BarChart>` (Recharts default layout). 10 bars
//     fit naturally on a desktop card.
//   - "municipality": horizontal `<BarChart>` (`layout="vertical"` puts the
//     categorical axis on the Y-axis = horizontal bars) inside a
//     scrollable container (`max-height: 600px; overflow-y: auto`) so the
//     60 LT municipalities fit. The scroll container carries a stable
//     `data-testid="region-bar-scroll"` for the unit test + REQ-15
//     integration test.
//
// Bar click invokes `onRegionSelect(region_code)` so the route can drive
// the drill-down loop (REQ-12 / REQ-15 wiring lands in T13/T15). Recharts
// surfaces `<Bar onClick>` whose payload's `region_code` field carries
// the bucket — we wired the source data with `region_code` as a property
// on each row so the click handler can read it back without a stable
// index lookup.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` wrappers with `cursor="default"` (charts
//     are non-clickable per CLAUDE.md hot-rule (d); the click handler
//     attaches to `<Bar>`, not the surrounding card).
//   - Chart chrome colors come from theme tokens via `system.token.var(...)`
//     — NO hex literals.
//   - `AXIS_TICK_FILL` + `AXIS_LINE_STROKE` hoisted per-file (no shared
//     `_chartTokens.ts` helper — prior precedent: BrandsChart, etc.).

import { Box, Card } from "@chakra-ui/react"
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import { isRealRegion } from "@/lib/regional"
import type { Granularity, StatsRegionalByRegion } from "@/lib/regional"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const ACCENT_FILL = system.token.var("colors.ui.accent")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

const numberFormatter = new Intl.NumberFormat("en-US")

const formatNumericTick = (v: number): string => {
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

interface BarRow {
  region_code: string
  name: string
  value: number
}

interface RegionBarProps {
  data: StatsRegionalByRegion
  granularity: Granularity
  selectedRegion: string | undefined
  onRegionSelect: (regionCode: string) => void
}

// Estimated row-height for the horizontal-layout municipality view —
// each bar gets ~28px of vertical space so all 60 LT municipalities have
// a readable bar without overlapping y-axis labels. Total chart height
// is `n * ROW_HEIGHT_PX` so the scroll container becomes active when the
// chart exceeds 600px (any list of >21 buckets).
const ROW_HEIGHT_PX = 28
const HORIZONTAL_MIN_HEIGHT_PX = 320
const SCROLL_MAX_HEIGHT_PX = 600

export function RegionBar({ data, granularity, selectedRegion, onRegionSelect }: RegionBarProps) {
  // Drop publisher-junk codes + the Unknown rollup before charting
  // (rubric §11 #10 / design-review iter 1 fix #1). The backend still
  // returns them faithfully — this is a presentation-layer call.
  const chartData: BarRow[] = data.items
    .filter((item) => isRealRegion(item.region_code))
    .map((item) => ({
      region_code: item.region_code,
      name: item.region_description_en ?? item.region_code,
      value: item.count,
    }))

  // Recharts `<Bar onClick>` provides a payload object whose properties
  // mirror the row in `chartData`. We pull `region_code` back out and
  // forward it to `onRegionSelect` — same value we'd hand the URL state.
  const handleBarClick = (clickPayload: { payload?: BarRow } | undefined) => {
    const code = clickPayload?.payload?.region_code
    if (code !== undefined) onRegionSelect(code)
  }

  if (granularity === "municipality") {
    // Horizontal-bar layout. The chart's natural height grows with item
    // count; we wrap it in a scroll container so the card itself caps at
    // 600px while the chart can extend below.
    const chartHeight = Math.max(HORIZONTAL_MIN_HEIGHT_PX, chartData.length * ROW_HEIGHT_PX)
    return (
      <Card.Root
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.border"
        borderRadius="card"
        cursor="default"
        data-testid="widget-region-bar"
        role="region"
        aria-label="Vehicle distribution by municipality"
      >
        <Card.Header>
          <Card.Title as="h2" fontSize="md" color="ui.text.primary">
            Vehicles by municipality
          </Card.Title>
        </Card.Header>
        <Card.Body p={4}>
          <Box
            data-testid="region-bar-scroll"
            style={{ maxHeight: `${SCROLL_MAX_HEIGHT_PX}px`, overflowY: "auto" }}
          >
            <ResponsiveContainer width="100%" height={chartHeight}>
              <BarChart
                data={chartData}
                layout="vertical"
                margin={{ top: 8, right: 16, left: 16, bottom: 12 }}
              >
                <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
                <XAxis
                  type="number"
                  allowDecimals={false}
                  tickFormatter={formatNumericTick}
                  tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
                  stroke={AXIS_LINE_STROKE}
                />
                <YAxis
                  type="category"
                  dataKey="name"
                  interval={0}
                  width={160}
                  tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
                  stroke={AXIS_LINE_STROKE}
                />
                <Tooltip formatter={formatTooltipValue} />
                <Bar
                  dataKey="value"
                  isAnimationActive={false}
                  minPointSize={1}
                  onClick={handleBarClick}
                  cursor="pointer"
                >
                  {chartData.map((row, idx) => (
                    <Cell
                      key={`cell-${idx}`}
                      fill={row.region_code === selectedRegion ? ACCENT_FILL : PRIMARY_FILL}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </Box>
        </Card.Body>
      </Card.Root>
    )
  }

  // Vertical-bar layout for `granularity === "county"`. 10 LT counties
  // fit naturally inside a 300px-tall card.
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-region-bar"
      role="region"
      aria-label="Vehicle distribution by county"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Vehicles by county
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 12, bottom: 8 }}>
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
              tickFormatter={formatNumericTick}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip formatter={formatTooltipValue} />
            <Bar
              dataKey="value"
              isAnimationActive={false}
              minPointSize={1}
              onClick={handleBarClick}
              cursor="pointer"
            >
              {chartData.map((row, idx) => (
                <Cell
                  key={`cell-${idx}`}
                  fill={row.region_code === selectedRegion ? ACCENT_FILL : PRIMARY_FILL}
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
