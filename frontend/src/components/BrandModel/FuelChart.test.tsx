// T10 unit tests for FuelChart — vertical bar chart of registrations per
// fuel category, FILTER-AWARE (REQ-7). Consumes the optional
// `applied_filters` field added in T03 (the brand-model variant of
// `/stats/by-fuel`).
//
// jsdom + Recharts polyfills mirror the proven pattern from
// `components/FuelEmissions/FuelDetailChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { FuelChart } from "./FuelChart"
import type { StatsByFuelFiltered } from "@/lib/brand-model"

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

function makeFixture(): StatsByFuelFiltered {
  // 8 fuel category buckets — mirrors the Fleet Overview canonical 8-bucket
  // order (no_engine / electric / hybrid / diesel / petrol / petrol_gas /
  // ice_unspecified / unknown). The chart is presentation-only; bucket
  // order ownership lives in the backend (`stats_by_fuel`).
  const codes = [
    "no_engine",
    "electric",
    "hybrid",
    "diesel",
    "petrol",
    "petrol_gas",
    "ice_unspecified",
    "unknown",
  ]
  return {
    snapshot_date: "2026-01-01",
    items: codes.map((code, i) => ({
      fuel_category: code,
      fuel_category_description_en: code,
      count: 100 - i * 5,
    })),
  }
}

describe("FuelChart — T10", () => {
  it("renders one vertical bar per fuel-category row", () => {
    const { container } = renderWithProviders(<FuelChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(8)
  })

  it("attaches data-testid='widget-by-fuel' to the Card.Root", () => {
    const { container } = renderWithProviders(<FuelChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='widget-by-fuel']")).not.toBeNull()
  })

  it("renders correctly when `applied_filters` is present (filter-aware response)", () => {
    // Backend ships `applied_filters` only when at least one filter axis is
    // populated. The chart should treat it as opaque metadata — render the
    // items list as usual.
    const data: StatsByFuelFiltered = {
      snapshot_date: "2026-01-01",
      items: [{ fuel_category: "diesel", fuel_category_description_en: "Diesel", count: 42 }],
      applied_filters: { fuel: ["Dyzelinas"], snapshot_date: "2026-01-01" },
    }
    const { container } = renderWithProviders(<FuelChart data={data} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(1)
  })

  it("renders an empty data array without crashing (zero bars)", () => {
    const data: StatsByFuelFiltered = { snapshot_date: "2026-01-01", items: [] }
    const { container } = renderWithProviders(<FuelChart data={data} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })

  // ---------------------------------------------------------------------
  // Tdesign-1 — Fix 3: horizontal-bar layout (fuel labels on Y-axis).
  // ---------------------------------------------------------------------

  it("Fix 3 — renders fuel labels on the categorical axis (horizontal-bar layout)", () => {
    const { container } = renderWithProviders(<FuelChart data={makeFixture()} />)
    // jsdom doesn't compute SVG layout, so Recharts may not class-tag axes
    // reliably under `layout="vertical"`. Verify the categorical labels are
    // rendered SOMEWHERE in the SVG (any axis tick).
    const allTickTexts = Array.from(
      container.querySelectorAll(".recharts-cartesian-axis-tick-value"),
    ).map((el) => el.textContent ?? "")
    expect(allTickTexts.some((t) => t.includes("diesel") || t.includes("petrol"))).toBe(true)
  })
})
