// T11 unit tests for the RegionBar Recharts widget (REQ-9 left column —
// per-region count bar chart).
//
// Two layout modes:
//   - granularity="county": vertical BarChart, 10 bars naturally fit.
//   - granularity="municipality": horizontal BarChart inside a scrollable
//     container (`max-height: 600px; overflow-y: auto`), 60 bars fit.
//
// Click on a bar fires `onRegionSelect(region_code)` so the route can
// drive the drill-down loop (REQ-12 / REQ-15 wiring lands in T13/T15).
//
// jsdom + Recharts polyfills follow the same pattern used by every other
// chart unit test in this repo (CategoryChart / OwnerTypeChart /
// BrandsChart) — see the comments in `CategoryChart.test.tsx` for the
// rationale (ResponsiveContainer reads 0×0 from getBoundingClientRect in
// jsdom and refuses to render).

import { fireEvent } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { RegionBar } from "./RegionBar"
import type { StatsRegionalByRegion } from "@/lib/regional"

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts ResponsiveContainer
// ---------------------------------------------------------------------------

let originalResizeObserver: typeof globalThis.ResizeObserver | undefined
let originalGetBoundingClientRect: typeof Element.prototype.getBoundingClientRect

class ResizeObserverPolyfill {
  private callback: ResizeObserverCallback
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback
  }
  observe(target: Element) {
    const rect = {
      x: 0,
      y: 0,
      width: 400,
      height: 300,
      top: 0,
      left: 0,
      right: 400,
      bottom: 300,
      toJSON() {},
    }
    this.callback(
      [
        {
          target,
          contentRect: rect as DOMRectReadOnly,
          borderBoxSize: [],
          contentBoxSize: [],
          devicePixelContentBoxSize: [],
        },
      ],
      this as unknown as ResizeObserver,
    )
  }
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  originalResizeObserver = globalThis.ResizeObserver
  globalThis.ResizeObserver = ResizeObserverPolyfill as unknown as typeof globalThis.ResizeObserver

  originalGetBoundingClientRect = Element.prototype.getBoundingClientRect
  Element.prototype.getBoundingClientRect = function () {
    return {
      x: 0,
      y: 0,
      width: 400,
      height: 300,
      top: 0,
      left: 0,
      right: 400,
      bottom: 300,
      toJSON() {},
    }
  }
})

afterEach(() => {
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
})

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

function makeCountyData(): StatsRegionalByRegion {
  return {
    snapshot_date: "2026-04-28",
    granularity: "county",
    items: [
      { region_code: "VIL", region_description_en: "Vilnius County", count: 500 },
      { region_code: "KAU", region_description_en: "Kaunas County", count: 300 },
      { region_code: "KLA", region_description_en: "Klaipėda County", count: 200 },
    ],
  }
}

function makeMunicipalityData(): StatsRegionalByRegion {
  return {
    snapshot_date: "2026-04-28",
    granularity: "municipality",
    items: [
      { region_code: "Vilniaus m. sav.", region_description_en: null, count: 400 },
      { region_code: "Kauno m. sav.", region_description_en: null, count: 250 },
      { region_code: "Trakų r. sav.", region_description_en: null, count: 100 },
    ],
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("RegionBar — T11", () => {
  it("renders a vertical Recharts BarChart for granularity='county' (one bar per item)", () => {
    const data = makeCountyData()
    const { container, getByTestId } = renderWithProviders(
      <RegionBar
        data={data}
        granularity="county"
        selectedRegion={undefined}
        onRegionSelect={() => {}}
      />,
    )

    expect(getByTestId("widget-region-bar")).toBeInTheDocument()
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(3)
  })

  it("renders inside a scrollable container with max-height 600px + overflow-y auto for granularity='municipality'", () => {
    const data = makeMunicipalityData()
    const { getByTestId } = renderWithProviders(
      <RegionBar
        data={data}
        granularity="municipality"
        selectedRegion={undefined}
        onRegionSelect={() => {}}
      />,
    )

    const scroll = getByTestId("region-bar-scroll")
    expect(scroll).toBeInTheDocument()
    // Inline style props (non-token: maxHeight + overflowY are CSS shorthand
    // not in the theme tokens — asserted via the element's `style` attribute).
    expect(scroll.style.maxHeight).toBe("600px")
    expect(scroll.style.overflowY).toBe("auto")
  })

  it("renders one bar per item (3 fixture rows -> 3 bars) for granularity='municipality'", () => {
    const data = makeMunicipalityData()
    const { container } = renderWithProviders(
      <RegionBar
        data={data}
        granularity="municipality"
        selectedRegion={undefined}
        onRegionSelect={() => {}}
      />,
    )

    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(3)
  })

  it("invokes onRegionSelect with the bar's region_code when a bar is clicked", () => {
    const onRegionSelect = vi.fn()
    const data = makeCountyData()
    const { container } = renderWithProviders(
      <RegionBar
        data={data}
        granularity="county"
        selectedRegion={undefined}
        onRegionSelect={onRegionSelect}
      />,
    )

    const bars = container.querySelectorAll(".recharts-bar-rectangle")
    expect(bars.length).toBeGreaterThan(0)
    // Click the first bar — fixture sort order: VIL, KAU, KLA.
    fireEvent.click(bars[0]!)

    expect(onRegionSelect).toHaveBeenCalledTimes(1)
    expect(onRegionSelect).toHaveBeenCalledWith("VIL")
  })
})
