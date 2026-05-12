// T14: `<StationsTable>` — filterable EV stations table (REQ-13).
//
// Composition (top-down inside `<VStack>`):
//   - Section heading `"Stations"` byte-exact from `strings.ts`.
//   - Toolbar row: [Filters button] + `<EvActiveFilterChips />` (only
//     rendered when at least one dimension is set per ADR-0026).
//   - Chakra `<Table.Root>` body with 7 columns:
//       Operator · Station · Municipality · County · Connectors · Max Power · Status
//
// Source-of-data contract (per task spec): the parent (EVChargingPanel)
// owns the URL ↔ `EvFilterSpec` sync AND calls
// `useQuery(evStationsQueryOptions(filterSpec))`, then feeds the resolved
// `StationSummary[]` into this component via the `stations` prop. The
// component is thus side-effect-free + trivially testable: no
// `useQuery`, no router context.
//
// Row click → `onStationSelect(stationId)` so T16's drawer can open from
// any consumer of the table. The map (T13) and this table share the same
// `onStationSelect` contract — both fire the same callback shape.
//
// Token discipline (CLAUDE.md hard rules):
//   - Chakra v3 components only — no raw HTML where Chakra equivalents
//     exist (Table.*, Tag.*, Button).
//   - Theme tokens only — no hardcoded hex.
//   - Numeric cells (Connectors, Max Power) use inline
//     `style={{ fontVariantNumeric: "tabular-nums" }}` per CLAUDE.md
//     hard rule (b).
//   - `ui.text.muted` is decorative-only; body uses `ui.text.primary`.
//   - Desktop-only — no mobile-responsive layout.

import {
  Button,
  Card,
  HStack,
  Heading,
  Table,
  Tag,
  Text,
  VStack,
  Wrap,
  WrapItem,
} from "@chakra-ui/react"

import type { StationSummary } from "@/lib/evCharging"

import type { EvFilterSpec } from "./EvFilterModal"
import {
  COLUMN_CONNECTORS,
  COLUMN_COUNTY,
  COLUMN_MAX_POWER,
  COLUMN_MUNICIPALITY,
  COLUMN_OPERATOR,
  COLUMN_STATION,
  COLUMN_STATUS,
  FILTER_CONNECTOR_TYPE,
  FILTER_COUNTY,
  FILTER_CURRENT_TYPE,
  FILTER_MUNICIPALITY,
  FILTER_OPERATOR,
  FILTER_STATUS,
  SECTION_STATIONS,
} from "./strings"

const integerFormatter = new Intl.NumberFormat("en-US")
const TABULAR_NUMS_STYLE = { fontVariantNumeric: "tabular-nums" as const }

// ---------------------------------------------------------------------------
// Active filter chips — EV-scoped (NOT reusing FleetDatabase's component
// because the dimensions differ). Each chip's ✕ trigger fires
// `onRemove(dimension)` with the structured `EvFilterSpec` key.
// ---------------------------------------------------------------------------

const CHIP_HUMAN_LABEL: Record<keyof EvFilterSpec, string> = {
  operator: FILTER_OPERATOR,
  municipality: FILTER_MUNICIPALITY,
  county: FILTER_COUNTY,
  connector_type: FILTER_CONNECTOR_TYPE,
  current_type: FILTER_CURRENT_TYPE,
  status: FILTER_STATUS,
}

const CHIP_ORDER: ReadonlyArray<keyof EvFilterSpec> = [
  "operator",
  "municipality",
  "county",
  "connector_type",
  "current_type",
  "status",
]

function formatChipLabel(dim: keyof EvFilterSpec, spec: EvFilterSpec): string | null {
  const label = CHIP_HUMAN_LABEL[dim]
  const filter = spec[dim]
  if (filter === undefined) return null
  if ("in" in filter) {
    if (filter.in.length === 0) return null
    return `${label}: ${filter.in.join(", ")}`
  }
  if ("eq" in filter) {
    return `${label}: ${filter.eq}`
  }
  return null
}

interface EvActiveFilterChipsProps {
  spec: EvFilterSpec
  onRemove: (dimension: string) => void
  onClearAll: () => void
}

function EvActiveFilterChips({ spec, onRemove, onClearAll }: EvActiveFilterChipsProps) {
  const chips: Array<{ dim: keyof EvFilterSpec; text: string }> = []
  for (const dim of CHIP_ORDER) {
    const text = formatChipLabel(dim, spec)
    if (text === null) continue
    chips.push({ dim, text })
  }
  if (chips.length === 0) return null

  return (
    <HStack gap={2} align="center" wrap="wrap" data-testid="ev-active-filter-chips" flex="1">
      <Wrap gap={2} flex="1">
        {chips.map(({ dim, text }) => (
          <WrapItem key={dim}>
            <Tag.Root
              size="md"
              variant="subtle"
              bg="ui.surface"
              borderWidth="1px"
              borderColor="ui.border"
              borderRadius="button"
              color="ui.text.primary"
              px={2}
              py={1}
            >
              <Tag.Label color="ui.text.primary" fontWeight="medium">
                {text}
              </Tag.Label>
              <Tag.CloseTrigger
                aria-label={`Remove filter ${CHIP_HUMAN_LABEL[dim]}`}
                color="ui.text.primary"
                onClick={() => onRemove(dim)}
              />
            </Tag.Root>
          </WrapItem>
        ))}
      </Wrap>
      <Button size="sm" variant="ghost" color="ui.text.primary" onClick={() => onClearAll()}>
        Clear all
      </Button>
    </HStack>
  )
}

// ---------------------------------------------------------------------------
// Public component
// ---------------------------------------------------------------------------

