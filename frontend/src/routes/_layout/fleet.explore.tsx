// Fleet Database route at `/_layout/fleet.explore.tsx` → URL `/fleet/explore`
// (fleet-database REQ-6 + REQ-10, polish-fleet-database REQ-6..REQ-11).
//
// Composition (top-down):
//   - Page header (Heading + subtitle).
//   - Toolbar row: [Filters button] + <ActiveFilterChips /> with Clear all.
//   - <SearchBar /> — debounced free-text search input bound to URL `?q=…`
//     (polish-fleet-database REQ-8). Sits between the toolbar and the
//     summary line.
//   - Summary line — `Showing N of M matching vehicles` byte-exact
//     (polish-fleet-database REQ-7); replaces the v1 <AggregatePanel>.
//   - Row table — Chakra <Table> with the 8 canonical columns
//     (polish-fleet-database REQ-6): Make · Model · Year · Mileage ·
//     Body · Age · Fuel · Origin. Numeric cells use
//     `Intl.NumberFormat("en-US")` + `tabular-nums` per CLAUDE.md
//     hard rule (b).
//   - Pagination row — Prev / Next buttons with a `Page X of Y` indicator.
//
// DataTable bypass: the existing `<DataTable>` primitive (table-foundation)
// assumes a GET endpoint and bakes the URL into its queryKey via
// `useTableQuery`. Our endpoint is POST-only.
//
// URL-state ownership (REQ-6 + polish-fleet-database REQ-8): URL search
// params are the canonical source of truth. `useSearch()` reads them,
// `searchParamsToFilterSpec` decodes to the structured `FilterSpec`,
// every state-change path (modal Apply / chip ✕ / Clear all / Pagination
// / SearchBar onCommit) calls `navigate({ search: () => next })` to
// write back. Page resets to 1 on filter change OR search commit
// (search narrows the universe → page 2 of the old universe almost
// never aligns with the new universe).
//
// Token discipline (CLAUDE.md hard rules):
//   - Chakra v3 components only — no raw HTML where Chakra has equivalent.
//   - Theme tokens — no hardcoded hex.
//   - Numeric values use `Intl.NumberFormat("en-US")` + inline
//     `style={{ fontVariantNumeric: "tabular-nums" }}`.
//   - `ui.text.muted` is decorative-only; body text uses `ui.text.primary`
//     / `ui.text.secondary`.
//   - Desktop-only — no responsive breakpoints.

