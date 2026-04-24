import { screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

import type { DemandRow } from "@/lib/parts"
import { renderWithProviders } from "@/test/renderWithProviders"

// Mock the react-leaflet primitives the underlying RegionalMap uses.
vi.mock("react-leaflet", async () => {
  const React = await import("react")
  return {
    MapContainer: ({ children }: { children?: React.ReactNode }) =>
      React.createElement("div", { "data-testid": "mock-map-container" }, children),
    TileLayer: () => React.createElement("div", { "data-testid": "mock-tile" }),
    GeoJSON: () => React.createElement("div", { "data-testid": "mock-geojson" }),
  }
})

import { PARTS_REGIONAL_MAP_TITLE, PartsRegionalMap } from "./PartsRegionalMap"

function makeRow(part_id: number, region_code: string, eligible: number): DemandRow {
  return {
    snapshot_date: "2026-04-01",
    marke: "TOYOTA",
    komercinis_pav: "COROLLA",
    region_code,
    part_id,
    code: "oil_filter",
    name_en: "Oil filter",
    eligible_now: eligible,
    projected_3mo: eligible,
    projected_6mo: eligible,
    projected_12mo: eligible,
    mean_age_years: 10,
    mean_mileage_km: 200_000,
    confidence_lower: Math.floor(eligible * 0.85),
    confidence_upper: Math.ceil(eligible * 1.15),
    projected_3mo_lower: null,
    projected_3mo_upper: null,
    projected_6mo_lower: null,
    projected_6mo_upper: null,
    projected_12mo_lower: null,
    projected_12mo_upper: null,
  }
}

describe("PartsRegionalMap", () => {
  it("renders the map wrapper with the frozen title", () => {
    const rows = [makeRow(1, "VIL", 50), makeRow(1, "KAU", 30)]
    renderWithProviders(<PartsRegionalMap rows={rows} />)
    expect(screen.getByText(PARTS_REGIONAL_MAP_TITLE)).toBeInTheDocument()
    expect(screen.getByTestId("widget-parts-regional-map")).toBeInTheDocument()
    // Underlying RegionalMap mounts its mocked react-leaflet primitives.
    expect(screen.getByTestId("mock-map-container")).toBeInTheDocument()
  })

  it("renders without throwing when rows are empty", () => {
    renderWithProviders(<PartsRegionalMap rows={[]} />)
    expect(screen.getByTestId("widget-parts-regional-map")).toBeInTheDocument()
  })
})
