// `<AggregatePanel />` — the 4-card aggregate panel rendered between the
// active-filter chip strip and the row table on `/fleet/explore`
// (fleet-database REQ-9).
//
// Receives a single `aggregates: FleetAggregates` prop carrying the
// optional Total + 3 named aggregations from the
// `POST /api/v1/vehicles/query` response. Each aggregation is OPTIONAL:
// the backend `response_model_exclude_none=True` strips unrequested
// keys, so the route component can request a subset (e.g. only `total`)
// without forcing the panel to render placeholders for the missing 3.
//
// Layout: a 4-column Grid (Desktop-only per CLAUDE.md — no responsive
// breakpoints). Order: Total → By Make → By Fuel → By Region.
//
// Recharts pattern: each chart card mirrors the canonical
// `components/FleetOverview/CategoryChart.tsx` structure verbatim:
//   - `Card.Root` wrapper with `bg="ui.surface"`, `borderColor="ui.border"`,
//     `borderRadius="card"`, `cursor="default"` (charts are non-clickable).
//   - `<ResponsiveContainer width="100%" height={240}>` — slightly shorter
//     than the FleetOverview 300px because the 4-column grid puts these
//     cards in a tighter horizontal slot.
//   - `<Bar dataKey="value" fill={system.token.var("colors.ui.primary")}>`
//     — NEVER a hex literal (CLAUDE.md hard rule).
//   - `isAnimationActive={false}` so re-renders on filter apply are
//     instantaneous (no tween) — matches FleetOverview parity and keeps
//     the test assertions deterministic.
//
// Empty-state per chart: when the relevant aggregation is missing OR
// the rows array is empty, render a small "No data" placeholder using
// `ui.text.secondary`. Do NOT render an empty Recharts component (it
// produces ugly empty axes).
//
// Numeric formatting (CLAUDE.md hard rule b): the Total card uses
// `Intl.NumberFormat("en-US")` + an inline `style={{ fontVariantNumeric:
// "tabular-nums" }}` so the digit grid is fixed across re-renders.
// Y-axis ticks use the same compact-thousands formatter as the
// FleetOverview charts (k / M suffixes) so the axis stays readable at
// any scale.
//
// Token discipline (CLAUDE.md hard rules):
//   - All UI uses Chakra v3 components — no raw HTML where a Chakra
//     equivalent exists.
//   - Theme tokens only — no hardcoded hex literals.
//   - Card body / label text uses `ui.text.primary`; secondary copy
//     (Total label, "No data" placeholder) uses `ui.text.secondary`.
//     NEVER `ui.text.muted` (decorative-only; fails AA contrast).
//   - `cursor="default"` on every chart card.

import { Box, Card, Grid, Text, VStack } from "@chakra-ui/react"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import type {
  ApskritisAggregateRow,
  FleetAggregates,
  FuelAggregateRow,
  MarkeAggregateRow,
} from "@/lib/fleet"
import { system } from "@/theme"

// ---------------------------------------------------------------------------
// Theme tokens — resolved once at module load (mirrors FleetOverview pattern).
// ---------------------------------------------------------------------------

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")

// ---------------------------------------------------------------------------
// Formatters
// ---------------------------------------------------------------------------

const TOTAL_FORMATTER = new Intl.NumberFormat("en-US")

/** Compact axis-tick formatter — mirrors `CategoryChart.tsx` `formatTick`. */
function formatAxisTick(v: number): string {
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (v >= 1_000) return `${Math.round(v / 1_000)}k`
  return `${v}`
}

// ---------------------------------------------------------------------------
// Card chrome — shared inner shell used by every card so the visual
// surface stays identical across the 4 slots. Module-private — promote
// to its own file only when a second consumer appears.
// ---------------------------------------------------------------------------

interface PanelCardProps {
  title: string
  testId: string
  children: React.ReactNode
}

function PanelCard({ title, testId, children }: PanelCardProps) {
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid={testId}
      role="region"
      aria-label={title}
    >
      <Card.Header>
        <Card.Title as="h3" fontSize="sm" color="ui.text.primary">
          {title}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>{children}</Card.Body>
    </Card.Root>
  )
}

/** Friendly placeholder rendered in lieu of an empty Recharts surface. */
function EmptyState() {
  return (
    <Box minH="240px" display="flex" alignItems="center" justifyContent="center">
      <Text fontSize="sm" color="ui.text.secondary">
        No data
      </Text>
    </Box>
  )
}

// ---------------------------------------------------------------------------
// Total card
// ---------------------------------------------------------------------------

interface TotalCardProps {
  total: number | undefined
}

