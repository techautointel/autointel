// T11 unit test — `<RegionEvAdoptionChart>` (REQ-3 widget side).

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { RegionEvAdoptionChart, REGION_EV_ADOPTION_TITLE } from "./RegionEvAdoptionChart"
import type { StatsRegionEvAdoption } from "@/lib/regional"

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

const sampleData: StatsRegionEvAdoption = {
  snapshot_date: "2026-01-01",
  region_code: "VIL",
  granularity: "county",
  items: Array.from({ length: 10 }, (_, i) => ({
    year: 2017 + i,
    ev_pct: i * 0.01,
    ev_count: i,
    total: 100,
  })),
}

describe("RegionEvAdoptionChart — T11", () => {
  it("renders the byte-exact title 'EV adoption (last 10 years)'", () => {
    const { getByText } = renderWithProviders(<RegionEvAdoptionChart data={sampleData} />)
    expect(getByText("EV adoption (last 10 years)")).toBeInTheDocument()
    expect(REGION_EV_ADOPTION_TITLE).toBe("EV adoption (last 10 years)")
  })

  it("renders a Recharts LineChart over 10 year ticks", () => {
    const { container, getByTestId } = renderWithProviders(
      <RegionEvAdoptionChart data={sampleData} />,
    )
    expect(getByTestId("widget-region-ev-adoption")).toBeInTheDocument()
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    // The Line component renders as a single path; assert it's there.
    expect(container.querySelector(".recharts-line")).toBeInTheDocument()
  })
})
