// T10 unit tests for YearChart — vertical bar chart of registrations per
// year bucket (REQ-5). 31 fixed buckets: 30 individual years (most-recent
// first) + a final `>30 yrs` catch-all.
//
// jsdom + Recharts polyfills mirror the proven pattern from
// `components/FuelEmissions/FuelDetailChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { YearChart } from "./YearChart"
import type { StatsByYear } from "@/lib/brand-model"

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
      width: 600,
      height: 300,
      top: 0,
      left: 0,
      right: 600,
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
      width: 600,
      height: 300,
      top: 0,
      left: 0,
      right: 600,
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

function makeFixture(): StatsByYear {
  // 30 single-year buckets (2026..1997) + 1 ">30 yrs" tail.
  const items = Array.from({ length: 30 }, (_, i) => ({
    year_bucket: String(2026 - i),
    count: 100 + i,
  }))
  items.push({ year_bucket: ">30 yrs", count: 5 })
  return { snapshot_date: "2026-01-01", items }
}

describe("YearChart — T10", () => {
  it("renders 31 vertical bars (30 years + >30 yrs)", () => {
    const { container } = renderWithProviders(<YearChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(31)
  })

  it("attaches data-testid='widget-by-year' to the Card.Root", () => {
    const { container } = renderWithProviders(<YearChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='widget-by-year']")).not.toBeNull()
  })

  it("renders zero-count buckets as bars too (no client-side filtering)", () => {
    // Fixture: 31 buckets, ALL with count=0. REQ-5 acceptance pins the
    // 31-bucket invariant — zero-count buckets MUST still render.
    const items = Array.from({ length: 30 }, (_, i) => ({
      year_bucket: String(2026 - i),
      count: 0,
    }))
    items.push({ year_bucket: ">30 yrs", count: 0 })
    const data: StatsByYear = { snapshot_date: "2026-01-01", items }
    const { container } = renderWithProviders(<YearChart data={data} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(31)
  })
})
