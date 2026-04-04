// T06 unit tests for the PowertrainChart Recharts donut component.
//
// Spec acceptance: render a donut over the 4 fixed powertrain buckets
// (`BEV`, `Hybrid`, `ICE`, `Unknown`) but FILTER OUT zero-count slices
// before passing data to `<Pie>` — different from `EmissionStandardChart`
// (which keeps zero-count bars for visual stability). Donuts hide them
// because a zero-area sector would be visually meaningless.
//
// jsdom + Recharts polyfills follow the same pattern as
// `EmissionStandardChart.test.tsx` / `AgeChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"
import { system } from "@/theme"

import { PowertrainChart } from "./PowertrainChart"
import type { PowertrainStatItem } from "@/lib/dashboard"

const PRIMARY_FILL = system.token.var("colors.ui.primary")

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

// Backend-mandated FIXED 4-bucket order (REQ-3 / `stats_by_powertrain`).
// We hand-craft a 4-item input where exactly ONE bucket has count: 0 to
// exercise the donut-side zero-count filter.
function makeFixture(): PowertrainStatItem[] {
  return [
    { powertrain: "BEV", count: 5 },
    { powertrain: "Hybrid", count: 0 }, // zero-count → MUST be filtered out
    { powertrain: "ICE", count: 12 },
    { powertrain: "Unknown", count: 2 },
  ]
}

describe("PowertrainChart — T06", () => {
  it("renders the PieChart primitive (recharts-pie present)", () => {
    const { container } = renderWithProviders(<PowertrainChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-pie")).not.toBeNull()
  })

  it("filters zero-count slices before passing data to <Pie> — exactly 3 sectors render", () => {
    const { container } = renderWithProviders(<PowertrainChart data={makeFixture()} />)

    // The hand-crafted fixture has 4 buckets but `Hybrid` is zero-count;
    // the donut MUST hide that slice (different from EmissionStandardChart
    // which keeps zero-count bars). We expect 3 sectors visually.
    expect(container.querySelectorAll(".recharts-pie-sector")).toHaveLength(3)
  })

  it("renders byte-exact labels for the 3 non-zero buckets in the rendered DOM", () => {
    const { container } = renderWithProviders(<PowertrainChart data={makeFixture()} />)

    // Recharts labels appear either on the legend (`<Legend>`) or on each
    // sector path's `name` attribute. The canonical / portable assertion
    // is the per-sector `<path name="…">` attribute, which preserves the
    // original dataKey value verbatim — same convention as AgeChart /
    // EmissionStandardChart's per-bar `<path name>` assertion.
    const sectorPaths = Array.from(
      container.querySelectorAll(".recharts-pie-sector path"),
    ) as SVGPathElement[]
    const sectorNames = sectorPaths.map((node) => node.getAttribute("name") ?? "")

    // Only the 3 non-zero buckets should appear; `Hybrid` (zero-count) is
    // filtered out before reaching `<Pie>`.
    expect(sectorNames).toEqual(["BEV", "ICE", "Unknown"])
  })

  it("renders the Card title `Powertrain mix` byte-exact", () => {
    const { getByText } = renderWithProviders(<PowertrainChart data={makeFixture()} />)

    expect(getByText("Powertrain mix")).toBeInTheDocument()
  })

  it("attaches `data-testid='chart-powertrain'` to the Card.Root", () => {
    const { container } = renderWithProviders(<PowertrainChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='chart-powertrain']")).not.toBeNull()
  })

  it("paints the largest slice with PRIMARY_FILL (focal-slice fix — argmax(value), not insertion order)", () => {
    // Tdesign-1 design-review fix #1: the focal accent must follow data
    // importance, not insertion order. With `[BEV=1, Hybrid=2, ICE=10,
    // Unknown=5]` the ICE slice (value=10) is the argmax and MUST receive
    // `PRIMARY_FILL`; the 3 non-focal slices must receive a non-primary
    // fill (graded gray palette per fix #2 — assert via inequality so the
    // test stays robust against the specific gray-shade choice).
    const focalFixture: PowertrainStatItem[] = [
      { powertrain: "BEV", count: 1 },
      { powertrain: "Hybrid", count: 2 },
      { powertrain: "ICE", count: 10 },
      { powertrain: "Unknown", count: 5 },
    ]
    const { container } = renderWithProviders(<PowertrainChart data={focalFixture} />)

    const sectorPaths = Array.from(
      container.querySelectorAll(".recharts-pie-sector path"),
    ) as SVGPathElement[]
    const fillByName = new Map<string, string>()
    for (const node of sectorPaths) {
      fillByName.set(node.getAttribute("name") ?? "", node.getAttribute("fill") ?? "")
    }

    // ICE is argmax → primary accent.
    expect(fillByName.get("ICE")).toBe(PRIMARY_FILL)
    // Non-focal slices must NOT use the primary accent.
    expect(fillByName.get("BEV")).not.toBe(PRIMARY_FILL)
    expect(fillByName.get("Hybrid")).not.toBe(PRIMARY_FILL)
    expect(fillByName.get("Unknown")).not.toBe(PRIMARY_FILL)
  })
})
