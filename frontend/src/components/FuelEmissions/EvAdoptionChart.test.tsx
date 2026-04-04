// T08 unit tests for EvAdoptionChart — multi-line chart of BEV + Hybrid
// counts per registration year (REQ-2). Two series rendered as separate
// `<Line>` curves; jsdom selects them via `.recharts-line-curve`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { EvAdoptionChart } from "./EvAdoptionChart"
import type { EvAdoptionItem } from "@/lib/dashboard"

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

function makeFixture(): EvAdoptionItem[] {
  // 5 mid-window years with non-trivial counts — enough to draw two
  // distinct line curves (BEV + Hybrid).
  return [
    { year: 2022, bev_count: 1, hybrid_count: 4 },
    { year: 2023, bev_count: 3, hybrid_count: 6 },
    { year: 2024, bev_count: 5, hybrid_count: 8 },
    { year: 2025, bev_count: 8, hybrid_count: 10 },
    { year: 2026, bev_count: 12, hybrid_count: 14 },
  ]
}

describe("EvAdoptionChart — T08", () => {
  it("renders the LineChart primitive with TWO line curves (BEV + Hybrid)", () => {
    const { container } = renderWithProviders(<EvAdoptionChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    // Two `<Line>` series -> two `.recharts-line-curve` paths.
    expect(container.querySelectorAll(".recharts-line-curve")).toHaveLength(2)
  })

  it("attaches data-testid='chart-ev-adoption' to the Card.Root", () => {
    const { container } = renderWithProviders(<EvAdoptionChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='chart-ev-adoption']")).not.toBeNull()
  })

  it("renders without crashing on an empty data array (zero curves still mounted)", () => {
    const { container } = renderWithProviders(<EvAdoptionChart data={[]} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
  })
})
