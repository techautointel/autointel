// HighMileageSegmentsTable — client-side table rendering the top-20
// `(MARKE, KOMERCINIS_PAV)` segments by `count_high_mileage` (REQ-7).
//
// Architecture note: `components/DataTable/DataTable.tsx` is server-driven
// (it owns its own `useQuery` against an `endpoint` prop); this widget
// receives a typed `data` prop from the route's parallel `useQuery` fan-out
// and renders Chakra `<Table>` directly. This mirrors the proven precedent
// at `components/BrandModel/ResultsTable.tsx` (see its file-header comment
// for the rationale).
//
// Initial sort: backend already orders by `count_high_mileage desc, marke
// asc, komercinis_pav asc` per REQ-7 — the table preserves insertion order
// so no client-side re-sort is needed.
//
// Number formatting: `count_high_mileage` and rounded `avg_rida` use
// `Intl.NumberFormat("en-US")` plus inline
// `style={{ fontVariantNumeric: "tabular-nums" }}` per CLAUDE.md hot-rule
// (b). `avg_age` is rendered with one decimal place (toFixed(1)) and
// likewise tabular.

import { Card, Table, Text } from "@chakra-ui/react"

import type { StatsHighMileageSegments } from "@/lib/dashboard"

// Byte-frozen card copy — hoisted as module-level consts so the source
// and the test files (route flow + this component's unit test) can
// share the same canonical string. Drift trips the test gate. The
// subtitle separator is the em-dash `—` (U+2014), NOT a hyphen-minus.
// See the matching `HEADER_PATTERN` precedent at `routes/_layout/age-
// mileage.tsx`.
export const HIGH_MILEAGE_SEGMENTS_TITLE =
  "Most common high-mileage models (RIDA > 200,000 km)"
export const HIGH_MILEAGE_SEGMENTS_SUBTITLE =
  "Top 20 (make, model) combinations by count among vehicles with mileage over 200,000 km — useful for parts-trader segment identification."

const numberFormatter = new Intl.NumberFormat("en-US")
const tabularNum = { fontVariantNumeric: "tabular-nums" } as const

interface HighMileageSegmentsTableProps {
  data: StatsHighMileageSegments
}

export function HighMileageSegmentsTable({ data }: HighMileageSegmentsTableProps) {
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      data-testid="high-mileage-segments-table"
      role="region"
      aria-label="Top high-mileage brand and model segments"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {HIGH_MILEAGE_SEGMENTS_TITLE}
        </Card.Title>
        {/*
          Subtitle uses `ui.text.secondary` per CLAUDE.md hot rule (a) —
          NOT `ui.text.muted` (which fails AA contrast on body text).
        */}
        <Text fontSize="sm" color="ui.text.secondary">
          {HIGH_MILEAGE_SEGMENTS_SUBTITLE}
        </Text>
      </Card.Header>
      <Card.Body p={4}>
        <Table.Root size="sm">
          <Table.Header>
            <Table.Row>
              <Table.ColumnHeader color="ui.text.secondary" textAlign="start">
                MARKE
              </Table.ColumnHeader>
              <Table.ColumnHeader color="ui.text.secondary" textAlign="start">
                KOMERCINIS_PAV
              </Table.ColumnHeader>
              <Table.ColumnHeader color="ui.text.secondary" textAlign="end" style={tabularNum}>
                count_high_mileage
              </Table.ColumnHeader>
              <Table.ColumnHeader color="ui.text.secondary" textAlign="end" style={tabularNum}>
                avg_rida
              </Table.ColumnHeader>
              <Table.ColumnHeader color="ui.text.secondary" textAlign="end" style={tabularNum}>
                avg_age
              </Table.ColumnHeader>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {data.items.map((row, idx) => (
              <Table.Row key={`${row.marke}-${row.komercinis_pav}-${idx}`}>
                <Table.Cell color="ui.text.primary">{row.marke}</Table.Cell>
                <Table.Cell color="ui.text.primary">{row.komercinis_pav}</Table.Cell>
                <Table.Cell color="ui.text.primary" textAlign="end" style={tabularNum}>
                  {numberFormatter.format(row.count_high_mileage)}
                </Table.Cell>
                <Table.Cell color="ui.text.primary" textAlign="end" style={tabularNum}>
                  {numberFormatter.format(Math.round(row.avg_rida_km))}
                </Table.Cell>
                <Table.Cell color="ui.text.primary" textAlign="end" style={tabularNum}>
                  {row.avg_age_years === null ? "—" : row.avg_age_years.toFixed(1)}
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table.Root>
      </Card.Body>
    </Card.Root>
  )
}
