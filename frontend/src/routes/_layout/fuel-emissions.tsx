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
import { createFileRoute } from "@tanstack/react-router"

import { Co2ByCountyChart } from "@/components/FuelEmissions/Co2ByCountyChart"
import { Co2DistributionChart } from "@/components/FuelEmissions/Co2DistributionChart"
import { EmissionStandardChart } from "@/components/FuelEmissions/EmissionStandardChart"
import { EuroByFuelChart } from "@/components/FuelEmissions/EuroByFuelChart"
import { EvAdoptionChart } from "@/components/FuelEmissions/EvAdoptionChart"
import { FuelDetailChart } from "@/components/FuelEmissions/FuelDetailChart"
import { TotalCo2Card } from "@/components/FuelEmissions/TotalCo2Card"
import { useAuth } from "@/hooks/useAuth"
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

// ---------------------------------------------------------------------------
// Route definition
// ---------------------------------------------------------------------------

export const Route = createFileRoute("/_layout/fuel-emissions")({
  component: FuelEmissionsPage,
})

export function FuelEmissionsPage() {
  const queryClient = useQueryClient()
  const { user } = useAuth()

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

        <TotalCo2Card data={co2Total} />

        <Box>
          <SimpleGrid columns={{ base: 1, md: 2, lg: 3 }} gap={4}>
            {/* REQ-10 fixed widget order */}
            <FuelDetailChart data={statsByFuelDetailQuery.data?.items ?? []} />
            <EvAdoptionChart data={statsEvAdoptionQuery.data?.items ?? []} />
            <EmissionStandardChart />
            <Co2DistributionChart data={statsCo2DistributionQuery.data?.items ?? []} />
            <Co2ByCountyChart data={statsCo2ByCountyQuery.data?.items ?? []} />
            <EuroByFuelChart data={statsEuroByFuelQuery.data?.items ?? []} />
          </SimpleGrid>
        </Box>
      </VStack>
    )
  })()

  return (
    <Container as="main" maxW="full" p={0}>
      <VStack align="stretch" gap={6}>
        {user?.email && (
          <Text fontSize="lg" color="ui.text.secondary">
            Welcome, {user.email}
          </Text>
        )}
        {dashboardBody}
      </VStack>
    </Container>
  )
}
