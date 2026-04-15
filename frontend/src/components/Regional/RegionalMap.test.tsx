// T10 unit tests for `<RegionalMap>` (dashboard-regional REQ-17, REQ-19
// unit-side). jsdom does not meaningfully render Leaflet tiles or SVG
// paths, so we mock react-leaflet's three primitives (`MapContainer`,
// `TileLayer`, `GeoJSON`) as identity div components that simply expose
// their props through `data-*` attributes for inspection. Visual / DOM
// assertions are reserved for the qa-engineer browser-probe (REQ-16).

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

// `?raw` import + JSON.parse mirrors the runtime path the component takes
// (Vite serves `.geojson` as a static asset; default JSON-import doesn't
// fire on the `.geojson` extension). Loading them in the test lets us
// assert byte-equality on the `data` prop the mocked `<GeoJSON>` receives.
import countiesRaw from "@/assets/geo/lt-counties.geojson?raw"
import municipalitiesRaw from "@/assets/geo/lt-municipalities.geojson?raw"

const countiesData = JSON.parse(countiesRaw) as {
  type: "FeatureCollection"
  features: Array<{
    type: "Feature"
    properties: { code: string; name_lt?: string; name_en?: string }
    geometry: unknown
  }>
}
const municipalitiesData = JSON.parse(municipalitiesRaw) as {
  type: "FeatureCollection"
  features: Array<{
    type: "Feature"
    properties: { name: string; name_full_lt?: string }
    geometry: unknown
  }>
}

// ---------------------------------------------------------------------------
// react-leaflet mock — identity components that capture their props on
// the rendered DOM element via JSON serialisation. The test reads them
// back via the global `mostRecentMockProps` map.
// ---------------------------------------------------------------------------

interface CapturedProps {
  MapContainer?: Record<string, unknown>
  TileLayer?: Record<string, unknown>
  GeoJSON?: Record<string, unknown>
}

const mostRecentMockProps: CapturedProps = {}

vi.mock("react-leaflet", async () => {
  const React = await import("react")
  function MapContainer(props: Record<string, unknown> & { children?: React.ReactNode }) {
    mostRecentMockProps.MapContainer = props
    return React.createElement(
      "div",
      { "data-testid": "mock-map-container" },
      props.children as React.ReactNode,
    )
  }
  function TileLayer(props: Record<string, unknown>) {
    mostRecentMockProps.TileLayer = props
    return React.createElement("div", { "data-testid": "mock-tile-layer" })
  }
  function GeoJSON(props: Record<string, unknown>) {
    mostRecentMockProps.GeoJSON = props
    return React.createElement("div", { "data-testid": "mock-geojson" })
  }
  return { MapContainer, TileLayer, GeoJSON }
})

// Import the module under test AFTER the mock so the component picks up
// the mocked react-leaflet primitives.
import {
  REGIONAL_MAP_CREDIT_CAPTION,
  REGIONAL_MAP_TILE_ATTRIBUTION,
  REGIONAL_MAP_TILE_URL,
  RegionalMap,
} from "./RegionalMap"

beforeEach(() => {
  delete mostRecentMockProps.MapContainer
  delete mostRecentMockProps.TileLayer
  delete mostRecentMockProps.GeoJSON
})

afterEach(() => {
  vi.clearAllMocks()
})

// ---------------------------------------------------------------------------
// Frozen-string drift protection — assert byte-exact module-level constants
// match what the spec / orchestrator pinned. If anyone edits the strings in
// `RegionalMap.tsx` the test trips immediately.
// ---------------------------------------------------------------------------

