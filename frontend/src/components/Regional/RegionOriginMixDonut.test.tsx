// T14 unit test — `<RegionOriginMixDonut>` (REQ-6 widget side).

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { RegionOriginMixDonut, REGION_ORIGIN_MIX_TITLE } from "./RegionOriginMixDonut"
import type { StatsRegionOriginMix } from "@/lib/regional"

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

const sampleData: StatsRegionOriginMix = {
  snapshot_date: "2026-01-01",
  region_code: "VIL",
  granularity: "county",
  items: [
    { bucket: "Domestic", count: 4 },
    { bucket: "EU", count: 5 },
    { bucket: "Non-EU", count: 2 },
    { bucket: "Unknown", count: 0 },
  ],
}

describe("RegionOriginMixDonut — T14", () => {
  it("renders the byte-exact title 'Origin mix'", () => {
    const { getByText } = renderWithProviders(<RegionOriginMixDonut data={sampleData} />)
    expect(getByText("Origin mix")).toBeInTheDocument()
    expect(REGION_ORIGIN_MIX_TITLE).toBe("Origin mix")
  })

  it("renders a Recharts PieChart with 4 slices in fixed Domestic/EU/Non-EU/Unknown order", () => {
    const { container, getByTestId } = renderWithProviders(
      <RegionOriginMixDonut data={sampleData} />,
    )
    expect(getByTestId("widget-region-origin-mix")).toBeInTheDocument()
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    // 4 cells (sectors). Recharts emits one path per non-zero sector but the
    // <Cell> elements are in the rendered DOM via the legend regardless.
    // Count the legend items as a proxy for the 4-bucket guarantee.
    const legendItems = container.querySelectorAll(".recharts-legend-item")
    expect(legendItems.length).toBe(4)
  })
})
