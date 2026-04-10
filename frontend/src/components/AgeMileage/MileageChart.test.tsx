// T12 unit tests for MileageChart — bar chart of the 7 fixed mileage
// buckets (REQ-3).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { MileageChart } from "./MileageChart"
import type { StatsByMileage } from "@/lib/dashboard"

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

const FIXED_ORDER = ["<50k", "50-100k", "100-200k", "200-300k", "300-500k", ">500k", "Unknown"]

function makeFixture(): StatsByMileage {
  // Match REQ-3 fixed order with non-trivial counts so every bucket renders.
  return {
    snapshot_date: "2026-01-01",
    items: FIXED_ORDER.map((label, i) => ({ bucket: label, count: 10 - i })),
  }
}

describe("MileageChart — T12", () => {
  it("renders 7 bars for the 7-bucket fixture", () => {
    const { container } = renderWithProviders(<MileageChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(7)
  })

  it("attaches data-testid='mileage-chart' to the Card.Root", () => {
    const { container } = renderWithProviders(<MileageChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='mileage-chart']")).not.toBeNull()
  })
})
