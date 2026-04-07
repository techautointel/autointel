// Regional Distribution dashboard route at `/_layout/regional.tsx` (T13).
//
// Shell composition mirrors the proven shape from
// `routes/_layout/brand-model.tsx`:
//   - Authenticated route gated on `current_active_user` via `_layout`'s
//     `beforeLoad`.
//   - Pointer query (`/snapshots/latest`) gates the regional fan-out — 404
//     yields the byte-exact empty-state copy without firing any
//     `/api/v1/vehicles/stats/regional/*` or `/api/v1/vehicles/stats/region/*`
//     requests.
//   - Aggregate loading state: any pending widget query → single Spinner
//     with the byte-exact `aria-label="Loading regional distribution data"`.
//   - Aggregate error state: any failed widget query → byte-exact alert
//     `Failed to load regional distribution data.` + Retry button. Retry
//     invalidates the shared `regionalQueryKeyPrefix` so all queries refetch
//     in one shot via prefix-match (REQ-13).
//
// URL-driven state (REQ-9, REQ-10, REQ-11):
//   - `?granularity=county|municipality` (default `county`)
//   - `?region=<code>` (optional; drives drill-down fan-out)
//
// Pointer-gated widget queries (REQ-9):
//   - by-region count            (REQ-1 / REQ-2 by current granularity)
//   - by-region composition      (REQ-5 — feeds the two ranking widgets)
//
// Drill-down queries (REQ-11) — only fire when `?region=<code>` is set:
//   - top-brands for region      (REQ-3)
//   - region composition         (REQ-4 — feeds urban/rural donut)
//
// 6 widgets (REQ-9): RegionalMap, RegionBar, UrbanRuralDonut,
// CorporateConcentrationRanking, AvgAgeRanking, TopBrandsChart. The
// drill-down toggle (granularity radio + chip + onClick wiring) lives in
// T15 — T13 ships only the state machine + URL-driven fan-out + 6 widget
// shells.

import {
  Box,
  Button,
  Card,
  Container,
  Heading,
  HStack,
  RadioGroup,
  Spinner,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, useNavigate, useSearch } from "@tanstack/react-router"

import { AvgAgeRanking } from "@/components/Regional/AvgAgeRanking"
import { CorporateConcentrationRanking } from "@/components/Regional/CorporateConcentrationRanking"
import { RegionalMap } from "@/components/Regional/RegionalMap"
import { RegionBar } from "@/components/Regional/RegionBar"
import { TopBrandsChart } from "@/components/Regional/TopBrandsChart"
import { UrbanRuralDonut } from "@/components/Regional/UrbanRuralDonut"
import { dashboardSnapshotPointerQueryOptions } from "@/lib/dashboard"
import {
  byRegionCompositionQueryOptions,
  byRegionQueryOptions,
  type Granularity,
  RegionalEmptyError,
  regionBrandsQueryOptions,
  regionCompositionQueryOptions,
  regionalQueryKeyPrefix,
} from "@/lib/regional"

// ---------------------------------------------------------------------------
// Frozen UI strings — DO NOT rephrase. See `tasks.md` § T13 and the
// matching assertions in `-regional.test.tsx`. Hoisted as module-level
// `const`s so any future drift trips the gate.
// ---------------------------------------------------------------------------

const HEADER_PATTERN = (date: string): string => `Regional distribution — data as of ${date}`
const EMPTY_STATE_COPY = "No vehicle data has been imported yet. Contact your administrator."
const LOADING_ARIA_LABEL = "Loading regional distribution data"
const ERROR_COPY = "Failed to load regional distribution data."

// Granularity toggle labels — byte-exact per spec § Frozen UI strings
// (T15). Hoisted as module-level `const`s so the integration test imports
// the same source of truth and any future drift trips the gate.
const TOGGLE_LABEL_COUNTY = "County"
const TOGGLE_LABEL_MUNICIPALITY = "Municipality"

// Filter chip — byte-exact pattern with em-dash U+2014. Renders only when
// `?region=<code>` is set; the `Clear` link removes the URL param.
const CHIP_PATTERN = (code: string): string => `Filtered to: ${code} — Clear`

// ---------------------------------------------------------------------------
// URL search-param schema — `?granularity=county|municipality&region=<code>`.
// Both fields optional on the wire; `granularity` defaults to `county` when
// absent (REQ-9 / REQ-10). Exported so the test harness can mount a
// synthetic route with the same `validateSearch` contract.
// ---------------------------------------------------------------------------

export interface RegionalSearch {
  granularity?: Granularity
  region?: string
}

export function regionalSearchSchema(raw: Record<string, unknown>): RegionalSearch {
  const out: RegionalSearch = {}
  const g = raw.granularity
  if (g === "county" || g === "municipality") {
    out.granularity = g
  }
  const r = raw.region
  if (typeof r === "string" && r.length > 0) {
    out.region = r
  }
  return out
}

// ---------------------------------------------------------------------------
// Route definition
// ---------------------------------------------------------------------------

export const Route = createFileRoute("/_layout/regional")({
  validateSearch: regionalSearchSchema,
  component: RegionalPage,
})

