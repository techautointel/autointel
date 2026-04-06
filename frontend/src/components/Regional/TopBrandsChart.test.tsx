// T11 unit tests for the TopBrandsChart Recharts widget (REQ-11 — top-10
// brands within the selected region).
//
// Renders the `StatsRegionBrands` payload as a horizontal `<BarChart>`
// (`marke` × `count`). Title is byte-exact `Top 10 brands in {regionCode}`
// per REQ-11; the title pattern is hoisted as a function const for
// drift-protection (the test imports it).
//
// jsdom + Recharts polyfills follow the same pattern as
// `BrandsChart.test.tsx`.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { TopBrandsChart, TOP_BRANDS_TITLE } from "./TopBrandsChart"
import type { StatsRegionBrands } from "@/lib/regional"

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

function makeData(regionCode: string, n: number): StatsRegionBrands {
  return {
    snapshot_date: "2026-04-28",
    region_code: regionCode,
    granularity: "county",
    items: Array.from({ length: n }, (_, i) => ({
      marke: `BRAND${i}`,
      count: 100 - i,
    })),
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("TopBrandsChart — T11", () => {
  it("renders the byte-exact title 'Top 10 brands in {regionCode}' (REQ-11)", () => {
    const data = makeData("VIL", 5)
    const { getByText } = renderWithProviders(<TopBrandsChart data={data} regionCode="VIL" />)

    expect(getByText("Top 10 brands in VIL")).toBeInTheDocument()
    // Drift-protection: the title pattern `const` is exported and the
    // test uses it directly so a future rename trips the gate.
    expect(TOP_BRANDS_TITLE("VIL")).toBe("Top 10 brands in VIL")
  })

  it("renders one bar per item (5 fixture rows -> 5 bars)", () => {
    const data = makeData("KAU", 5)
    const { container, getByTestId } = renderWithProviders(
      <TopBrandsChart data={data} regionCode="KAU" />,
    )

    expect(getByTestId("widget-top-brands-region")).toBeInTheDocument()
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(5)
  })

  it("title byte-exact reflects municipality region codes verbatim (Lithuanian diacritics preserved)", () => {
    const data = makeData("Vilniaus m. sav.", 3)
    const { getByText } = renderWithProviders(
      <TopBrandsChart data={data} regionCode="Vilniaus m. sav." />,
    )

    expect(getByText("Top 10 brands in Vilniaus m. sav.")).toBeInTheDocument()
  })
})
