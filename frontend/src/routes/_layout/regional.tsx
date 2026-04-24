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
  Flex,
  Heading,
  HStack,
  RadioGroup,
  SimpleGrid,
  Spinner,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, useNavigate, useSearch } from "@tanstack/react-router"
import { FiBriefcase, FiClock, FiMap, FiTruck } from "react-icons/fi"

import { AvgAgeRanking } from "@/components/Regional/AvgAgeRanking"
import { CorporateConcentrationRanking } from "@/components/Regional/CorporateConcentrationRanking"
import { RegionalMap } from "@/components/Regional/RegionalMap"
import { RegionBar } from "@/components/Regional/RegionBar"
import { RegionDrillDownPanel } from "@/components/Regional/RegionDrillDownPanel"
import { TopBrandsChart } from "@/components/Regional/TopBrandsChart"
import { UrbanRuralDonut } from "@/components/Regional/UrbanRuralDonut"
import { dashboardSnapshotPointerQueryOptions } from "@/lib/dashboard"
import {
  byRegionCompositionQueryOptions,
  byRegionQueryOptions,
  type Granularity,
  isRealRegion,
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

// Filter chip — byte-exact pattern with em-dash U+2014 (REQ-11 Frozen
// UI strings). Renders only when `?region=<code>` is set. The
// `<Text>Filtered to: {code} — </Text><Button>Clear</Button>` split
// in the JSX preserves the combined `textContent` byte-exact, so the
// integration test asserts against the chip's textContent rather than
// using this constant directly. Exported so the test harness can re-
// derive the expected string from the same source.
export const CHIP_PATTERN = (code: string): string => `Filtered to: ${code} — Clear`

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
  // (REQ-11 / REQ-13 toggle). Re-clicking the currently-selected code
  // clears the selection (drops `?region=` from the URL). The panel's
  // own selection-change effect handles the auto-scroll + collapse.
  function onRegionSelect(regionCode: string) {
    const next = regionCode === selectedRegion ? undefined : regionCode
    void navigate({
      to: "/regional",
      search: (prev: Record<string, unknown>) => ({ ...prev, region: next }),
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
            size="lg"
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
                <RadioGroup.ItemText color="ui.text.primary" fontSize="md" ml={2}>
                  {TOGGLE_LABEL_COUNTY}
                </RadioGroup.ItemText>
              </RadioGroup.Item>
              <RadioGroup.Item value="municipality" cursor="pointer">
                <RadioGroup.ItemHiddenInput aria-label={TOGGLE_LABEL_MUNICIPALITY} />
                <RadioGroup.ItemControl borderColor="ui.border">
                  <RadioGroup.ItemIndicator />
                </RadioGroup.ItemControl>
                <RadioGroup.ItemText color="ui.text.primary" fontSize="md" ml={2}>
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
              {/* Cleanup pass — design-review iter 1 fix #2: split the
               * frozen chip pattern so the literal word `Clear` is the
               * visible button label (underlined `ui.primary`) instead
               * of overlaying an invisibly-styled button on top of a
               * single static Text node. The combined textContent of
               * the row still equals `Filtered to: {code} — Clear`
               * verbatim, so byte-exact `findByText(CHIP_PATTERN(...))`
               * tests continue to pass. The button now has a visible
               * focus ring + click affordance. */}
              <Text color="ui.text.primary" fontSize="sm">
                {`Filtered to: ${selectedRegion} — `}
              </Text>
              <Button
                variant="plain"
                size="xs"
                color="ui.primary"
                fontSize="sm"
                fontWeight="normal"
                textDecoration="underline"
                onClick={onClearRegion}
                p={0}
                minW="auto"
                height="auto"
                lineHeight="1"
                aria-label="Clear"
              >
                Clear
              </Button>
            </HStack>
          )}
        </HStack>

        {/* KPI tile row — 3 headline metrics summed across the real
         * counties / municipalities (rubric §11 #10 noise excluded so
         * `Total vehicles` matches the bar-chart sum and `Average
         * fleet age` isn't dragged up by the 1-vehicle `- B` outlier).
         * Cleanup pass — design-review iter 1 fix #3 / rubric §11 #1. */}
        <SimpleGrid columns={{ base: 1, md: 3 }} gap={4} data-testid="regional-kpi-row">
          {(() => {
            const realRegions = byRegionComposition.items.filter((item) =>
              isRealRegion(item.region_code),
            )
            const totalVehicles = realRegions.reduce((acc, item) => acc + item.total, 0)
            const totalJuridinis = realRegions.reduce((acc, item) => acc + item.juridinis, 0)
            const corporateShare = totalVehicles > 0 ? totalJuridinis / totalVehicles : 0
            const avgAgeAccumulator = realRegions.reduce(
              (acc, item) => {
                if (item.avg_vehicle_age_years === null) return acc
                return {
                  weighted: acc.weighted + item.avg_vehicle_age_years * item.total,
                  weight: acc.weight + item.total,
                }
              },
              { weighted: 0, weight: 0 },
            )
            const avgFleetAge =
              avgAgeAccumulator.weight > 0
                ? avgAgeAccumulator.weighted / avgAgeAccumulator.weight
                : null

            const numFmt = new Intl.NumberFormat("en-US")
            const pctFmt = new Intl.NumberFormat("en-US", {
              style: "percent",
              maximumFractionDigits: 1,
            })
            const ageFmt = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 })

            const tiles = [
              {
                label: "Total vehicles",
                value: numFmt.format(totalVehicles),
                icon: <FiTruck size={56} aria-hidden />,
                gradient:
                  "linear-gradient(to right, var(--chakra-colors-blue-100) 0%, var(--chakra-colors-blue-50) 35%, var(--chakra-colors-ui-surface) 75%)",
                accent: "ui.primary",
              },
              {
                label: "Corporate fleet share",
                value: pctFmt.format(corporateShare),
                icon: <FiBriefcase size={56} aria-hidden />,
                gradient:
                  "linear-gradient(to right, var(--chakra-colors-cyan-100) 0%, var(--chakra-colors-cyan-50) 35%, var(--chakra-colors-ui-surface) 75%)",
                accent: "ui.primary",
              },
              {
                label: "Average fleet age",
                value: avgFleetAge === null ? "—" : `${ageFmt.format(avgFleetAge)} yrs`,
                icon: <FiClock size={56} aria-hidden />,
                gradient:
                  "linear-gradient(to right, var(--chakra-colors-orange-100) 0%, var(--chakra-colors-orange-50) 35%, var(--chakra-colors-ui-surface) 75%)",
                accent: "ui.warning",
              },
            ] as const

            return tiles.map((tile) => (
              <Card.Root
                key={tile.label}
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
                        {tile.label}
                      </Text>
                      <Text
                        fontSize="4xl"
                        fontWeight="bold"
                        color="ui.text.primary"
                        style={{ fontVariantNumeric: "tabular-nums" }}
                      >
                        {tile.value}
                      </Text>
                    </VStack>
                    <Box color={tile.accent} display="flex" alignItems="center">
                      {tile.icon}
                    </Box>
                  </HStack>
                </Card.Body>
              </Card.Root>
            ))
          })()}
        </SimpleGrid>

        {/* Map row — full width on its own so individual regions are large
         * enough to click comfortably. */}
        <Box w="100%">
          <RegionalMap
            granularity={granularity}
            counts={byRegion.items}
            selectedRegion={selectedRegion}
            onRegionSelect={onRegionSelect}
          />
        </Box>

        {/* RegionBar gets its own full-width row so the bar labels
         * have room to breathe. */}
        <Box w="100%">
          <RegionBar
            data={byRegion}
            granularity={granularity}
            selectedRegion={selectedRegion}
            onRegionSelect={onRegionSelect}
          />
        </Box>

        {/* The two composition rankings share the same payload and the
         * same horizontal-bar shape — pair them in a 2-column grid for
         * side-by-side comparison (cleanup pass — design-review iter 1
         * fix #4 / rubric §11 #2). */}
        <SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>
          <CorporateConcentrationRanking data={byRegionComposition} />
          <AvgAgeRanking data={byRegionComposition} />
        </SimpleGrid>

        {/* Empty drill-down placeholders — styled with full Card chrome
         * (Card.Header + icon-led empty state + height cap) so they
         * read as deliberate "select a region to populate" widgets,
         * not as missing chart cards (cleanup pass — design-review
         * iter 1 fix #6 / rubric §7). */}
        <SimpleGrid columns={{ base: 1, lg: 2 }} gap={4}>
          <Box>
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
                minH="360px"
              >
                <Card.Header>
                  <Card.Title as="h2" fontSize="md" color="ui.text.primary">
                    Urban vs. rural
                  </Card.Title>
                </Card.Header>
                <Card.Body p={8}>
                  <Flex direction="column" align="center" justify="center" gap={3} h="100%">
                    <Box style={{ opacity: 0.4 }} aria-hidden="true">
                      <FiMap size={48} />
                    </Box>
                    <Text color="ui.text.secondary" fontSize="sm" textAlign="center">
                      Select a region on the map or in the bar chart to see its urban / rural split.
                    </Text>
                  </Flex>
                </Card.Body>
              </Card.Root>
            )}
          </Box>
          <Box>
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
                minH="360px"
              >
                <Card.Header>
                  <Card.Title as="h2" fontSize="md" color="ui.text.primary">
                    Top brands per region
                  </Card.Title>
                </Card.Header>
                <Card.Body p={8}>
                  <Flex direction="column" align="center" justify="center" gap={3} h="100%">
                    <Box style={{ opacity: 0.4 }} aria-hidden="true">
                      <FiTruck size={48} />
                    </Box>
                    <Text color="ui.text.secondary" fontSize="sm" textAlign="center">
                      Select a region on the map or in the bar chart to see its top brands.
                    </Text>
                  </Flex>
                </Card.Body>
              </Card.Root>
            )}
          </Box>
        </SimpleGrid>

        {/* feature-regional-drilldown — micro-dashboard panel that
         * fans out 6 region-scoped queries. Mounts only when a real
         * region is selected; absent entirely otherwise (REQ-10). */}
        {selectedRegion !== undefined && isRealRegion(selectedRegion) && (
          <RegionDrillDownPanel
            code={selectedRegion}
            granularity={granularity}
            onUnknownRegion={onClearRegion}
          />
        )}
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
