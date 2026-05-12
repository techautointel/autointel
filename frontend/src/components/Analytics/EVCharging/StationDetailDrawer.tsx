// T16: `<StationDetailDrawer>` — Chakra v3 right-side drawer that shows
// a single EV station's detail (REQ-15).
//
// Composition:
//   - Right-side `<Drawer.Root placement="end">` with Chakra defaults
//     (Esc closes, click-outside closes, close button via `Drawer.CloseTrigger`).
//   - Owns its own `useQuery(evStationQueryOptions(stationId))`; skips
//     the fetch when `stationId === null` by rendering an empty fragment
//     (the parent decides when to open by setting `stationId`).
//   - Two byte-exact panel headings sourced from `strings.ts`:
//     `"Connectors"` and `"Recent Status"`. Spec REQ-15 acceptance.
//   - Per-connector rows surface every field from REQ-7 / REQ-15:
//     index, type, current_type, `power_kw kW`, `voltage V`,
//     `amperage A`, latest status.
//   - Per-connector "Recent Status" sub-list renders up to 20 snapshots
//     in `observed_at DESC` order — the backend already caps + sorts.
//
// Hard-rules from CLAUDE.md applied verbatim:
//   - Theme tokens only — no hex literals.
//   - Body text uses `ui.text.primary` / `ui.text.secondary` ONLY; the
//     decorative-only token (rule (a)) is forbidden here — this drawer
//     is entirely body text with no decorative dots.
//   - Numeric values formatted via `Intl.NumberFormat("en-US")` with
//     inline `style={{ fontVariantNumeric: "tabular-nums" }}` per
//     rule (b).
//   - Desktop-only — drawer pinned to a fixed-width panel; no mobile
//     responsive breakpoints.
//
// The drawer's open/close is driven by the parent via `stationId`:
//   - `stationId === null` → drawer is closed (mounted but `open=false`).
//   - `stationId !== null` → drawer is open; data is read from the
//     queryClient cache (or fetched if absent).
// Any close path (Esc, close button, backdrop click) fires the
// `onClose()` callback so the parent can reset `stationId` to `null`.

import { Box, Drawer, Flex, Portal, Spinner, Text } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"

import { evStationQueryOptions, type ConnectorDetail, type StationDetail } from "@/lib/evCharging"

import { DRAWER_CONNECTORS, DRAWER_RECENT_STATUS } from "./strings"

const integerFormatter = new Intl.NumberFormat("en-US")
const decimalFormatter = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
})
const TABULAR_NUMS_STYLE = { fontVariantNumeric: "tabular-nums" as const }

interface StationDetailDrawerProps {
  /** When non-null, the drawer is open and the station is queried. */
  stationId: number | null
  /** Fired on every Chakra close path (Esc, close button, backdrop click). */
  onClose: () => void
}

export function StationDetailDrawer({ stationId, onClose }: StationDetailDrawerProps) {
  const isOpen = stationId !== null

  // `enabled: false` when no station selected so we never trigger a
  // network call for the closed state. `staleTime` is inherited from
  // `evStationQueryOptions` (30s).
  const { data, isLoading, isError } = useQuery({
    ...evStationQueryOptions(stationId ?? 0),
    enabled: isOpen,
  })

  return (
    <Drawer.Root
      open={isOpen}
      onOpenChange={(details) => {
        if (!details.open) onClose()
      }}
      placement="end"
      closeOnEscape
      closeOnInteractOutside
    >
      <Portal>
        <Drawer.Backdrop bg="blackAlpha.500" data-testid="ev-station-drawer-backdrop" />
        <Drawer.Positioner>
          <Drawer.Content
            bg="ui.surface"
            borderLeftWidth="1px"
            borderLeftColor="ui.border"
            // Desktop-only fixed width — no mobile breakpoint variants.
            w="45vw"
            minW="720px"
            maxW="45vw"
            display="flex"
            flexDirection="column"
            data-testid="ev-station-drawer-content"
          >
            <Drawer.Header borderBottomWidth="1px" borderBottomColor="ui.border" px={4} py={3}>
              <Flex align="center" justify="space-between" gap={2}>
                <Drawer.Title fontSize="md" fontWeight="semibold" color="ui.text.primary">
                  {data?.operator_name ?? data?.site_id ?? "Station"}
                </Drawer.Title>
                <Drawer.CloseTrigger
                  aria-label="Close station details"
                  data-testid="ev-station-drawer-close"
                  color="ui.text.primary"
                />
              </Flex>
            </Drawer.Header>

            <Drawer.Body p={4} overflowY="auto" bg="ui.surface">
              {isLoading ? (
                <Flex align="center" justify="center" py={8}>
                  <Spinner color="ui.text.primary" />
                </Flex>
              ) : isError ? (
                <Text color="ui.text.primary">Could not load station details.</Text>
              ) : data ? (
                <DrawerBody detail={data} />
              ) : null}
            </Drawer.Body>
          </Drawer.Content>
        </Drawer.Positioner>
      </Portal>
    </Drawer.Root>
  )
}

// ---------------------------------------------------------------------------
// Drawer body — header metadata + Connectors panel + Recent Status panels
// ---------------------------------------------------------------------------

function DrawerBody({ detail }: { detail: StationDetail }) {
  return (
    <Flex direction="column" gap={6}>
      <StationMetadata detail={detail} />
      <ConnectorsPanel connectors={detail.connectors} />
    </Flex>
  )
}

