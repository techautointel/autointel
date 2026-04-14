// Import Origins dashboard route at `/_layout/import-origins` (T13).
//
// T13 ships the SHELL only — header line + loading / error / empty branches —
// with a placeholder `<div data-testid="charts-grid" />` that T14 fills with
// the 6 widgets (origin-bloc donut, origin bar, origin-by-year area,
// origin-by-county matrix, brand-by-origin stacked bar, avg-age-by-origin
// bar).
//
// The four byte-frozen UI strings (REQ-9 / REQ-10 / REQ-11 / REQ-13 in
// `spec.md` § Frozen UI strings) are hoisted into module-level `const`s
// referenced by both the component and the vitest assertions in
// `-import-origins.test.tsx`, so any drift trips the gate.
//
// Header pattern note: the separator between "Vehicle import origins" and
// "data as of …" is the EM-DASH `—` (U+2014), NOT a hyphen-minus `-`. This
// is asserted byte-exact in the test.
//
// REQ-9: when `/snapshots/latest` returns 404 (modeled as
// `DashboardEmptyError`), render the empty-state copy and DO NOT fan out the
// 6 `/stats/*` queries. The pointer's queryKey gates all 6 stats queries via
// the `enabled: !!pointerQuery.data` flag — react-query keeps disabled
// queries in `pending` state without firing their `queryFn`, so the
// fan-out genuinely never happens on empty.
//
// Retry: the Retry button calls
// `queryClient.invalidateQueries({ queryKey: importOriginsQueryKeyPrefix })`
// to refetch ALL 6 stats queries via prefix-match in one shot. The pointer
// is intentionally not invalidated by Retry — it has its own staleTime and
// is the gate for the whole tree; refetching it would race with the stats
// refetch.

import { Button, Container, Heading, HStack, Spinner, Text, VStack } from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

import { DashboardEmptyError, dashboardSnapshotPointerQueryOptions } from "@/lib/dashboard"
import {
  avgAgeByOriginQueryOptions,
  brandByOriginQueryOptions,
  byOriginQueryOptions,
  importOriginsQueryKeyPrefix,
  originBlocBreakdownQueryOptions,
  originByCountyQueryOptions,
  originByYearQueryOptions,
} from "@/lib/importOrigins"

// ---------------------------------------------------------------------------
// Frozen UI strings — DO NOT rephrase. See `spec.md` § Frozen UI strings and
// the matching assertions in `-import-origins.test.tsx`.
// ---------------------------------------------------------------------------

const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
const LOADING_ARIA_LABEL = "Loading import-origins dashboard"
const ERROR_COPY = "Failed to load import-origins data."
const HEADER_PATTERN = (date: string) => `Vehicle import origins — data as of ${date}`

// ---------------------------------------------------------------------------
// Route definition
// ---------------------------------------------------------------------------

export const Route = createFileRoute("/_layout/import-origins")({
  component: ImportOriginsPage,
})

export function ImportOriginsPage() {
  const queryClient = useQueryClient()

  // Pointer is the canonical "data exists" check (REQ-9). On 404 the
  // dashboard renders the empty state without fanning out the 6 stats
  // fetches. On 200 the 6 stats queries enable.
  const pointerQuery = useQuery(dashboardSnapshotPointerQueryOptions())

  const statsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError

  const byOriginQuery = useQuery({
    ...byOriginQueryOptions(),
    enabled: statsEnabled,
  })
  const originByYearQuery = useQuery({
    ...originByYearQueryOptions(),
    enabled: statsEnabled,
  })
  const originByCountyQuery = useQuery({
    ...originByCountyQueryOptions(),
    enabled: statsEnabled,
  })
  const brandByOriginQuery = useQuery({
    ...brandByOriginQueryOptions(),
    enabled: statsEnabled,
  })
  const avgAgeByOriginQuery = useQuery({
    ...avgAgeByOriginQueryOptions(),
    enabled: statsEnabled,
  })
  const originBlocBreakdownQuery = useQuery({
    ...originBlocBreakdownQueryOptions(),
    enabled: statsEnabled,
  })

  const statsQueries = [
    byOriginQuery,
    originByYearQuery,
    originByCountyQuery,
    brandByOriginQuery,
    avgAgeByOriginQuery,
    originBlocBreakdownQuery,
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
                queryKey: importOriginsQueryKeyPrefix,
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
    // shared `["vehicles", "stats", "import-origins"]` prefix so all 6 stats
    // queries refetch in one shot via prefix-match.
    const anyStatsError = statsQueries.some((q) => q.isError)
    if (anyStatsError) {
      return (
        <HStack>
          <Text>{ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({
                queryKey: importOriginsQueryKeyPrefix,
              })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 5 — success. Header + charts-grid placeholder (T14 fills it).
    const pointer = pointerQuery.data
    if (!pointer) {
      // Defensive — should be unreachable since the loading / error branches
      // above already short-circuited.
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    return (
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          {HEADER_PATTERN(pointer.snapshot_date)}
        </Heading>

        <div data-testid="charts-grid" />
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
