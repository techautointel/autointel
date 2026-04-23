// Fuel & Emissions dashboard route at `/_layout/fuel-emissions.tsx` (T09).
//
// Mirrors the proven shell from `routes/_layout/index.tsx`:
//   - Authenticated route gated on `current_active_user` via `_layout`'s
//     `beforeLoad`.
//   - Pointer query (`/snapshots/latest`) gates the 7 stats fan-out — 404
//     yields the byte-exact empty-state copy without firing any
//     `/api/v1/vehicles/stats/*` request (REQ-9).
//   - Aggregate loading state: any pending stats query -> single Spinner
//     with the byte-exact `aria-label="Loading dashboard data"` (REQ-12).
//   - Aggregate error state: any failed stats query -> byte-exact alert
//     `Failed to load dashboard data.` + Retry button. Retry invalidates
//     the shared `dashboardStatsQueryKeyPrefix` so all 7 queries refetch
//     in one shot (REQ-13).
//
// 7-query fan-out (REQ-10) — 6 owned by this spec + 1 sibling-imported
// from `fleet-overview-emissions-widgets`:
//   1. dashboardStatsByFuelDetailQueryOptions          (REQ-1)
//   2. dashboardStatsEvAdoptionByYearQueryOptions      (REQ-2)
//   3. dashboardStatsByEmissionStandardQueryOptions    (sibling, REQ-11)
//   4. dashboardStatsCo2DistributionQueryOptions       (REQ-3)
//   5. dashboardStatsCo2ByCountyQueryOptions           (REQ-4)
//   6. dashboardStatsEuroByFuelQueryOptions            (REQ-5)
//   7. dashboardStatsCo2TotalQueryOptions              (REQ-6)
//
// Note that widget #3 (EmissionStandardChart) self-fetches via the sibling
// hook — but the route still owns the `useQuery` so the aggregate
// loading/error state covers it AND the Retry button's prefix-invalidation
// reliably triggers a refetch (the sibling factory uses
// `dashboardStatsQueryKeyPrefix`).
//
// Header pattern note: separator between "Fuel & emissions" and "data as
// of …" is the EM-DASH `—` (U+2014), NOT a hyphen-minus `-`. Asserted
// byte-exact in `-fuel-emissions.test.tsx`.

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
import { createFileRoute, useNavigate, useSearch } from "@tanstack/react-router"

import { UnknownToggle } from "@/components/Common/UnknownToggle"
import { Co2ByCountyChart } from "@/components/FuelEmissions/Co2ByCountyChart"
import { Co2DistributionChart } from "@/components/FuelEmissions/Co2DistributionChart"
import { EmissionStandardChart } from "@/components/FuelEmissions/EmissionStandardChart"
import { EuroByFuelChart } from "@/components/FuelEmissions/EuroByFuelChart"
import { EvAdoptionChart } from "@/components/FuelEmissions/EvAdoptionChart"
import { FuelDetailChart } from "@/components/FuelEmissions/FuelDetailChart"
import { TotalCo2Card } from "@/components/FuelEmissions/TotalCo2Card"
import {
  DashboardEmptyError,
  dashboardSnapshotPointerQueryOptions,
  dashboardStatsByEmissionStandardQueryOptions,
  dashboardStatsByFuelDetailQueryOptions,
  dashboardStatsCo2ByCountyQueryOptions,
  dashboardStatsCo2DistributionQueryOptions,
  dashboardStatsCo2TotalQueryOptions,
  dashboardStatsEuroByFuelQueryOptions,
  dashboardStatsEvAdoptionByYearQueryOptions,
  dashboardStatsQueryKeyPrefix,
} from "@/lib/dashboard"

// ---------------------------------------------------------------------------
// Frozen UI strings — DO NOT rephrase. See `spec.md` § Frozen UI strings and
// the matching assertions in `-fuel-emissions.test.tsx`.
// ---------------------------------------------------------------------------

