// T12 unit tests for BodyTypeChart — bar chart of the up-to-10 body-type
// buckets (REQ-5).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { BodyTypeChart } from "./BodyTypeChart"
import type { StatsByBodyType } from "@/lib/dashboard"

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

function makeFixture(): StatsByBodyType {
  // Top 8 + Other + Unknown = 10 buckets — the maximum response width.
  return {
    snapshot_date: "2026-01-01",
    items: [
      { bucket: "Sedanas", count: 100 },
      { bucket: "Universalas", count: 80 },
      { bucket: "Hečbekas", count: 60 },
      { bucket: "Visureigis", count: 50 },
      { bucket: "Furgonas", count: 40 },
      { bucket: "Mikroautobusas", count: 30 },
      { bucket: "Krosoveris", count: 25 },
      { bucket: "Kupė", count: 20 },
      { bucket: "Other", count: 15 },
      { bucket: "Unknown", count: 5 },
    ],
  }
}

describe("BodyTypeChart — T12", () => {
  it("renders one bar per body-type bucket", () => {
    const { container } = renderWithProviders(<BodyTypeChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })

  it("attaches data-testid='body-type-chart' to the Card.Root", () => {
    const { container } = renderWithProviders(<BodyTypeChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='body-type-chart']")).not.toBeNull()
  })
})
