// T11 + T12 + T13 + T14 + T15 + T16: EV Charging dashboard shell.
//
// T11 stubbed the panel as a single placeholder card. T12 wired the KPI
// tile row at the top of the panel via
// `useQuery(evStatsSummaryQueryOptions())`. T13 mounts the clustered
// stations map under the "Stations Map" section heading. T14 adds the
// filterable stations table + EvFilterModal under the "Stations" section
// heading (REQ-13, ADR-0026). T15 mounts the 4 breakdown charts
// vertically below the table (REQ-14, ADR-0027 one-graph-per-row).
// T16 wires the station detail drawer (REQ-15) — clicking a map marker
// or a table row sets `selectedStationId`, which opens the drawer.
//
// Component-shape decisions:
//
//   - Map (T13): `StationsMap` takes a `stations` prop (NOT an internal
//     `useQuery`). The panel owns the `/stations` query.
//   - Table (T14): `StationsTable` takes a `stations` prop AND a
//     `filterSpec` prop. The panel owns the URL ↔ filter-spec sync. The
//     filter sync is local component state for now (T14 boundary does
//     not include the `/analytics` route file); the modal's "Apply"
//     callback updates panel state and re-runs the `evStationsQueryOptions`
//     query. Surfacing the route-level URL search-param round-trip is
//     deferred to T17 (analytics-flow integration test) where the route
//     file gets touched.
//
// Filter URL key (per task spec, surfaced in notes.md T14): `evFilter`
// — single base64-JSON-encoded URL search-param. Codec lives in
// `EvFilterModal.tsx` (`encodeEvFilterToSearchParams` /
// `decodeEvFilterFromSearchParams`). The panel uses the codec for
// future-proofing even though it currently holds the spec in
// component state.

import { useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { VStack } from "@chakra-ui/react"

import {
  evStationsQueryOptions,
  evStatsByConnectorTypeQueryOptions,
  evStatsByMunicipalityQueryOptions,
  evStatsByOperatorQueryOptions,
  evStatsSummaryQueryOptions,
} from "@/lib/evCharging"

import {
  EvFilterModal,
  evFilterSpecToStationsQuery,
  removeEvFilterDimension,
  type EvFilterSpec,
} from "./EvFilterModal"
import { EvKpiTiles } from "./EvKpiTiles"
import { StationDetailDrawer } from "./StationDetailDrawer"
import { StationsMap } from "./StationsMap"
import { StationsTable } from "./StationsTable"
import { AcVsDcChart } from "./charts/AcVsDcChart"
import { ChargingByMunicipalityChart } from "./charts/ChargingByMunicipalityChart"
import { ChargingByOperatorChart } from "./charts/ChargingByOperatorChart"
import { ConnectorTypesChart } from "./charts/ConnectorTypesChart"

export function EVChargingPanel() {
  const [filterSpec, setFilterSpec] = useState<EvFilterSpec>({})
  const [modalOpen, setModalOpen] = useState(false)
  // T16: station detail drawer state. `null` keeps the drawer closed;
  // any non-null id opens it and triggers the
  // `evStationQueryOptions(id)` fetch inside the drawer component.
  const [selectedStationId, setSelectedStationId] = useState<number | null>(null)

  const stationsQuery = useMemo(() => {
    const query = evFilterSpecToStationsQuery(filterSpec)
    return { ...query, page: 1, page_size: 100 }
  }, [filterSpec])

  const { data: summary } = useQuery(evStatsSummaryQueryOptions())
  const { data: stationsPage } = useQuery(evStationsQueryOptions(stationsQuery))
  const { data: byOperator } = useQuery(evStatsByOperatorQueryOptions())
  const { data: byMunicipality } = useQuery(evStatsByMunicipalityQueryOptions())
  const { data: byConnectorType } = useQuery(evStatsByConnectorTypeQueryOptions())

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

  // Derive option catalogues for the 4 multi-select filter dimensions
  // from the loaded stations list so the modal only surfaces values that
  // actually exist in the current dataset.
  const filterOptions = useMemo(() => {
    const operators = new Set<string>()
    const municipalities = new Set<string>()
    const counties = new Set<string>()
    if (stationsPage) {
      for (const s of stationsPage.items) {
        if (s.operator_name) operators.add(s.operator_name)
        if (s.municipality) municipalities.add(s.municipality)
        if (s.county) counties.add(s.county)
      }
    }
    return {
      operatorOptions: Array.from(operators).sort(),
      municipalityOptions: Array.from(municipalities).sort(),
      countyOptions: Array.from(counties).sort(),
      // Connector types are not surfaced on `/stations` list rows in v1;
      // until the backend ships a /lookup endpoint, default to a
      // documented short list. Mirrors the spec § "Filter dimensions"
      // multi-select shape.
      connectorTypeOptions: ["Type 2", "CCS", "CHAdeMO"] as readonly string[],
    }
  }, [stationsPage])

  function handleStationSelect(stationId: number) {
    setSelectedStationId(stationId)
  }

  const handleApplyFilter = (spec: EvFilterSpec) => {
    setFilterSpec(spec)
  }

  const handleRemoveFilter = (dim: string) => {
    setFilterSpec((prev) => removeEvFilterDimension(prev, dim as keyof EvFilterSpec))
  }

  const handleClearAllFilters = () => {
    setFilterSpec({})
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
      <StationsTable
        stations={stationsPage?.items ?? []}
        filterSpec={filterSpec}
        onStationSelect={handleStationSelect}
        onRemoveFilter={handleRemoveFilter}
        onClearAllFilters={handleClearAllFilters}
        onOpenFilters={() => setModalOpen(true)}
      />
      <EvFilterModal
        isOpen={modalOpen}
        initialSpec={filterSpec}
        operatorOptions={filterOptions.operatorOptions}
        municipalityOptions={filterOptions.municipalityOptions}
        countyOptions={filterOptions.countyOptions}
        connectorTypeOptions={filterOptions.connectorTypeOptions}
        onApply={handleApplyFilter}
        onClose={() => setModalOpen(false)}
      />
      {/*
        T15: 4 breakdown charts, one graph per row at full container
        width per ADR-0027. NO `SimpleGrid columns={...}` for the chart
        row — vertical stacking inside the panel's outer VStack.
      */}
      {byOperator ? <ChargingByOperatorChart data={byOperator} /> : null}
      {byMunicipality ? <ChargingByMunicipalityChart data={byMunicipality} /> : null}
      {summary ? <AcVsDcChart data={summary} /> : null}
      {byConnectorType ? <ConnectorTypesChart data={byConnectorType} /> : null}
      {/* T16: station detail drawer (REQ-15). Open/close is driven by
          `selectedStationId`; both the map and the table call
          `handleStationSelect`, which sets the id and opens the drawer.
          The close callback resets to `null` so the next click can
          re-open via the same path. */}
      <StationDetailDrawer
        stationId={selectedStationId}
        onClose={() => setSelectedStationId(null)}
      />
    </VStack>
  )
}
