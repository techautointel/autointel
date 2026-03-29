// Fleet Overview dashboard route at `/_layout/index.tsx` (T05).
//
// Replaces the previous placeholder. T05 ships the SHELL only — header strip,
// totals card, plus loading / error / empty branches — with a placeholder
// `<div data-testid="charts-grid" />` that T06 fills with the 5 Recharts
// visualisations.
//
// The four byte-frozen UI strings (REQ-9 / REQ-10 / REQ-11 / REQ-12) are
// hoisted into module-level `const`s referenced by both the component and
// the vitest assertions in `-index.test.tsx`, so any drift trips the gate.
//
// Header pattern note: the separator between "Lithuanian vehicle fleet" and
// "data as of …" is the EM-DASH `—` (U+2014), NOT a hyphen-minus `-`. This
// is asserted byte-exact in the test.
//
// REQ-9: when `/snapshots/latest` returns 404 (modeled as
// `DashboardEmptyError`), render the empty-state copy and DO NOT fan out the
// 6 `/stats/*` queries. The pointer's queryKey gates all 6 stats queries via
// the `enabled: !!pointerQuery.data` flag — which works because react-query
// keeps the disabled queries in `pending` state without firing their
// `queryFn`. The aggregate-loading check (`isLoading` for any of the 7) only
// triggers the spinner once the pointer is enabled too, so the loading
// branch never blocks empty / error rendering.
//
// REQ-12 retry: the Retry button calls
// `queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })`
// to refetch ALL 6 stats queries via prefix-match in one shot. The pointer
// is intentionally not invalidated by Retry — it has its own staleTime and
// is the gate for the whole tree; refetching it would race with the stats
// refetch.

