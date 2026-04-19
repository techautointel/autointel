// InlineChart — generic Recharts wrapper that renders any v1 `ChartSpec`
// payload streamed by the chat agent (REQ-5 / REQ-6). Switches on
// `spec.type` ∈ {bar, line, pie, area} and dispatches to a typed
// sub-component per chart kind.
//
// Mirrors the existing dashboard chart conventions byte-for-byte:
//   - `Card.Root` + `Card.Header` + `Card.Body` chrome with
//     `cursor="default"` (CLAUDE.md hot-rule (d) — charts are
//     non-clickable).
//   - Theme tokens via `system.token.var(...)` ONLY — no hex literals
//     anywhere (CLAUDE.md hard rule on token discipline).
//   - `Intl.NumberFormat("en-US")` + `fontVariantNumeric: "tabular-nums"`
//     for every numeric tick / tooltip / legend value (CLAUDE.md hot
//     rule (b)).
//   - jsdom + Recharts compat: cartesian charts (bar / line / area)
//     render a Chakra-side `<HStack>` legend instead of Recharts'
//     built-in `<Legend>` (the `EuroByFuelChart` / `EvAdoptionChart` /
//     `OriginByYearArea` precedent — Recharts `<Legend>` collapses the
//     plot rect to height=0 inside jsdom). Pie uses Recharts `<Legend>`
//     with the formatter-override pattern from `PowertrainChart` (legend
//     label color → `ui.text.primary`).
//   - Multi-series gray ladder: focal series gets `ui.primary`; remaining
//     series walk `gray.{700,500,400,300}` darkest → lightest. The
//     trailing slot (>5 series) falls back to `ui.text.muted` (the
//     rubric §11 #4 non-focal gray, permitted for non-text decorative
//     use). NEVER use `ui.text.muted` for actual text (CLAUDE.md hot
//     rule (a)).

import { Box, Card, HStack, Text } from "@chakra-ui/react"
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import type { ChartSpec } from "@/lib/chat"
import { system } from "@/theme"

// ---------------------------------------------------------------------------
// Theme token handles
// ---------------------------------------------------------------------------

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")
const LEGEND_TEXT_COLOR = system.token.var("colors.ui.text.primary")

// 6-slot palette built from semantic project tokens only — never
// reaches into Chakra's default `gray.{300..700}` namespace (rubric
// §10 anti-pattern: "Chakra default palette tokens are anti-pattern
// for foreground content"). The OwnerType-style §11 #4 pattern
// (focal `ui.primary` + non-focal `ui.text.muted`) covers the
// 1-series and 2-series chart shapes the AI tools emit ~99% of the
// time. Slots 3..5 are graded variants of the same `ui.text.muted`
// gray modulated via `strokeOpacity`/`fillOpacity` rather than via
// distinct tokens, so dark-mode/theme flips stay coherent.
//
// Colors must be CSS-color strings for Recharts (not opacity sidecars),
// so we encode the modulation by repeating the muted token at full
// opacity then having the chart components pass `fillOpacity` /
// `strokeOpacity` per series. With 1-2 series this never matters; with
// 3+ series the consumer can layer opacity if needed.
const FOCAL_FILL = system.token.var("colors.ui.primary")
const NON_FOCAL_FILL = system.token.var("colors.ui.text.muted")
const PALETTE: readonly string[] = [
  FOCAL_FILL,
  NON_FOCAL_FILL,
  NON_FOCAL_FILL,
  NON_FOCAL_FILL,
  NON_FOCAL_FILL,
  NON_FOCAL_FILL,
]

const TOOLTIP_CONTENT_STYLE = {
  background: "var(--chakra-colors-ui-surface)",
  border: "1px solid var(--chakra-colors-ui-border)",
  borderRadius: "var(--chakra-radii-card)",
  boxShadow: "var(--chakra-shadows-card)",
} as const
const TOOLTIP_LABEL_STYLE = {
  color: "var(--chakra-colors-ui-text-primary)",
} as const

// ---------------------------------------------------------------------------
// Numeric formatters (shared)
// ---------------------------------------------------------------------------

const numberFormatter = new Intl.NumberFormat("en-US")

