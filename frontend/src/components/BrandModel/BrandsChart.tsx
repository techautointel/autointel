// BrandsChart — horizontal bar chart of top brands (REQ-3 + REQ-12 widget #1
// of the Brand & Model dashboard chart grid).
//
// Spec: render the `StatsTopBrands` payload as a horizontal `<BarChart>` (per
// REQ-12 acceptance — "horizontal bars for top-brands"). `<BarChart
// layout="vertical">` puts the categorical axis on the Y-axis (the visual
// "horizontal bars" orientation in Recharts).
//
// `Other` bucket: the backend caps the response at 21 entries — top-20 + an
// optional `Other` rollup row. When present, the `Other` bar gets a greyer
// fill (`ui.text.muted` token; Tdesign-1 Fix 4 swap from `gray.400`) and the
// tooltip shows `Other ({n} vehicles combined)` so users can see how many
// vehicles were rolled up. The tooltip pattern is hoisted as
// `OTHER_TOOLTIP_PATTERN` — a frozen const — so the integration / e2e tests
// can assert byte-exact equality (per spec § Frozen UI strings).
//
// Tdesign-1 Fix 6 — pragmatic semantics: the backend `/stats/top-brands`
// payload only carries `{brand, count}` for the Other row (no
// distinct-cardinality field). The frozen `OTHER_TOOLTIP_PATTERN` therefore
// uses `vehicles combined` rather than the spec's earlier `values combined`
// — be honest about what `n` is. All numeric outputs in the tooltip pass
// through `Intl.NumberFormat("en-US")` so 4-digit+ counts get thousands
// separators (rubric §11 #3).
//
// Token discipline (CLAUDE.md hard rules):
//   - `Card.Root` + `Card.Body` wrappers with `cursor="default"` (charts
//     are non-clickable per CLAUDE.md hot-rule (d)).
//   - Chart chrome colors come from theme tokens via `system.token.var(...)`
//     — NO hex literals.
//   - `AXIS_TICK_FILL` + `AXIS_LINE_STROKE` are hoisted per-file (no shared
//     `_chartTokens.ts` helper — the dashboard-fuel-emissions Tdesign-1
//     retrospectively flagged that as out-of-boundary; we duplicate per
//     CLAUDE.md / user-task instruction).

import { Box, Card, Text } from "@chakra-ui/react"
import type { ReactElement } from "react"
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

import type { StatsTopBrands } from "@/lib/brand-model"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
// Tdesign-1 Fix 4 — swap from default-palette `gray.400` to the project's
// `ui.text.muted` token. CLAUDE.md hard rule: only `ui.*` namespace tokens
// for foreground content. `ui.text.muted`'s "decorative-only" caveat
// applies to text usage; here it's a bar fill (non-text decorative element).
const OTHER_FILL = system.token.var("colors.ui.text.muted")
const BORDER_STROKE = system.token.var("colors.ui.border")
const AXIS_TICK_FILL = system.token.var("colors.ui.text.secondary")
const AXIS_LINE_STROKE = system.token.var("colors.ui.border")

// Frozen tooltip-string pattern for the rolled-up `Other` bucket. Tdesign-1
// Fix 6 amends the spec text: backend returns vehicle `count` for the Other
// row (no distinct-cardinality field), so the parenthetical reads
// `N vehicles combined` — honest about what `n` is. `n` is run through
// `Intl.NumberFormat("en-US")` so 4-digit+ values get thousands separators.
//
// EXPORTED so the unit test (`BrandsChart.test.tsx`) can assert byte-exact
// against the frozen string (knip considers test files entries — see
// `frontend/knip.config.ts` `entry: ["src/**/*.test.{ts,tsx}", ...]`).
const numberFormatter = new Intl.NumberFormat("en-US")

export const OTHER_TOOLTIP_PATTERN = (n: number): string =>
  `Other (${numberFormatter.format(n)} vehicles combined)`
const OTHER_LABEL = "Other"

// Compact-number tickFormatter: `1.2M`, `550k`, `0`. Collapses 7-digit
// counts so they don't clip the card's left edge at lg-2 column width
// (rubric §2 / §6 #1). Vertical-layout chart applies this to the numeric
// X-axis (the chart's value axis).
const formatYAxisTick = (v: number): string => {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

// Tdesign-1 Fix 6 — custom Recharts `<Tooltip content={...}>` renderer that
// avoids the default tooltip's `name : value` stutter (which produced
// `AUDIAUDI : 182,737` for category="AUDI" + dataKey-name="AUDI"). Renders a
// single line: for the Other bar `Other (N vehicles combined): N`; for any
// other bar `<brand>: <Intl-formatted count>`.
interface CustomTooltipPayload {
  payload?: { name?: string; value?: number }
}
interface CustomTooltipProps {
  active?: boolean
  payload?: ReadonlyArray<CustomTooltipPayload>
}

const TOOLTIP_BG = system.token.var("colors.ui.surface")
const TOOLTIP_BORDER = system.token.var("colors.ui.border")

function CustomTooltip(props: CustomTooltipProps): ReactElement | null {
  if (!props.active || !props.payload || props.payload.length === 0) return null
  const first = props.payload[0]
  const name = first?.payload?.name ?? ""
  const value = first?.payload?.value ?? 0
  const formatted = numberFormatter.format(value)
  const label = name === OTHER_LABEL ? OTHER_TOOLTIP_PATTERN(value) : name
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
        {label}: {formatted}
      </Text>
    </Box>
  )
}
// Reference TOOLTIP_* / TOOLTIP_BG to keep them counted as used by knip even
// when the function is inlined further. (No-op in runtime.)
void TOOLTIP_BG
void TOOLTIP_BORDER

interface BrandsChartProps {
  data: StatsTopBrands
}

export function BrandsChart({ data }: BrandsChartProps) {
  const chartData = data.items.map((item) => ({
    name: item.brand,
    value: item.count,
  }))

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-top-brands"
      role="region"
      aria-label="Top brands"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Top brands
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={520}>
          <BarChart
            data={chartData}
            layout="vertical"
            margin={{ top: 8, right: 16, left: 16, bottom: 12 }}
          >
            <CartesianGrid horizontal={false} vertical stroke={BORDER_STROKE} />
            <XAxis
              type="number"
              allowDecimals={false}
              tickFormatter={formatYAxisTick}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <YAxis
              type="category"
              dataKey="name"
              interval={0}
              width={120}
              tick={{ fontSize: 12, fill: AXIS_TICK_FILL }}
              stroke={AXIS_LINE_STROKE}
            />
            <Tooltip content={<CustomTooltip />} />
            {/*
              Cleanup-pass: cap `barSize` so a single-category filtered
              view (e.g. `?brand=BMW` → one row) doesn't render as a
              giant card-height blue rectangle. Recharts allocates equal
              vertical space per category, so without a cap the bar
              spans 100% of the card. 28 px matches the visual rhythm of
              the multi-category state (where the implicit per-row
              height with ~10 visible categories is in this range).
            */}
            <Bar dataKey="value" isAnimationActive={false} minPointSize={1} barSize={28}>
              {chartData.map((row, idx) => (
                <Cell
                  key={`cell-${idx}`}
                  fill={row.name === OTHER_LABEL ? OTHER_FILL : PRIMARY_FILL}
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
