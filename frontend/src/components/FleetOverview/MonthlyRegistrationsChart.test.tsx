// Unit tests for MonthlyRegistrationsChart (feature-fleet-overview-trends
// REQ-4, REQ-8 #1).
//
// Asserts the component renders a Recharts <LineChart> primitive with
// the mocked 24-bucket data, and that X-axis tick labels are formatted
// as `MMM YYYY` (en-US locale, e.g. `Apr 2024`). Mirrors the harness
// pattern from CategoryChart.test.tsx — same ResizeObserver +
// getBoundingClientRect polyfill so Recharts renders inside jsdom.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import type { MonthlyRegistrationItem } from "@/lib/dashboard"
import { renderWithProviders } from "@/test/renderWithProviders"

import { MonthlyRegistrationsChart } from "./MonthlyRegistrationsChart"

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts ResponsiveContainer (mirrors CategoryChart.test).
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
// Fixtures — 24-bucket payload spanning 2024-02..2026-01.
// ---------------------------------------------------------------------------

function makeBuckets(): MonthlyRegistrationItem[] {
  // 24 chronologically ordered months ending at 2026-01.
  const labels: string[] = []
  for (let offset = 0; offset < 24; offset++) {
    const total = 2026 * 12 + (1 - 1) - 23 + offset
    const year = Math.floor(total / 12)
    const month = (total % 12) + 1
    labels.push(`${year.toString().padStart(4, "0")}-${month.toString().padStart(2, "0")}`)
  }
  return labels.map((m, i) => ({ month: m, count: i % 3 === 0 ? 0 : 100 + i }))
}

// ---------------------------------------------------------------------------
// Tests (REQ-8 #1)
// ---------------------------------------------------------------------------

describe("MonthlyRegistrationsChart — T06", () => {
  it("renders a Recharts LineChart with one line over the 24-bucket payload", () => {
    const data = makeBuckets()
    const { container } = renderWithProviders(<MonthlyRegistrationsChart data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    // LineChart renders a single `.recharts-line` group.
    expect(container.querySelectorAll(".recharts-line")).toHaveLength(1)
  })

  it("formats X-axis tick labels as `MMM YYYY` (en-US, e.g. `Jan 2026`)", () => {
    const data = makeBuckets()
    const { container } = renderWithProviders(<MonthlyRegistrationsChart data={data} />)

    // Pull all SVG <text> nodes; the X-axis ticks land here. Recharts wraps
    // tick text into separate <tspan> children when it word-wraps, which
    // jsdom's `textContent` concatenates WITHOUT the visual space. We
    // therefore assert the tick text matches `^(Jan|Feb|...|Dec)\s?\d{4}$`
    // (the locale-formatted MMM YYYY shape, with optional space).
    const ticks = Array.from(container.querySelectorAll("text"))
    const tickTexts = ticks.map((t) => t.textContent ?? "")
    const monthYearShape = /^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s?\d{4}$/
    const matchedAny = tickTexts.some((t) => monthYearShape.test(t))
    expect(
      matchedAny,
      `expected at least one tick to match MMM YYYY shape; got ${JSON.stringify(tickTexts)}`,
    ).toBe(true)
  })
})