import {
  Box,
  Button,
  Card,
  Container,
  Heading,
  HStack,
  Spinner,
  Table,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { createFileRoute, useNavigate, useSearch } from "@tanstack/react-router"
import { useState } from "react"

import { ActiveFilterChips } from "@/components/FleetDatabase/ActiveFilterChips"
import { FilterModal } from "@/components/FleetDatabase/FilterModal"
import { SearchBar } from "@/components/FleetDatabase/SearchBar"
import {
  FleetEmptyError,
  FleetUnauthorizedError,
  fleetQueryOptions,
  type FilterSpec,
  type VehicleRow,
} from "@/lib/fleet"
import {
  filterSpecToSearchParams,
  fleetSearchSchema,
  removeFilter,
  searchParamsToFilterSpec,
  type FleetSearchParams,
} from "@/lib/fleetSearchParams"

// ---------------------------------------------------------------------------
// Frozen UI strings — kept at module scope so any future drift trips both
// the route render and the integration test in one shot.
// ---------------------------------------------------------------------------

const PAGE_TITLE = "Fleet Database"
const PAGE_SUBTITLE =
  "Browse the full Lithuanian vehicle registry — narrow with filters, see live aggregates."
const FILTERS_BUTTON_LABEL = "Filters"
const LOADING_ARIA_LABEL = "Loading fleet data"
const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
const ERROR_COPY = "Failed to load fleet data."

// polish-fleet-database REQ-10: byte-exact empty-state copy when search
// or filters yield zero matches. Frozen at module scope.
const NO_MATCH_COPY = "No vehicles match your search."

// REQ-10 default sort.
const DEFAULT_SORT = "-gamybos_metai"

// polish-data-quality REQ-3 / ADR-0028: byte-exact frozen footer note.
const PRODUCTION_YEAR_FOOTER_NOTE =
  "* estimated from first registration date when production year is missing in source data"

// REQ-3 / REQ-4: the 4 named aggregations the page always requests.
// Pinned at module scope so the queryKey + body shapes stay stable
// across renders.
const PAGE_AGGREGATIONS: ReadonlyArray<string> = [
  "total",
  "by_marke_top_20",
  "by_fuel_category",
  "by_apskritis",
]

// ---------------------------------------------------------------------------
// Formatters
// ---------------------------------------------------------------------------

const intFmt = new Intl.NumberFormat("en-US")

function formatInt(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—"
  return intFmt.format(v)
}

/**
 * polish-fleet-database REQ-6: render the Year cell from
 * `production_year_derived` with a `*` provenance suffix when the
 * Wave-1 fallback ladder picked a tier OTHER than the publisher's
 * `gamybos_metai` column. Years are integers — never thousands-separated
 * (`formatInt(2018)` would emit `"2,018"`); the cell wrapper still
 * carries the `tabular-nums` style so cell widths align.
 */
function formatYearWithProvenance(row: VehicleRow): string {
  if (row.production_year_derived == null) return "—"
  if (row.vehicle_age_years_source === "gamybos_metai") {
    return String(row.production_year_derived)
  }
  return `${String(row.production_year_derived)}*`
}

// ---------------------------------------------------------------------------
// Route definition
// ---------------------------------------------------------------------------

export const Route = createFileRoute("/_layout/fleet/explore")({
  validateSearch: fleetSearchSchema,
  component: FleetExplorePage,
})

export function FleetExplorePage() {
  const navigate = useNavigate()
  const search = useSearch({ strict: false }) as unknown as FleetSearchParams
  const filterSpec: FilterSpec = searchParamsToFilterSpec(search)

  const [modalOpen, setModalOpen] = useState(false)
  const [page, setPage] = useState(1)

  // Drive the row + aggregates fetch directly via fleetQueryOptions.
  const queryResult = useQuery(
    fleetQueryOptions(filterSpec, [...PAGE_AGGREGATIONS], page, DEFAULT_SORT),
  )

  // ---------------------------------------------------------------------
  // URL-write handlers — every transition routes through `navigate(...)`.
  // ---------------------------------------------------------------------

  const writeSearch = (next: FleetSearchParams) => {
    void navigate({
      to: "/fleet/explore" as never,
      search: () => next as unknown as Record<string, unknown>,
      replace: false,
    })
  }

  const handleApplyFilter = (spec: FilterSpec) => {
    setPage(1)
    // polish-fleet-database REQ-9: filter modal Apply preserves the
    // current `?q=…` value. The structured `spec` carries `q` already
    // (it survives modal lifecycle because the modal's internal state
    // is seeded from `filterSpec`); `filterSpecToSearchParams` round-
    // trips it back into the URL.
    writeSearch(filterSpecToSearchParams({ ...spec, q: filterSpec.q }))
  }

  const handleRemoveDimension = (dim: string) => {
    setPage(1)
    const next = removeFilter(filterSpec, dim as keyof FilterSpec)
    writeSearch(filterSpecToSearchParams(next))
  }

  const handleClearAll = () => {
    setPage(1)
    writeSearch({})
  }

  const handleSearchCommit = (value: string) => {
    setPage(1)
    // polish-fleet-database REQ-8: the codec drops whitespace-only `q`,
    // so an empty string clears the URL key cleanly without a special
    // case here.
    const nextSpec: FilterSpec = { ...filterSpec, q: value }
    writeSearch(filterSpecToSearchParams(nextSpec))
  }

  // ---------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------

  const items: VehicleRow[] = queryResult.data?.items ?? []
  const total = queryResult.data?.total ?? 0
  const totalPages = queryResult.data?.total_pages ?? 1
  const hasSearch = (filterSpec.q ?? "").trim() !== ""
  const hasFilters = Object.keys(filterSpec).filter((k) => k !== "q").length > 0
  const isEmptyResult = !queryResult.isPending && items.length === 0 && total === 0

  return (
    <Container maxW="full" p={0}>
      <VStack align="stretch" gap={6}>
        {/* Page header */}
        <Box>
          <Heading as="h1" fontSize="3xl" fontWeight="bold" color="ui.text.primary" mb={2}>
            {PAGE_TITLE}
          </Heading>
          <Text fontSize="lg" color="ui.text.secondary">
            {PAGE_SUBTITLE}
          </Text>
        </Box>

        {/* Toolbar — Filters button + active chips + Clear all */}
        <HStack gap={4} align="center">
          <Button
            onClick={() => setModalOpen(true)}
            bg="ui.primary"
            color="white"
            borderRadius="button"
          >
            {FILTERS_BUTTON_LABEL}
          </Button>
          <ActiveFilterChips
            spec={filterSpec}
            onRemove={handleRemoveDimension}
            onClearAll={handleClearAll}
          />
        </HStack>

        {/* polish-fleet-database REQ-8: search input between the toolbar
            chips and the summary line. URL `?q=…` hydrates the value;
            onCommit pushes the debounced value back into the URL. */}
        <Box maxW="md">
          <SearchBar value={filterSpec.q ?? ""} onCommit={handleSearchCommit} />
        </Box>

        {/* polish-fleet-database REQ-7: byte-exact summary line above the
            table. Replaces the v1 <AggregatePanel>. Numeric counters use
            en-US Intl.NumberFormat + inline tabular-nums per CLAUDE.md. */}
        <Text
          fontSize="sm"
          color="ui.text.secondary"
          style={{ fontVariantNumeric: "tabular-nums" }}
          data-testid="fleet-summary"
        >
          Showing {intFmt.format(items.length)} of {intFmt.format(total)} matching vehicles
        </Text>

        {/* Row table */}
        <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
          <Card.Body p={0}>
            {queryResult.isPending ? (
              <Box p={8} display="flex" justifyContent="center">
                <Spinner aria-label={LOADING_ARIA_LABEL} />
              </Box>
            ) : queryResult.isError && queryResult.error instanceof FleetEmptyError ? (
              <Box p={8}>
                <Text color="ui.text.secondary">{EMPTY_STATE_COPY}</Text>
              </Box>
            ) : queryResult.isError && queryResult.error instanceof FleetUnauthorizedError ? (
              <Box p={8}>
                <Text color="ui.text.secondary">{EMPTY_STATE_COPY}</Text>
              </Box>
            ) : queryResult.isError ? (
              <Box p={8}>
                <Text color="ui.error">{ERROR_COPY}</Text>
              </Box>
            ) : isEmptyResult && (hasSearch || hasFilters) ? (
              // polish-fleet-database REQ-10: byte-exact no-match copy
              // when search and/or filters yield zero rows. Renders in
              // place of the table body so the visual surface stays
              // calm (no empty header rows / chrome). Body color uses
              // ui.text.secondary per CLAUDE.md (NEVER ui.text.muted).
              <Box p={8} data-testid="fleet-no-match">
                <Text color="ui.text.secondary">{NO_MATCH_COPY}</Text>
              </Box>
            ) : (
              <>
                <Table.Root size="sm" data-testid="fleet-row-table">
                  <Table.Header>
                    <Table.Row>
                      {/* polish-fleet-database REQ-6: 8 canonical
                          columns in left-to-right order. */}
                      <Table.ColumnHeader color="ui.text.primary">Make</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">Model</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">Year</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">Mileage</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">Body</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">Age</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">Fuel</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">Origin</Table.ColumnHeader>
                    </Table.Row>
                  </Table.Header>
                  <Table.Body>
                    {items.map((row, idx) => (
                      <Table.Row key={idx}>
                        <Table.Cell color="ui.text.primary">{row.marke ?? "—"}</Table.Cell>
                        <Table.Cell color="ui.text.primary">{row.komercinis_pav ?? "—"}</Table.Cell>
                        <Table.Cell
                          color="ui.text.primary"
                          style={{ fontVariantNumeric: "tabular-nums" }}
                        >
                          {/* polish-data-quality REQ-3: derived year +
                              `*` when source != gamybos_metai. */}
                          {formatYearWithProvenance(row)}
                        </Table.Cell>
                        <Table.Cell
                          color="ui.text.primary"
                          style={{ fontVariantNumeric: "tabular-nums" }}
                        >
                          {formatInt(row.rida)}
                        </Table.Cell>
                        <Table.Cell color="ui.text.primary">
                          {row.keb_pavadinimas ?? "—"}
                        </Table.Cell>
                        <Table.Cell
                          color="ui.text.primary"
                          style={{ fontVariantNumeric: "tabular-nums" }}
                        >
                          {formatInt(row.vehicle_age_years)}
                        </Table.Cell>
                        <Table.Cell color="ui.text.primary">
                          {row.fuel_category_description_en ?? row.fuel_category ?? "—"}
                        </Table.Cell>
                        <Table.Cell color="ui.text.primary">{row.kilmes_salis ?? "—"}</Table.Cell>
                      </Table.Row>
                    ))}
                  </Table.Body>
                </Table.Root>

                {/* polish-data-quality REQ-3: footer note explaining the
                    `*` on derived production years. Sits between the
                    table and pagination so it reads as a caption for the
                    Year column. */}
                <Text fontSize="sm" color="ui.text.secondary" px={4} pt={2}>
                  {PRODUCTION_YEAR_FOOTER_NOTE}
                </Text>

                {/* Pagination */}
                <HStack
                  justify="space-between"
                  align="center"
                  p={4}
                  borderTopWidth="1px"
                  borderTopColor="ui.border"
                >
                  <Text
                    fontSize="sm"
                    color="ui.text.secondary"
                    style={{ fontVariantNumeric: "tabular-nums" }}
                  >
                    Page {page} of {totalPages} · {formatInt(queryResult.data?.total ?? 0)} total
                  </Text>
                  <HStack gap={2}>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      disabled={page <= 1}
                    >
                      Prev
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      disabled={page >= totalPages}
                    >
                      Next
                    </Button>
                  </HStack>
                </HStack>
              </>
            )}
          </Card.Body>
        </Card.Root>

        {/* Filter modal — controlled by local state */}
        <FilterModal
          isOpen={modalOpen}
          initialSpec={filterSpec}
          onApply={handleApplyFilter}
          onClose={() => setModalOpen(false)}
        />
      </VStack>
    </Container>
  )
}
