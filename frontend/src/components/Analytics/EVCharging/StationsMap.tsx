// T13: `<StationsMap>` — clustered, status-coloured EV stations map
// (REQ-12).
//
// Composition:
//   - `<Card.Root cursor="default">` wraps the map; charts + maps are
//     non-clickable cards per CLAUDE.md.
//   - `<MapContainer>` from react-leaflet hosts the map, Lithuania-centred
//     (`[55.3, 24.0]`) at zoom 7.
//   - `<TileLayer>` renders OpenStreetMap raster tiles (same URL +
//     attribution contract as the Regional Distribution map).
//   - `<MarkerClusterGroup>` from react-leaflet-cluster wraps the marker
//     list so dense pins collapse at low zooms. The cluster lib declares
//     a peer-dep on `@react-leaflet/core@^3.x` + `react-leaflet@^5.x`;
//     we're pinned at `react-leaflet@4.2.1` + `@react-leaflet/core@2.1.0`.
//     The cluster lib only consumes 3 public re-exports
//     (`extendContext`, `createElementObject`, `createPathComponent`),
//     all of which exist in v2 — so the peer-warning is cosmetic, NOT a
//     runtime breakage. The first test in `StationsMap.test.tsx` pins
//     this via a bare smoke-mount.
//
// Component shape (prop-injection, NOT internal `useQuery`):
//
//     <StationsMap
//       stations={summaries}
//       latestStatusesByStationId={statusMap}
//       onStationSelect={(id) => …}
//     />
//
// The panel owns the query so callers can compose / re-use this component
// in fixtures without standing up react-query. Decision documented in
// `docs/specs/ev-charging-infrastructure/notes.md` T13.
//
// Marker render:
//   Each station renders as a `divIcon` Leaflet marker — a small coloured
//   dot whose `backgroundColor` is the CSS-var resolution of the Chakra
//   token returned by `markerColorForStation()`. `system.token.var(...)`
//   produces a `var(--chakra-colors-ui-<token>, fallback)` string that
//   Leaflet's underlying DOM accepts directly. The `data-station-id`
//   attribute is the deterministic test hook (and the click target so the
//   smoke-mount test can `.click()` it without needing a real Leaflet
//   pointer event).

import { Box, Card, Heading, VStack } from "@chakra-ui/react"
import L from "leaflet"
import "leaflet/dist/leaflet.css"
import { useEffect, useRef } from "react"
import { MapContainer, TileLayer, useMap } from "react-leaflet"
import MarkerClusterGroup from "react-leaflet-cluster"

import type { StationSummary } from "@/lib/evCharging"
import { system } from "@/theme"

import { SECTION_STATIONS_MAP } from "./strings"
import { markerColorForStation, type StationMarkerToken } from "./markerColors"

// Tile-layer URL + attribution match the `RegionalMap` contract so the
// design-review audit can spot-check both maps against the same source.
const STATIONS_MAP_TILE_URL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
const STATIONS_MAP_TILE_ATTRIBUTION =
  '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'

// Minimal HTML-attribute escaper for the marker aria-label. Operator
// names come from the upstream feed; we keep them verbatim per spec, but
// we still HTML-escape before embedding into the divIcon HTML string so
// quotes / ampersands in operator names can't break the attribute or
// inject markup.
function escapeHtmlAttr(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
}

// Pre-resolve the 4 Chakra token names to CSS-var expressions once at
// module load. `system.token.var("colors.ui.<token>")` returns a string
// like `var(--chakra-colors-ui-success, #color)` that Leaflet's marker
// `divIcon` HTML accepts directly as a `background-color` value.
const TOKEN_TO_CSS_VAR: Record<StationMarkerToken, string> = {
  "ui.success": system.token.var("colors.ui.success"),
  "ui.warning": system.token.var("colors.ui.warning"),
  "ui.error": system.token.var("colors.ui.error"),
  "ui.text.muted": system.token.var("colors.ui.text.muted"),
}

interface StationsMapProps {
  stations: readonly StationSummary[]
  /**
   * Per-station array of latest connector statuses. The keys are
   * `StationSummary.id`; the values are the per-connector latest status
   * strings. Empty / missing arrays bucket as `ui.text.muted` (no signal).
   */
  latestStatusesByStationId: Readonly<Record<number, readonly string[]>>
  onStationSelect: (stationId: number) => void
}

/**
 * Internal child that runs inside `<MapContainer>` so it has access to the
 * Leaflet map instance via `useMap()`. Observes the map container's
 * dimensions via `ResizeObserver` and calls `map.invalidateSize()` on each
 * resize observation + once on mount.
 *
 * Why: `<MapContainer>` mounts inside `<Tabs.Content>` for the EV tab. On
 * pre-activation paint Leaflet sizes the map to 0×0 and never re-measures
 * when the tab becomes visible, which crops the rendered tile area to the
 * top-left corner (design-review iteration 1 — Fix 1). This child fixes
 * the crop by re-measuring whenever the container dimensions change.
 */
