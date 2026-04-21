// T12 unit tests for ProductionYearChart — bar chart of the 33-bucket
// production-year histogram (REQ-1).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { ProductionYearChart } from "./ProductionYearChart"
import type { StatsByProductionYear } from "@/lib/dashboard"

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

function makeFixture(): StatsByProductionYear {
  // 5 stable buckets — enough to assert bar count + ordering without
  // exercising the full 33-label sequence (that's the route-level test).
  return {
    snapshot_date: "2026-01-01",
    items: [
      { bucket: "1996", count: 2 },
      { bucket: "2000", count: 5 },
      { bucket: "2010", count: 8 },
      { bucket: ">30 yrs", count: 1 },
      { bucket: "Unknown", count: 3 },
    ],
  }
}

describe("ProductionYearChart — T12", () => {
  it("renders a bar per item in the fixture", () => {
    const { container } = renderWithProviders(<ProductionYearChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(5)
  })

  it("attaches data-testid='prod-year-chart' to the Card.Root", () => {
    const { container } = renderWithProviders(<ProductionYearChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='prod-year-chart']")).not.toBeNull()
  })

  // ---- polish-age-mileage T02 (REQ-2) ----
  it("wires all 33 X-axis ticks with angle=-45 + textAnchor=end (interval=0)", () => {
    // Build the canonical 33-bucket sequence: 31 individual years from
    // 1996..2026 + ">30 yrs" + "Unknown" (matches the route-level fixture
    // and the backend contract for the production-year endpoint).
    const SNAPSHOT_YEAR = 2026
    const labels: readonly string[] = [
      ...Array.from({ length: 31 }, (_, i) => String(SNAPSHOT_YEAR - 30 + i)),
      ">30 yrs",
      "Unknown",
    ]
    const fixture: StatsByProductionYear = {
      snapshot_date: "2026-01-01",
      items: labels.map((bucket, i) => ({ bucket, count: i % 5 })),
    }

    const { container } = renderWithProviders(<ProductionYearChart data={fixture} />)

    // Recharts emits an `<g class="recharts-xAxis">` containing one
    // `recharts-cartesian-axis-tick` group per bucket when `interval={0}`
    // is wired. The XAxis-level props (`angle`, `textAnchor`, `height`)
    // are propagated as SVG attributes on the per-tick `<line>` elements,
    // which is the jsdom-stable surface for this assertion (the default
    // Recharts tick renderer skips `<text>` emission when 33 ticks would
    // overlap on a polyfilled 400×300 jsdom canvas — see the
    // `CategoryChart` pattern for the custom-renderer workaround; here we
    // assert prop wiring against attributes that DO emit reliably).
    const xAxis = container.querySelector(".recharts-xAxis")
    expect(xAxis).not.toBeNull()

    // 33 tick groups present (one per bucket — proves `interval={0}` is
    // wired; without it Recharts auto-thins to ~5–7 ticks).
    const tickGroups = xAxis!.querySelectorAll(".recharts-cartesian-axis-tick")
    expect(tickGroups).toHaveLength(33)

    // Every tick `<line>` carries `angle="-45"` + `text-anchor="end"`,
    // which proves `<XAxis angle={-45} textAnchor="end">` is wired (REQ-2
    // acceptance bullet 1).
    const tickLines = xAxis!.querySelectorAll<SVGLineElement>(".recharts-cartesian-axis-tick-line")
    expect(tickLines).toHaveLength(33)
    for (const line of tickLines) {
      expect(line.getAttribute("angle")).toBe("-45")
      expect(line.getAttribute("text-anchor")).toBe("end")
    }

    // Axis container emits `height="60"` (proves the height bump landed
    // so rotated labels would not be clipped on a real browser).
    const axisLine = xAxis!.querySelector(".recharts-cartesian-axis-line")
    expect(axisLine?.getAttribute("height")).toBe("60")
  })
})
