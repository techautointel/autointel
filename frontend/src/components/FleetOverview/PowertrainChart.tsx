// PowertrainChart — donut chart of the 4 fixed powertrain buckets
// (`BEV`, `Hybrid`, `ICE`, `Unknown`) derived from the boolean +
// lookup-table fields (`ELEKTRINE_TP`, `HIBRIDINES_TP_KATEGORIJA`,
// `DEGALAI`).
//
// Spec acceptance: render a donut over the 4 fixed buckets but FILTER OUT
// zero-count slices BEFORE passing data to `<Pie data={...}>` — different
// from `EmissionStandardChart` (which keeps zero-count bars for visual
// stability). Donuts hide them because a zero-area sector has no
// meaningful visual footprint. The input array still has length 4 (the
// backend mandates the FIXED 4-bucket order including zero-count entries
// per `stats_by_powertrain`); only the `<Pie>` data is filtered.
//
// Mirrors the `Card.Root` / `Card.Header` skeleton used by the other
// FleetOverview charts (FuelChart, OwnerTypeChart, EmissionStandardChart).

import { Card } from "@chakra-ui/react"
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"

import type { PowertrainStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const LEGEND_TEXT_COLOR = system.token.var("colors.ui.text.primary")
// Non-focal palette: graded Chakra default-theme `gray.{500,400,300}` tokens
// (darkest → lightest) so the 3 non-focal wedges remain visually
// distinguishable while ceding the primary accent to the argmax slice.
// `ui.text.muted` is intentionally NOT used here — that token is reserved
// for decorative non-text elements (rubric §10 anti-pattern: not a chart-
// data fill); design-review iteration 1 fix #2.
const NON_FOCAL_FILLS = [
  system.token.var("colors.gray.500"),
  system.token.var("colors.gray.400"),
  system.token.var("colors.gray.300"),
] as const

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

interface PowertrainChartProps {
  data: PowertrainStatItem[]
}

export function PowertrainChart({ data }: PowertrainChartProps) {
  // Backend returns the FIXED 4-bucket order including zero-count entries
  // (REQ-3 / `stats_by_powertrain`). Map first, then filter zero-count
  // slices BEFORE passing to `<Pie>` so the donut shows only meaningful
  // sectors. Insertion order is preserved (the spec mandates the fixed
  // BEV → Hybrid → ICE → Unknown order from the backend); only the
  // *visual accent target* is data-driven via `focalIndex`.
  const chartData = data
    .map((item) => ({
      name: item.powertrain,
      value: item.count,
    }))
    .filter((d) => d.value > 0)

  // Single-accent convention: paint the LARGEST slice with `ui.primary`
  // (design-review iteration 1 fix #1 — was `index === 0` before, which
  // mis-paints the dominant wedge in production where `Unknown` ≈ 55% but
  // is not first in the fixed bucket order). `argmax(value)` over the
  // FILTERED data; ties resolve to the earliest occurrence (stable).
  const focalIndex = chartData.reduce(
    (best, item, idx, arr) => (item.value > arr[best].value ? idx : best),
    0,
  )

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-powertrain"
      role="region"
      aria-label="Vehicle powertrain mix"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Powertrain mix
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <PieChart>
            <Pie
              data={chartData}
              dataKey="value"
              nameKey="name"
              innerRadius={60}
              outerRadius={100}
              isAnimationActive={false}
            >
              {(() => {
                // Walk a separate counter for non-focal slices so their
                // grays grade darkest → lightest in iteration order.
                let nonFocalSeen = 0
                return chartData.map((entry, index) => {
                  if (index === focalIndex) {
                    return <Cell key={entry.name} fill={PRIMARY_FILL} />
                  }
                  const grayFill =
                    NON_FOCAL_FILLS[Math.min(nonFocalSeen, NON_FOCAL_FILLS.length - 1)]
                  nonFocalSeen += 1
                  return <Cell key={entry.name} fill={grayFill} />
                })
              })()}
            </Pie>
            <Tooltip formatter={formatTooltipValue} />
            {/*
              Legend text color overrides Recharts' default (which inherits
              the per-entry swatch color and fails AA against the white
              card surface for the lighter non-focal grays). The
              `formatter` prop lets us wrap each label in a span pinned
              to `ui.text.primary` so the legend reads at AA contrast for
              every wedge regardless of the slice fill.
            */}
            <Legend
              verticalAlign="bottom"
              height={32}
              formatter={(value: string) => (
                <span style={{ color: LEGEND_TEXT_COLOR }}>{value}</span>
              )}
            />
          </PieChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
