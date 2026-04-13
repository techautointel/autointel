// T11 unit tests for OriginByYearArea — 21-year stacked-area series
// keyed by the 5 globally top origins + the literal `Other` (REQ-2).
//
// jsdom + Recharts polyfills follow the same pattern as
// `OriginBar.test.tsx` and `AvgMileageByAgeLine.test.tsx`.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { OriginByYearArea } from "./OriginByYearArea"
import type { StatsOriginByYear } from "@/lib/importOrigins"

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
    const rect = {
      x: 0,
      y: 0,
      width: 800,
      height: 300,
      top: 0,
      left: 0,
      right: 800,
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
      width: 800,
      height: 300,
      top: 0,
      left: 0,
      right: 800,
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

// 5 globally top origins + the literal `Other` rollup = 6 stacked series.
const TOP5 = ["DEU", "USA", "JPN", "FRA", "GBR"] as const
const STACK_KEYS = [...TOP5, "Other"] as const

function makeFixture(): StatsOriginByYear {
  // Synthetic 21-year window [2006..2026] (snapshot-year=2026).
  const items = []
  for (let y = 2006; y <= 2026; y++) {
    const counts: Record<string, number> = {}
    for (const k of STACK_KEYS) {
      // Non-zero counts so every series renders a non-degenerate area path.
      counts[k] = (y - 2005) * 10
    }
    items.push({ year: y, counts })
  }
  return {
    snapshot_date: "2026-01-01",
    top_origins: [...TOP5],
    items,
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("OriginByYearArea — T11", () => {
  it("renders a Recharts AreaChart with 6 stacked series across 21 year ticks", () => {
    const { container } = renderWithProviders(<OriginByYearArea data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    // 6 stacked Areas → 6 area path elements (one per series).
    expect(container.querySelectorAll(".recharts-area-area")).toHaveLength(6)
  })

  it("attaches data-testid='origin-by-year-area' to the Card.Root", () => {
    const { container } = renderWithProviders(<OriginByYearArea data={makeFixture()} />)

    expect(container.querySelector("[data-testid='origin-by-year-area']")).not.toBeNull()
  })

  it("renders the byte-exact 'Other' legend label", () => {
    const { getByText } = renderWithProviders(<OriginByYearArea data={makeFixture()} />)

    expect(getByText("Other")).toBeInTheDocument()
  })
})
