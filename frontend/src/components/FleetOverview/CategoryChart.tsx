// CategoryChart — bar chart of the top-10 vehicle categories
// (`KATEGORIJA_KLASE`) by row count. Renders the
// `/api/v1/vehicles/stats/by-category` payload sliced to its 10 largest
// buckets per REQ-10 ("by-category (bar, top 10)").
//
// EN labels for the EU vehicle classification codes are frontend-owned via
// `./categoryLabels` (per `polish-fleet-overview-labels` spec). The backend's
// `kategorija_klase_description_en` field is intentionally ignored — it is
// Lithuanian-derived and not aligned with the spec's canonical EN strings.

import { Card } from "@chakra-ui/react"
import type { ReactElement } from "react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type { CategoryStatItem } from "@/lib/dashboard"
import { system } from "@/theme"

import { formatCategoryTick, formatCategoryTooltip } from "./categoryLabels"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const TOP_N = 10

const formatTick = (v: number): string =>
  v >= 1_000_000
    ? `${(v / 1_000_000).toFixed(1)}M`
    : v >= 1_000
      ? `${Math.round(v / 1_000)}k`
      : `${v}`

interface CategoryChartProps {
  data: CategoryStatItem[]
}

interface CategoryTickProps {
  x?: number
  y?: number
  payload?: { value: string }
}

/**
 * Custom XAxis tick renderer: emits a single `<text>` element holding the full
 * `Code — Label` string. Recharts' default tick renderer word-wraps long
 * strings into multiple `<tspan>` children, which would break byte-exact
 * `textContent` assertions; rendering one `<text>` keeps the content stable.
 */
function CategoryTick({ x = 0, y = 0, payload }: CategoryTickProps): ReactElement {
  const text = payload ? formatCategoryTick(payload.value) : ""
  return (
    <g transform={`translate(${x},${y})`}>
      <text
        x={0}
        y={0}
        dy={12}
        textAnchor="end"
        transform="rotate(-20)"
        fontSize={11}
        fill={system.token.var("colors.ui.text.secondary")}
      >
        {text}
      </text>
    </g>
  )
}

interface CategoryTooltipPayloadEntry {
  payload: { code: string; count: number }
}

interface CategoryTooltipProps {
  active?: boolean
  payload?: CategoryTooltipPayloadEntry[]
}

/**
 * Recharts custom tooltip: emits `Label (Code): n,nnn` for known codes and
 * `Code: n,nnn` for unknown codes (REQ-1 + REQ-2). Exported for unit tests
 * so the byte-exact text can be asserted without driving a synthetic
 * mouse-over through Recharts.
 */
export function CategoryTooltip({ active, payload }: CategoryTooltipProps) {
  if (!active || !payload || payload.length === 0) {
    return null
  }
  const { code, count } = payload[0].payload
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      px={3}
      py={2}
      color="ui.text.primary"
      fontSize="sm"
      style={{ fontVariantNumeric: "tabular-nums" }}
    >
      {formatCategoryTooltip(code, count)}
    </Card.Root>
  )
}

export function CategoryChart({ data }: CategoryChartProps) {
  const chartData = data
    .map((item) => ({
      code: item.kategorija_klase_code,
      count: item.count,
    }))
    .slice(0, TOP_N)

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="chart-category"
      role="region"
      aria-label="Top vehicle categories"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          Top categories
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <ResponsiveContainer width="100%" height={340}>
          <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 56 }}>
            <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
            <XAxis dataKey="code" interval={0} height={64} tick={<CategoryTick />} />
            <YAxis tickFormatter={formatTick} />
            <Tooltip content={<CategoryTooltip />} />
            <Bar dataKey="count" fill={PRIMARY_FILL} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card.Root>
  )
}