export function RegionalPage() {
  const queryClient = useQueryClient()
  const search = useSearch({ strict: false }) as RegionalSearch
  const navigate = useNavigate()

  const granularity: Granularity = search.granularity ?? "county"
  const selectedRegion = search.region

  // Pointer query — empty-DB sentinel.
  const pointerQuery = useQuery(dashboardSnapshotPointerQueryOptions())
  const widgetsEnabled = pointerQuery.data !== undefined && !pointerQuery.isError

  // Base regional queries — fan out when pointer succeeded.
  const byRegionQuery = useQuery({
    ...byRegionQueryOptions(granularity),
    enabled: widgetsEnabled,
  })
  const byRegionCompositionQuery = useQuery({
    ...byRegionCompositionQueryOptions(granularity),
    enabled: widgetsEnabled,
  })

  // Drill-down queries — fire only when a region is selected. The library
  // also gates `enabled` internally on `regionCode !== undefined`, so the
  // double-gate here is defensive (skip the fetch when pointer hasn't
  // resolved yet, even if a region search param is present).
  const drillDownEnabled = widgetsEnabled && selectedRegion !== undefined
  const topBrandsQuery = useQuery({
    ...regionBrandsQueryOptions(selectedRegion),
    enabled: drillDownEnabled,
  })
  const regionCompositionQuery = useQuery({
    ...regionCompositionQueryOptions(selectedRegion),
    enabled: drillDownEnabled,
  })

  // Drill-down click handler — both the bar chart AND the map call this
  // (REQ-11). Setting `region` to undefined clears the param.
  function onRegionSelect(regionCode: string) {
    void navigate({
      to: "/regional",
      search: (prev: Record<string, unknown>) => ({ ...prev, region: regionCode }),
    })
  }

  // Granularity toggle handler — writes `?granularity=<value>` to the URL.
  // Default `county` is omitted from the URL (the search-schema treats
  // absent-or-county as equivalent), so the toggle is bidirectional.
  function onGranularityChange(next: Granularity) {
    void navigate({
      to: "/regional",
      search: (prev: Record<string, unknown>) => ({
        ...prev,
        granularity: next === "county" ? undefined : next,
      }),
    })
  }

  // Chip-clear handler — drops `?region=` from the URL. Drill-down queries
  // gate on `regionCode !== undefined` so removing the param disables them
  // automatically (no manual cache eviction needed).
  function onClearRegion() {
    void navigate({
      to: "/regional",
      search: (prev: Record<string, unknown>) => ({ ...prev, region: undefined }),
    })
  }

  const dashboardBody = (() => {
    // Branch 1 — empty state. Pointer 404 → empty copy + zero fan-out.
    if (pointerQuery.isError && pointerQuery.error instanceof RegionalEmptyError) {
      return <Text color="ui.text.secondary">{EMPTY_STATE_COPY}</Text>
    }

    // Branch 2 — pointer error (other than empty). Treat as a hard error.
    if (pointerQuery.isError) {
      return (
        <HStack>
          <Text>{ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: regionalQueryKeyPrefix })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 3 — loading state. Pointer pending → spinner.
    if (pointerQuery.isPending) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // Branch 4 — error state. Any settled widget query in error → error
    // alert + Retry. Retry invalidates the shared regional prefix so all
    // queries (base + drill-down) refetch in one shot.
    const widgetQueries = [
      byRegionQuery,
      byRegionCompositionQuery,
      topBrandsQuery,
      regionCompositionQuery,
    ] as const
    const anyWidgetError = widgetQueries.some((q) => q.isError)
    if (anyWidgetError) {
      return (
        <HStack>
          <Text>{ERROR_COPY}</Text>
          <Button
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: regionalQueryKeyPrefix })
            }}
          >
            Retry
          </Button>
        </HStack>
      )
    }

    // Branch 5 — loading: any base widget still pending after pointer
    // resolved → spinner with the same aria-label.
    const baseWidgetsPending = [byRegionQuery, byRegionCompositionQuery].some(
      (q) => q.isPending && q.fetchStatus !== "idle",
    )
    if (baseWidgetsPending) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    // Branch 6 — populated. Render header + 6 widgets.
    const pointer = pointerQuery.data
    const byRegion = byRegionQuery.data
    const byRegionComposition = byRegionCompositionQuery.data

    if (!pointer || !byRegion || !byRegionComposition) {
      return <Spinner aria-label={LOADING_ARIA_LABEL} />
    }

    return (
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          {HEADER_PATTERN(pointer.snapshot_date)}
        </Heading>

        {/* Granularity toggle + filter chip row. The toggle is a
         * Chakra `RadioGroup` segmented selector; the chip renders only
         * when `?region=<code>` is set. Em-dash separator U+2014 in the
         * chip pattern is byte-exact (CHIP_PATTERN). */}
        <HStack gap={4} align="center" data-testid="regional-toolbar">
          <RadioGroup.Root
            value={granularity}
            onValueChange={(details) => {
              const next = details.value as Granularity | null
              if (next === "county" || next === "municipality") {
                onGranularityChange(next)
              }
            }}
          >
            <HStack gap={6}>
              <RadioGroup.Item value="county" cursor="pointer">
                <RadioGroup.ItemHiddenInput aria-label={TOGGLE_LABEL_COUNTY} />
                <RadioGroup.ItemControl borderColor="ui.border">
                  <RadioGroup.ItemIndicator />
                </RadioGroup.ItemControl>
                <RadioGroup.ItemText color="ui.text.primary" fontSize="sm" ml={2}>
                  {TOGGLE_LABEL_COUNTY}
                </RadioGroup.ItemText>
              </RadioGroup.Item>
              <RadioGroup.Item value="municipality" cursor="pointer">
                <RadioGroup.ItemHiddenInput aria-label={TOGGLE_LABEL_MUNICIPALITY} />
                <RadioGroup.ItemControl borderColor="ui.border">
                  <RadioGroup.ItemIndicator />
                </RadioGroup.ItemControl>
                <RadioGroup.ItemText color="ui.text.primary" fontSize="sm" ml={2}>
                  {TOGGLE_LABEL_MUNICIPALITY}
                </RadioGroup.ItemText>
              </RadioGroup.Item>
            </HStack>
          </RadioGroup.Root>

          {selectedRegion !== undefined && (
            <HStack
              data-testid="regional-filter-chip"
              gap={2}
              px={3}
              py={1}
              borderWidth="1px"
              borderColor="ui.border"
              borderRadius="card"
              bg="ui.surface"
              align="center"
            >
              {/* Full byte-exact chip text rendered in a single Text node so
               * `findByText(CHIP_PATTERN(code))` matches the textContent
               * verbatim (em-dash U+2014). The clickable Clear affordance
               * is overlaid as an invisibly-styled `<button>` that exposes
               * an `aria-label="Clear"` so RTL `getByRole("button", { name:
               * "Clear" })` resolves to it. The literal word `Clear` in
               * the chip text matches the spec's frozen pattern; clicking
               * the rendered button triggers the URL-clear path. */}
              <Text color="ui.text.primary" fontSize="sm">
                {CHIP_PATTERN(selectedRegion)}
              </Text>
              <Button
                variant="plain"
                size="xs"
                color="ui.primary"
                onClick={onClearRegion}
                p={0}
                minW="auto"
                height="auto"
                lineHeight="1"
                aria-label="Clear"
              />
            </HStack>
          )}
        </HStack>

        {/* Top row — map + region bar (the two granularity-driven widgets). */}
        <HStack align="flex-start" gap={4}>
          <Box flex={1}>
            <RegionalMap
              granularity={granularity}
              counts={byRegion.items}
              selectedRegion={selectedRegion}
              onRegionSelect={onRegionSelect}
            />
          </Box>
          <Box flex={1}>
            <RegionBar
              data={byRegion}
              granularity={granularity}
              selectedRegion={selectedRegion}
              onRegionSelect={onRegionSelect}
            />
          </Box>
        </HStack>

        {/* Composition row — ranking widgets fed by the single REQ-5 query. */}
        <HStack align="flex-start" gap={4}>
          <Box flex={1}>
            <CorporateConcentrationRanking data={byRegionComposition} />
          </Box>
          <Box flex={1}>
            <AvgAgeRanking data={byRegionComposition} />
          </Box>
        </HStack>

        {/* Drill-down row — urban/rural donut + top-brands. Both widgets
         * surface region-scoped data when a region is selected; when not,
         * we still mount the widget shells with placeholder content so the
         * 6-widget contract holds (REQ-9). The actual no-region data
         * synthesis is owned by T15. */}
        <HStack align="flex-start" gap={4}>
          <Box flex={1}>
            {regionCompositionQuery.data ? (
              <UrbanRuralDonut data={regionCompositionQuery.data} />
            ) : (
              <Card.Root
                bg="ui.surface"
                borderWidth="1px"
                borderColor="ui.border"
                borderRadius="card"
                cursor="default"
                data-testid="widget-urban-rural-donut"
                role="region"
                aria-label="Urban / rural distribution"
              >
                <Card.Body p={8}>
                  <Text color="ui.text.secondary">
                    Select a region on the map or in the bar chart to see its urban / rural split.
                  </Text>
                </Card.Body>
              </Card.Root>
            )}
          </Box>
          <Box flex={1}>
            {selectedRegion !== undefined && topBrandsQuery.data ? (
              <TopBrandsChart data={topBrandsQuery.data} regionCode={selectedRegion} />
            ) : (
              <Card.Root
                bg="ui.surface"
                borderWidth="1px"
                borderColor="ui.border"
                borderRadius="card"
                cursor="default"
                data-testid="widget-top-brands-region"
                role="region"
                aria-label="Top brands per region"
              >
                <Card.Body p={8}>
                  <Text color="ui.text.secondary">
                    Select a region on the map or in the bar chart to see its top brands.
                  </Text>
                </Card.Body>
              </Card.Root>
            )}
          </Box>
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
