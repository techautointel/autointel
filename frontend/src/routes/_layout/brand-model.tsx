// Brand & Model dashboard route at `/_layout/brand-model.tsx`.
//
// polish-brand-model T18 + T19 reshape:
//   - 2-up SimpleGrid collapsed into a single-column `<VStack>` (REQ-3).
//   - `<FilterPanel>` removed — replaced with the canonical
//     `<FilterModal>` + `<ActiveFilterChips>` from FleetDatabase + the
//     `<UnknownToggle>` shared component (REQ-1, REQ-5).
//   - Four new widgets mounted below the existing chart group (REQ-4):
//     * <AgeMileageHeatmapPerBrand>
//     * <CountyByTopModelsMatrix>
//     * <AvgMileageByRegYearLine>
//     * <BrandFuelMixOverTimeArea>

import { Box, Button, Container, Heading, HStack, Spinner, Text, VStack } from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"

import { AgeMileageHeatmapPerBrand } from "@/components/BrandModel/AgeMileageHeatmapPerBrand"
import { AvgMileageByRegYearLine } from "@/components/BrandModel/AvgMileageByRegYearLine"
import { BrandFuelMixOverTimeArea } from "@/components/BrandModel/BrandFuelMixOverTimeArea"
import { BrandsChart } from "@/components/BrandModel/BrandsChart"
import { CountyByTopModelsMatrix } from "@/components/BrandModel/CountyByTopModelsMatrix"
import { FuelChart } from "@/components/BrandModel/FuelChart"
import { ModelsChart } from "@/components/BrandModel/ModelsChart"
import { RegionChart } from "@/components/BrandModel/RegionChart"
import { ResultsTable } from "@/components/BrandModel/ResultsTable"
import { YearChart } from "@/components/BrandModel/YearChart"
import { UnknownToggle } from "@/components/Common/UnknownToggle"
import { ActiveFilterChips } from "@/components/FleetDatabase/ActiveFilterChips"
import { FilterModal } from "@/components/FleetDatabase/FilterModal"
import { brandModelSearchSchema, useBrandModelFilters } from "@/hooks/useBrandModelFilters"
import {
  brandModelQueryKeyPrefix,
  dashboardSearchVehiclesQueryOptions,
  dashboardStatsAgeMileageHeatmapQueryOptions,
  dashboardStatsAvgMileageByRegYearQueryOptions,
  dashboardStatsBrandFuelMixOverTimeQueryOptions,
  dashboardStatsByFuelFilteredQueryOptions,
  dashboardStatsByRegionQueryOptions,
  dashboardStatsByYearQueryOptions,
  dashboardStatsCountyByTopModelsQueryOptions,
  dashboardStatsTopBrandsQueryOptions,
  dashboardStatsTopModelsQueryOptions,
  DashboardEmptyError,
  type BrandModelFilters,
} from "@/lib/brand-model"
import { dashboardSnapshotPointerQueryOptions } from "@/lib/dashboard"
import type { FilterSpec } from "@/lib/fleet"

// ---------------------------------------------------------------------------
// Frozen UI strings.
// ---------------------------------------------------------------------------

const HEADER_PATTERN = (date: string): string => `Brand & Model — data as of ${date}`
const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
const LOADING_ARIA_LABEL = "Loading brand & model data"
const ERROR_COPY = "Failed to load brand & model data."
const UNKNOWN_TOGGLE_LABEL = "Show anonymized records"

export const Route = createFileRoute("/_layout/brand-model")({
  validateSearch: brandModelSearchSchema,
  component: BrandModelPage,
})