interface StationsTableProps {
  stations: readonly StationSummary[]
  filterSpec: EvFilterSpec
  onStationSelect: (stationId: number) => void
  onRemoveFilter: (dimension: string) => void
  onClearAllFilters: () => void
  onOpenFilters: () => void
}

export function StationsTable({
  stations,
  filterSpec,
  onStationSelect,
  onRemoveFilter,
  onClearAllFilters,
  onOpenFilters,
}: StationsTableProps) {
  // Tdesign-1 Fix 4 — when every visible row has null Municipality, null
  // County, AND null max_power_kw (which today is always null because the
  // list endpoint does not yet surface per-station max-power — see the
  // em-dash comment on the cell render below), surface a one-shot banner
  // explaining that the upstream feed does not provide these fields.
  // Stations table still renders all 7 frozen-string column headers
  // (REQ-13 / spec § Frozen UI strings).
  const allColumnsUnpopulated =
    stations.length > 0 &&
    stations.every(
      (s) =>
        (s.municipality === null || s.municipality === undefined) &&
        (s.county === null || s.county === undefined),
    )

  return (
    <VStack align="stretch" gap={3}>
      <Heading as="h2" size="md" color="ui.text.primary">
        {SECTION_STATIONS}
      </Heading>

      {/* Toolbar — Filters button + active chips. */}
      <HStack gap={4} align="center">
        <Button
          onClick={() => onOpenFilters()}
          bg="ui.primary"
          color="white"
          borderRadius="button"
          flexShrink={0}
        >
          Filters
        </Button>
        <EvActiveFilterChips
          spec={filterSpec}
          onRemove={onRemoveFilter}
          onClearAll={onClearAllFilters}
        />
      </HStack>

      <Card.Root
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.border"
        borderRadius="card"
        overflow="hidden"
      >
        {allColumnsUnpopulated ? (
          <Text
            color="ui.text.secondary"
            px={4}
            py={2}
            data-testid="ev-stations-table-unpopulated-banner"
          >
            Municipality, County, and Max Power are not provided by the current upstream feed.
          </Text>
        ) : null}
        <Card.Body p={0}>
          <Table.Root size="sm" data-testid="ev-stations-table">
            <Table.Header>
              <Table.Row>
                <Table.ColumnHeader color="ui.text.primary">{COLUMN_OPERATOR}</Table.ColumnHeader>
                <Table.ColumnHeader color="ui.text.primary">{COLUMN_STATION}</Table.ColumnHeader>
                <Table.ColumnHeader color="ui.text.primary">
                  {COLUMN_MUNICIPALITY}
                </Table.ColumnHeader>
                <Table.ColumnHeader color="ui.text.primary">{COLUMN_COUNTY}</Table.ColumnHeader>
                <Table.ColumnHeader color="ui.text.primary">{COLUMN_CONNECTORS}</Table.ColumnHeader>
                <Table.ColumnHeader color="ui.text.primary">{COLUMN_MAX_POWER}</Table.ColumnHeader>
                <Table.ColumnHeader color="ui.text.primary">{COLUMN_STATUS}</Table.ColumnHeader>
              </Table.Row>
            </Table.Header>
            <Table.Body>
              {stations.length === 0 ? (
                <Table.Row>
                  <Table.Cell colSpan={7}>
                    <Text color="ui.text.secondary" p={4}>
                      No stations match the current filters.
                    </Text>
                  </Table.Cell>
                </Table.Row>
              ) : (
                stations.map((station) => (
                  <Table.Row
                    key={station.id}
                    data-testid={`ev-stations-row-${station.id}`}
                    data-station-id={station.id}
                    onClick={() => onStationSelect(station.id)}
                    cursor="pointer"
                    _hover={{ bg: "ui.border" }}
                  >
                    <Table.Cell color="ui.text.primary">{station.operator_name ?? "—"}</Table.Cell>
                    <Table.Cell color="ui.text.primary">{station.site_id}</Table.Cell>
                    <Table.Cell color="ui.text.primary">{station.municipality ?? "—"}</Table.Cell>
                    <Table.Cell color="ui.text.primary">{station.county ?? "—"}</Table.Cell>
                    <Table.Cell
                      color="ui.text.primary"
                      data-testid={`ev-stations-cell-connectors-${station.id}`}
                      style={TABULAR_NUMS_STYLE}
                    >
                      {integerFormatter.format(station.connector_count)}
                    </Table.Cell>
                    <Table.Cell
                      color="ui.text.primary"
                      data-testid={`ev-stations-cell-max-power-${station.id}`}
                      style={TABULAR_NUMS_STYLE}
                    >
                      {/* The `/stations` list endpoint does not surface
                          a per-station max-power figure today; until the
                          backend ships it (post-T18 follow-up), we
                          render an em-dash placeholder. The cell still
                          carries tabular-nums so column edges align if
                          numeric values land later. */}
                      —
                    </Table.Cell>
                    <Table.Cell color="ui.text.primary">{formatStationStatus(station)}</Table.Cell>
                  </Table.Row>
                ))
              )}
            </Table.Body>
          </Table.Root>
        </Card.Body>
      </Card.Root>
    </VStack>
  )
}

/**
 * Aggregate-availability summary for the table's Status column. v1
 * mirrors the map's marker-colour signal: a station with at least one
 * available connector reports "Available"; otherwise we surface the
 * `available_count / connector_count` mix so the row carries a useful
 * signal without the per-connector latest-status pull (which lands in
 * T16 alongside the drawer).
 */
function formatStationStatus(station: StationSummary): string {
  if (station.available_count > 0) {
    return `Available (${integerFormatter.format(station.available_count)}/${integerFormatter.format(station.connector_count)})`
  }
  if (station.connector_count === 0) return "—"
  return `Unavailable (0/${integerFormatter.format(station.connector_count)})`
}
