// RegionDrillDownPanel — REQ-8/9/10/12/14/15. Container that fans out
// 6 region-scoped queries in parallel and renders the 6 widgets in a
// single-column VStack (ADR-0027). Auto-scrolls into view once per
// selection-change. Shows a single error banner when ANY of the 6
// queries fails. On a 404 `unknown region` reply (granularity flip
// invalidated the code), invokes `onUnknownRegion` so the host can
// drop `?region=` from the URL.

import { Box, Button, Card, Heading, HStack, Spinner, Text, VStack } from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef } from "react"

import {
  type Granularity,
  REGION_DRILL_DOWN_KEY,
  RegionalEmptyError,
  regionAgeMileageQueryOptions,
  regionAvgAgeQueryOptions,
  regionEvAdoptionQueryOptions,
  regionFuelMixQueryOptions,
  regionOriginMixQueryOptions,
  regionTopModelsQueryOptions,
} from "@/lib/regional"

import { RegionAgeMileageHeatmap } from "./RegionAgeMileageHeatmap"
import { RegionAvgAgeKpi } from "./RegionAvgAgeKpi"
import { RegionEvAdoptionChart } from "./RegionEvAdoptionChart"
import { RegionFuelMixChart } from "./RegionFuelMixChart"
import { RegionOriginMixDonut } from "./RegionOriginMixDonut"
import { RegionTopModelsChart } from "./RegionTopModelsChart"

// Frozen UI strings — byte-exact per spec § Frozen UI strings.
export const PANEL_TITLE = (regionName: string): string => `Drill-down: ${regionName}`
export const PANEL_ERROR_COPY = "Failed to load drill-down data."
const PANEL_LOADING_ARIA = "Loading drill-down data"

interface RegionDrillDownPanelProps {
  code: string
  granularity: Granularity
  onUnknownRegion: () => void
}

function isUnknownRegionError(err: unknown): boolean {
  if (!(err instanceof Error)) return false
  // The fetcher in `lib/regional.ts` throws RegionalEmptyError on 404
  // regardless of the body. The drill-down panel can't distinguish
  // empty-DB from unknown-region from the error class alone — but
  // because the panel only mounts AFTER the host has resolved the
  // pointer query (REQ-10), any 404 here is by definition an
  // unknown-region 404. Treat RegionalEmptyError → onUnknownRegion.
  return err instanceof RegionalEmptyError
}

export function RegionDrillDownPanel({
  code,
  granularity,
  onUnknownRegion,
}: RegionDrillDownPanelProps) {
  const queryClient = useQueryClient()

  // 6 queries in parallel — react-query handles the fan-out.
  const ageMileage = useQuery(regionAgeMileageQueryOptions(code, granularity))
  const fuelMix = useQuery(regionFuelMixQueryOptions(code, granularity))
  const evAdoption = useQuery(regionEvAdoptionQueryOptions(code, granularity))
  const topModels = useQuery(regionTopModelsQueryOptions(code, granularity))
  const avgAge = useQuery(regionAvgAgeQueryOptions(code, granularity))
  const originMix = useQuery(regionOriginMixQueryOptions(code, granularity))

  const queries = [ageMileage, fuelMix, evAdoption, topModels, avgAge, originMix] as const

  // Auto-scroll: fires once per selection-change (when `code` differs
  // from the previously-tracked value). Mounts also count as a "change"
  // (prev=undefined -> current=defined).
  const panelRef = useRef<HTMLDivElement>(null)
  const prevCodeRef = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (prevCodeRef.current !== code) {
      // jsdom doesn't implement Element.prototype.scrollIntoView. Guard
      // so the test harness doesn't throw before installing a polyfill.
      const node = panelRef.current
      if (node && typeof node.scrollIntoView === "function") {
        node.scrollIntoView({ behavior: "smooth", block: "start" })
      }
      prevCodeRef.current = code
    }
  }, [code])

  // Unknown-region recovery — runs when ANY of the 6 queries surfaces a
  // RegionalEmptyError. Wrapped in an effect (not during render) so we
  // don't violate React 18's render-purity contract.
  useEffect(() => {
    const anyUnknown = queries.some((q) => isUnknownRegionError(q.error))
    if (anyUnknown) {
      onUnknownRegion()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    ageMileage.error,
    fuelMix.error,
    evAdoption.error,
    topModels.error,
    avgAge.error,
    originMix.error,
  ])

  // Aggregate state.
  const anyPending = queries.some((q) => q.isPending && q.fetchStatus !== "idle")
  const anyError = queries.some((q) => q.isError)

  // Resolve panel title from the avg-age payload (region_name) — fall
  // back to raw code when the field is null.
  const headerName = avgAge.data?.region_name ?? code

  return (
    <Card.Root
      ref={panelRef}
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      data-testid="region-drill-down-panel"
      role="region"
      aria-label={PANEL_TITLE(headerName)}
    >
      <Card.Body p={6}>
        <VStack align="stretch" gap={6}>
          <Heading as="h2" size="xl" color="ui.text.primary">
            {PANEL_TITLE(headerName)}
          </Heading>

          {anyPending && !anyError && (
            <HStack>
              <Spinner aria-label={PANEL_LOADING_ARIA} />
            </HStack>
          )}

          {anyError && (
            <HStack data-testid="region-drill-down-error">
              <Text color="ui.text.primary">{PANEL_ERROR_COPY}</Text>
              <Button
                onClick={() => {
                  void queryClient.invalidateQueries({
                    queryKey: REGION_DRILL_DOWN_KEY,
                  })
                }}
              >
                Retry
              </Button>
            </HStack>
          )}

          {!anyPending && !anyError && (
            <VStack align="stretch" gap={6} data-testid="region-drill-down-widgets">
              {ageMileage.data && (
                <Box w="100%">
                  <RegionAgeMileageHeatmap data={ageMileage.data} />
                </Box>
              )}
              {fuelMix.data && (
                <Box w="100%">
                  <RegionFuelMixChart data={fuelMix.data} />
                </Box>
              )}
              {evAdoption.data && (
                <Box w="100%">
                  <RegionEvAdoptionChart data={evAdoption.data} />
                </Box>
              )}
              {topModels.data && (
                <Box w="100%">
                  <RegionTopModelsChart data={topModels.data} />
                </Box>
              )}
              {avgAge.data && (
                <Box w="100%">
                  <RegionAvgAgeKpi data={avgAge.data} />
                </Box>
              )}
              {originMix.data && (
                <Box w="100%">
                  <RegionOriginMixDonut data={originMix.data} />
                </Box>
              )}
            </VStack>
          )}
        </VStack>
      </Card.Body>
    </Card.Root>
  )
}
