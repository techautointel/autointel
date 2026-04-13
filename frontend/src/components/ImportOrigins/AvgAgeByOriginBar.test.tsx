// T11 unit tests for AvgAgeByOriginBar — top-10 origins by row count
// with mean fleet age per origin (REQ-5).
//
// jsdom + Recharts polyfills follow the same pattern as
// `OriginBar.test.tsx`.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { AvgAgeByOriginBar } from "./AvgAgeByOriginBar"
import type { StatsAvgAgeByOrigin } from "@/lib/importOrigins"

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

const TOP10 = ["DEU", "USA", "JPN", "FRA", "GBR", "ITA", "ESP", "BEL", "POL", "NLD"] as const

function makeFixture(): StatsAvgAgeByOrigin {
  return {
    snapshot_date: "2026-01-01",
    items: TOP10.map((code, i) => ({
      kilmes_salis_code: code,
      count: 1000 - i * 50,
      avg_age_years: 8.0 + i * 0.5,
    })),
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("AvgAgeByOriginBar — T11", () => {
  it("renders a Recharts BarChart with ≤10 bars driven by avg_age_years", () => {
    const { container } = renderWithProviders(<AvgAgeByOriginBar data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    const bars = container.querySelectorAll(".recharts-bar-rectangle")
    expect(bars.length).toBeLessThanOrEqual(10)
    expect(bars).toHaveLength(10)
  })

  it("attaches data-testid='avg-age-by-origin-bar' to the Card.Root", () => {
    const { container } = renderWithProviders(<AvgAgeByOriginBar data={makeFixture()} />)

    expect(container.querySelector("[data-testid='avg-age-by-origin-bar']")).not.toBeNull()
  })

  it("renders the byte-exact 'DEU' x-axis tick label", () => {
    const { getByText } = renderWithProviders(<AvgAgeByOriginBar data={makeFixture()} />)

    expect(getByText("DEU")).toBeInTheDocument()
  })

  it("handles a null avg_age_years entry without throwing", () => {
    const fixture = makeFixture()
    fixture.items[5] = { kilmes_salis_code: "ITA", count: 100, avg_age_years: null }
    const { container } = renderWithProviders(<AvgAgeByOriginBar data={fixture} />)
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
  })
})