// Map a FilterSpec returned by FilterModal back into BrandModelFilters
// shape used by this dashboard.
function specToBrandModelFilters(spec: FilterSpec): Partial<BrandModelFilters> {
  const out: Partial<BrandModelFilters> = {}
  if (spec.marke?.in.length) out.brand = [...spec.marke.in]
  if (spec.komercinis_pav?.contains) out.model = [spec.komercinis_pav.contains]
  if (spec.apskritis_code?.in.length) out.region = [...spec.apskritis_code.in]
  // Production-bug fix: ``FilterModal`` ships the 8 derived ``fuel_category``
  // bucket codes (``diesel``, ``petrol``, ...). Route them to the new
  // ``fuel_category`` axis (direct column on ``vehicle_snapshots``) — NOT
  // the legacy ``fuel`` axis, which goes through the ``Degalai.code`` FK
  // lookup whose values are RAW (``Dyzelinas`` / ``Benzinas``) and never
  // match derived buckets.
  if (spec.fuel_category?.in.length) out.fuel_category = [...spec.fuel_category.in]
  if (spec.kategorija_klase_code?.in.length) {
    out.kategorija_klase_code = [...spec.kategorija_klase_code.in]
  }
  if (spec.kilmes_salis?.in.length) out.kilmes_salis = [...spec.kilmes_salis.in]
  if (spec.gamybos_metai?.gte != null) out.gamybos_metai_gte = Number(spec.gamybos_metai.gte)
  if (spec.gamybos_metai?.lte != null) out.gamybos_metai_lte = Number(spec.gamybos_metai.lte)
  if (spec.rida?.gte != null) out.rida_gte = Number(spec.rida.gte)
  if (spec.rida?.lte != null) out.rida_lte = Number(spec.rida.lte)
  if (spec.dae_statusas_code?.eq) {
    const s = spec.dae_statusas_code.eq
    if (s === "T" || s === "N") out.status = s
  }
  return out
}

// Project the route's BrandModelFilters back into a FilterSpec shape so
// FilterModal can seed its initial state.
function brandModelFiltersToSpec(filters: BrandModelFilters): FilterSpec {
  const spec: FilterSpec = {}
  if (filters.brand?.length) spec.marke = { in: [...filters.brand] }
  if (filters.region?.length) spec.apskritis_code = { in: [...filters.region] }
  if (filters.fuel_category?.length) spec.fuel_category = { in: [...filters.fuel_category] }
  if (filters.kategorija_klase_code?.length) {
    spec.kategorija_klase_code = { in: [...filters.kategorija_klase_code] }
  }
  if (filters.kilmes_salis?.length) {
    spec.kilmes_salis = { in: [...filters.kilmes_salis] }
  }
  if (filters.gamybos_metai_gte != null || filters.gamybos_metai_lte != null) {
    spec.gamybos_metai = {
      gte: filters.gamybos_metai_gte ?? null,
      lte: filters.gamybos_metai_lte ?? null,
    } as never
  }
  if (filters.rida_gte != null || filters.rida_lte != null) {
    spec.rida = {
      gte: filters.rida_gte ?? null,
      lte: filters.rida_lte ?? null,
    } as never
  }
  if (filters.status) spec.dae_statusas_code = { eq: filters.status }
  return spec
}