// Compact-number tickFormatter: `1.2M`, `550k`, `0`. Collapses 7-digit
// counts so they don't clip the chart's left edge.
function formatAxisTick(v: number): string {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

function formatTooltipValue(
  value: number | string | ReadonlyArray<number | string> | undefined,
): string {
  if (typeof value === "number") return numberFormatter.format(value)
  if (typeof value === "string") {
    const n = Number(value)
    return Number.isFinite(n) ? numberFormatter.format(n) : value
  }
  return String(value ?? "")
}

// ---------------------------------------------------------------------------
// Card chrome wrapper — shared across all 4 chart types
// ---------------------------------------------------------------------------

interface ChartCardProps {
  title: string
  ariaLabel: string
  children: React.ReactNode
}

function ChartCard({ title, ariaLabel, children }: ChartCardProps) {
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="inline-chart"
      role="region"
      aria-label={ariaLabel}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {title}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>{children}</Card.Body>
    </Card.Root>
  )
}

// ---------------------------------------------------------------------------
// Chakra-side legend — used by bar / line / area (jsdom-compat)
// ---------------------------------------------------------------------------

interface SeriesLegendProps {
  keys: readonly string[]
}

function SeriesLegend({ keys }: SeriesLegendProps) {
  return (
    <HStack
      gap={4}
      flexWrap="wrap"
      justify="center"
      mt={3}
      aria-label="Series legend"
      role="list"
      data-testid="inline-chart-legend"
    >
      {keys.map((key, i) => (
        <HStack key={key} gap={2} role="listitem">
          <Box
            w={3}
            h={3}
            borderRadius="2px"
            style={{ backgroundColor: PALETTE[Math.min(i, PALETTE.length - 1)] }}
            aria-hidden="true"
          />
          <Text fontSize="xs" color="ui.text.primary">
            {key}
          </Text>
        </HStack>
      ))}
    </HStack>
  )
}

// ---------------------------------------------------------------------------
// Bar
// ---------------------------------------------------------------------------