import {
  Button,
  Card,
  Container,
  HStack,
  SimpleGrid,
  Spinner,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

import { AgeChart } from "@/components/FleetOverview/AgeChart"
import { CategoryChart } from "@/components/FleetOverview/CategoryChart"
import { CountyChart } from "@/components/FleetOverview/CountyChart"
import { FuelChart } from "@/components/FleetOverview/FuelChart"
import { OwnerTypeChart } from "@/components/FleetOverview/OwnerTypeChart"
import { useAuth } from "@/hooks/useAuth"
import {
  DashboardEmptyError,
  dashboardSnapshotPointerQueryOptions,
  dashboardStatsByAgeQueryOptions,
  dashboardStatsByCategoryQueryOptions,
  dashboardStatsByCountyQueryOptions,
  dashboardStatsByFuelQueryOptions,
  dashboardStatsByOwnerTypeQueryOptions,
  dashboardStatsQueryKeyPrefix,
  dashboardStatsTotalQueryOptions,
} from "@/lib/dashboard"

// ---------------------------------------------------------------------------
// Frozen UI strings — DO NOT rephrase. See `spec.md` § Frozen UI strings and
// the matching assertions in `-index.test.tsx`.
// ---------------------------------------------------------------------------

const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
const LOADING_ARIA_LABEL = "Loading dashboard data"
const ERROR_COPY = "Failed to load dashboard data."
const HEADER_PATTERN = (date: string) => `Lithuanian vehicle fleet — data as of ${date}`

// ---------------------------------------------------------------------------
// Route definition
// ---------------------------------------------------------------------------

export const Route = createFileRoute("/_layout/")({
  component: FleetOverviewPage,
})

export function FleetOverviewPage() {
  const queryClient = useQueryClient()
  const { user } = useAuth()

  // The pointer is the canonical "data exists" check (REQ-9). On 404
  // (DashboardEmptyError) the dashboard renders the empty state without
  // fanning out the 6 stats fetches. On 200 the 6 stats queries enable.
  const pointerQuery = useQuery(dashboardSnapshotPointerQueryOptions())

  const statsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError
  const statsTotalQuery = useQuery({
    ...dashboardStatsTotalQueryOptions(),
    enabled: statsEnabled,
  })
  const statsByCategoryQuery = useQuery({
    ...dashboardStatsByCategoryQueryOptions(),
    enabled: statsEnabled,
  })
  const statsByFuelQuery = useQuery({
    ...dashboardStatsByFuelQueryOptions(),
    enabled: statsEnabled,
  })
  const statsByOwnerTypeQuery = useQuery({
    ...dashboardStatsByOwnerTypeQueryOptions(),
    enabled: statsEnabled,
  })
  const statsByCountyQuery = useQuery({
    ...dashboardStatsByCountyQueryOptions(),
    enabled: statsEnabled,
  })
  const statsByAgeQuery = useQuery({
    ...dashboardStatsByAgeQueryOptions(),
    enabled: statsEnabled,
  })

  const statsQueries = [
    statsTotalQuery,
    statsByCategoryQuery,
    statsByFuelQuery,
    statsByOwnerTypeQuery,
    statsByCountyQuery,
    statsByAgeQuery,
  ] as const

  // Compute the dashboard body once via a discriminated branch. The wrapping
  // <Container> + greeting render once at the bottom so the auth-1 REQ-8
  // "Welcome, {email}" contract holds across every branch (loading / empty
  // / error / success) without duplicating chrome.
  const dashboardBody = (() => {
    // Branch 1 — empty state (REQ-9). Pointer 404 (modeled as
    // `DashboardEmptyError`) means no snapshot has been ingested. Skip the
    // fan-out entirely.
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

    // Branch 3 — loading state (REQ-11). Pointer pending OR (pointer succeeded
    // AND any stats query still pending) -> single spinner with the frozen
    // aria-label.
    const anyStatsLoading = statsQueries.some((q) => q.isPending && q.fetchStatus !== "idle")
    if (pointerQuery.isPending || anyStatsLoading) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // Branch 4 — error state (REQ-12). Any settled stats query in error ->
    // render the alert with the byte-exact copy + Retry button. Retry
    // invalidates the shared `["vehicles", "stats"]` prefix so all 6 stats
    // queries refetch in one shot via prefix-match.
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

    // Branch 5 — success. Render header + totals card + charts-grid placeholder
    // (T06 fills it with 5 Recharts visualisations).
    const pointer = pointerQuery.data
    const total = statsTotalQuery.data
    if (!pointer || !total) {
      // Defensive — should be unreachable since the loading / error branches
      // above already short-circuited. Render the spinner so the dashboard
      // never crashes.
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    return (
      <VStack align="stretch" gap={6}>
        <Text fontSize="3xl" fontWeight="bold" color="ui.text.primary">
          {HEADER_PATTERN(pointer.snapshot_date)}
        </Text>

        <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
          <Card.Body p={6}>
            <VStack align="stretch" gap={2}>
              <Text fontSize="5xl" fontWeight="bold" color="ui.text.primary">
                {total.total_active}
              </Text>
              <Text fontSize="sm" color="ui.text.secondary">
                Active vehicles
              </Text>
              <Text fontSize="sm" color="ui.text.muted">
                Deregistered: {total.total_deregistered}
              </Text>
              <Text fontSize="sm" color="ui.text.muted">
                Total: {total.total}
              </Text>
            </VStack>
          </Card.Body>
        </Card.Root>

        <SimpleGrid data-testid="charts-grid" columns={{ base: 1, md: 2, lg: 3 }} gap={4}>
          <CategoryChart data={statsByCategoryQuery.data?.items ?? []} />
          <FuelChart data={statsByFuelQuery.data?.items ?? []} />
          <OwnerTypeChart data={statsByOwnerTypeQuery.data?.items ?? []} />
          <CountyChart data={statsByCountyQuery.data?.items ?? []} />
          <AgeChart data={statsByAgeQuery.data?.items ?? []} />
        </SimpleGrid>
      </VStack>
    )
  })()

  return (
    <Container maxW="full" p={0}>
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
