// Age & Mileage dashboard route at `/_layout/age-mileage` (T14).
//
// T14 ships the SHELL only — header line + loading / error / empty branches —
// with a placeholder `<div data-testid="widgets-grid" />` that T15 fills with
// the 7 widgets (production-year, first-LT-reg-year, mileage, age×mileage
// matrix, body-type, avg-mileage-by-age, high-mileage-segments).
//
// The four byte-frozen UI strings (REQ-9 / REQ-10 / REQ-11 / REQ-13) are
// hoisted into module-level `const`s referenced by both the component and
// the vitest assertions in `-age-mileage.test.tsx`, so any drift trips the
// gate.
//
// Header pattern note: the separator between "Vehicle age and mileage" and
// "data as of …" is the EM-DASH `—` (U+2014), NOT a hyphen-minus `-`. This
// is asserted byte-exact in the test.
//
// REQ-9: when `/snapshots/latest` returns 404 (modeled as
// `DashboardEmptyError`), render the empty-state copy and DO NOT fan out the
// 7 `/stats/*` queries. The pointer's queryKey gates all 7 stats queries via
// the `enabled: !!pointerQuery.data` flag — react-query keeps disabled
// queries in `pending` state without firing their `queryFn`, so the
// fan-out genuinely never happens on empty.
//
// Retry: the Retry button calls
// `queryClient.invalidateQueries({ queryKey: dashboardStatsQueryKeyPrefix })`
// to refetch ALL 7 stats queries via prefix-match in one shot. The pointer
// is intentionally not invalidated by Retry — it has its own staleTime and
// is the gate for the whole tree; refetching it would race with the stats
// refetch.

