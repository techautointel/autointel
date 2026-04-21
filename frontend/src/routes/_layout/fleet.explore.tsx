// Fleet Database route at `/_layout/fleet.explore.tsx` → URL `/fleet/explore`
// (fleet-database REQ-6 + REQ-10).
//
// File-naming: TanStack Router 1.19's vite plugin maps a dotted file name
// to a slash-separated route path (`generator.js`:34
// `filePathNoExt.split(".").join("/")`), so this file lands at
// `/_layout/fleet/explore`. The fallback option `fleet-database.tsx` at
// `/fleet-database` was retained in the T10 boundary in case the dotted
// convention failed; it didn't — the routeTree regenerates cleanly with
// the dotted form (see notes.md § "T10 notes" routeTree-regen log).
//
// Composition (top-down):
//   - Page header (Heading + subtitle).
//   - Toolbar row: [Filters button] + <ActiveFilterChips /> with Clear all.
//   - <AggregatePanel /> — the 4-card aggregate panel (Total + 3 charts).
//   - Row table — Chakra <Table> wrapping the mocked `items` from the
//     `/api/v1/vehicles/query` POST response. The default 9-column set is
//     locked by REQ-10; numeric cells use `Intl.NumberFormat("en-US")` +
//     `tabular-nums` per CLAUDE.md hard rule (b).
//   - Pagination row — Prev / Next buttons with a `Page X of Y` indicator.
//
// DataTable bypass: the existing `<DataTable>` primitive (table-foundation)
// assumes a GET endpoint and bakes the URL into its queryKey via
// `useTableQuery`. Our endpoint is POST-only (REQ-3 / spec § Constraints
// "Endpoint shape") because filter arrays exceed URL length. We therefore
// drive the row table directly with `useQuery(fleetQueryOptions(...))`
// and render a thin Chakra `<Table>` wrapper. This is the explicit
// bypass the T10 boundary calls out — documented in notes.md.
//
// URL-state ownership (REQ-6): URL search params are the canonical source
// of truth. `useSearch()` reads them, `searchParamsToFilterSpec` decodes
// to the structured `FilterSpec`, every state-change path
// (modal Apply / chip ✕ / Clear all / Pagination) calls `navigate({
// search: () => next })` to write back. Local component state owns ONLY
// the modal's open/close boolean and the current page number. Page
// resets to 1 on filter change (filter narrows universe → page 2 of the
// old universe almost never aligns with the new universe).
//
// Auth-guard: inherited from the `_layout` parent's `beforeLoad`
// (`/users/me` 200 or redirect to `/login` carrying the intended path).
// No per-route guard needed.
//
// Default sort: `-gamybos_metai` per REQ-10. The v1 page-table does NOT
// surface a column-header click-to-sort affordance — sort is pinned to
// the default and overridable only by future spec extension. This keeps
// the v1 surface small while the spec acceptance ("default page renders
// 25 rows, sorted descending by GAMYBOS_METAI") is still met.
//
// Token discipline (CLAUDE.md hard rules):
//   - Chakra v3 components only — no raw HTML where Chakra has equivalent.
//   - Theme tokens — no hardcoded hex.
//   - Numeric values use `Intl.NumberFormat("en-US")` + inline
//     `style={{ fontVariantNumeric: "tabular-nums" }}` (the inline style
//     is mandatory; Chakra's `fontVariantNumeric` shorthand sometimes
//     does not propagate through theme transforms — T05/T09 notes).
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
import { AggregatePanel } from "@/components/FleetDatabase/AggregatePanel"
import { FilterModal } from "@/components/FleetDatabase/FilterModal"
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

// REQ-10 default sort.
const DEFAULT_SORT = "-gamybos_metai"

// polish-data-quality REQ-3 / ADR-0028: byte-exact frozen footer note
// hoisted to module scope so a future drift trips the integration test in
// one shot (T09 vitest assertion 4). Asterisk is the literal `*`
// (Unicode U+002A); the cell-side asterisk uses the same character, never
// a glyph variant.
const PRODUCTION_YEAR_FOOTER_NOTE =
  "* estimated from first registration date when production year is missing in source data"

// REQ-3 / REQ-4: the 4 named aggregations the page always requests.
// Pinned at module scope so the queryKey + body shapes stay stable
// across renders (the array identity feeds react-query's deep-equal
// hash via `fleetQueryOptions`).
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