const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
const LOADING_ARIA_LABEL = "Loading dashboard data"
const ERROR_COPY = "Failed to load dashboard data."
const HEADER_PATTERN = (date: string): string => `Fuel & emissions — data as of ${date}`
// polish-fuel-emissions REQ-1: byte-exact toggle copy passed into the
// shared `<UnknownToggle>` `label` prop. Distinct from Brand & Model's
// "Show anonymized records" — different framing for this dashboard's
// data-shape sparsity (NULL fuel/Euro buckets, not Nuasmeninta records).
const UNKNOWN_TOGGLE_LABEL = "Include unknown buckets"

// ---------------------------------------------------------------------------
// URL search schema (polish-fuel-emissions REQ-2 / REQ-7)
// ---------------------------------------------------------------------------

/**
 * Search shape: optional boolean `include_unknown`. Absent / undefined =
 * default OFF (toggle unchecked, charts hide Unknown buckets). Hand-rolled
 * narrowing (no runtime dep) — same pattern `brandModelSearchSchema` ships.
 */
export interface FuelEmissionsSearch {
  include_unknown?: boolean
}

function coerceBoolean(raw: unknown): boolean | undefined {
  if (raw === undefined || raw === null) return undefined
  if (typeof raw === "boolean") return raw
  if (typeof raw === "string") {
    if (raw === "true" || raw === "1") return true
    if (raw === "false" || raw === "0") return false
  }
  return undefined
}

export function fuelEmissionsSearchSchema(raw: Record<string, unknown>): FuelEmissionsSearch {
  const out: FuelEmissionsSearch = {}
  const includeUnknown = coerceBoolean(raw.include_unknown)
  // Only persist `true` in the search shape — `false` is the default and
  // should normalise to "absent" so the URL stays clean per spec
  // Constraints § URL semantics.
  if (includeUnknown === true) out.include_unknown = true
  return out
}

// ---------------------------------------------------------------------------
// Route definition
// ---------------------------------------------------------------------------

export const Route = createFileRoute("/_layout/fuel-emissions")({
  validateSearch: fuelEmissionsSearchSchema,
  component: FuelEmissionsPage,
})

