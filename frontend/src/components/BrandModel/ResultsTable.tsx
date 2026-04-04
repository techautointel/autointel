// ResultsTable — Chakra `<Table>` rendering the `Page<VehicleSearchRow>`
// envelope from `GET /api/v1/vehicles/search` (REQ-8 widget #6 of the
// Brand & Model dashboard).
//
// Per the T10 task description, this widget consumes a `data` prop directly
// (the route in T11 owns the `useQuery(...)` call against
// `dashboardSearchVehiclesQueryOptions`). The existing `<DataTable>`
// primitive at `@/components/DataTable` is server-driven (it owns its own
// query via `dataTableQueryOptions`) and so cannot accept a hand-crafted
// `data` prop — we render Chakra `<Table>` directly here, mirroring the
// fleet-database `fleet.explore.tsx` bypass pattern (see notes.md T07).
//
// Empty-result UX: when `total === 0`, render the byte-exact frozen string
// `EMPTY_RESULT_COPY` (`No vehicles match the selected filters.`) — pinned
// by the spec's § Frozen UI strings.
//
// Tdesign-1 additions (from design-review.md iteration 1):
//   * Row-count badge (Fix 1) — header right-side `${n.toLocaleString("en-US")}
//     ${n === 1 ? "vehicle matches" : "vehicles match"}` (frozen
//     `ROW_COUNT_PATTERN` from spec § Frozen UI strings).
//   * Pagination controls (Fix 2) — `Showing X-Y of N` status + Prev/Next
//     buttons. Prev/Next callbacks are owned by the route (via
//     `useBrandModelFilters().setFilter({cursor: …})`); when omitted in unit
//     tests, the buttons render disabled-by-bounds without firing anything.
//   * Right-aligned Year + Mileage columns (Fix 5) — `textAlign="end"` plus
//     inline `style={{ fontVariantNumeric: "tabular-nums" }}` so digit-column
//     alignment holds row-to-row for variable-width counts (e.g. "—" vs
//     "1,506,389"). CLAUDE.md hot-rule (b) requires the inline-style form.
//
// Token discipline (CLAUDE.md hard rules):
//   - Chakra v3 components only (no raw HTML where Chakra has equivalent).
//   - Numeric cells use `Intl.NumberFormat("en-US")` + inline
//     `style={{ fontVariantNumeric: "tabular-nums" }}` (CLAUDE.md hot-rule
//     (b) — the inline style is mandatory; Chakra's shorthand sometimes
//     does not propagate).
//   - `ui.text.muted` is decorative-only — body cells use
//     `ui.text.primary` / `ui.text.secondary`.
//   - Pagination state is read from URL via `useBrandModelFilters` (T09);
//     the route file (T11) wires the read/write bridge. This component is
//     router-agnostic at the unit-test layer — the parent passes typed
//     `onPrev` / `onNext` callbacks plus the `page` / `page_size` / `total`
//     numbers carried on the response envelope.

import { Box, Button, Card, HStack, Table, Text } from "@chakra-ui/react"

import type { VehicleSearchPage, VehicleSearchRow } from "@/lib/brand-model"

/**
 * Frozen empty-result copy — byte-exact equality with spec §
 * Frozen UI strings. Hoisted as a module-level `const` so the integration /
 * e2e tests + the route file (T11) can `getByText` it without duplicating
 * the literal.
 */
export const EMPTY_RESULT_COPY = "No vehicles match the selected filters."

/**
 * Frozen row-count pattern (spec § Frozen UI strings, hoisted at the
 * `brand-model.tsx` route level under the same name). Re-declared here as
 * a module-private const so the unit test can assert the rendered text
 * without importing across the route boundary.
 */
const ROW_COUNT_PATTERN = (n: number): string =>
  n === 1 ? "1 vehicle matches" : `${numberFormatter.format(n)} vehicles match`

const numberFormatter = new Intl.NumberFormat("en-US")

const tabularNum = { fontVariantNumeric: "tabular-nums" } as const

interface ColumnDef {
  /** Canonical column id — matches the backend `VehicleSearchRow` field. */
  id: keyof Omit<VehicleSearchRow, "snapshot_date">
  /** Display label rendered in the `<thead>`. */
  header: string
  /** Right-align numeric cells; defaults to `false` (left-aligned). */
  numeric?: boolean
}

// 7 columns 1:1 with `VehicleSearchRow` (the 8th `snapshot_date` field is
// page-level metadata and NOT a column). Order is deterministic — pinned
// here so a future re-shuffle is intentional.
const COLUMNS: ReadonlyArray<ColumnDef> = [
  { id: "marke", header: "Brand" },
  { id: "komercinis_pav", header: "Model" },
  { id: "gamybos_metai", header: "Year", numeric: true },
  { id: "degalai_code", header: "Fuel" },
  { id: "apskritis_code", header: "Region" },
  { id: "rida", header: "Mileage", numeric: true },
  { id: "dae_statusas_code", header: "Status" },
] as const

