// T10 unit tests for OriginBar — top-15 origins + Other + Unknown bar
// chart (REQ-1).
//
// jsdom + Recharts polyfills follow the same pattern as
// `MileageChart.test.tsx`.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { OriginBar } from "./OriginBar"
import type { StatsByOrigin } from "@/lib/importOrigins"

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

// Top-15 ISO-3 codes (synthetic) + the literal `Other` rollup + the
// literal `Unknown` trailing bucket = 17 bars total. Mirrors the wire
// shape from `services.stats_by_origin`.
const TOP15_CODES = [
  "DEU",
  "USA",
  "JPN",
  "FRA",
  "GBR",
  "ITA",
  "ESP",
  "BEL",
  "POL",
  "NLD",
  "SWE",
  "CZE",
  "AUT",
  "DNK",
  "FIN",
] as const

function makeFixture(): StatsByOrigin {
  const top15 = TOP15_CODES.map((code, i) => ({
    kilmes_salis_code: code,
    count: 1000 - i * 50,
  }))
  return {
    snapshot_date: "2026-01-01",
    items: [
      ...top15,
      { kilmes_salis_code: "Other", count: 250 },
      { kilmes_salis_code: "Unknown", count: 10 },
    ],
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("OriginBar — T10", () => {
  it("renders 17 bars for a top-15 + Other + Unknown payload", () => {
    const { container } = renderWithProviders(<OriginBar data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(17)
  })

  it("renders the byte-exact 'Other' label in the DOM", () => {
    const { getByText } = renderWithProviders(<OriginBar data={makeFixture()} />)

    expect(getByText("Other")).toBeInTheDocument()
  })

  it("attaches data-testid='origin-bar' to the Card.Root", () => {
    const { container } = renderWithProviders(<OriginBar data={makeFixture()} />)

    expect(container.querySelector("[data-testid='origin-bar']")).not.toBeNull()
  })
})
