// Thin wrapper around the existing `<RegionalMap>` from
// `feature-regional-drilldown` (REQ-12 widget #3).
//
// The underlying `<RegionalMap>` accepts a `RegionalCountItem[]` shape
// (`region_code` + `region_description_en` + `count`); we adapt
// `parts_demand_estimate` rows by summing `eligible_now` per
// `region_code`. The caller can pre-filter to a single `part_id` for
// part-specific intensity, or pass the full demand response for the
// summed-across-parts headline view.

import { Card } from "@chakra-ui/react"

import type { DemandRow } from "@/lib/parts"
import type { RegionalCountItem } from "@/lib/regional"
import { RegionalMap } from "@/components/Regional/RegionalMap"

export const PARTS_REGIONAL_MAP_TITLE = "Parts demand by region"

interface PartsRegionalMapProps {
  rows: DemandRow[]
}

function aggregate(rows: DemandRow[]): RegionalCountItem[] {
  const byRegion = new Map<string, number>()
  for (const row of rows) {
    byRegion.set(row.region_code, (byRegion.get(row.region_code) ?? 0) + row.eligible_now)
  }
  return Array.from(byRegion.entries()).map(([region_code, count]) => ({
    region_code,
    region_description_en: null,
    count,
  }))
}

export function PartsRegionalMap({ rows }: PartsRegionalMapProps) {
  const counts = aggregate(rows)
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-parts-regional-map"
      role="region"
      aria-label={PARTS_REGIONAL_MAP_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {PARTS_REGIONAL_MAP_TITLE}
        </Card.Title>
      </Card.Header>
      <Card.Body p={0}>
        <RegionalMap
          granularity="county"
          counts={counts}
          selectedRegion={undefined}
          onRegionSelect={() => {
            /* parts dashboard does not yet drive region drill-down */
          }}
        />
      </Card.Body>
    </Card.Root>
  )
}
