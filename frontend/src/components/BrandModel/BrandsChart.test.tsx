// T10 unit tests for BrandsChart — horizontal bar chart of top brands
// (REQ-3 + REQ-12). `<BarChart layout="vertical">` so the categorical axis
// is the brand on the Y-axis (the visual "horizontal bars" orientation in
// Recharts).
//
// jsdom + Recharts polyfills mirror the proven pattern from
// `components/FuelEmissions/Co2ByCountyChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { BrandsChart, OTHER_TOOLTIP_PATTERN } from "./BrandsChart"
import type { StatsTopBrands } from "@/lib/brand-model"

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
      height: 400,
      top: 0,
      left: 0,
      right: 400,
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
      width: 400,
      height: 400,
      top: 0,
      left: 0,
      right: 400,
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

function makeFixture(brandCount: number): StatsTopBrands {
  return {
    snapshot_date: "2026-01-01",
    items: Array.from({ length: brandCount }, (_, i) => ({
      brand: `BRAND${i}`,
      count: 100 - i,
    })),
  }
}

describe("BrandsChart — T10", () => {
  it("renders one horizontal bar per brand item", () => {
    const data = makeFixture(10)
    const { container } = renderWithProviders(<BrandsChart data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })

  it("attaches data-testid='widget-top-brands' to the Card.Root", () => {
    const data = makeFixture(5)
    const { container } = renderWithProviders(<BrandsChart data={data} />)

    expect(container.querySelector("[data-testid='widget-top-brands']")).not.toBeNull()
  })

  it("renders the 'Other' bar with a visually distinct (greyer) fill when present", () => {
    // Fixture: 20 normal brands + 1 `Other` rollup row (the backend caps at 21
    // entries — top-20 + Other).
    const data: StatsTopBrands = {
      snapshot_date: "2026-01-01",
      items: [
        ...Array.from({ length: 20 }, (_, i) => ({ brand: `BRAND${i}`, count: 100 - i })),
        { brand: "Other", count: 50 },
      ],
    }
    const { container } = renderWithProviders(<BrandsChart data={data} />)
    const bars = container.querySelectorAll(".recharts-bar-rectangle path")
    expect(bars).toHaveLength(21)

    // The 21st bar (the `Other` bucket) carries a different fill from the
    // first 20. Recharts paints the per-Cell fill as the `fill` attribute on
    // the underlying `<path>`.
    const otherFill = bars[20]?.getAttribute("fill")
    const primaryFill = bars[0]?.getAttribute("fill")
    expect(otherFill).toBeTruthy()
    expect(primaryFill).toBeTruthy()
    expect(otherFill).not.toBe(primaryFill)
  })

  it("renders an empty data array without crashing (zero bars)", () => {
    const data: StatsTopBrands = { snapshot_date: "2026-01-01", items: [] }
    const { container } = renderWithProviders(<BrandsChart data={data} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })

  // ---------------------------------------------------------------------
  // Tdesign-1 fixes
  // ---------------------------------------------------------------------

  it("Fix 4 — Other-bar fill comes from `ui.text.muted` (NOT `gray.400`)", () => {
    // Per CLAUDE.md hard rule + rubric §10 anti-pattern: foreground tokens
    // must use the `ui.*` namespace. Recharts paints the per-Cell fill on
    // the underlying `<path>` as the literal CSS-var reference resolved by
    // Chakra's Panda system token. The token is rendered as
    // `var(--chakra-colors-ui-text-muted)`.
    const data: StatsTopBrands = {
      snapshot_date: "2026-01-01",
      items: [
        ...Array.from({ length: 20 }, (_, i) => ({ brand: `BRAND${i}`, count: 100 - i })),
        { brand: "Other", count: 50 },
      ],
    }
    const { container } = renderWithProviders(<BrandsChart data={data} />)
    const bars = container.querySelectorAll(".recharts-bar-rectangle path")
    const otherFill = bars[20]?.getAttribute("fill") ?? ""
    // Allow either the resolved CSS-var form or the raw token name.
    expect(otherFill).toMatch(/ui-text-muted|ui\.text\.muted/)
    expect(otherFill).not.toMatch(/gray-400|gray\.400/)
  })

  it("Fix 6 — OTHER_TOOLTIP_PATTERN is byte-exact `Other (N vehicles combined)`", () => {
    // Tdesign-1 amends the spec const: backend ships `count` (vehicle count)
    // for the Other row, not a distinct-cardinality field. The tooltip text
    // is honest about what `n` is.
    expect(OTHER_TOOLTIP_PATTERN(50)).toBe("Other (50 vehicles combined)")
    // 4-digit + thousands separator (Intl.NumberFormat("en-US")).
    expect(OTHER_TOOLTIP_PATTERN(2_333_665)).toBe("Other (2,333,665 vehicles combined)")
  })
})