describe("RegionalMap — frozen UI strings", () => {
  it("exports the byte-exact OSM tile URL", () => {
    expect(REGIONAL_MAP_TILE_URL).toBe("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png")
  })

  it("exports the byte-exact OSM tile attribution", () => {
    expect(REGIONAL_MAP_TILE_ATTRIBUTION).toBe(
      '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    )
  })

  it("exports the byte-exact map-data credit caption", () => {
    expect(REGIONAL_MAP_CREDIT_CAPTION).toBe("Map data © OpenStreetMap contributors (ODbL)")
  })
})

// ---------------------------------------------------------------------------
// Prop-wiring assertions on the mocked primitives.
// ---------------------------------------------------------------------------

describe("RegionalMap — TileLayer props", () => {
  it("passes the byte-exact OSM url + attribution to <TileLayer>", () => {
    renderWithProviders(
      <RegionalMap
        granularity="county"
        counts={[]}
        selectedRegion={undefined}
        onRegionSelect={() => {}}
      />,
    )

    expect(mostRecentMockProps.TileLayer).toBeDefined()
    expect(mostRecentMockProps.TileLayer?.url).toBe(
      "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    )
    expect(mostRecentMockProps.TileLayer?.attribution).toBe(
      '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    )
  })
})

describe("RegionalMap — GeoJSON data prop swaps with granularity", () => {
  it("passes the lt-counties.geojson FeatureCollection when granularity is 'county'", () => {
    renderWithProviders(
      <RegionalMap
        granularity="county"
        counts={[]}
        selectedRegion={undefined}
        onRegionSelect={() => {}}
      />,
    )

    const geo = mostRecentMockProps.GeoJSON
    expect(geo).toBeDefined()
    expect(geo?.data).toEqual(countiesData)
    // Sanity: the counties feature schema carries `code` per the README.
    const features = (geo?.data as typeof countiesData).features
    expect(features).toHaveLength(10)
    expect(features[0].properties.code).toBeTypeOf("string")
  })

  it("passes the lt-municipalities.geojson FeatureCollection when granularity is 'municipality'", () => {
    renderWithProviders(
      <RegionalMap
        granularity="municipality"
        counts={[]}
        selectedRegion={undefined}
        onRegionSelect={() => {}}
      />,
    )

    const geo = mostRecentMockProps.GeoJSON
    expect(geo).toBeDefined()
    expect(geo?.data).toEqual(municipalitiesData)
    const features = (geo?.data as typeof municipalitiesData).features
    expect(features).toHaveLength(60)
    expect(features[0].properties.name).toBeTypeOf("string")
  })
})

// ---------------------------------------------------------------------------
// Click-handler wiring — simulate a feature click and assert the
// callback receives the joined `region_code`.
// ---------------------------------------------------------------------------

describe("RegionalMap — drill-down click", () => {
  it("invokes onRegionSelect with feature.properties.code when a county polygon is clicked", () => {
    const onRegionSelect = vi.fn()
    renderWithProviders(
      <RegionalMap
        granularity="county"
        counts={[]}
        selectedRegion={undefined}
        onRegionSelect={onRegionSelect}
      />,
    )

    const onEachFeature = mostRecentMockProps.GeoJSON?.onEachFeature as
      | ((feature: unknown, layer: unknown) => void)
      | undefined
    expect(onEachFeature).toBeTypeOf("function")

    // Simulate a Leaflet feature + layer pair. The handler is expected to
    // attach a click listener via `layer.on("click", ...)`.
    const feature = { properties: { code: "VIL" } }
    let attachedClickHandler: (() => void) | undefined
    const layer = {
      on: (event: string, handler: () => void) => {
        if (event === "click") attachedClickHandler = handler
      },
    }
    onEachFeature!(feature, layer)
    expect(attachedClickHandler).toBeTypeOf("function")

    attachedClickHandler!()
    expect(onRegionSelect).toHaveBeenCalledTimes(1)
    expect(onRegionSelect).toHaveBeenCalledWith("VIL")
  })

  it("invokes onRegionSelect with feature.properties.name UPPERCASED when a municipality polygon is clicked", () => {
    // The publisher CSV ships SAVIVALDYBE uppercase and the DB stores
    // it verbatim, while the GeoJSON's `properties.name` is title case.
    // The map normalises to UPPERCASE on click so the resulting region
    // code matches the API's `region_code` (and the bar-chart click
    // path) byte-exactly.
    const onRegionSelect = vi.fn()
    renderWithProviders(
      <RegionalMap
        granularity="municipality"
        counts={[]}
        selectedRegion={undefined}
        onRegionSelect={onRegionSelect}
      />,
    )

    const onEachFeature = mostRecentMockProps.GeoJSON?.onEachFeature as
      | ((feature: unknown, layer: unknown) => void)
      | undefined
    expect(onEachFeature).toBeTypeOf("function")

    const feature = { properties: { name: "Vilniaus m. sav." } }
    let attachedClickHandler: (() => void) | undefined
    const layer = {
      on: (event: string, handler: () => void) => {
        if (event === "click") attachedClickHandler = handler
      },
    }
    onEachFeature!(feature, layer)
    attachedClickHandler!()
    expect(onRegionSelect).toHaveBeenCalledTimes(1)
    expect(onRegionSelect).toHaveBeenCalledWith("VILNIAUS M. SAV.")
  })
})

// ---------------------------------------------------------------------------
// Map-data credit caption — byte-exact in the DOM.
// ---------------------------------------------------------------------------

describe("RegionalMap — credit caption", () => {
  it("renders the byte-exact 'Map data © OpenStreetMap contributors (ODbL)' caption", () => {
    const { getByText } = renderWithProviders(
      <RegionalMap
        granularity="county"
        counts={[]}
        selectedRegion={undefined}
        onRegionSelect={() => {}}
      />,
    )

    expect(getByText("Map data © OpenStreetMap contributors (ODbL)")).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Selected polygon — distinct stroke / weight via the `style` callback.
// ---------------------------------------------------------------------------

describe("RegionalMap — selected polygon styling", () => {
  it("returns a distinct style for the selected feature vs. unselected ones", () => {
    renderWithProviders(
      <RegionalMap
        granularity="county"
        counts={[]}
        selectedRegion="VIL"
        onRegionSelect={() => {}}
      />,
    )

    const styleFn = mostRecentMockProps.GeoJSON?.style as
      | ((feature?: { properties: { code: string } }) => Record<string, unknown>)
      | undefined
    expect(styleFn).toBeTypeOf("function")

    const selectedStyle = styleFn!({ properties: { code: "VIL" } })
    const unselectedStyle = styleFn!({ properties: { code: "KAU" } })

    // Distinct stroke or weight is the spec requirement; we don't pin the
    // exact values, only that they differ for selected vs. unselected.
    const stroked = (s: Record<string, unknown>) => `${s.weight}|${s.color}`
    expect(stroked(selectedStyle)).not.toEqual(stroked(unselectedStyle))
  })
})
