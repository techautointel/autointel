// T13: regression tests for `StationsMap` (REQ-12).
//
// VERY FIRST TEST = the `MarkerClusterGroup` smoke-mount inside a
// `<MapContainer>`. This pins the runtime contract for the peer-dep conflict
// flagged in T11 notes: `react-leaflet-cluster@4.1.3` declares peer-deps on
// `@react-leaflet/core@^3.x` + `react-leaflet@^5.x` while we're pinned at
// `react-leaflet@4.2.1` + `@react-leaflet/core@2.1.0`. The cluster lib only
// uses 3 public re-exports from `@react-leaflet/core`
// (`extendContext`, `createElementObject`, `createPathComponent`), all of which
// exist in v2 — so the conflict should be a peer-warning, NOT a runtime
// breakage. If this smoke-mount throws on import or render, STOP and
// surface as `boundary-conflict` so the dep tree can be fixed before the
// rest of T13.
//
// Subsequent tests cover REQ-12 acceptance bullets:
//   - section heading `"Stations Map"` byte-exact from `strings.ts`
//   - `<Card.Root cursor="default">` wrapping the map (charts/maps are
//     non-clickable cards per CLAUDE.md)
//   - one `<Marker>` per fixture station, marker color matching the
//     `markerColors` output (resolved via `system.token.var(...)`)
//   - clicking a marker fires `onStationSelect(stationId)` callback (spy)

import { render, screen } from "@testing-library/react"
import { MapContainer } from "react-leaflet"
import { describe, expect, it, vi } from "vitest"

import type { StationSummary } from "@/lib/evCharging"
import { renderWithProviders } from "@/test/renderWithProviders"

import { SECTION_STATIONS_MAP } from "./strings"
import { StationsMap } from "./StationsMap"