import {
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

import { AgeMileageMatrix } from "@/components/AgeMileage/AgeMileageMatrix"
import { AvgMileageByAgeLine } from "@/components/AgeMileage/AvgMileageByAgeLine"
import { BodyTypeChart } from "@/components/AgeMileage/BodyTypeChart"
import { FirstLtRegYearChart } from "@/components/AgeMileage/FirstLtRegYearChart"
import { HighMileageSegmentsTable } from "@/components/AgeMileage/HighMileageSegmentsTable"
import { MileageChart } from "@/components/AgeMileage/MileageChart"
import { ProductionYearChart } from "@/components/AgeMileage/ProductionYearChart"
import {
  DashboardEmptyError,
  dashboardSnapshotPointerQueryOptions,
  dashboardStatsAgeMileageMatrixQueryOptions,
  dashboardStatsAvgMileageByAgeQueryOptions,
  dashboardStatsByBodyTypeQueryOptions,
  dashboardStatsByFirstLtRegYearQueryOptions,
  dashboardStatsByMileageQueryOptions,
  dashboardStatsByProductionYearQueryOptions,
  dashboardStatsHighMileageSegmentsQueryOptions,
  dashboardStatsQueryKeyPrefix,
} from "@/lib/dashboard"

// ---------------------------------------------------------------------------
// Frozen UI strings — DO NOT rephrase. See `spec.md` § Frozen UI strings and
// the matching assertions in `-age-mileage.test.tsx`.
// ---------------------------------------------------------------------------

const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
const LOADING_ARIA_LABEL = "Loading age and mileage data"
const ERROR_COPY = "Failed to load age and mileage data."
const HEADER_PATTERN = (date: string) => `Vehicle age and mileage — data as of ${date}`

// ---------------------------------------------------------------------------
// Route definition
// ---------------------------------------------------------------------------

export const Route = createFileRoute("/_layout/age-mileage")({
  component: AgeMileagePage,
})

export function AgeMileagePage() {
  const queryClient = useQueryClient()

  // Pointer is the canonical "data exists" check (REQ-9). On 404 the
  // dashboard renders the empty state without fanning out the 7 stats
  // fetches. On 200 the 7 stats queries enable.
  const pointerQuery = useQuery(dashboardSnapshotPointerQueryOptions())

  const statsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError

  const productionYearQuery = useQuery({
    ...dashboardStatsByProductionYearQueryOptions(),
    enabled: statsEnabled,
  })
  const firstLtRegYearQuery = useQuery({
    ...dashboardStatsByFirstLtRegYearQueryOptions(),
    enabled: statsEnabled,
  })
  const byMileageQuery = useQuery({
    ...dashboardStatsByMileageQueryOptions(),
    enabled: statsEnabled,
  })
  const ageMileageMatrixQuery = useQuery({
    ...dashboardStatsAgeMileageMatrixQueryOptions(),
    enabled: statsEnabled,
  })
  const byBodyTypeQuery = useQuery({
    ...dashboardStatsByBodyTypeQueryOptions(),
    enabled: statsEnabled,
  })
  const avgMileageByAgeQuery = useQuery({
    ...dashboardStatsAvgMileageByAgeQueryOptions(),
    enabled: statsEnabled,
  })
  const highMileageSegmentsQuery = useQuery({
    ...dashboardStatsHighMileageSegmentsQueryOptions(),
    enabled: statsEnabled,
  })

  const statsQueries = [
    productionYearQuery,
    firstLtRegYearQuery,
    byMileageQuery,
    ageMileageMatrixQuery,
    byBodyTypeQuery,
    avgMileageByAgeQuery,
    highMileageSegmentsQuery,
  ] as const

  const dashboardBody = (() => {
    // Branch 1 — empty state (REQ-9). Pointer 404 (`DashboardEmptyError`)
    // means no snapshot has been ingested. Skip the fan-out entirely.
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
              void queryClient.invalidateQueries({
                queryKey: dashboardStatsQueryKeyPrefix,
              })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 3 — loading. Pointer pending OR (pointer succeeded AND any stats
    // query still pending) → single spinner with the frozen aria-label.
    const anyStatsLoading = statsQueries.some((q) => q.isPending && q.fetchStatus !== "idle")
    if (pointerQuery.isPending || anyStatsLoading) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // Branch 4 — error state. Any settled stats query in error → render the
    // alert with the byte-exact copy + Retry button. Retry invalidates the
    // shared `["vehicles", "stats"]` prefix so all 7 stats queries refetch in
    // one shot via prefix-match.
    const anyStatsError = statsQueries.some((q) => q.isError)
    if (anyStatsError) {
      return (
        <HStack>
          <Text>{ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({
                queryKey: dashboardStatsQueryKeyPrefix,
              })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 5 — success. Header + widgets-grid placeholder (T15 fills it).
    const pointer = pointerQuery.data
    if (!pointer) {
      // Defensive — should be unreachable since the loading / error branches
      // above already short-circuited.
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // TS-narrow each query result. The aggregate-loading branch above
    // guarantees `q.isPending` is false for every stats query at this point,
    // and the aggregate-error branch guarantees `q.isError` is false — so
    // `q.data` is defined. The non-null assertion is safe and intentional.
    const productionYearData = productionYearQuery.data!
    const firstLtRegYearData = firstLtRegYearQuery.data!
    const byMileageData = byMileageQuery.data!
    const ageMileageMatrixData = ageMileageMatrixQuery.data!
    const byBodyTypeData = byBodyTypeQuery.data!
    const avgMileageByAgeData = avgMileageByAgeQuery.data!
    const highMileageSegmentsData = highMileageSegmentsQuery.data!

    return (
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          {HEADER_PATTERN(pointer.snapshot_date)}
        </Heading>

        <VStack data-testid="widgets-grid" align="stretch" gap={4}>
          <SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>
            <ProductionYearChart data={productionYearData} />
            <FirstLtRegYearChart data={firstLtRegYearData} />
            <MileageChart data={byMileageData} />
            <BodyTypeChart data={byBodyTypeData} />
            <AvgMileageByAgeLine data={avgMileageByAgeData} />
          </SimpleGrid>
          <AgeMileageMatrix data={ageMileageMatrixData} />
          <HighMileageSegmentsTable data={highMileageSegmentsData} />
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
