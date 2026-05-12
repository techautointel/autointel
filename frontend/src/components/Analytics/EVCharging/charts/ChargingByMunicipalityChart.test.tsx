// T15 unit tests for `<ChargingByMunicipalityChart>` — REQ-14 chart #2.
//
// Recharts `<BarChart>` from `/stats/by-municipality`. Top-15 +
// "Other" folding for the long tail. (Spec leaves choropleth open;
// v1 ships a bar chart per task brief.)
//
// Pinned by the task spec:
//   1. Section heading "Charging by Municipality" byte-exact (from strings.ts)
//   2. `.recharts-bar-rectangle` selector present (chart renders)
//   3. Bar fill resolves to a CSS var (NOT a hex literal) — token-driven
//   4. Wrapped in `<Card.Root cursor="default">`
//   5. Top-15-plus-Other folding when input has >15 buckets.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import type { EvMunicipalityBucketResponse } from "@/lib/evCharging"

import { ChargingByMunicipalityChart } from "./ChargingByMunicipalityChart"
import { SECTION_CHARGING_BY_MUNICIPALITY } from "../strings"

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

function makeFixture(municipalityCount: number): EvMunicipalityBucketResponse {
  return {
    items: Array.from({ length: municipalityCount }, (_, i) => ({
      municipality: `Municipality ${i}`,
      station_count: 100 - i,
      connector_count: 200 - i,
    })),
  }
}

describe("ChargingByMunicipalityChart — T15", () => {
  it("renders the byte-exact section heading 'Charging by Municipality'", () => {
    const { getByText } = renderWithProviders(<ChargingByMunicipalityChart data={makeFixture(5)} />)
    expect(getByText("Charging by Municipality")).toBeInTheDocument()
    expect(SECTION_CHARGING_BY_MUNICIPALITY).toBe("Charging by Municipality")
  })

  it("renders one bar per municipality (≤15 input → exact pass-through)", () => {
    const { container } = renderWithProviders(
      <ChargingByMunicipalityChart data={makeFixture(10)} />,
    )
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })

  it("folds the long tail into a single 'Other' bar when input has >15 buckets", () => {
    const { container, getAllByText } = renderWithProviders(
      <ChargingByMunicipalityChart data={makeFixture(25)} />,
    )
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(16)
    expect(getAllByText("Other").length).toBeGreaterThan(0)
  })

  it("uses a CSS-var (theme-token) bar fill — NOT a hex literal", () => {
    const { container } = renderWithProviders(<ChargingByMunicipalityChart data={makeFixture(5)} />)
    const bars = container.querySelectorAll(".recharts-bar-rectangle path")
    const fill = bars[0]?.getAttribute("fill") ?? ""
    expect(fill).toMatch(/var\(.*colors.*ui.*primary/i)
    expect(fill).not.toMatch(/^#[0-9a-f]{3,8}$/i)
  })

  it("wraps the chart in a Card.Root with cursor='default'", () => {
    const { container } = renderWithProviders(<ChargingByMunicipalityChart data={makeFixture(3)} />)
    const card = container.querySelector("[data-testid='ev-chart-by-municipality']")
    expect(card).not.toBeNull()
    expect(window.getComputedStyle(card as HTMLElement).cursor).toBe("default")
  })

  // --- Tdesign-1 Fix 3 — empty-state when only `Unknown` rows ------------
  it("renders the empty-state copy when meaningfulRows is empty (all 'Unknown')", () => {
    const onlyUnknown: EvMunicipalityBucketResponse = {
      items: [{ municipality: "Unknown", station_count: 10, connector_count: 20 }],
    }
    const { container, getByText, queryByText } = renderWithProviders(
      <ChargingByMunicipalityChart data={onlyUnknown} />,
    )

    // Byte-exact empty-state copy.
    expect(
      getByText("Municipality breakdown unavailable in the current data feed."),
    ).toBeInTheDocument()
    // Section heading still present.
    expect(queryByText("Charging by Municipality")).toBeInTheDocument()
    // No BarChart rectangles emitted.
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
    // Empty-state marker present.
    expect(container.querySelector("[data-testid='ev-chart-by-municipality-empty']")).not.toBeNull()
  })

  it("renders the empty-state copy when items is the empty list (no upstream data)", () => {
    const empty: EvMunicipalityBucketResponse = { items: [] }
    const { getByText } = renderWithProviders(<ChargingByMunicipalityChart data={empty} />)
    expect(
      getByText("Municipality breakdown unavailable in the current data feed."),
    ).toBeInTheDocument()
  })
})
