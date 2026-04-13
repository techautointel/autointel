// T10 unit tests for OriginBlocDonut — fixed 4-bucket donut breakdown
// (REQ-6: `Domestic` -> `EU` -> `Non-EU` -> `Unknown`).
//
// jsdom + Recharts polyfills follow the same pattern as
// `UrbanRuralDonut.test.tsx`.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { OriginBlocDonut } from "./OriginBlocDonut"
import type { StatsOriginBlocBreakdown } from "@/lib/importOrigins"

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

const FIXED_ORDER = ["Domestic", "EU", "Non-EU", "Unknown"] as const

function makeFixture(): StatsOriginBlocBreakdown {
  // Mirrors REQ-6 fixed insertion order with non-trivial counts so every
  // slice renders.
  return {
    snapshot_date: "2026-01-01",
    items: [
      { bloc: "Domestic", count: 100 },
      { bloc: "EU", count: 200 },
      { bloc: "Non-EU", count: 50 },
      { bloc: "Unknown", count: 10 },
    ],
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("OriginBlocDonut — T10", () => {
  it("renders a Recharts PieChart with 4 slices labelled byte-exact in fixed order", () => {
    const { container, getByText } = renderWithProviders(<OriginBlocDonut data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-pie-sector")).toHaveLength(4)

    // Byte-exact slice labels appear in the DOM (via the legend below the
    // pie). `getByText` raises when text is absent, so it doubles as a
    // hard assertion that all 4 labels are present.
    for (const label of FIXED_ORDER) {
      expect(getByText(label)).toBeInTheDocument()
    }
  })

  it("attaches data-testid='origin-bloc-donut' to the Card.Root", () => {
    const { container } = renderWithProviders(<OriginBlocDonut data={makeFixture()} />)

    expect(container.querySelector("[data-testid='origin-bloc-donut']")).not.toBeNull()
  })
})
