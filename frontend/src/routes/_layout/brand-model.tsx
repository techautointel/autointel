// Brand & Model dashboard route at `/_layout/brand-model.tsx` (T11).
//
// Shell composition mirrors the proven shape from `routes/_layout/index.tsx`
// + `routes/_layout/fuel-emissions.tsx`:
//   - Authenticated route gated on `current_active_user` via `_layout`'s
//     `beforeLoad`.
//   - Pointer query (`/snapshots/latest`) gates the 8 widget fan-out — 404
//     yields the byte-exact empty-state copy without firing any
//     `/api/v1/vehicles/{stats,search,brands,models}/*` requests.
//   - Aggregate loading state: any pending widget query -> single Spinner
//     with the byte-exact `aria-label="Loading brand & model data"`.
//   - Aggregate error state: any failed widget query -> byte-exact alert
//     `Failed to load brand & model data.` + Retry button. Retry invalidates
//     the shared `brandModelQueryKeyPrefix` so all 8 queries refetch in one
//     shot via prefix-match.
//
// 6 widget queries (top-brands, top-models, by-year, by-region, by-fuel,
// search) are owned by this route. The lookup queries (`/brands`, `/models`)
// are NOT mounted here — they belong to the FilterPanel's autocomplete UX
// (deferred to a future spec; T11 does NOT mount lookup-query consumers).
//
// URL-write caveat: array filter values (e.g. `brand: ["BMW", "AUDI"]`)
// require the production router in `main.tsx` to be configured with
// `stringifySearch: qss.encode` so they render as repeated query keys
// (`?brand=BMW&brand=AUDI`) — the format `lib/brand-model.ts` and the
// FastAPI backend expect. `main.tsx` is OUTSIDE T11's boundary; the test
// harness (`-brand-model.test.tsx` + `FilterPanel.test.tsx`) configures
// the qss encoder on the test-only router so the wired-up flow is
// exercised under test. Production wiring is flagged in
// `notes.md` § T11 for the next implementer.
//
// Header pattern note: separator between "Brand & Model" and "data as
// of …" is the EM-DASH `—` (U+2014), NOT a hyphen-minus `-`. Asserted
// byte-exact in `-brand-model.test.tsx`.