function renderCell(row: VehicleSearchRow, col: ColumnDef): string {
  const v = row[col.id]
  if (v === null || v === undefined) return "—"
  if (typeof v === "number") return numberFormatter.format(v)
  return String(v)
}

interface ResultsTableProps {
  data: VehicleSearchPage
  /**
   * Optional callback fired when the user clicks `Prev`. The route owns
   * URL-cursor navigation (`setFilter({cursor: prev - 1})`); this component
   * stays presentational. When omitted, the button renders but is a no-op
   * (still bounds-disabled correctly via `data.page`).
   */
  onPrev?: () => void
  /**
   * Optional callback fired when the user clicks `Next`. See `onPrev`.
   */
  onNext?: () => void
}

export function ResultsTable({ data, onPrev, onNext }: ResultsTableProps) {
  const isEmpty = data.total === 0

  // Pagination math (REQ-8 / Fix 2). `data.page` is 1-based; `data.page_size`
  // is the per-page cap. The displayed range is the inclusive
  // [page-start, page-end] under the page_size cap, clamped to total.
  const totalPages = Math.max(1, Math.ceil(data.total / Math.max(1, data.page_size)))
  const isFirstPage = data.page <= 1
  const isLastPage = data.page >= totalPages
  const rangeStart = isEmpty ? 0 : (data.page - 1) * data.page_size + 1
  const rangeEnd = isEmpty ? 0 : Math.min(data.page * data.page_size, data.total)
  const showingStatus = `Showing ${numberFormatter.format(rangeStart)}-${numberFormatter.format(
    rangeEnd,
  )} of ${numberFormatter.format(data.total)}`

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      data-testid="widget-results-table"
      role="region"
      aria-label="Search results"
    >
      <Card.Header>
        <HStack justify="space-between" align="center">
          <Card.Title as="h2" fontSize="md" color="ui.text.primary">
            Search results
          </Card.Title>
          {/* Row-count badge (Fix 1). Always rendered — even when total === 0
              the spec contract is `0 vehicles match` (plural form for n != 1). */}
          <Text
            fontSize="sm"
            color="ui.text.secondary"
            style={tabularNum}
            data-testid="results-row-count"
          >
            {ROW_COUNT_PATTERN(data.total)}
          </Text>
        </HStack>
      </Card.Header>
      <Card.Body p={4}>
        {isEmpty ? (
          <Box py={6}>
            <Text color="ui.text.primary" fontSize="md">
              {EMPTY_RESULT_COPY}
            </Text>
          </Box>
        ) : (
          <>
            <Table.Root size="sm">
              <Table.Header>
                <Table.Row>
                  {COLUMNS.map((col) => (
                    <Table.ColumnHeader
                      key={col.id}
                      color="ui.text.secondary"
                      textAlign={col.numeric ? "end" : "start"}
                      style={col.numeric ? tabularNum : undefined}
                    >
                      {col.header}
                    </Table.ColumnHeader>
                  ))}
                </Table.Row>
              </Table.Header>
              <Table.Body>
                {data.items.map((row, rowIdx) => (
                  <Table.Row key={rowIdx}>
                    {COLUMNS.map((col) => (
                      <Table.Cell
                        key={col.id}
                        color="ui.text.primary"
                        textAlign={col.numeric ? "end" : "start"}
                        style={col.numeric ? tabularNum : undefined}
                      >
                        {renderCell(row, col)}
                      </Table.Cell>
                    ))}
                  </Table.Row>
                ))}
              </Table.Body>
            </Table.Root>
            {/* Pagination footer (Fix 2). Mirrors the proven HStack +
                Prev/Next pattern from `components/DataTable/DataTable.tsx`
                lines 352-373 (REQ-6 of data-ingestion-tp). */}
            <HStack mt={3} justify="space-between">
              <Text fontSize="sm" color="ui.text.secondary" style={tabularNum}>
                {showingStatus}
              </Text>
              <HStack>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={onPrev}
                  disabled={isFirstPage}
                  aria-disabled={isFirstPage ? "true" : undefined}
                >
                  Prev
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={onNext}
                  disabled={isLastPage}
                  aria-disabled={isLastPage ? "true" : undefined}
                >
                  Next
                </Button>
              </HStack>
            </HStack>
          </>
        )}
      </Card.Body>
    </Card.Root>
  )
}
