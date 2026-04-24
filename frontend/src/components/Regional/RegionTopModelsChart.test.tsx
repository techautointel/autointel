// T12 unit test — `<RegionTopModelsChart>` (REQ-4 widget side).

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { RegionTopModelsChart, REGION_TOP_MODELS_TITLE } from "./RegionTopModelsChart"
import type { StatsRegionTopModels } from "@/lib/regional"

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

const sampleData: StatsRegionTopModels = {
  snapshot_date: "2026-01-01",
  region_code: "VIL",
  granularity: "county",
  items: Array.from({ length: 5 }, (_, i) => ({
    marke: `BRAND${i}`,
    komercinis_pav: `MODEL${i}`,
    count: 100 - i,
  })),
}

describe("RegionTopModelsChart — T12", () => {
  it("renders the byte-exact title 'Top 10 models'", () => {
    const { getByText } = renderWithProviders(<RegionTopModelsChart data={sampleData} />)
    expect(getByText("Top 10 models")).toBeInTheDocument()
    expect(REGION_TOP_MODELS_TITLE).toBe("Top 10 models")
  })

  it("renders a horizontal Recharts BarChart with one bar per item", () => {
    const { container, getByTestId } = renderWithProviders(
      <RegionTopModelsChart data={sampleData} />,
    )
    expect(getByTestId("widget-region-top-models")).toBeInTheDocument()
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle").length).toBe(5)
  })
})
