// T12 unit tests for FirstLtRegYearChart — bar chart of the 33-bucket
// first-LT-registration-year histogram (REQ-2).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { FirstLtRegYearChart } from "./FirstLtRegYearChart"
import type { StatsByFirstLtRegYear } from "@/lib/dashboard"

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

function makeFixture(): StatsByFirstLtRegYear {
  return {
    snapshot_date: "2026-01-01",
    items: [
      { bucket: "2000", count: 4 },
      { bucket: "2010", count: 7 },
      { bucket: "2020", count: 12 },
      { bucket: ">30 yrs", count: 1 },
    ],
  }
}

describe("FirstLtRegYearChart — T12", () => {
  it("renders a bar per item in the fixture", () => {
    const { container } = renderWithProviders(<FirstLtRegYearChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(4)
  })

  it("attaches data-testid='first-lt-reg-chart' to the Card.Root", () => {
    const { container } = renderWithProviders(<FirstLtRegYearChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='first-lt-reg-chart']")).not.toBeNull()
  })

  // ---- polish-age-mileage T03 (REQ-2) ----
  it("wires all 33 X-axis ticks with angle=-45 + textAnchor=end (interval=0)", () => {
    // Same 33-bucket sequence as the production-year chart — the two
    // charts read as a matched pair.
    const SNAPSHOT_YEAR = 2026
    const labels: readonly string[] = [
      ...Array.from({ length: 31 }, (_, i) => String(SNAPSHOT_YEAR - 30 + i)),
      ">30 yrs",
      "Unknown",
    ]
    const fixture: StatsByFirstLtRegYear = {
      snapshot_date: "2026-01-01",
      items: labels.map((bucket, i) => ({ bucket, count: i % 5 })),
    }

    const { container } = renderWithProviders(<FirstLtRegYearChart data={fixture} />)

    // See the matching ProductionYearChart test note for why we assert on
    // the per-tick `<line>` SVG attributes rather than tick `<text>`
    // content (jsdom + Recharts 3.x skip text emission for 33 rotated
    // ticks; the line attributes mirror the XAxis props reliably).
    const xAxis = container.querySelector(".recharts-xAxis")
    expect(xAxis).not.toBeNull()
    const tickGroups = xAxis!.querySelectorAll(".recharts-cartesian-axis-tick")
    expect(tickGroups).toHaveLength(33)

    const tickLines = xAxis!.querySelectorAll<SVGLineElement>(".recharts-cartesian-axis-tick-line")
    expect(tickLines).toHaveLength(33)
    for (const line of tickLines) {
      expect(line.getAttribute("angle")).toBe("-45")
      expect(line.getAttribute("text-anchor")).toBe("end")
    }

    const axisLine = xAxis!.querySelector(".recharts-cartesian-axis-line")
    expect(axisLine?.getAttribute("height")).toBe("60")
  })
})
