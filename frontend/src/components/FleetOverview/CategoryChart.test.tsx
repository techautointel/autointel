// T06 unit tests for the CategoryChart Recharts component.
//
// REQ-10 acceptance: each chart is a separate component under
// `components/FleetOverview/` and has a unit test asserting it renders the
// correct Recharts primitive (`<BarChart>`) with the expected data wired in.
//
// Spec acceptance pre-resolution: CategoryChart slices to **top-10**, so a
// 15-item input yields exactly 10 bars in the rendered SVG (REQ-10
// acceptance: "by-category (bar, top 10)"). Recharts emits `<rect>` elements
// inside the `recharts-bar-rectangle` class for each bar, so we count those.
//
// jsdom + Recharts caveat: `<ResponsiveContainer width="100%" height={300}>`
// computes its child chart dimensions from `containerRef.getBoundingClientRect()`
// and the global `ResizeObserver`. jsdom returns 0×0 for both, which causes
// Recharts to refuse to render the chart (`isAcceptableSize` short-circuits
// to `null`). To exercise the chart in unit tests we install a minimal
// `ResizeObserver` polyfill that immediately calls back with positive
// dimensions and stub `Element.prototype.getBoundingClientRect` to return a
// fixed 400×300 box for the `recharts-responsive-container` div. Both stubs
// are installed in `beforeEach` and removed in `afterEach` so they don't
// leak across test files.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { CategoryChart } from "./CategoryChart"
import type { CategoryStatItem } from "@/lib/dashboard"

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts ResponsiveContainer
// ---------------------------------------------------------------------------

let originalResizeObserver: typeof globalThis.ResizeObserver | undefined
let originalGetBoundingClientRect: typeof Element.prototype.getBoundingClientRect

class ResizeObserverPolyfill {
  private callback: ResizeObserverCallback
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback
  }
  observe(target: Element) {
    // Synchronously fire the callback with a 400×300 contentRect so Recharts
    // computes a positive chart size and renders the BarChart contents.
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

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

function makeItem(code: string, count: number): CategoryStatItem {
  return {
    kategorija_klase_code: code,
    kategorija_klase_description_en: null,
    count,
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("CategoryChart — T06", () => {
  it("renders a Recharts BarChart with one bar per data row (3-row input -> 3 bars)", () => {
    const data: CategoryStatItem[] = [makeItem("M1", 10), makeItem("N1", 5), makeItem("L3", 2)]
    const { container } = renderWithProviders(<CategoryChart data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(3)
  })

  it("slices a 15-row input to the TOP 10 highest-count rows (REQ-10 'by-category (bar, top 10)')", () => {
    // Build 15 items with descending counts; only the top 10 should render.
    const data: CategoryStatItem[] = Array.from({ length: 15 }, (_, i) =>
      makeItem(`C${i}`, 100 - i),
    )
    const { container } = renderWithProviders(<CategoryChart data={data} />)

    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })

  it("renders nothing crashy on an empty data array (no bars, no exceptions)", () => {
    const { container } = renderWithProviders(<CategoryChart data={[]} />)

    // Surface still renders; just zero bars.
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })
})