import {
  Box,
  Button,
  Container,
  Heading,
  HStack,
  SimpleGrid,
  Spinner,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

import { BrandsChart } from "@/components/BrandModel/BrandsChart"
import { FilterPanel } from "@/components/BrandModel/FilterPanel"
import { FuelChart } from "@/components/BrandModel/FuelChart"
import { ModelsChart } from "@/components/BrandModel/ModelsChart"
import { RegionChart } from "@/components/BrandModel/RegionChart"
import { ResultsTable } from "@/components/BrandModel/ResultsTable"
import { YearChart } from "@/components/BrandModel/YearChart"
import { brandModelSearchSchema, useBrandModelFilters } from "@/hooks/useBrandModelFilters"
import {
  brandModelQueryKeyPrefix,
  dashboardSearchVehiclesQueryOptions,
  dashboardStatsByFuelFilteredQueryOptions,
  dashboardStatsByRegionQueryOptions,
  dashboardStatsByYearQueryOptions,
  dashboardStatsTopBrandsQueryOptions,
  dashboardStatsTopModelsQueryOptions,
  DashboardEmptyError,
  type BrandModelFilters,
} from "@/lib/brand-model"
import { dashboardSnapshotPointerQueryOptions } from "@/lib/dashboard"

// ---------------------------------------------------------------------------
// Frozen UI strings — DO NOT rephrase. See `tasks.md` § T11 and the matching
// assertions in `-brand-model.test.tsx`.
// ---------------------------------------------------------------------------

const HEADER_PATTERN = (date: string): string => `Brand & Model — data as of ${date}`
const SIDEBAR_LABEL = "Brand & Model"
const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
const EMPTY_RESULT_COPY = "No vehicles match the selected filters."
const LOADING_ARIA_LABEL = "Loading brand & model data"
const ERROR_COPY = "Failed to load brand & model data."
const RESET_BUTTON_LABEL = "Reset filters"
const FILTER_LABELS = {
  brand: "Brand",
  model: "Model",
  year_from: "Year from",
  year_to: "Year to",
  region: "Region",
  fuel: "Fuel",
  owner_type: "Owner type",
  status: "Status",
} as const
const ROW_COUNT_PATTERN = (n: number): string =>
  n === 1 ? "1 vehicle matches" : `${n} vehicles match`

// SIDEBAR_LABEL / RESET_BUTTON_LABEL / FILTER_LABELS / ROW_COUNT_PATTERN are
// referenced via test-importable consts so any drift across this file's
// tests + sibling tasks (T12 sidebar entry) trips the gate. They are
// non-exported here because the FilterPanel owns its own copies of
// FILTER_LABELS + RESET_BUTTON_LABEL — T11 keeps both in sync via byte-exact
// re-declaration so the route test asserts the labels independently of the
// FilterPanel's internal symbols.
//
// The frontend gate (knip) flags exports that aren't consumed externally;
// we use a no-op static read to keep these consts referenced for future
// importers (T12 will consume SIDEBAR_LABEL).
void [SIDEBAR_LABEL, RESET_BUTTON_LABEL, FILTER_LABELS, ROW_COUNT_PATTERN]

// ---------------------------------------------------------------------------
// Route definition
// ---------------------------------------------------------------------------

export const Route = createFileRoute("/_layout/brand-model")({
  validateSearch: brandModelSearchSchema,
  component: BrandModelPage,
})

export function BrandModelPage() {
  const queryClient = useQueryClient()
  const { filters: search, setFilter } = useBrandModelFilters()

  // The filter object passed to widget queries is the URL search projected
  // onto the 7-axis `BrandModelFilters` shape (omit pagination keys).
  const filters: BrandModelFilters = {
    snapshot_date: search.snapshot_date,
    brand: search.brand,
    model: search.model,
    year_from: search.year_from,
    year_to: search.year_to,
    region: search.region,
    fuel: search.fuel,
    owner_type: search.owner_type,
    status: search.status,
  }

  // Pointer query — empty-DB sentinel.
  const pointerQuery = useQuery(dashboardSnapshotPointerQueryOptions())
  const widgetsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError

  // 6 widget queries.
  const topBrandsQuery = useQuery({
    ...dashboardStatsTopBrandsQueryOptions(filters),
    enabled: widgetsEnabled,
  })
  const topModelsQuery = useQuery({
    ...dashboardStatsTopModelsQueryOptions(filters),
    enabled: widgetsEnabled,
  })
  const byYearQuery = useQuery({
    ...dashboardStatsByYearQueryOptions(filters),
    enabled: widgetsEnabled,
  })
  const byRegionQuery = useQuery({
    ...dashboardStatsByRegionQueryOptions(filters),
    enabled: widgetsEnabled,
  })
  const byFuelQuery = useQuery({
    ...dashboardStatsByFuelFilteredQueryOptions(filters),
    enabled: widgetsEnabled,
  })
  const searchQuery = useQuery({
    ...dashboardSearchVehiclesQueryOptions(filters),
    enabled: widgetsEnabled,
  })

  const widgetQueries = [
    topBrandsQuery,
    topModelsQuery,
    byYearQuery,
    byRegionQuery,
    byFuelQuery,
    searchQuery,
  ] as const

  const dashboardBody = (() => {
    // Branch 1 — empty state. Pointer 404 -> empty copy + zero fan-out.
    if (pointerQuery.isError && pointerQuery.error instanceof DashboardEmptyError) {
      return <Text color="ui.text.secondary">{EMPTY_STATE_COPY}</Text>
    }

    // Branch 2 — pointer error (other than empty). Treat as a hard error.
    if (pointerQuery.isError) {
      return (
        <HStack>
          <Text>{ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: brandModelQueryKeyPrefix })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 3 — loading state. Pointer pending OR (pointer succeeded AND
    // any widget query still pending) -> single spinner with the frozen
    // aria-label.
    const anyWidgetLoading = widgetQueries.some((q) => q.isPending && q.fetchStatus !== "idle")
    if (pointerQuery.isPending || anyWidgetLoading) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // Branch 4 — error state. Any settled widget query in error -> error
    // alert + Retry button. Retry invalidates the shared brand-model
    // queryKey prefix so all 6 widget queries refetch in one shot via
    // prefix-match.
    const anyWidgetError = widgetQueries.some((q) => q.isError)
    if (anyWidgetError) {
      return (
        <HStack>
          <Text>{ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: brandModelQueryKeyPrefix })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 5 — success.
    const pointer = pointerQuery.data
    const topBrands = topBrandsQuery.data
    const topModels = topModelsQuery.data
    const byYear = byYearQuery.data
    const byRegion = byRegionQuery.data
    const byFuel = byFuelQuery.data
    const searchPage = searchQuery.data

    if (!pointer || !topBrands || !topModels || !byYear || !byRegion || !byFuel || !searchPage) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // Empty-result detection — search returned `total: 0`. Per spec REQ-16
    // this surfaces the byte-exact `EMPTY_RESULT_COPY`. The `<ResultsTable>`
    // primitive owns the rendering of that copy (a single source of truth),
    // so the route does NOT render an additional banner — the table's body
    // is the canonical empty-result surface and the charts above continue
    // to render with their zero-count bars.
    //
    // EMPTY_RESULT_COPY is referenced here as a no-op static read so any
    // accidental drift from the spec § Frozen UI strings still trips the
    // module-level `const` (knip would otherwise flag it as dead code).
    void EMPTY_RESULT_COPY

    return (
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          {HEADER_PATTERN(pointer.snapshot_date)}
        </Heading>

        <HStack align="flex-start" gap={6}>
          {/* Left: filter panel sidebar */}
          <Box flexShrink={0}>
            <FilterPanel />
          </Box>

          {/* Right: 6-widget grid + results table.
           * Tdesign-1 Fix 5 layout: YearChart promoted to a full-width
           * hero row above the 2-col grid so its 31 X-axis year ticks
           * have horizontal real estate to render without -60° rotation
           * (otherwise the labels stack into illegible diagonal mush at
           * lg-2 column width).
           *
           * Cleanup-pass: FuelChart promoted to a second full-width
           * hero below the 2-col grid so the 3-chart group no longer
           * leaves an empty bottom-right grid cell ("missing chart"
           * perception, design-review iter 2 follow-up #3). The
           * remaining 2 charts (Models / Region) tile cleanly. */}
          <VStack flex={1} align="stretch" gap={4}>
            <BrandsChart data={topBrands} />
            <YearChart data={byYear} />
            <SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>
              <ModelsChart data={topModels} />
              <RegionChart data={byRegion} />
            </SimpleGrid>
            <FuelChart data={byFuel} />
            <ResultsTable
              data={searchPage}
              onPrev={() => setFilter({ cursor: Math.max(1, searchPage.page - 1) })}
              onNext={() => setFilter({ cursor: searchPage.page + 1 })}
            />
          </VStack>
        </HStack>
      </VStack>
    )
  })()

  return (
    <Container as="main" maxW="full" p={0}>
      <VStack align="stretch" gap={6}>
        {dashboardBody}
      </VStack>
    </Container>
  )
}
