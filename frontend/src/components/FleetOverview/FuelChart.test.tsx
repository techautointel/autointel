// T06 unit tests for the FuelChart Recharts component.
//
// REQ-10 acceptance: chart-component unit test asserts the correct Recharts
// primitive (`<BarChart>`) renders with the expected data shape.
//
// Spec REQ-10 acceptance: "by-fuel (bar, all)" — no top-N slicing here, all
// fuel buckets render. With 5 fuel rows the chart MUST emit 5 bars.
//
// jsdom + Recharts polyfills follow the same pattern as
// `CategoryChart.test.tsx` — see that file for the rationale.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { FuelChart } from "./FuelChart"
import type { FuelStatItem } from "@/lib/dashboard"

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

function makeItem(code: string, count: number): FuelStatItem {
  return {
    degalai_code: code,
    degalai_description_en: null,
    count,
  }
}

describe("FuelChart — T06", () => {
  it("renders one bar per fuel row (5-row input -> 5 bars)", () => {
    const data: FuelStatItem[] = [
      makeItem("Dyzelinas", 50),
      makeItem("Benzinas", 40),
      makeItem("Hibridas", 7),
      makeItem("Elektra", 2),
      makeItem("Dujos", 1),
    ]
    const { container } = renderWithProviders(<FuelChart data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(5)
  })
})
