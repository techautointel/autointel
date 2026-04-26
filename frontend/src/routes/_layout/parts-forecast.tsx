// AI-1 Parts Forecast dashboard route at `/_layout/parts-forecast.tsx` (T13).
//
// Layout per ADR-0027 single-graph-per-row + KPI exemption:
//   1. KPI row (4 tiles)                                     ← KPI exemption
//   2. Forecast-window toggle (3mo / 6mo / 12mo) — REQ-13
//   3. Top 15 parts by demand bar chart (full-width)         ← REQ-12 #2
//   4. Demand by region map (full-width)                     ← REQ-12 #3
//   5. Demand by brand × part heatmap (full-width)           ← REQ-12 #4
//   6. AI narrative placeholder (full-width)                 ← REQ-12 #5
//
// Pointer-gate via `/api/v1/vehicles/snapshots/latest` — 404 yields the
// byte-exact empty-state copy WITHOUT firing the 5 parts queries
// (mirrors `routes/_layout/regional.tsx`). Aggregate loading + error
// states keyed on the shared `partsQueryKeyPrefix` so the Retry button
// invalidates all queries in one shot.
//
// Phase-1 caveat: all three forecast-window buckets render identical
// values (the SQL pins `projected_3mo == projected_6mo == projected_12mo
// == eligible_now`). The toggle still functions — Phase 3 will populate
// distinct projection values.

import { Box, Button, Heading, HStack, Spinner, Text, VStack } from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"

import { AiNarrativePanel } from "@/components/Parts/AiNarrativePanel"
import { AskAiButton } from "@/components/Parts/AskAiButton"
import { BrandPartHeatmap } from "@/components/Parts/BrandPartHeatmap"
import { ForecastWindowToggle } from "@/components/Parts/ForecastWindowToggle"
import { PartsKpiTiles } from "@/components/Parts/PartsKpiTiles"
import { PartsRegionalMap } from "@/components/Parts/PartsRegionalMap"
import { Top15PartsBarChart, type ForecastWindow } from "@/components/Parts/Top15PartsBarChart"
import { dashboardSnapshotPointerQueryOptions } from "@/lib/dashboard"
import {
  demandSummaryQueryOptions,
  partsDemandQueryOptions,
  PartsEmptyError,
  partsQueryKeyPrefix,
} from "@/lib/parts"

// Frozen UI strings — match the integration test verbatim.
export const PARTS_FORECAST_HEADER = (date: string): string => `Parts forecast — data as of ${date}`
export const PARTS_FORECAST_EMPTY_COPY =
  "No vehicle data has been imported yet. Contact your administrator."
export const PARTS_FORECAST_LOADING_ARIA_LABEL = "Loading parts forecast data"
export const PARTS_FORECAST_ERROR_COPY = "Failed to load parts forecast data."

export const Route = createFileRoute("/_layout/parts-forecast")({
  component: PartsForecastPage,
})

export function PartsForecastPage() {
  const queryClient = useQueryClient()
  const [window, setWindow] = useState<ForecastWindow>("3mo")

  const pointerQuery = useQuery(dashboardSnapshotPointerQueryOptions())
  const widgetsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError

  const summaryQuery = useQuery({
    ...demandSummaryQueryOptions(),
    enabled: widgetsEnabled,
  })
  const demandQuery = useQuery({
    ...partsDemandQueryOptions({}),
    enabled: widgetsEnabled,
  })

  const dashboardBody = (() => {
    // Empty state — pointer 404 maps to the empty-state copy.
    if (pointerQuery.isError && pointerQuery.error instanceof PartsEmptyError) {
      return (
        <Text color="ui.text.secondary" data-testid="parts-empty-copy">
          {PARTS_FORECAST_EMPTY_COPY}
        </Text>
      )
    }

    // Pointer error (non-empty) — error alert + Retry.
    if (pointerQuery.isError) {
      return (
        <HStack>
          <Text>{PARTS_FORECAST_ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: partsQueryKeyPrefix })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Pointer pending — spinner.
    if (pointerQuery.isPending) {
      return <Spinner aria-label={PARTS_FORECAST_LOADING_ARIA_LABEL} />
    }

    // Widget error — distinguish empty-state (PartsEmptyError, fired when
    // /parts/* endpoints return 404 because parts_demand_estimate hasn't
    // been refreshed for the current snapshot yet) from generic errors.
    // The empty-state branch covers both the no-ingest case (pointer 404)
    // and the post-ingest pre-materialization window where the Celery
    // refresh task hasn't completed yet.
    const widgetQueries = [summaryQuery, demandQuery] as const
    if (widgetQueries.some((q) => q.error instanceof PartsEmptyError)) {
      return (
        <Text color="ui.text.secondary" data-testid="parts-empty-copy">
          {PARTS_FORECAST_EMPTY_COPY}
        </Text>
      )
    }
    if (widgetQueries.some((q) => q.isError)) {
      return (
        <HStack>
          <Text>{PARTS_FORECAST_ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: partsQueryKeyPrefix })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Loading — any pending widget after pointer resolved.
    const widgetsPending = widgetQueries.some((q) => q.isPending && q.fetchStatus !== "idle")
    if (widgetsPending) {
      return <Spinner aria-label={PARTS_FORECAST_LOADING_ARIA_LABEL} />
    }

    const summary = summaryQuery.data
    const demand = demandQuery.data
    if (summary === undefined || demand === undefined) {
      return <Spinner aria-label={PARTS_FORECAST_LOADING_ARIA_LABEL} />
    }

    return (
      <VStack align="stretch" gap={6}>
        <HStack justify="space-between" align="center">
          <Heading as="h1" size="2xl" color="ui.text.primary">
            {PARTS_FORECAST_HEADER(summary.snapshot_date)}
          </Heading>
          <AskAiButton snapshotDate={summary.snapshot_date} />
        </HStack>
        {/* KPI row — only multi-column section per ADR-0027 KPI exemption */}
        <PartsKpiTiles summary={summary} />
        {/* Forecast-window toggle */}
        <ForecastWindowToggle value={window} onChange={setWindow} />
        {/* Single-graph-per-row, full-width */}
        <Top15PartsBarChart rows={demand.items} window={window} />
        <PartsRegionalMap rows={demand.items} />
        <BrandPartHeatmap rows={demand.items} />
        <AiNarrativePanel snapshotDate={summary.snapshot_date} />
      </VStack>
    )
  })()

  return (
    <Box maxW="7xl" mx="auto" px={6} py={6}>
      {dashboardBody}
    </Box>
  )
}