/** REQ-10: render `dae_statusas_code` as Active / Deregistered / raw. */
function formatStatus(code: string | null | undefined): string {
  if (code === "T") return "Active"
  if (code === "N") return "Deregistered"
  return code ?? "—"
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
  // `from: Route.id` would lock to the registered route tree; the test
  // harness uses a synthetic re-parented tree, so `strict: false` is the
  // canonical bypass (mirrors `DataTable.flow.test.tsx`'s pattern). The
  // router still strips unknown keys via the `validateSearch` callable
  // above, so the structural type is honest.
  const search = useSearch({ strict: false }) as unknown as FleetSearchParams
  const filterSpec: FilterSpec = searchParamsToFilterSpec(search)

  const [modalOpen, setModalOpen] = useState(false)
  const [page, setPage] = useState(1)

  // Drive the row + aggregates fetch directly via fleetQueryOptions.
  // (`<DataTable>` assumes GET; this endpoint is POST-only — see header
  // comment.)
  const queryResult = useQuery(
    fleetQueryOptions(filterSpec, [...PAGE_AGGREGATIONS], page, DEFAULT_SORT),
  )

  // ---------------------------------------------------------------------
  // URL-write handlers — every transition routes through `navigate(...)`
  // so the URL stays canonical (REQ-6).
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
    writeSearch(filterSpecToSearchParams(spec))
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

  // ---------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------

  const aggregates = queryResult.data?.aggregations ?? {}
  const items: VehicleRow[] = queryResult.data?.items ?? []
  const totalPages = queryResult.data?.total_pages ?? 1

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

        {/* AggregatePanel — always rendered with whatever aggregations
            the response carried (or empty if not yet loaded). */}
        <AggregatePanel aggregates={aggregates} />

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
              // Layout guard normally catches 401 first via `beforeLoad`
              // → redirect; this is a defensive belt-and-braces branch
              // for a mid-session 401 that beats the layout's `useAuth`
              // listener to the punch.
              <Box p={8}>
                <Text color="ui.text.secondary">{EMPTY_STATE_COPY}</Text>
              </Box>
            ) : queryResult.isError ? (
              <Box p={8}>
                <Text color="ui.error">{ERROR_COPY}</Text>
              </Box>
            ) : (
              <>
                <Table.Root size="sm" data-testid="fleet-row-table">
                  <Table.Header>
                    <Table.Row>
                      <Table.ColumnHeader color="ui.text.primary">MARKE</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">
                        KOMERCINIS_PAV
                      </Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">GAMYBOS_METAI</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">
                        KATEGORIJA_KLASE
                      </Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">fuel_category</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">RIDA</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">GALIA</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">APSKRITIS</Table.ColumnHeader>
                      <Table.ColumnHeader color="ui.text.primary">DAE_STATUSAS</Table.ColumnHeader>
                    </Table.Row>
                  </Table.Header>
                  <Table.Body>
                    {items.map((row, idx) => (
                      // Index keys are acceptable here because rows are
                      // server-paginated + replaced wholesale on each
                      // refetch (no in-place reordering). React's
                      // reconciliation cost is moot at page_size=25.
                      <Table.Row key={idx}>
                        <Table.Cell color="ui.text.primary">{row.marke ?? "—"}</Table.Cell>
                        <Table.Cell color="ui.text.primary">{row.komercinis_pav ?? "—"}</Table.Cell>
                        <Table.Cell
                          color="ui.text.primary"
                          style={{ fontVariantNumeric: "tabular-nums" }}
                        >
                          {/* polish-data-quality REQ-3 / ADR-0028:
                              render `production_year_derived` with
                              provenance — bare year when source is the
                              publisher's `gamybos_metai` column, `{year}*`
                              for any derived tier, em-dash when null.
                              Years are rendered as plain integers (no
                              thousands separator) — `formatInt` would
                              emit "2,018" for 2018, which contradicts the
                              REQ-3 visual contract `{year}` (e.g. "2018").
                              The numeric `tabular-nums` style above still
                              applies so cell widths align across rows. */}
                          {row.production_year_derived == null
                            ? "—"
                            : row.vehicle_age_years_source === "gamybos_metai"
                              ? String(row.production_year_derived)
                              : `${String(row.production_year_derived)}*`}
                        </Table.Cell>
                        <Table.Cell color="ui.text.primary">
                          {row.kategorija_klase_description_en ?? row.kategorija_klase_code ?? "—"}
                        </Table.Cell>
                        <Table.Cell color="ui.text.primary">
                          {row.fuel_category_description_en ?? row.fuel_category ?? "—"}
                        </Table.Cell>
                        <Table.Cell
                          color="ui.text.primary"
                          style={{ fontVariantNumeric: "tabular-nums" }}
                        >
                          {formatInt(row.rida)}
                        </Table.Cell>
                        <Table.Cell
                          color="ui.text.primary"
                          style={{ fontVariantNumeric: "tabular-nums" }}
                        >
                          {formatInt(row.galia)}
                        </Table.Cell>
                        <Table.Cell color="ui.text.primary">
                          {row.apskritis_description_en ?? row.apskritis_code ?? "—"}
                        </Table.Cell>
                        <Table.Cell color="ui.text.primary">
                          {formatStatus(row.dae_statusas_code)}
                        </Table.Cell>
                      </Table.Row>
                    ))}
                  </Table.Body>
                </Table.Root>

                {/* polish-data-quality REQ-3: footer note explaining the
                    asterisk on derived production years. Sits between the
                    table and pagination so it reads as a caption for the
                    column above it. Frozen string at module scope — any
                    drift trips the T09 vitest assertion. */}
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
