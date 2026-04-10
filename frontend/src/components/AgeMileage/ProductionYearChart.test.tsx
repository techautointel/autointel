// T12 unit tests for ProductionYearChart — bar chart of the 33-bucket
// production-year histogram (REQ-1).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { ProductionYearChart } from "./ProductionYearChart"
import type { StatsByProductionYear } from "@/lib/dashboard"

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

function makeFixture(): StatsByProductionYear {
  // 5 stable buckets — enough to assert bar count + ordering without
  // exercising the full 33-label sequence (that's the route-level test).
  return {
    snapshot_date: "2026-01-01",
    items: [
      { bucket: "1996", count: 2 },
      { bucket: "2000", count: 5 },
      { bucket: "2010", count: 8 },
      { bucket: ">30 yrs", count: 1 },
      { bucket: "Unknown", count: 3 },
    ],
  }
}

describe("ProductionYearChart — T12", () => {
  it("renders a bar per item in the fixture", () => {
    const { container } = renderWithProviders(<ProductionYearChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(5)
  })

  it("attaches data-testid='prod-year-chart' to the Card.Root", () => {
    const { container } = renderWithProviders(<ProductionYearChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='prod-year-chart']")).not.toBeNull()
  })
})
