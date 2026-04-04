// T08 unit tests for FuelDetailChart — bar chart of all fuel codes
// (no top-N truncation). Per spec REQ-1 + design.md.
//
// jsdom + Recharts polyfills mirror the proven pattern from
// `components/FleetOverview/AgeChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { FuelDetailChart } from "./FuelDetailChart"
import type { FuelDetailStatItem } from "@/lib/dashboard"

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

function makeItem(code: string, count: number): FuelDetailStatItem {
  return {
    degalai_code: code,
    degalai_description_en: null,
    count,
  }
}

describe("FuelDetailChart — T08", () => {
  it("renders the BarChart with one bar per fuel row (no top-N truncation)", () => {
    // 12 distinct fuel codes — REQ-1 mandates ALL appear (no top-N slice).
    const data: FuelDetailStatItem[] = Array.from({ length: 12 }, (_, i) =>
      makeItem(`F${i}`, 100 - i),
    )
    const { container } = renderWithProviders(<FuelDetailChart data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(12)
  })

  it("attaches data-testid='chart-fuel-detail' to the Card.Root", () => {
    const { container } = renderWithProviders(<FuelDetailChart data={[makeItem("Diesel", 5)]} />)

    expect(container.querySelector("[data-testid='chart-fuel-detail']")).not.toBeNull()
  })

  it("renders an empty data array without crashing (zero bars)", () => {
    const { container } = renderWithProviders(<FuelDetailChart data={[]} />)

    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })
})
