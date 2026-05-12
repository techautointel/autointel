// T11 + T12 + T13: EV Charging dashboard shell.
//
// T11 stubbed the panel as a single placeholder card. T12 wired the KPI
// tile row at the top of the panel via
// `useQuery(evStatsSummaryQueryOptions())`. T13 mounts the clustered
// stations map under the "Stations Map" section heading.
//
// Stations table + FilterModal (T14), breakdown charts (T15), and the
// station detail drawer (T16) all land in follow-up tasks.
//
// Component-shape decision for the map (T13): `StationsMap` takes a
// `stations` prop (NOT an internal `useQuery`). The panel owns the
// `/stations` query so the map component stays trivially renderable in
// fixtures + Storybook + design-review screenshots without standing up
// react-query. Documented in
// `docs/specs/ev-charging-infrastructure/notes.md` T13.
//
// The `latestStatusesByStationId` map is the marker-colour signal; v1
// derives it from the page's `available_count` proxy (passing an empty
// array per station so anything with `available_count > 0` still bucks
// into `ui.success` via the `markerColors` short-circuit). Once T16
// lands the per-connector status pull, the panel can populate richer
// status data; until then the `ui.success` / `ui.text.muted` two-state
// is sufficient for the map's render contract.

import { useMemo } from "react"
import { useQuery } from "@tanstack/react-query"
import { Card, Text, VStack } from "@chakra-ui/react"

import { evStationsQueryOptions, evStatsSummaryQueryOptions } from "@/lib/evCharging"

import { EvKpiTiles } from "./EvKpiTiles"
import { StationsMap } from "./StationsMap"

export function EVChargingPanel() {
  const { data: summary } = useQuery(evStatsSummaryQueryOptions())
  const { data: stationsPage } = useQuery(evStationsQueryOptions({ page: 1, page_size: 100 }))

  // Until T16 wires per-connector latest statuses, the panel passes an
  // empty array per station. `markerColors` collapses no-status +
  // `available_count > 0` to `ui.success`, and no-status +
  // `available_count === 0` to `ui.text.muted` — the v1 two-state map.
  const latestStatusesByStationId = useMemo<Record<number, readonly string[]>>(() => {
    const m: Record<number, readonly string[]> = {}
    if (stationsPage) {
      for (const station of stationsPage.items) m[station.id] = []
    }
    return m
  }, [stationsPage])

  function handleStationSelect(stationId: number) {
    // T16 will wire this to open the station detail drawer. Holding the
    // shape now so the map's `onStationSelect` contract is honoured.
    // `void` cast keeps the lint clean without a leading-underscore param
    // (T16 will consume the id properly).
    void stationId
  }

  return (
    <VStack align="stretch" gap={8}>
      {summary ? <EvKpiTiles data={summary} /> : null}
      {stationsPage ? (
        <StationsMap
          stations={stationsPage.items}
          latestStatusesByStationId={latestStatusesByStationId}
          onStationSelect={handleStationSelect}
        />
      ) : null}
      <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
        <Card.Body p={8}>
          <Text color="ui.text.primary">EV Charging dashboard</Text>
        </Card.Body>
      </Card.Root>
    </VStack>
  )
}