function TotalCard({ total }: TotalCardProps) {
  // Render the en-US-formatted big number with tabular-nums. CLAUDE.md
  // hard rule: the inline `style={{ fontVariantNumeric: "tabular-nums" }}`
  // is mandatory — Chakra's `fontVariantNumeric` shorthand sometimes
  // doesn't propagate reliably through theme transforms (T05/T06 notes
  // documented similar issues with `opacity` on icon-wrapping <Box>).
  // Inline style is the canonical safe path.
  const formatted = total === undefined ? "—" : TOTAL_FORMATTER.format(total)
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="agg-total"
      role="region"
      aria-label="Total vehicles"
    >
      <Card.Body p={4}>
        <VStack align="flex-start" gap={2}>
          <Text fontSize="sm" color="ui.text.secondary">
            Total vehicles
          </Text>
          <Text
            as="span"
            fontSize="3xl"
            fontWeight="bold"
            color="ui.text.primary"
            style={{ fontVariantNumeric: "tabular-nums" }}
          >
            {formatted}
          </Text>
        </VStack>
      </Card.Body>
    </Card.Root>
  )
}

// ---------------------------------------------------------------------------
// Chart cards — one per aggregation. Each accepts already-shaped
// `{ name, value }[]` rows so the BarChart contract is dimension-agnostic.
// ---------------------------------------------------------------------------

interface ChartRow {
  name: string
  value: number
}

interface BarChartCardProps {
  title: string
  testId: string
  rows: ChartRow[]
}

function BarChartCard({ title, testId, rows }: BarChartCardProps) {
  if (rows.length === 0) {
    return (
      <PanelCard title={title} testId={testId}>
        <EmptyState />
      </PanelCard>
    )
  }
  return (
    <PanelCard title={title} testId={testId}>
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={rows} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
          <CartesianGrid horizontal vertical={false} stroke={BORDER_STROKE} />
          <XAxis dataKey="name" interval={0} />
          <YAxis tickFormatter={formatAxisTick} />
          <Tooltip
            formatter={(value) =>
              typeof value === "number" ? TOTAL_FORMATTER.format(value) : String(value)
            }
            cursor={{ fill: BORDER_STROKE, fillOpacity: 0.15 }}
          />
          {/*
            `minPointSize={2}` ensures zero-count buckets still render a
            thin visible rectangle. Required for the By Fuel chart per
            REQ-9 acceptance ("8 bars, canonical bucket order, zero-count
            buckets included") — Recharts otherwise drops the rectangle
            element for value=0 and the user can't tell "zero" from
            "missing". Mirrors REQ-6's stable axis layout for AgeChart.
          */}
          <Bar dataKey="value" fill={PRIMARY_FILL} isAnimationActive={false} minPointSize={2} />
        </BarChart>
      </ResponsiveContainer>
    </PanelCard>
  )
}

// ---------------------------------------------------------------------------
// Row mappers — translate the wire shape into the chart-row contract.
// ---------------------------------------------------------------------------

function mapMarkeRows(rows: MarkeAggregateRow[] | undefined): ChartRow[] {
  if (!rows) return []
  return rows.map((row) => ({ name: row.marke, value: row.count }))
}

function mapFuelRows(rows: FuelAggregateRow[] | undefined): ChartRow[] {
  if (!rows) return []
  // Backend (REQ-4 acceptance) pads to 8 buckets in canonical order +
  // includes zero-count buckets. Render as-is — no client-side sort.
  return rows.map((row) => ({
    name: row.fuel_category_description_en,
    value: row.count,
  }))
}

function mapApskritisRows(rows: ApskritisAggregateRow[] | undefined): ChartRow[] {
  if (!rows) return []
  return rows.map((row) => ({
    name: row.apskritis_description_en ?? row.apskritis_code,
    value: row.count,
  }))
}

// ---------------------------------------------------------------------------
// Public component
// ---------------------------------------------------------------------------

// Module-private — the only consumer is the JSX call below. Knip flags
// an exported `AggregatePanelProps` as unused (the route file in T10
// will pass the prop inline; no type-import needed). Promote to
// `export` if a sibling component (e.g. a feature wrapper or a Storybook
// story) needs the type.
interface AggregatePanelProps {
  aggregates: FleetAggregates
}

export function AggregatePanel({ aggregates }: AggregatePanelProps) {
  // Desktop-only per CLAUDE.md — no responsive breakpoints. 4 equal
  // columns line up Total + 3 charts on a single row at the standard
  // dashboard width.
  return (
    <Grid templateColumns="repeat(4, 1fr)" gap={4} data-testid="aggregate-panel">
      <TotalCard total={aggregates.total} />
      <BarChartCard
        title="By Make (top 20)"
        testId="agg-chart-marke"
        rows={mapMarkeRows(aggregates.by_marke_top_20)}
      />
      <BarChartCard
        title="By Fuel"
        testId="agg-chart-fuel"
        rows={mapFuelRows(aggregates.by_fuel_category)}
      />
      <BarChartCard
        title="By Region"
        testId="agg-chart-region"
        rows={mapApskritisRows(aggregates.by_apskritis)}
      />
    </Grid>
  )
}
