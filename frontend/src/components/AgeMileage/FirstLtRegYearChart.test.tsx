// T12 unit tests for FirstLtRegYearChart — bar chart of the 33-bucket
// first-LT-registration-year histogram (REQ-2).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { FirstLtRegYearChart } from "./FirstLtRegYearChart"
import type { StatsByFirstLtRegYear } from "@/lib/dashboard"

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

function makeFixture(): StatsByFirstLtRegYear {
  return {
    snapshot_date: "2026-01-01",
    items: [
      { bucket: "2000", count: 4 },
      { bucket: "2010", count: 7 },
      { bucket: "2020", count: 12 },
      { bucket: ">30 yrs", count: 1 },
    ],
  }
}

describe("FirstLtRegYearChart — T12", () => {
  it("renders a bar per item in the fixture", () => {
    const { container } = renderWithProviders(<FirstLtRegYearChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(4)
  })

  it("attaches data-testid='first-lt-reg-chart' to the Card.Root", () => {
    const { container } = renderWithProviders(<FirstLtRegYearChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='first-lt-reg-chart']")).not.toBeNull()
  })
})
