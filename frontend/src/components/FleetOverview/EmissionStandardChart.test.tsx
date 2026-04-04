// T05 unit tests for the EmissionStandardChart Recharts component.
//
// Spec acceptance: render all 8 fixed Euro-level buckets in the FIXED order
// `["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5", "Euro 6", "Other",
// "Unknown"]`. The backend already returns the items list in this order
// (REQ-3 / `stats_by_emission_standard`) — including zero-count buckets —
// so the chart MUST preserve insertion order (do NOT sort by count).
//
// The 8-bar invariant mirrors AgeChart's 7-bar invariant: zero-count bars
// are INCLUDED for visual stability.
//
// jsdom + Recharts polyfills follow the same pattern as AgeChart.test.tsx.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { EmissionStandardChart } from "./EmissionStandardChart"
import type { EmissionStandardStatItem } from "@/lib/dashboard"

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

const FIXED_ORDER = ["Euro 1", "Euro 2", "Euro 3", "Euro 4", "Euro 5", "Euro 6", "Other", "Unknown"]

function makeFixture(): EmissionStandardStatItem[] {
  // Backend (REQ-3) returns the FIXED 8-bucket order including zero-count
  // entries. Mix at least one zero count to exercise the
  // "zero-count bars INCLUDED" invariant.
  const counts = [10, 0, 8, 6, 4, 2, 1, 3]
  return FIXED_ORDER.map((label, i) => ({
    emission_standard: label,
    count: counts[i] ?? 0,
  }))
}

describe("EmissionStandardChart — T05", () => {
  it("renders the BarChart primitive with 8 bars (zero-count bars included)", () => {
    const { container } = renderWithProviders(<EmissionStandardChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    // 8 bars MUST be rendered, including the zero-count `Euro 2` slot —
    // mirrors AgeChart for visual stability.
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(8)
  })

  it("renders all 8 byte-exact Euro-level x-axis tick labels in the FIXED input order", () => {
    const { container } = renderWithProviders(<EmissionStandardChart data={makeFixture()} />)

    // Each Recharts `<Bar>` rectangle wraps a `<path>` whose `name`
    // attribute preserves the original `dataKey="name"` value verbatim —
    // including the literal space character in `Euro 1`..`Euro 6` that
    // SVG `<tspan>` line-wrapping would otherwise split across two
    // children (jsdom drops the space when concatenating split tspans
    // into `textContent`). Reading the `<path name>` attribute is the
    // canonical way to assert per-bar byte-exact labels in jsdom and
    // mirrors the pattern used in `AgeChart.test.tsx`.
    const barRects = Array.from(
      container.querySelectorAll(".recharts-bar-rectangle path"),
    ) as SVGPathElement[]
    const barNames = barRects.map((node) => node.getAttribute("name") ?? "")

    expect(barNames).toEqual(FIXED_ORDER)

    // Defense-in-depth: also assert each FIXED label is present somewhere
    // in the X-axis tick DOM. Recharts wraps `Euro N` into two `<tspan>`
    // children (`Euro` + `N`) when the column is narrow, so we walk each
    // tick's tspan children and reconstruct a space-joined label per tick
    // before comparing against the FIXED order.
    // Filter to X-axis ticks via the `orientation="bottom"` attribute —
    // Recharts emits it on the underlying `<text>` element of every X-axis
    // tick (Y-axis ticks have `orientation="left"`).
    const xAxisTicks = container.querySelectorAll(
      ".recharts-cartesian-axis-tick-value[orientation='bottom']",
    )
    const tickTexts = Array.from(xAxisTicks).map((tick) => {
      const tspans = Array.from(tick.querySelectorAll("tspan"))
      // If multiple tspans, they're a Recharts auto-wrap of a single
      // dataKey value (e.g. `Euro 1` → ["Euro", "1"]). Joining with a
      // single space recovers the original byte-exact label.
      return tspans.map((s) => s.textContent ?? "").join(" ")
    })

    expect(tickTexts).toEqual(FIXED_ORDER)
  })

  it("renders the Card title `Emission standards` byte-exact", () => {
    const { getByText } = renderWithProviders(<EmissionStandardChart data={makeFixture()} />)

    expect(getByText("Emission standards")).toBeInTheDocument()
  })

  it("attaches `data-testid='chart-emission-standard'` to the Card.Root", () => {
    const { container } = renderWithProviders(<EmissionStandardChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='chart-emission-standard']")).not.toBeNull()
  })
})