function StationMetadata({ detail }: { detail: StationDetail }) {
  // All metadata renders as body text on `ui.text.primary`. The
  // decorative-only token (rule (a)) stays unused — body text only.
  // Coordinates use tabular-nums so the latitude / longitude pair
  // aligns vertically with sibling cards.
  const lat = detail.latitude
  const lng = detail.longitude
  return (
    <Flex direction="column" gap={1}>
      {detail.operator_name ? (
        <Text color="ui.text.primary" fontSize="sm">
          Operator: {detail.operator_name}
        </Text>
      ) : null}
      {detail.address ? (
        <Text color="ui.text.primary" fontSize="sm">
          Address: {detail.address}
        </Text>
      ) : null}
      {detail.municipality ? (
        <Text color="ui.text.primary" fontSize="sm">
          Municipality: {detail.municipality}
        </Text>
      ) : null}
      {detail.county ? (
        <Text color="ui.text.primary" fontSize="sm">
          County: {detail.county}
        </Text>
      ) : null}
      {lat !== null && lng !== null ? (
        <Text color="ui.text.primary" fontSize="sm" data-numeric="true" style={TABULAR_NUMS_STYLE}>
          {`Coordinates: ${decimalFormatter.format(lat)}, ${decimalFormatter.format(lng)}`}
        </Text>
      ) : null}
      {detail.last_updated ? (
        <Text color="ui.text.primary" fontSize="sm">
          Last updated: {detail.last_updated}
        </Text>
      ) : null}
    </Flex>
  )
}

function ConnectorsPanel({ connectors }: { connectors: readonly ConnectorDetail[] }) {
  return (
    <Box>
      <Text color="ui.text.primary" fontSize="md" fontWeight="semibold" mb={2}>
        {DRAWER_CONNECTORS}
      </Text>
      <Flex direction="column" gap={4}>
        {connectors.length === 0 ? (
          <Text color="ui.text.primary" fontSize="sm">
            No connectors for this station.
          </Text>
        ) : (
          connectors.map((connector) => <ConnectorRow key={connector.id} connector={connector} />)
        )}
      </Flex>
    </Box>
  )
}

function ConnectorRow({ connector }: { connector: ConnectorDetail }) {
  return (
    <Box
      data-testid={`ev-station-drawer-connector-${connector.id}`}
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      p={3}
      bg="ui.surface"
    >
      <Flex direction="row" gap={4} wrap="wrap" align="center">
        <Text
          color="ui.text.primary"
          fontSize="sm"
          fontWeight="semibold"
          data-numeric="true"
          style={TABULAR_NUMS_STYLE}
        >
          #{integerFormatter.format(connector.connector_index)}
        </Text>
        {connector.connector_type ? (
          <Text color="ui.text.primary" fontSize="sm">
            {connector.connector_type}
          </Text>
        ) : null}
        {connector.current_type ? (
          <Text color="ui.text.primary" fontSize="sm">
            {connector.current_type}
          </Text>
        ) : null}
        {connector.power_kw !== null ? (
          <Text
            color="ui.text.primary"
            fontSize="sm"
            data-numeric="true"
            style={TABULAR_NUMS_STYLE}
          >
            {`${decimalFormatter.format(connector.power_kw)} kW`}
          </Text>
        ) : null}
        {connector.voltage !== null ? (
          <Text
            color="ui.text.primary"
            fontSize="sm"
            data-numeric="true"
            style={TABULAR_NUMS_STYLE}
          >
            {`${integerFormatter.format(connector.voltage)} V`}
          </Text>
        ) : null}
        {connector.amperage !== null ? (
          <Text
            color="ui.text.primary"
            fontSize="sm"
            data-numeric="true"
            style={TABULAR_NUMS_STYLE}
          >
            {`${integerFormatter.format(connector.amperage)} A`}
          </Text>
        ) : null}
        {connector.latest_status ? (
          <Text color="ui.text.primary" fontSize="sm" fontWeight="medium">
            {connector.latest_status}
          </Text>
        ) : null}
      </Flex>

      <Box mt={3}>
        <Text color="ui.text.primary" fontSize="sm" fontWeight="semibold" mb={1}>
          {DRAWER_RECENT_STATUS}
        </Text>
        <Box data-testid={`ev-station-drawer-connector-${connector.id}-recent-history`}>
          {connector.recent_history.length === 0 ? (
            <Text color="ui.text.primary" fontSize="xs" data-empty="true">
              No status history yet.
            </Text>
          ) : (
            <Flex direction="column" gap={1}>
              {connector.recent_history.slice(0, 20).map((snap, idx) => (
                <Flex
                  key={`${connector.id}-${idx}`}
                  gap={3}
                  align="center"
                  data-testid={`ev-station-drawer-status-${connector.id}-${idx}`}
                  data-observed-at={snap.observed_at}
                >
                  <Text
                    color="ui.text.primary"
                    fontSize="xs"
                    data-numeric="true"
                    style={TABULAR_NUMS_STYLE}
                  >
                    {snap.observed_at}
                  </Text>
                  <Text color="ui.text.primary" fontSize="xs">
                    {snap.status}
                  </Text>
                </Flex>
              ))}
            </Flex>
          )}
        </Box>
      </Box>
    </Box>
  )
}