export function FuelEmissionsPage() {
  const queryClient = useQueryClient()
  // `strict: false` — same canonical TanStack Router escape hatch
  // `useBrandModelFilters` ships. Keeps the existing state-machine tests
  // (which mount `<FuelEmissionsPage>` without a router harness) green
  // while the integration flow test exercises the full URL round-trip.
  const search = useSearch({ strict: false }) as Partial<FuelEmissionsSearch>
  const navigate = useNavigate()
  // polish-fuel-emissions REQ-2: derive `excludeUnknown` from the URL.
  // Toggle ON (`include_unknown=true`) -> excludeUnknown=false (charts
  // render full data). Toggle OFF / absent -> excludeUnknown=true.
  const excludeUnknown = !(search.include_unknown ?? false)

  // Pointer is the canonical "data exists" check (REQ-9). 404 ->
  // DashboardEmptyError -> empty state without fan-out. 200 -> fan out 7.
  const pointerQuery = useQuery(dashboardSnapshotPointerQueryOptions())
  const statsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError

  // 6 owned + 1 sibling = 7 stats queries. Each enabled only after the
  // pointer succeeds.
  const statsByFuelDetailQuery = useQuery({
    ...dashboardStatsByFuelDetailQueryOptions(),
    enabled: statsEnabled,
  })
  const statsEvAdoptionQuery = useQuery({
    ...dashboardStatsEvAdoptionByYearQueryOptions(),
    enabled: statsEnabled,
  })
  const statsByEmissionStandardQuery = useQuery({
    ...dashboardStatsByEmissionStandardQueryOptions(),
    enabled: statsEnabled,
  })
  const statsCo2DistributionQuery = useQuery({
    ...dashboardStatsCo2DistributionQueryOptions(),
    enabled: statsEnabled,
  })
  const statsCo2ByCountyQuery = useQuery({
    ...dashboardStatsCo2ByCountyQueryOptions(),
    enabled: statsEnabled,
  })
  const statsEuroByFuelQuery = useQuery({
    ...dashboardStatsEuroByFuelQueryOptions(),
    enabled: statsEnabled,
  })
  const statsCo2TotalQuery = useQuery({
    ...dashboardStatsCo2TotalQueryOptions(),
    enabled: statsEnabled,
  })

  const statsQueries = [
    statsByFuelDetailQuery,
    statsEvAdoptionQuery,
    statsByEmissionStandardQuery,
    statsCo2DistributionQuery,
    statsCo2ByCountyQuery,
    statsEuroByFuelQuery,
    statsCo2TotalQuery,
  ] as const

  const dashboardBody = (() => {
    // Branch 1 — empty state (REQ-9). Pointer 404 modeled as
    // `DashboardEmptyError`. Skip the stats fan-out entirely.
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
              void queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 3 — loading state (REQ-12). Pointer pending OR (pointer
    // succeeded AND any stats query still pending) -> single spinner with
    // the frozen aria-label.
    const anyStatsLoading = statsQueries.some((q) => q.isPending && q.fetchStatus !== "idle")
    if (pointerQuery.isPending || anyStatsLoading) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // Branch 4 — error state (REQ-13). Any settled stats query in error ->
    // alert + Retry button. Retry invalidates the shared
    // ['vehicles', 'stats'] prefix so all 7 stats queries refetch.
    const anyStatsError = statsQueries.some((q) => q.isError)
    if (anyStatsError) {
      return (
        <HStack>
          <Text>{ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 5 — success.
    const pointer = pointerQuery.data
    const co2Total = statsCo2TotalQuery.data
    if (!pointer || !co2Total) {
      // Defensive — should be unreachable since the loading / error branches
      // above already short-circuited.
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    return (
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          {HEADER_PATTERN(pointer.snapshot_date)}
        </Heading>

        {/*
          polish-fuel-emissions REQ-1 / REQ-2: shared `<UnknownToggle>`
          mounted ABOVE the first chart `Card.Root` in DOM order. URL is
          source of truth — toggle ON encodes `?include_unknown=true`,
          toggle OFF strips the param so the URL stays clean on default.
        */}
        <UnknownToggle
          label={UNKNOWN_TOGGLE_LABEL}
          checked={!excludeUnknown}
          onChange={(next) => {
            void navigate({
              // `as never` matches the test-harness escape hatch the
              // sibling `useBrandModelFilters` uses — keeps the typed
              // routeTree.gen pinning happy when the route id isn't
              // registered in the harness.
              to: "/fuel-emissions" as never,
              search: next ? { include_unknown: true } : {},
            })
          }}
        />

        <TotalCo2Card data={co2Total} />

        <Box>
          {/*
            Hero/full-width layout (design-review iter 1, fix #5 / rubric §11 #2).
            The two most data-dense charts (`Co2DistributionChart` with 22 bins,
            `EuroByFuelChart` with 17×8 = 136 cells) get full-width hero slots
            so they have ~870px instead of ~426px to render their X-axis labels
            and bar widths cleanly. The remaining four charts tile in a 2-col
            grid below the hero.
          */}
          <VStack align="stretch" gap={4}>
            {/* Hero: most data-dense — full width */}
            <Co2DistributionChart data={statsCo2DistributionQuery.data?.items ?? []} />
            <SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>
              <FuelDetailChart
                data={statsByFuelDetailQuery.data?.items ?? []}
                excludeUnknown={excludeUnknown}
              />
              <EvAdoptionChart
                data={statsEvAdoptionQuery.data?.items ?? []}
                excludeUnknown={excludeUnknown}
              />
              <EmissionStandardChart />
              <Co2ByCountyChart data={statsCo2ByCountyQuery.data?.items ?? []} />
            </SimpleGrid>
            <EuroByFuelChart
              data={statsEuroByFuelQuery.data?.items ?? []}
              excludeUnknown={excludeUnknown}
            />
          </VStack>
        </Box>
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
