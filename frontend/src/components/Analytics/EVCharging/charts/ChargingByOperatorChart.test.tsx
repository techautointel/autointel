// T15 unit tests for `<ChargingByOperatorChart>` — REQ-14 chart #1.
//
// Recharts `<BarChart>` from `/stats/by-operator`. Top-15 + "Other"
// folding for the long tail.
//
// Pinned by the task spec:
//   1. Section heading "Charging by Operator" byte-exact (from strings.ts)
//   2. `.recharts-bar-rectangle` selector present (chart renders)
//   3. Bar fill resolves to a CSS var (NOT a hex literal) — token-driven
//   4. Wrapped in `<Card.Root cursor="default">`
//   5. Top-15-plus-Other folding when input has >15 buckets.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import type { EvOperatorBucketResponse } from "@/lib/evCharging"

import { ChargingByOperatorChart } from "./ChargingByOperatorChart"
import { SECTION_CHARGING_BY_OPERATOR } from "../strings"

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
      height: 520,
      top: 0,
      left: 0,
      right: 800,
      bottom: 520,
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
      height: 520,
      top: 0,
      left: 0,
      right: 800,
      bottom: 520,
      toJSON() {},
    } as DOMRect
  }
})

afterEach(() => {
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
})

function makeFixture(operatorCount: number): EvOperatorBucketResponse {
  return {
    items: Array.from({ length: operatorCount }, (_, i) => ({
      operator_name: `Operator ${i}`,
      station_count: 100 - i,
      connector_count: 200 - i,
    })),
  }
}

describe("ChargingByOperatorChart — T15", () => {
  it("renders the byte-exact section heading 'Charging by Operator'", () => {
    const { getByText } = renderWithProviders(<ChargingByOperatorChart data={makeFixture(5)} />)
    expect(getByText("Charging by Operator")).toBeInTheDocument()
    expect(SECTION_CHARGING_BY_OPERATOR).toBe("Charging by Operator")
  })

  it("renders one bar per operator (≤15 input → exact pass-through)", () => {
    const { container } = renderWithProviders(<ChargingByOperatorChart data={makeFixture(10)} />)
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })

  it("folds the long tail into a single 'Other' bar when input has >15 buckets", () => {
    // 25 operators → 15 top + 1 Other rollup = 16 bars rendered.
    const { container, getAllByText } = renderWithProviders(
      <ChargingByOperatorChart data={makeFixture(25)} />,
    )
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(16)
    // "Other" appears at least once as a Y-axis tick label.
    expect(getAllByText("Other").length).toBeGreaterThan(0)
  })

  it("uses a CSS-var (theme-token) bar fill — NOT a hex literal", () => {
    const { container } = renderWithProviders(<ChargingByOperatorChart data={makeFixture(5)} />)
    const bars = container.querySelectorAll(".recharts-bar-rectangle path")
    const fill = bars[0]?.getAttribute("fill") ?? ""
    expect(fill).toMatch(/var\(.*colors.*ui.*primary/i)
    expect(fill).not.toMatch(/^#[0-9a-f]{3,8}$/i)
  })

  it("wraps the chart in a Card.Root with cursor='default'", () => {
    const { container } = renderWithProviders(<ChargingByOperatorChart data={makeFixture(3)} />)
    const card = container.querySelector("[data-testid='ev-chart-by-operator']")
    expect(card).not.toBeNull()
    expect(window.getComputedStyle(card as HTMLElement).cursor).toBe("default")
  })
})