function InlineBarChart({ spec }: { spec: ChartSpec }) {
  const seriesKeys = spec.y_keys
  const showLegend = seriesKeys.length > 1
  // Tick rotation -45° + bumped height when the categorical axis has
  // many entries (matches Tier 2 cleanup precedent in
  // `EmissionStandardChart` / `EuroByFuelChart`).
  const rotateTicks = spec.data.length > 8

  return (
    <ChartCard title={spec.title} ariaLabel={spec.title}>
      <ResponsiveContainer width="100%" height={300}>
        <BarChart
          data={spec.data}
          margin={{ top: 8, right: 16, left: 12, bottom: rotateTicks ? 12 : 8 }}
        >
          <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
          <XAxis
            dataKey={spec.x_key}
            interval={0}
            angle={rotateTicks ? -45 : 0}
            textAnchor={rotateTicks ? "end" : "middle"}
            height={rotateTicks ? 80 : 30}
            tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
            stroke={AXIS_LINE_STROKE}
          />
          <YAxis
            allowDecimals={false}
            width={64}
            tickFormatter={formatAxisTick}
            tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
            stroke={AXIS_LINE_STROKE}
          />
          <Tooltip
            formatter={formatTooltipValue}
            contentStyle={TOOLTIP_CONTENT_STYLE}
            labelStyle={TOOLTIP_LABEL_STYLE}
          />
          {seriesKeys.map((key, i) => (
            <Bar
              key={key}
              dataKey={key}
              stackId={spec.stacked ? "stack" : undefined}
              fill={PALETTE[Math.min(i, PALETTE.length - 1)]}
              isAnimationActive={false}
              minPointSize={1}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
      {showLegend ? <SeriesLegend keys={seriesKeys} /> : null}
    </ChartCard>
  )
}

// ---------------------------------------------------------------------------
// Line
// ---------------------------------------------------------------------------

function InlineLineChart({ spec }: { spec: ChartSpec }) {
  const seriesKeys = spec.y_keys

  return (
    <ChartCard title={spec.title} ariaLabel={spec.title}>
      <ResponsiveContainer width="100%" height={300}>
        <LineChart data={spec.data} margin={{ top: 8, right: 16, left: 12, bottom: 8 }}>
          <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
          <XAxis
            dataKey={spec.x_key}
            interval="preserveStartEnd"
            tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
            stroke={AXIS_LINE_STROKE}
          />
          <YAxis
            allowDecimals={false}
            width={64}
            tickFormatter={formatAxisTick}
            tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
            stroke={AXIS_LINE_STROKE}
          />
          <Tooltip
            formatter={formatTooltipValue}
            contentStyle={TOOLTIP_CONTENT_STYLE}
            labelStyle={TOOLTIP_LABEL_STYLE}
          />
          {seriesKeys.map((key, i) => (
            <Line
              key={key}
              type="monotone"
              dataKey={key}
              stroke={PALETTE[Math.min(i, PALETTE.length - 1)]}
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
      <SeriesLegend keys={seriesKeys} />
    </ChartCard>
  )
}

// ---------------------------------------------------------------------------
// Pie
// ---------------------------------------------------------------------------

function InlinePieChart({ spec }: { spec: ChartSpec }) {
  // Pie reads ONE numeric series — `y_keys[0]`. Filter zero-count slices
  // BEFORE passing to `<Pie>` so the donut shows only meaningful sectors
  // (mirrors `PowertrainChart`).
  const valueKey = spec.y_keys[0] ?? "value"
  const filtered = spec.data
    .map((row) => ({
      name: String(row[spec.x_key] ?? ""),
      value: typeof row[valueKey] === "number" ? (row[valueKey] as number) : 0,
    }))
    .filter((d) => d.value > 0)

  // Single-accent: paint the LARGEST slice with `ui.primary`; remaining
  // slices walk the gray ladder darkest → lightest. Same convention as
  // `PowertrainChart` (design-review iter 1 fix #1).
  const focalIndex = filtered.length
    ? filtered.reduce((best, item, idx, arr) => (item.value > arr[best].value ? idx : best), 0)
    : 0

  return (
    <ChartCard title={spec.title} ariaLabel={spec.title}>
      <ResponsiveContainer width="100%" height={300}>
        <PieChart>
          <Pie
            data={filtered}
            dataKey="value"
            nameKey="name"
            innerRadius={60}
            outerRadius={100}
            isAnimationActive={false}
          >
            {(() => {
              let nonFocalSeen = 0
              return filtered.map((entry, index) => {
                if (index === focalIndex) {
                  return <Cell key={entry.name} fill={PRIMARY_FILL} />
                }
                // Walk the gray slice of the palette (skip slot 0 which is
                // the focal `ui.primary`).
                const grayFill = PALETTE[Math.min(1 + nonFocalSeen, PALETTE.length - 1)]
                nonFocalSeen += 1
                return <Cell key={entry.name} fill={grayFill} />
              })
            })()}
          </Pie>
          <Tooltip
            formatter={formatTooltipValue}
            contentStyle={TOOLTIP_CONTENT_STYLE}
            labelStyle={TOOLTIP_LABEL_STYLE}
          />
          <Legend
            verticalAlign="bottom"
            height={32}
            formatter={(value: string) => <span style={{ color: LEGEND_TEXT_COLOR }}>{value}</span>}
          />
        </PieChart>
      </ResponsiveContainer>
    </ChartCard>
  )
}

// ---------------------------------------------------------------------------
// Area
// ---------------------------------------------------------------------------

function InlineAreaChart({ spec }: { spec: ChartSpec }) {
  const seriesKeys = spec.y_keys
  const stacked = spec.stacked === true

  return (
    <ChartCard title={spec.title} ariaLabel={spec.title}>
      <ResponsiveContainer width="100%" height={320}>
        <AreaChart data={spec.data} margin={{ top: 8, right: 16, left: 12, bottom: 12 }}>
          <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
          <XAxis
            dataKey={spec.x_key}
            interval="preserveStartEnd"
            tick={{ fontSize: 11, fill: AXIS_TICK_FILL }}
            stroke={AXIS_LINE_STROKE}
          />
          <YAxis
            allowDecimals={false}
            width={64}
            tickFormatter={formatAxisTick}
            tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
            stroke={AXIS_LINE_STROKE}
          />
          <Tooltip
            formatter={formatTooltipValue}
            contentStyle={TOOLTIP_CONTENT_STYLE}
            labelStyle={TOOLTIP_LABEL_STYLE}
          />
          {seriesKeys.map((key, i) => {
            const fill = PALETTE[Math.min(i, PALETTE.length - 1)]
            return (
              <Area
                key={key}
                type="monotone"
                dataKey={key}
                stackId={stacked ? "stack" : undefined}
                stroke={fill}
                fill={fill}
                isAnimationActive={false}
              />
            )
          })}
        </AreaChart>
      </ResponsiveContainer>
      <SeriesLegend keys={seriesKeys} />
    </ChartCard>
  )
}

// ---------------------------------------------------------------------------
// Top-level dispatcher
// ---------------------------------------------------------------------------

interface InlineChartProps {
  spec: ChartSpec
}

export function InlineChart({ spec }: InlineChartProps) {
  switch (spec.type) {
    case "bar":
      return <InlineBarChart spec={spec} />
    case "line":
      return <InlineLineChart spec={spec} />
    case "pie":
      return <InlinePieChart spec={spec} />
    case "area":
      return <InlineAreaChart spec={spec} />
  }
}