export function BrandModelPage() {
  const queryClient = useQueryClient()
  const { filters: search, setFilter } = useBrandModelFilters()
  const [filterModalOpen, setFilterModalOpen] = useState(false)

  const filters: BrandModelFilters = {
    snapshot_date: search.snapshot_date,
    brand: search.brand,
    model: search.model,
    year_from: search.year_from,
    year_to: search.year_to,
    region: search.region,
    fuel: search.fuel,
    fuel_category: search.fuel_category,
    owner_type: search.owner_type,
    status: search.status,
    include_unknown: search.include_unknown,
    kategorija_klase_code: search.kategorija_klase_code,
    kilmes_salis: search.kilmes_salis,
    gamybos_metai_gte: search.gamybos_metai_gte,
    gamybos_metai_lte: search.gamybos_metai_lte,
    rida_gte: search.rida_gte,
    rida_lte: search.rida_lte,
  }

  // Pointer query — empty-DB sentinel.
  const pointerQuery = useQuery(dashboardSnapshotPointerQueryOptions())
  const widgetsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError

  // 6 existing widget queries + 4 new ones.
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
  const ageMileageHeatmapQuery = useQuery({
    ...dashboardStatsAgeMileageHeatmapQueryOptions(
      filters,
      filters.brand?.length === 1 ? filters.brand[0] : undefined,
    ),
    enabled: widgetsEnabled,
  })
  const countyByTopModelsQuery = useQuery({
    ...dashboardStatsCountyByTopModelsQueryOptions(filters),
    enabled: widgetsEnabled,
  })
  const avgMileageByRegYearQuery = useQuery({
    ...dashboardStatsAvgMileageByRegYearQueryOptions(filters),
    enabled: widgetsEnabled,
  })
  const brandFuelMixQuery = useQuery({
    ...dashboardStatsBrandFuelMixOverTimeQueryOptions(
      filters,
      filters.brand?.length === 1 ? filters.brand[0] : undefined,
    ),
    enabled: widgetsEnabled,
  })

  const widgetQueries = [
    topBrandsQuery,
    topModelsQuery,
    byYearQuery,
    byRegionQuery,
    byFuelQuery,
    searchQuery,
    ageMileageHeatmapQuery,
    countyByTopModelsQuery,
    avgMileageByRegYearQuery,
    brandFuelMixQuery,
  ] as const

  const dashboardBody = (() => {
    // Branch 1 — empty state.
    if (pointerQuery.isError && pointerQuery.error instanceof DashboardEmptyError) {
      return <Text color="ui.text.secondary">{EMPTY_STATE_COPY}</Text>
    }

    // Branch 2 — pointer error.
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

    // Branch 3 — loading state.
    const anyWidgetLoading = widgetQueries.some((q) => q.isPending && q.fetchStatus !== "idle")
    if (pointerQuery.isPending || anyWidgetLoading) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // Branch 4 — error state.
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
    const heatmapData = ageMileageHeatmapQuery.data
    const countyMatrixData = countyByTopModelsQuery.data
    const avgMileageData = avgMileageByRegYearQuery.data
    const brandFuelMixData = brandFuelMixQuery.data

    if (
      !pointer ||
      !topBrands ||
      !topModels ||
      !byYear ||
      !byRegion ||
      !byFuel ||
      !searchPage ||
      !heatmapData ||
      !countyMatrixData ||
      !avgMileageData ||
      !brandFuelMixData
    ) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    const initialSpec = brandModelFiltersToSpec(filters)

    return (
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          {HEADER_PATTERN(pointer.snapshot_date)}
        </Heading>

        {/* Top-of-page filter row: trigger + chips + UnknownToggle. */}
        <HStack align="flex-start" gap={4} flexWrap="wrap">
          <Button onClick={() => setFilterModalOpen(true)} aria-label="Open filters">
            Filters
          </Button>
          <Box flex="1">
            <ActiveFilterChips
              spec={initialSpec}
              onRemove={() => {
                // Empty handler — chip removal closes the chip but the
                // canonical state edit happens via the FilterModal.
              }}
              onClearAll={() => {
                setFilter({
                  brand: undefined,
                  model: undefined,
                  region: undefined,
                  fuel: undefined,
                  fuel_category: undefined,
                  kategorija_klase_code: undefined,
                  kilmes_salis: undefined,
                  gamybos_metai_gte: undefined,
                  gamybos_metai_lte: undefined,
                  rida_gte: undefined,
                  rida_lte: undefined,
                  status: undefined,
                })
              }}
            />
          </Box>
          <UnknownToggle
            label={UNKNOWN_TOGGLE_LABEL}
            checked={Boolean(filters.include_unknown)}
            onChange={(next) => setFilter({ include_unknown: next })}
          />
        </HStack>

        <FilterModal
          isOpen={filterModalOpen}
          initialSpec={initialSpec}
          onApply={(spec) => {
            const next = specToBrandModelFilters(spec)
            // Wipe stale axes that are no longer in the spec.
            setFilter({
              brand: next.brand ?? undefined,
              model: next.model ?? undefined,
              region: next.region ?? undefined,
              fuel: next.fuel ?? undefined,
              fuel_category: next.fuel_category ?? undefined,
              kategorija_klase_code: next.kategorija_klase_code ?? undefined,
              kilmes_salis: next.kilmes_salis ?? undefined,
              gamybos_metai_gte: next.gamybos_metai_gte,
              gamybos_metai_lte: next.gamybos_metai_lte,
              rida_gte: next.rida_gte,
              rida_lte: next.rida_lte,
              status: next.status,
            })
            setFilterModalOpen(false)
          }}
          onClose={() => setFilterModalOpen(false)}
        />

        {/* Single-column widget stack (REQ-3). */}
        <VStack align="stretch" gap={6}>
          <BrandsChart data={topBrands} />
          <YearChart data={byYear} />
          <ModelsChart data={topModels} />
          <RegionChart data={byRegion} />
          <FuelChart data={byFuel} />
          <ResultsTable
            data={searchPage}
            onPrev={() => setFilter({ cursor: Math.max(1, searchPage.page - 1) })}
            onNext={() => setFilter({ cursor: searchPage.page + 1 })}
          />
          {/* 4 new widgets in declared order (REQ-4). */}
          <AgeMileageHeatmapPerBrand data={heatmapData} />
          <CountyByTopModelsMatrix data={countyMatrixData} />
          <AvgMileageByRegYearLine data={avgMileageData} />
          <BrandFuelMixOverTimeArea data={brandFuelMixData} />
        </VStack>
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
