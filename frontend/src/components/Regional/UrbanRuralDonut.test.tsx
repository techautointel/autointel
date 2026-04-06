// T11 unit tests for the UrbanRuralDonut Recharts widget (REQ-9 right
// column — urban vs. rural composition for the selected region).
//
// Renders the per-region composition payload (`StatsRegionComposition`)
// as a 2-slice `<PieChart>` labelled byte-exact `Urban` and `Rural`.
//
// jsdom + Recharts polyfills follow the same pattern as
// `OwnerTypeChart.test.tsx`.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { UrbanRuralDonut } from "./UrbanRuralDonut"
import type { StatsRegionComposition } from "@/lib/regional"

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

function makeData(urban: number, rural: number): StatsRegionComposition {
  return {
    snapshot_date: "2026-04-28",
    region_code: "VIL",
    granularity: "county",
    urban_rural: { urban, rural },
    owner_type: { fizinis: 100, juridinis: 50 },
    avg_vehicle_age_years: 12.5,
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("UrbanRuralDonut — T11", () => {
  it("renders a Recharts PieChart with 2 slices labelled byte-exact 'Urban' and 'Rural'", () => {
    const data = makeData(800, 200)
    const { container, getByTestId, getByText } = renderWithProviders(
      <UrbanRuralDonut data={data} />,
    )

    expect(getByTestId("widget-urban-rural-donut")).toBeInTheDocument()
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-pie-sector")).toHaveLength(2)

    // Byte-exact slice labels — surfaced via the Recharts legend below the
    // pie. `getByText` raises when text is absent so this also functions
    // as a hard assertion that both labels are present in the DOM.
    expect(getByText("Urban")).toBeInTheDocument()
    expect(getByText("Rural")).toBeInTheDocument()
  })

  it("renders only the non-zero slice when one bucket is zero (Recharts skips zero-area sectors)", () => {
    // Edge case: an entirely-rural municipality (e.g. `Trakų r. sav.`) — the
    // urban slice value is 0 so Recharts elides the zero-area sector from
    // the SVG and only renders the rural slice. The widget itself is
    // resilient — both legend entries still register because the
    // legend reads the `chartData` array directly.
    const data = makeData(0, 100)
    const { container, getByText } = renderWithProviders(<UrbanRuralDonut data={data} />)

    expect(container.querySelectorAll(".recharts-pie-sector")).toHaveLength(1)
    // Both legend labels remain present — chart-shape stability across
    // regions is preserved by the legend, not the SVG slices.
    expect(getByText("Urban")).toBeInTheDocument()
    expect(getByText("Rural")).toBeInTheDocument()
  })
})
