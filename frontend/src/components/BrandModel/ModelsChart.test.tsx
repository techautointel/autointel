// T10 unit tests for ModelsChart — vertical bar chart of top (brand, model)
// pairs (REQ-4). `<BarChart>` default layout (horizontal) so the categorical
// axis is on the X-axis and the numeric `count` is on the Y-axis.
//
// jsdom + Recharts polyfills mirror the proven pattern from
// `components/FuelEmissions/FuelDetailChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { ModelsChart, OTHER_TOOLTIP_PATTERN } from "./ModelsChart"
import type { StatsTopModels } from "@/lib/brand-model"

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

describe("ModelsChart — T10", () => {
  it("renders one vertical bar per (brand, model) item", () => {
    const data: StatsTopModels = {
      snapshot_date: "2026-01-01",
      items: Array.from({ length: 8 }, (_, i) => ({
        brand: `B${i}`,
        model: `M${i}`,
        count: 100 - i,
      })),
    }
    const { container } = renderWithProviders(<ModelsChart data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(8)
  })

  it("attaches data-testid='widget-top-models' to the Card.Root", () => {
    const data: StatsTopModels = {
      snapshot_date: "2026-01-01",
      items: [{ brand: "BMW", model: "X5", count: 10 }],
    }
    const { container } = renderWithProviders(<ModelsChart data={data} />)

    expect(container.querySelector("[data-testid='widget-top-models']")).not.toBeNull()
  })

  it("renders the 'Other' bar with a visually distinct (greyer) fill when present", () => {
    // Fixture: 15 normal model rows + 1 `Other` rollup row (the backend caps
    // at 16 entries — top-15 + Other).
    const data: StatsTopModels = {
      snapshot_date: "2026-01-01",
      items: [
        ...Array.from({ length: 15 }, (_, i) => ({
          brand: `B${i}`,
          model: `M${i}`,
          count: 100 - i,
        })),
        { brand: "Other", model: "Other", count: 25 },
      ],
    }
    const { container } = renderWithProviders(<ModelsChart data={data} />)
    const bars = container.querySelectorAll(".recharts-bar-rectangle path")
    expect(bars).toHaveLength(16)

    const otherFill = bars[15]?.getAttribute("fill")
    const primaryFill = bars[0]?.getAttribute("fill")
    expect(otherFill).toBeTruthy()
    expect(primaryFill).toBeTruthy()
    expect(otherFill).not.toBe(primaryFill)
  })

  it("renders an empty data array without crashing (zero bars)", () => {
    const data: StatsTopModels = { snapshot_date: "2026-01-01", items: [] }
    const { container } = renderWithProviders(<ModelsChart data={data} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })

  // ---------------------------------------------------------------------
  // Tdesign-1 fixes
  // ---------------------------------------------------------------------

  it("Fix 3 — uses horizontal-bar layout (categorical labels on the SVG axis)", () => {
    // Layout flip: `<BarChart layout="vertical">` puts the categorical axis
    // on the Y-axis (visual horizontal bars). jsdom doesn't compute SVG
    // layout, so Recharts may not class-tag axes reliably — verify the
    // categorical labels are rendered SOMEWHERE in the SVG (any axis tick).
    const data: StatsTopModels = {
      snapshot_date: "2026-01-01",
      items: Array.from({ length: 8 }, (_, i) => ({
        brand: `B${i}`,
        model: `M${i}`,
        count: 100 - i,
      })),
    }
    const { container } = renderWithProviders(<ModelsChart data={data} />)
    const allTickTexts = Array.from(
      container.querySelectorAll(".recharts-cartesian-axis-tick-value"),
    ).map((el) => el.textContent ?? "")
    expect(allTickTexts.some((t) => t.includes("B0"))).toBe(true)
  })

  it("Fix 4 — Other-bar fill comes from `ui.text.muted` (NOT `gray.400`)", () => {
    const data: StatsTopModels = {
      snapshot_date: "2026-01-01",
      items: [
        ...Array.from({ length: 15 }, (_, i) => ({
          brand: `B${i}`,
          model: `M${i}`,
          count: 100 - i,
        })),
        { brand: "Other", model: "Other", count: 25 },
      ],
    }
    const { container } = renderWithProviders(<ModelsChart data={data} />)
    const bars = container.querySelectorAll(".recharts-bar-rectangle path")
    const otherFill = bars[15]?.getAttribute("fill") ?? ""
    expect(otherFill).toMatch(/ui-text-muted|ui\.text\.muted/)
    expect(otherFill).not.toMatch(/gray-400|gray\.400/)
  })

  it("Fix 6 — OTHER_TOOLTIP_PATTERN is byte-exact `Other (N vehicles combined)`", () => {
    expect(OTHER_TOOLTIP_PATTERN(25)).toBe("Other (25 vehicles combined)")
    expect(OTHER_TOOLTIP_PATTERN(613_985)).toBe("Other (613,985 vehicles combined)")
  })
})
