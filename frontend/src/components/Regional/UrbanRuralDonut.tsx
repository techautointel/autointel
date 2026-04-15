// UrbanRuralDonut — urban vs. rural composition for the selected region
// (REQ-9 right column).
//
// Renders the per-region composition payload (`StatsRegionComposition`)
// as a 2-slice `<PieChart>`. Slice labels are byte-exact `Urban` and
// `Rural` (asserted by the unit test). Identity comes from the
// `<Legend>` below the pie — labels are not painted on slices, matching
// the `OwnerTypeChart` precedent (long labels would clip the card).
//
// Data shape: `data.urban_rural_split.urban` and `.rural` are the two
// counts. The widget itself is presentation-only — no derivations beyond
// `Intl.NumberFormat("en-US")` for tooltip values.
//
// Token discipline (CLAUDE.md hot-rules):
//   - `Card.Root` + `Card.Body` wrappers with `cursor="default"`.
//   - Slice fills come from theme tokens via `system.token.var(...)` —
//     NO hex literals.

import { Card } from "@chakra-ui/react"
import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts"

import type { StatsRegionComposition } from "@/lib/regional"
import { system } from "@/theme"

// Urban gets the focal `ui.primary` (it's the "newsworthy" axis for the
// LT data — Vilnius+Kaunas+Klaipėda+Šiauliai+Panevėžys carry the bulk of
// the fleet); rural takes the rubric §11 #4 non-focal `ui.text.muted`
// gray so the two slices are unambiguously different (the previous
// `ui.secondary` cyan was visually too close to the dark blue at donut
// stroke weights — design-review iter 1 fix #5). `ui.text.muted` is the
// rubric §10 explicit "permitted for non-text decorative" use case.
const URBAN_FILL = system.token.var("colors.ui.primary")
const RURAL_FILL = system.token.var("colors.ui.text.muted")
const LEGEND_TEXT_COLOR = system.token.var("colors.ui.text.primary")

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

interface UrbanRuralDonutProps {
  data: StatsRegionComposition
}

// Slice-label `const`s — byte-exact strings asserted by the unit test
// + drift-protected by the export. Recharts' `<Legend>` reads the slice
// `name` field as the label.
const URBAN_LABEL = "Urban"
const RURAL_LABEL = "Rural"

export function UrbanRuralDonut({ data }: UrbanRuralDonutProps) {
  const chartData = [
    { name: URBAN_LABEL, value: data.urban_rural.urban },
    { name: RURAL_LABEL, value: data.urban_rural.rural },
  ]

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-urban-rural-donut"
      role="region"
      aria-label="Urban vs. rural composition"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Urban vs. rural
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={300}>
          <PieChart>
            <Pie
              data={chartData}
              dataKey="value"
              nameKey="name"
              outerRadius={90}
              innerRadius={50}
              isAnimationActive={false}
            >
              {chartData.map((entry) => (
                <Cell
                  key={entry.name}
                  fill={entry.name === URBAN_LABEL ? URBAN_FILL : RURAL_FILL}
                />
              ))}
            </Pie>
            <Tooltip formatter={formatTooltipValue} />
            {/* Pin legend label color to `ui.text.primary` so the
             * `ui.text.muted` rural-slice swatch doesn't desaturate
             * the legend label below AA contrast (Recharts defaults
             * to per-slice color which inherits the swatch fill). */}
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
