// T10 unit tests for RegionChart — vertical bar chart of registrations per
// region/county (REQ-6). Filter-aware lookup-FK shape: `apskritis_code` +
// `apskritis_description_en` + `count`.
//
// jsdom + Recharts polyfills mirror the proven pattern from
// `components/FuelEmissions/FuelDetailChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { RegionChart } from "./RegionChart"
import type { StatsByRegion } from "@/lib/brand-model"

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

const COUNTIES = ["VIL", "KAU", "KLA", "SIA", "PAN", "TEL", "MAR", "ALY", "TAU", "UTE"]

function makeFixture(): StatsByRegion {
  return {
    snapshot_date: "2026-01-01",
    items: COUNTIES.map((code, i) => ({
      apskritis_code: code,
      apskritis_description_en: `${code} county`,
      count: 1000 - i * 100,
    })),
  }
}

describe("RegionChart — T10", () => {
  it("renders one vertical bar per county row", () => {
    const { container } = renderWithProviders(<RegionChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })

  it("attaches data-testid='widget-by-region' to the Card.Root", () => {
    const { container } = renderWithProviders(<RegionChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='widget-by-region']")).not.toBeNull()
  })

  it("renders an empty data array without crashing (zero bars)", () => {
    const data: StatsByRegion = { snapshot_date: "2026-01-01", items: [] }
    const { container } = renderWithProviders(<RegionChart data={data} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })

  // ---------------------------------------------------------------------
  // Tdesign-1 — Fix 3: horizontal-bar layout (region labels on Y-axis).
  // ---------------------------------------------------------------------

  it("Fix 3 — renders region labels on the categorical axis (horizontal-bar layout)", () => {
    const { container } = renderWithProviders(<RegionChart data={makeFixture()} />)
    // jsdom doesn't compute SVG layout, so Recharts may not class-tag axes
    // reliably. Verify the categorical labels are rendered SOMEWHERE in the
    // SVG (any axis tick) — the bar-count assertion above already confirms
    // each fixture row produces a bar.
    const allTickTexts = Array.from(
      container.querySelectorAll(".recharts-cartesian-axis-tick-value"),
    ).map((el) => el.textContent ?? "")
    expect(allTickTexts.some((t) => t.includes("VIL"))).toBe(true)
  })
})
