// T06 unit tests for the CountyChart Recharts component.
//
// REQ-10 acceptance: "by-county (bar, all 10 counties)". The 10 LT counties
// + an optional Unknown bucket. Test asserts one bar per row.
//
// jsdom + Recharts polyfills follow the same pattern as
// `CategoryChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { CountyChart } from "./CountyChart"
import type { CountyStatItem } from "@/lib/dashboard"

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

function makeItem(code: string, count: number): CountyStatItem {
  return {
    apskritis_code: code,
    apskritis_description_en: null,
    count,
  }
}

describe("CountyChart — T06", () => {
  it("renders one bar per county row (10-row input -> 10 bars)", () => {
    const counties = ["VIL", "KAU", "KLA", "SIA", "PAN", "ALY", "MAR", "TAU", "TEL", "UTE"]
    const data: CountyStatItem[] = counties.map((c, i) => makeItem(c, 100 - i * 5))
    const { container } = renderWithProviders(<CountyChart data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })
})
