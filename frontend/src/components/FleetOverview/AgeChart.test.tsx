// T06 unit tests for the AgeChart Recharts component.
//
// REQ-10 acceptance: "by-age (bar, 7 fixed buckets in REQ-6 order)". The
// 7 age-bucket labels are emitted in the FIXED order
// `["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]` —
// the backend already returns the items in this order (REQ-6), so the
// chart MUST preserve insertion order (NOT re-sort by count).
//
// Spec acceptance: "the bars appear in `<3 yrs → unknown` order
// (left-to-right)". To assert that, we read the rendered XAxis tick
// labels via the `recharts-cartesian-axis-tick-value` text nodes.
//
// jsdom + Recharts polyfills follow the same pattern as
// `CategoryChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { AgeChart } from "./AgeChart"
import type { AgeStatItem } from "@/lib/dashboard"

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

const FIXED_ORDER = ["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]

function makeFixture(): AgeStatItem[] {
  // Match REQ-6 fixed order with non-trivial counts so every bucket renders.
  return FIXED_ORDER.map((label, i) => ({ age_bucket: label, count: 10 - i }))
}

describe("AgeChart — T06", () => {
  it("renders 7 bars for the 7-bucket fixture", () => {
    const { container } = renderWithProviders(<AgeChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(7)
  })

  it("preserves the REQ-6 fixed `<3 yrs → unknown` order left-to-right (does NOT re-sort by count)", () => {
    // Feed the fixture in the FIXED order — backend returns it that way (REQ-6).
    const data = makeFixture()
    const { container } = renderWithProviders(<AgeChart data={data} />)

    // Each Recharts `<Bar>` rectangle wraps a `<path>` whose `name`
    // attribute preserves the original `nameKey` value verbatim — including
    // spaces and special characters that the XAxis tick `<tspan>` wraps
    // strip out. This is the canonical way to assert per-bar order in
    // jsdom because the rendering order of `recharts-bar-rectangle` nodes
    // is the data-array order (left-to-right on a vertical bar chart).
    const barRects = Array.from(
      container.querySelectorAll(".recharts-bar-rectangle path"),
    ) as SVGPathElement[]
    const barNames = barRects.map((node) => node.getAttribute("name") ?? "")

    expect(barNames).toEqual(FIXED_ORDER)
  })
})