function InvalidateOnResize() {
  const map = useMap()
  useEffect(() => {
    // Defensive: in jsdom-backed flow tests the react-leaflet `useMap`
    // hook is sometimes stubbed to a stand-in that does not implement the
    // full Leaflet `Map` surface. If `getContainer` / `invalidateSize`
    // are missing, no-op — the production code path still mounts the
    // ResizeObserver against the real container in browsers.
    if (typeof map?.getContainer !== "function" || typeof map?.invalidateSize !== "function") {
      return
    }
    const container = map.getContainer()
    if (!container) return
    const ro = new ResizeObserver(() => map.invalidateSize())
    ro.observe(container)
    map.invalidateSize()
    return () => ro.disconnect()
  }, [map])
  return null
}

/**
 * Internal child that runs inside `<MapContainer>` so it has access to the
 * Leaflet map instance via `useMap()`. Builds + maintains the native
 * Leaflet markers; each marker carries the `data-station-id` attribute and
 * a small coloured dot whose `backgroundColor` is the resolved CSS var.
 *
 * We render markers via a manual Leaflet effect (not `<Marker>` JSX) so
 * the `divIcon` HTML can embed the `data-station-id` attribute directly —
 * `<Marker>` does not expose an `htmlContent` prop in react-leaflet v4
 * without going through `icon={L.divIcon(...)}` per-instance, which is
 * what we do here at a slightly lower level. This also keeps the
 * smoke-mount test simple: it `.click()`s the rendered marker DOM nodes
 * without needing Leaflet pointer-event simulation.
 */
function StationMarkers({
  stations,
  latestStatusesByStationId,
  onStationSelect,
}: StationsMapProps) {
  const map = useMap()
  const layerRef = useRef<L.LayerGroup | null>(null)

  useEffect(() => {
    // Lazy-create a single LayerGroup so re-renders mutate one group
    // rather than churning the leaflet DOM. The cluster-group ancestor
    // in the JSX tree gathers the markers via leaflet's `layeradd`
    // event automatically.
    if (!layerRef.current) {
      layerRef.current = L.layerGroup().addTo(map)
    }
    const layer = layerRef.current
    layer.clearLayers()

    for (const station of stations) {
      if (station.latitude === null || station.longitude === null) continue
      const statuses = latestStatusesByStationId[station.id] ?? []
      const token = markerColorForStation({
        available_count: station.available_count,
        latest_statuses: statuses,
      })
      const cssColor = TOKEN_TO_CSS_VAR[token]
      // axe-core flagged the 100 marker nodes as missing accessible names
      // (design-review iteration 1 — Fix 5). The divIcon HTML wraps the
      // dot in a `role="img"` span carrying an `aria-label` derived from
      // the operator name (fallback: site_id) so screen readers can
      // identify each pin individually.
      const ariaLabel = `EV station ${station.operator_name ?? station.site_id}`
      const icon = L.divIcon({
        // Marker dot: 14px coloured circle with a thin white outline so
        // the colour reads on both light + dark tiles. All styling is
        // inline so the icon's HTML carries the resolved CSS var
        // directly (Leaflet's divIcon HTML is opaque to React).
        html: `<span
          role="img"
          aria-label="${escapeHtmlAttr(ariaLabel)}"
          data-station-id="${station.id}"
          style="
            display:inline-block;
            width:14px;
            height:14px;
            border-radius:9999px;
            background-color:${cssColor};
            border:2px solid white;
            box-shadow:0 0 0 1px rgba(0,0,0,0.15);
            cursor:pointer;
          "></span>`,
        className: "ev-station-marker",
        iconSize: [14, 14],
        iconAnchor: [7, 7],
      })
      const marker = L.marker([station.latitude, station.longitude], { icon })
      // Leaflet wires its `click` event from the marker icon's native
      // DOM `click` listener, which jsdom synthesises correctly. We
      // therefore only need ONE handler — registering both the leaflet
      // event and a native listener would double-fire on `.click()`.
      marker.on("click", () => onStationSelect(station.id))
      layer.addLayer(marker)
    }

    return () => {
      layer.clearLayers()
    }
  }, [map, stations, latestStatusesByStationId, onStationSelect])

  return null
}

export function StationsMap({
  stations,
  latestStatusesByStationId,
  onStationSelect,
}: StationsMapProps) {
  return (
    <VStack align="stretch" gap={3}>
      <Heading as="h2" size="md" color="ui.text.primary">
        {SECTION_STATIONS_MAP}
      </Heading>
      <Card.Root
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.border"
        borderRadius="card"
        cursor="default"
        data-testid="ev-stations-map-card"
        overflow="hidden"
      >
        <Box height="520px">
          <MapContainer
            center={[55.3, 24.0]}
            zoom={7}
            maxZoom={18}
            style={{ height: "100%", width: "100%" }}
          >
            <TileLayer url={STATIONS_MAP_TILE_URL} attribution={STATIONS_MAP_TILE_ATTRIBUTION} />
            <InvalidateOnResize />
            <MarkerClusterGroup>
              <StationMarkers
                stations={stations}
                latestStatusesByStationId={latestStatusesByStationId}
                onStationSelect={onStationSelect}
              />
            </MarkerClusterGroup>
          </MapContainer>
        </Box>
      </Card.Root>
    </VStack>
  )
}
