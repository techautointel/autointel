// T10 unit test — `<RegionFuelMixChart>` (REQ-2 widget side).

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { RegionFuelMixChart, REGION_FUEL_MIX_TITLE } from "./RegionFuelMixChart"
import type { StatsRegionFuelMix } from "@/lib/regional"

let originalRO: typeof globalThis.ResizeObserver | undefined
let originalRect: typeof Element.prototype.getBoundingClientRect

class ROStub {
  private cb: ResizeObserverCallback
  constructor(cb: ResizeObserverCallback) {
    this.cb = cb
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
    this.cb(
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
  originalRO = globalThis.ResizeObserver
  globalThis.ResizeObserver = ROStub as unknown as typeof globalThis.ResizeObserver
  originalRect = Element.prototype.getBoundingClientRect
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
    } as DOMRect
  }
})

afterEach(() => {
  if (originalRO) globalThis.ResizeObserver = originalRO
  Element.prototype.getBoundingClientRect = originalRect
})

const sampleData: StatsRegionFuelMix = {
  snapshot_date: "2026-01-01",
  region_code: "VIL",
  granularity: "county",
  items: [
    { fuel_category: "petrol", count: 12 },
    { fuel_category: "diesel", count: 8 },
    { fuel_category: "electric", count: 4 },
    { fuel_category: "hybrid", count: 2 },
  ],
}

describe("RegionFuelMixChart — T10", () => {
  it("renders the byte-exact title 'Fuel category distribution'", () => {
    const { getByText } = renderWithProviders(<RegionFuelMixChart data={sampleData} />)
    expect(getByText("Fuel category distribution")).toBeInTheDocument()
    expect(REGION_FUEL_MIX_TITLE).toBe("Fuel category distribution")
  })

  it("renders a Recharts BarChart with one bar per fuel category", () => {
    const { container, getByTestId } = renderWithProviders(<RegionFuelMixChart data={sampleData} />)
    expect(getByTestId("widget-region-fuel-mix")).toBeInTheDocument()
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle").length).toBe(4)
  })
})
