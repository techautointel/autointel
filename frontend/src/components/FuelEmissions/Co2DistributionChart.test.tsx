// T08 unit tests for Co2DistributionChart — bar chart of the 22-bin fixed
// CO₂ histogram (REQ-3 / spec). The corrected bin count is 22 (20 standard
// 20-g/km bins covering 0..399 + `400+` overflow + `Unknown`) — matches
// the backend's `CO2_BIN_LABELS` tuple verbatim.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { Co2DistributionChart } from "./Co2DistributionChart"
import type { Co2BinItem } from "@/lib/dashboard"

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

// 22-bin fixed order (en-dash separator on the standard bins per spec).
const CO2_BIN_LABELS: readonly string[] = [
  "0–19",
  "20–39",
  "40–59",
  "60–79",
  "80–99",
  "100–119",
  "120–139",
  "140–159",
  "160–179",
  "180–199",
  "200–219",
  "220–239",
  "240–259",
  "260–279",
  "280–299",
  "300–319",
  "320–339",
  "340–359",
  "360–379",
  "380–399",
  "400+",
  "Unknown",
]

function makeFixture(): Co2BinItem[] {
  return CO2_BIN_LABELS.map((label, i) => ({
    bin_label: label,
    bin_lower: label === "Unknown" ? null : i * 20,
    bin_upper: label === "Unknown" || label === "400+" ? null : i * 20 + 19,
    count: i % 3, // mix zero + non-zero counts
  }))
}

describe("Co2DistributionChart — T08", () => {
  it("renders a BarChart with exactly 22 bars (one per fixed CO₂ bin)", () => {
    const { container } = renderWithProviders(<Co2DistributionChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(22)
  })

  it("preserves the backend's fixed-bin order on the X axis (no client-side sort)", () => {
    const { container } = renderWithProviders(<Co2DistributionChart data={makeFixture()} />)

    const barRects = Array.from(
      container.querySelectorAll(".recharts-bar-rectangle path"),
    ) as SVGPathElement[]
    const barNames = barRects.map((node) => node.getAttribute("name") ?? "")

    expect(barNames).toEqual([...CO2_BIN_LABELS])
  })

  it("attaches data-testid='chart-co2-distribution' to the Card.Root", () => {
    const { container } = renderWithProviders(<Co2DistributionChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='chart-co2-distribution']")).not.toBeNull()
  })
})