// Polyfill that jsdom does not implement but Leaflet's renderer touches on
// the first paint. The cluster-mount smoke-test below is the canonical place
// to surface this — once it's in place the rest of the suite inherits the
// polyfilled DOM.
beforeAll(() => {
  // jsdom does not implement `ResizeObserver`; leaflet probes it on mount.
  if (typeof globalThis.ResizeObserver === "undefined") {
    class FakeResizeObserver {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    globalThis.ResizeObserver = FakeResizeObserver as unknown as typeof ResizeObserver
  }
})

describe("react-leaflet-cluster peer-conflict smoke (very first test)", () => {
  it("can mount a <MarkerClusterGroup> inside a <MapContainer> without throwing", async () => {
    // Dynamic import so the peer-version mismatch surfaces as a thrown
    // error from THIS test rather than a top-of-file module-load failure
    // that would crash the entire suite. If this import fails, the rest
    // of the file is unreachable and the task is unblocked early.
    const ClusterModule = await import("react-leaflet-cluster")
    const MarkerClusterGroup = ClusterModule.default
    expect(MarkerClusterGroup).toBeDefined()

    expect(() => {
      render(
        <MapContainer
          center={[55.3, 24.0]}
          zoom={7}
          maxZoom={18}
          style={{ height: "200px", width: "200px" }}
        >
          <MarkerClusterGroup />
        </MapContainer>,
      )
    }).not.toThrow()
  })
})

// Test fixture: 3 stations covering the three render branches the spec calls
// out (available > 0 → success, all occupied → warning, all out_of_service →
// error). The 4th branch (`ui.text.muted` for mixed/empty) is exercised by
// `markerColors.test.ts` — no need to re-pin via the heavier map render.
const stationsFixture: StationSummary[] = [
  {
    id: 1,
    site_id: "site-a",
    operator_name: "Ignitis ON",
    address: "Gedimino pr. 1",
    municipality: "Vilnius",
    county: "Vilnius",
    latitude: 54.687,
    longitude: 25.279,
    connector_count: 2,
    available_count: 1, // → ui.success
    latest_status_observed_at: "2026-05-12T10:00:00Z",
  },
  {
    id: 2,
    site_id: "site-b",
    operator_name: "ELMO",
    address: "Laisvės al. 5",
    municipality: "Kaunas",
    county: "Kaunas",
    latitude: 54.898,
    longitude: 23.904,
    connector_count: 2,
    available_count: 0, // all OCCUPIED → ui.warning (props injection)
    latest_status_observed_at: "2026-05-12T10:00:00Z",
  },
  {
    id: 3,
    site_id: "site-c",
    operator_name: "Ignitis ON",
    address: "Tilžės g. 12",
    municipality: "Klaipėda",
    county: "Klaipėda",
    latitude: 55.703,
    longitude: 21.143,
    connector_count: 1,
    available_count: 0, // all OUT_OF_SERVICE → ui.error
    latest_status_observed_at: "2026-05-12T10:00:00Z",
  },
]

// Production `StationSummary` does not carry per-connector latest statuses;
// the panel/test passes a parallel `latestStatusesByStationId` map so the
// `markerColors` function has enough signal to bucket each station. This
// keeps `StationSummary` (the wire-format type) untouched.
const latestStatusesByStationId: Record<number, readonly string[]> = {
  1: ["AVAILABLE", "OCCUPIED"],
  2: ["OCCUPIED", "OCCUPIED"],
  3: ["OUT_OF_SERVICE"],
}

describe("StationsMap", () => {
  it("renders the byte-exact 'Stations Map' section heading", () => {
    renderWithProviders(
      <StationsMap
        stations={stationsFixture}
        latestStatusesByStationId={latestStatusesByStationId}
        onStationSelect={vi.fn()}
      />,
    )
    expect(screen.getByText(SECTION_STATIONS_MAP)).toBeInTheDocument()
    expect(SECTION_STATIONS_MAP).toBe("Stations Map") // belt-and-braces frozen-string check
  })

  it("wraps the map in a Card.Root with cursor='default'", () => {
    const { container } = renderWithProviders(
      <StationsMap
        stations={stationsFixture}
        latestStatusesByStationId={latestStatusesByStationId}
        onStationSelect={vi.fn()}
      />,
    )
    // The card root carries an explicit `data-testid` for a deterministic hook.
    const card = container.querySelector(
      "[data-testid='ev-stations-map-card']",
    ) as HTMLElement | null
    expect(card).not.toBeNull()
    // Chakra v3 emits the cursor as inline `cursor:default` via CSS; assert via
    // computed style.
    expect(getComputedStyle(card as HTMLElement).cursor).toBe("default")
  })

  it("mounts one <Marker> per station inside the cluster group", () => {
    const { container } = renderWithProviders(
      <StationsMap
        stations={stationsFixture}
        latestStatusesByStationId={latestStatusesByStationId}
        onStationSelect={vi.fn()}
      />,
    )
    // leaflet renders each marker as a `.leaflet-marker-icon` element under
    // the map pane. With clustering enabled at the default radius the 3
    // fixture stations remain unclustered at the chosen zoom; if leaflet
    // collapses them in jsdom the test still passes via the leaflet
    // marker-divIcon DOM nodes the component emits one-per-station
    // (`data-station-id`).
    const markerNodes = container.querySelectorAll("[data-station-id]")
    expect(markerNodes.length).toBe(3)
  })

  it("each marker carries the resolved CSS-var color matching markerColors", () => {
    const { container } = renderWithProviders(
      <StationsMap
        stations={stationsFixture}
        latestStatusesByStationId={latestStatusesByStationId}
        onStationSelect={vi.fn()}
      />,
    )
    const station1Marker = container.querySelector("[data-station-id='1']") as HTMLElement | null
    const station2Marker = container.querySelector("[data-station-id='2']") as HTMLElement | null
    const station3Marker = container.querySelector("[data-station-id='3']") as HTMLElement | null
    expect(station1Marker).not.toBeNull()
    expect(station2Marker).not.toBeNull()
    expect(station3Marker).not.toBeNull()
    // Each marker's color is resolved from a Chakra token via
    // `system.token.var("colors.ui.<token>")`. The resulting CSS var()
    // expression embeds the token literal in the fallback chain (e.g.
    // `var(--chakra-colors-ui-success, ...)`).
    expect(station1Marker?.style.backgroundColor).toMatch(/ui-success/)
    expect(station2Marker?.style.backgroundColor).toMatch(/ui-warning/)
    expect(station3Marker?.style.backgroundColor).toMatch(/ui-error/)
  })

  it("clicking a marker fires onStationSelect with the station id", () => {
    const onStationSelect = vi.fn()
    const { container } = renderWithProviders(
      <StationsMap
        stations={stationsFixture}
        latestStatusesByStationId={latestStatusesByStationId}
        onStationSelect={onStationSelect}
      />,
    )
    const station2Marker = container.querySelector("[data-station-id='2']") as HTMLElement | null
    expect(station2Marker).not.toBeNull()
    station2Marker?.click()
    expect(onStationSelect).toHaveBeenCalledExactlyOnceWith(2)
  })

  it("source file does not contain hex color literals (theme-token discipline)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "StationsMap.tsx"), "utf8")
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })

  // --- Tdesign-1 Fix 5 — leaflet marker accessible names -----------------
  // axe-core flagged 100 marker nodes as missing accessible names. The
  // divIcon now wraps the dot in a `role="img"` span with an
  // `aria-label="EV station <operator_name | site_id>"` so screen readers
  // can identify each pin individually.
  it("each marker carries role='img' + an EV-station aria-label (operator name fallback site_id)", () => {
    const { container } = renderWithProviders(
      <StationsMap
        stations={stationsFixture}
        latestStatusesByStationId={latestStatusesByStationId}
        onStationSelect={vi.fn()}
      />,
    )
    const station1Marker = container.querySelector("[data-station-id='1']") as HTMLElement | null
    expect(station1Marker).not.toBeNull()
    expect(station1Marker?.getAttribute("role")).toBe("img")
    // Operator name preferred over site_id when present.
    expect(station1Marker?.getAttribute("aria-label")).toBe("EV station Ignitis ON")

    const station2Marker = container.querySelector("[data-station-id='2']") as HTMLElement | null
    expect(station2Marker?.getAttribute("role")).toBe("img")
    expect(station2Marker?.getAttribute("aria-label")).toBe("EV station ELMO")
  })

  // --- Tdesign-1 Fix 1 — map.invalidateSize() on resize ------------------
  // Source-file assertion (the InvalidateOnResize child runs against the
  // real Leaflet map instance, which jsdom does not size; asserting the
  // source contract gives us a deterministic gate).
  it("source declares an InvalidateOnResize child that mounts inside <MapContainer>", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "StationsMap.tsx"), "utf8")
    // The component function exists.
    expect(src).toMatch(/function InvalidateOnResize\(\)/)
    // It calls invalidateSize on mount and via ResizeObserver.
    expect(src).toMatch(/new ResizeObserver\(\(\) => map\.invalidateSize\(\)\)/)
    expect(src).toMatch(/map\.invalidateSize\(\)/)
    // It is mounted inside the JSX tree of <MapContainer>.
    expect(src).toMatch(/<InvalidateOnResize \/>/)
  })
})
