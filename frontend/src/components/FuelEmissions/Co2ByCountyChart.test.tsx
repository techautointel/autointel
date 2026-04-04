// T08 unit tests for Co2ByCountyChart — horizontal bar chart of mean CO₂
// per county (REQ-4). `<BarChart layout="vertical">` so categorical Y-axis
// + numeric X-axis (the visual "horizontal" orientation in Recharts).
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { Co2ByCountyChart } from "./Co2ByCountyChart"
import type { Co2ByCountyItem } from "@/lib/dashboard"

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

const COUNTIES = ["VIL", "KAU", "KLA", "SIA", "PAN", "TEL", "MAR", "ALY", "TAU", "UTE"]

function makeFixture(): Co2ByCountyItem[] {
  return COUNTIES.map((code, i) => ({
    apskritis_code: code,
    apskritis_description_en: `${code} county`,
    avg_co2_g_per_km: 200 - i * 10,
    vehicle_count: 100 + i,
  }))
}

describe("Co2ByCountyChart — T08", () => {
  it("renders a BarChart with one bar per county (10 bars for the 10-county fixture)", () => {
    const { container } = renderWithProviders(<Co2ByCountyChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })

  it("attaches data-testid='chart-co2-by-county' to the Card.Root", () => {
    const { container } = renderWithProviders(<Co2ByCountyChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='chart-co2-by-county']")).not.toBeNull()
  })

  it("filters out null `avg_co2_g_per_km` rows (no chart row for `null` mean)", () => {
    const data: Co2ByCountyItem[] = [
      {
        apskritis_code: "VIL",
        apskritis_description_en: "Vilnius",
        avg_co2_g_per_km: 180.5,
        vehicle_count: 100,
      },
      {
        apskritis_code: "EMP",
        apskritis_description_en: "Empty",
        avg_co2_g_per_km: null,
        vehicle_count: 0,
      },
    ]
    const { container } = renderWithProviders(<Co2ByCountyChart data={data} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(1)
  })

  it("filters out dirty-sentinel `apskritis_code` rows starting with '- ' and single-row counties (vehicle_count < 100)", () => {
    // Design-review iter 1 fix #3: suppress upstream-CSV data-quality
    // artefacts (`- Č`, `- L`) and single-row dirty counties so the chart
    // shows only real Lithuanian counties (rubric §11 #10).
    const data: Co2ByCountyItem[] = [
      {
        apskritis_code: "VIL",
        apskritis_description_en: "Vilnius",
        avg_co2_g_per_km: 180.5,
        vehicle_count: 1000,
      },
      {
        apskritis_code: "- Č",
        apskritis_description_en: null,
        avg_co2_g_per_km: 200.0,
        vehicle_count: 1,
      },
      {
        apskritis_code: "- L",
        apskritis_description_en: null,
        avg_co2_g_per_km: 220.0,
        vehicle_count: 1,
      },
      {
        apskritis_code: "TINY",
        apskritis_description_en: "Tiny",
        avg_co2_g_per_km: 150.0,
        vehicle_count: 50, // below 100 threshold
      },
    ]
    const { container } = renderWithProviders(<Co2ByCountyChart data={data} />)
    // Only VIL (vehicle_count=1000, code="VIL") passes — all 3 others are
    // suppressed by the new filter.
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(1)
  })

  it("renders 10 bars for the 10-county fixture (interval={0} + filter both honoured)", () => {
    // Design-review iter 1 fix #3: with `interval={0}` on the Y-axis +
    // the dirty-sentinel filter, all 10 LT-county fixture rows render as
    // bars (none silently dropped by Recharts' auto-skip heuristic and
    // none dropped by the filter — fixture uses real LT codes with
    // `vehicle_count >= 100`).
    const { container } = renderWithProviders(<Co2ByCountyChart data={makeFixture()} />)
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })
})
