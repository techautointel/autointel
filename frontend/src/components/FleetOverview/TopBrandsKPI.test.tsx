// Unit tests for TopBrandsKPI (feature-fleet-overview-trends REQ-4,
// REQ-8 #2).
//
// Asserts the component renders a Recharts horizontal <BarChart>
// (`layout="vertical"`) with the mocked 11-row payload (top-10 +
// `Other`), and that count labels are formatted via
// `Intl.NumberFormat("en-US")`. Mirrors the harness pattern from
// CategoryChart.test.tsx — same ResizeObserver +
// getBoundingClientRect polyfill so Recharts renders inside jsdom.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import type { TopBrandItem } from "@/lib/dashboard"
import { renderWithProviders } from "@/test/renderWithProviders"

import { TopBrandsKPI, TopBrandsKPITooltip } from "./TopBrandsKPI"

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts ResponsiveContainer.
// ---------------------------------------------------------------------------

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
      width: 800,
      height: 400,
      top: 0,
      left: 0,
      right: 800,
      bottom: 400,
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
      width: 800,
      height: 400,
      top: 0,
      left: 0,
      right: 800,
      bottom: 400,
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
// Fixtures — top-10 brands + 1 ``Other`` row.
// ---------------------------------------------------------------------------

function makeData(): TopBrandItem[] {
  // Brands B0..B9 with descending counts from 1234 to 1225, plus an
  // ``Other`` rollup carrying 9876 (large enough to format with a comma
  // separator under en-US).
  const items: TopBrandItem[] = Array.from({ length: 10 }, (_, i) => ({
    brand: `B${i}`,
    count: 1234 - i,
  }))
  items.push({ brand: "Other", count: 9876 })
  return items
}

// ---------------------------------------------------------------------------
// Tests (REQ-8 #2)
// ---------------------------------------------------------------------------

describe("TopBrandsKPI — T07", () => {
  it("renders a Recharts horizontal BarChart with one bar per row (11 bars)", () => {
    const data = makeData()
    const { container } = renderWithProviders(<TopBrandsKPI data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(11)
  })

  it("formats tooltip count via Intl.NumberFormat('en-US') (e.g. `1,234`)", () => {
    // Render the tooltip directly with a 1234-count row — asserts the
    // byte-exact `1,234` thousands-separator format.
    const { container } = renderWithProviders(
      <div data-testid="tooltip-host">
        <TopBrandsKPITooltip active payload={[{ payload: { name: "B0", value: 1234 } }]} />
      </div>,
    )
    const host = container.querySelector('[data-testid="tooltip-host"]')
    expect(host?.textContent).toContain("1,234")
  })
})
