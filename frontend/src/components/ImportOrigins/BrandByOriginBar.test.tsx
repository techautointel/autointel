// T11 unit tests for BrandByOriginBar — vertical stacked-bar of top-10
// brands segmented by top-5 origins + `Other` (REQ-4).
//
// jsdom + Recharts polyfills follow the same pattern as
// `OriginBar.test.tsx`.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { BrandByOriginBar } from "./BrandByOriginBar"
import type { StatsBrandByOrigin } from "@/lib/importOrigins"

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
// Fixtures
// ---------------------------------------------------------------------------

const TOP5 = ["DEU", "USA", "JPN", "FRA", "GBR"] as const
const STACK_KEYS = [...TOP5, "Other"] as const

const TOP10_BRANDS = [
  "VOLKSWAGEN",
  "AUDI",
  "BMW",
  "MERCEDES-BENZ",
  "TOYOTA",
  "OPEL",
  "FORD",
  "RENAULT",
  "PEUGEOT",
  "SKODA",
] as const

function makeFixture(): StatsBrandByOrigin {
  const items = TOP10_BRANDS.map((brand, i) => {
    const counts: Record<string, number> = {}
    for (const k of STACK_KEYS) {
      counts[k] = 100 - i * 5
    }
    const total = Object.values(counts).reduce((a, b) => a + b, 0)
    return { marke_code: brand, total, counts }
  })
  return {
    snapshot_date: "2026-01-01",
    top_origins: [...TOP5],
    items,
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("BrandByOriginBar — T11", () => {
  it("renders a vertical Recharts BarChart with 10 brand rows × 6 stacks (60 segments)", () => {
    const { container } = renderWithProviders(<BrandByOriginBar data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    // 10 brands × 6 stacked segments → 60 bar rectangles.
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(60)
  })

  it("attaches data-testid='brand-by-origin-bar' to the Card.Root", () => {
    const { container } = renderWithProviders(<BrandByOriginBar data={makeFixture()} />)

    expect(container.querySelector("[data-testid='brand-by-origin-bar']")).not.toBeNull()
  })

  it("renders the byte-exact 'Other' legend label", () => {
    const { getByText } = renderWithProviders(<BrandByOriginBar data={makeFixture()} />)

    expect(getByText("Other")).toBeInTheDocument()
  })
})
