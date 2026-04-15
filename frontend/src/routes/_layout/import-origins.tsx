// Import Origins dashboard route at `/_layout/import-origins` (T13 + T14).
//
// T13 shipped the SHELL — header line + loading / error / empty branches —
// with a placeholder `<div data-testid="charts-grid" />`.
//
// T14 fills the grid with the 6 widgets in this canonical order:
//   1. <OriginBlocDonut data={blocData} />            (chart-origin-bloc)
//   2. <OriginBar data={byOriginData} />              (chart-origin-bar)
//   3. <OriginByYearArea data={byYearData} />         (chart-origin-year)
//   4. <OriginCountyMatrix data={byCountyData} />     (chart-origin-county)
//   5. <BrandByOriginBar data={brandData} />          (chart-brand-origin)
//   6. <AvgAgeByOriginBar data={avgAgeData} />        (chart-avg-age)
//
// Each widget is wrapped in a `<Box data-testid="…">` so the integration
// tests can locate it by id — the assertion is structural, not visual. The
// `data` prop is non-null-asserted because Branch 4 (any-stats-pending) and
// Branch 3 (any-stats-error) above already short-circuited; once we reach
// Branch 5 every `useQuery.data` is defined.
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

import {
  Box,
  Button,
  Card,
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
import { FiGlobe, FiHelpCircle, FiHome, FiNavigation } from "react-icons/fi"

import { AvgAgeByOriginBar } from "@/components/ImportOrigins/AvgAgeByOriginBar"
import { BrandByOriginBar } from "@/components/ImportOrigins/BrandByOriginBar"
import { OriginBar } from "@/components/ImportOrigins/OriginBar"
import { OriginBlocDonut } from "@/components/ImportOrigins/OriginBlocDonut"
import { OriginByYearArea } from "@/components/ImportOrigins/OriginByYearArea"
import { OriginCountyMatrix } from "@/components/ImportOrigins/OriginCountyMatrix"
import type { BlocBreakdownItem } from "@/lib/importOrigins"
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

    // Branch 5 — success. Header + 6-widget grid (T14).
    const pointer = pointerQuery.data
    if (!pointer) {
      // Defensive — should be unreachable since the loading / error branches
      // above already short-circuited.
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // TS-narrow each query result. Branches 3 & 4 above guarantee that no
    // stats query is `isPending` and none is `isError`, so `q.data` is
    // defined for all 6 — the non-null assertions are safe.
    const blocData = originBlocBreakdownQuery.data!
    const byOriginData = byOriginQuery.data!
    const byYearData = originByYearQuery.data!
    const byCountyData = originByCountyQuery.data!
    const brandData = brandByOriginQuery.data!
    const avgAgeData = avgAgeByOriginQuery.data!

    // KPI tile metadata — Domestic / EU / Non-EU / Unknown bloc counts
    // surfaced as headline metrics (cleanup pass — design-review iter 1
    // fix #5 / rubric §11 #1). The per-bloc gradient mirrors the visual
    // identity used for slice fills in `OriginBlocDonut`.
    const KPI_NUMBER_FORMATTER = new Intl.NumberFormat("en-US")
    const blocByName = new Map<string, number>()
    for (const item of blocData.items) {
      blocByName.set(item.bloc, item.count)
    }
    const kpiTiles: ReadonlyArray<{
      bloc: BlocBreakdownItem["bloc"]
      icon: JSX.Element
      gradient: string
      accent: string
    }> = [
      {
        bloc: "Domestic",
        icon: <FiHome size={56} aria-hidden />,
        gradient:
          "linear-gradient(to right, var(--chakra-colors-blue-100) 0%, var(--chakra-colors-blue-50) 35%, var(--chakra-colors-ui-surface) 75%)",
        accent: "ui.primary",
      },
      {
        bloc: "EU",
        icon: <FiGlobe size={56} aria-hidden />,
        gradient:
          "linear-gradient(to right, var(--chakra-colors-cyan-100) 0%, var(--chakra-colors-cyan-50) 35%, var(--chakra-colors-ui-surface) 75%)",
        accent: "ui.primary",
      },
      {
        bloc: "Non-EU",
        icon: <FiNavigation size={56} aria-hidden />,
        gradient:
          "linear-gradient(to right, var(--chakra-colors-orange-100) 0%, var(--chakra-colors-orange-50) 35%, var(--chakra-colors-ui-surface) 75%)",
        accent: "ui.warning",
      },
      {
        bloc: "Unknown",
        icon: <FiHelpCircle size={56} aria-hidden />,
        gradient:
          "linear-gradient(to right, var(--chakra-colors-gray-100) 0%, var(--chakra-colors-gray-50) 35%, var(--chakra-colors-ui-surface) 75%)",
        accent: "ui.text.muted",
      },
    ]

    return (
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          {HEADER_PATTERN(pointer.snapshot_date)}
        </Heading>

        {/* KPI row — bloc breakdown surfaced as 4 headline tiles
         * (cleanup pass — design-review iter 1 fix #5 / rubric §11 #1). */}
        <SimpleGrid
          columns={{ base: 1, md: 2, lg: 4 }}
          gap={4}
          data-testid="import-origins-kpi-row"
        >
          {kpiTiles.map((tile) => (
            <Card.Root
              key={tile.bloc}
              borderWidth="1px"
              borderColor="ui.border"
              borderRadius="card"
              position="relative"
              overflow="hidden"
              style={{ background: tile.gradient }}
            >
              <Card.Body p={6}>
                <HStack justify="space-between" align="center" gap={4}>
                  <VStack align="start" gap={2}>
                    <Text fontSize="sm" color="ui.text.primary" fontWeight="medium">
                      {tile.bloc}
                    </Text>
                    <Text
                      fontSize="4xl"
                      fontWeight="bold"
                      color="ui.text.primary"
                      style={{ fontVariantNumeric: "tabular-nums" }}
                    >
                      {KPI_NUMBER_FORMATTER.format(blocByName.get(tile.bloc) ?? 0)}
                    </Text>
                  </VStack>
                  <Box color={tile.accent} display="flex" alignItems="center">
                    {tile.icon}
                  </Box>
                </HStack>
              </Card.Body>
            </Card.Root>
          ))}
        </SimpleGrid>

        {/* Hero + half-card layout (cleanup pass — design-review iter 1
         * fix #4 / rubric §11 #2). The data-densest charts get full
         * horizontal real estate; the donut + avg-age bar tile in
         * half-card rows. The `data-testid="charts-grid"` anchor stays
         * on the outer container so existing integration tests still
         * resolve it. */}
        <VStack data-testid="charts-grid" align="stretch" gap={4}>
          <Box data-testid="chart-origin-year">
            <OriginByYearArea data={byYearData} />
          </Box>
          <SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>
            <Box data-testid="chart-origin-bar">
              <OriginBar data={byOriginData} />
            </Box>
            <Box data-testid="chart-brand-origin">
              <BrandByOriginBar data={brandData} />
            </Box>
          </SimpleGrid>
          <Box data-testid="chart-origin-county">
            <OriginCountyMatrix data={byCountyData} />
          </Box>
          <SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>
            <Box data-testid="chart-origin-bloc">
              <OriginBlocDonut data={blocData} />
            </Box>
            <Box data-testid="chart-avg-age">
              <AvgAgeByOriginBar data={avgAgeData} />
            </Box>
          </SimpleGrid>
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
