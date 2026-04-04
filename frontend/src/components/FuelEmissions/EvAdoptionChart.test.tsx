// T08 unit tests for EvAdoptionChart — multi-line chart of BEV + Hybrid
// counts per registration year (REQ-2). Two series rendered as separate
// `<Line>` curves; jsdom selects them via `.recharts-line-curve`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { EvAdoptionChart } from "./EvAdoptionChart"
import type { EvAdoptionItem } from "@/lib/dashboard"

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

function makeFixture(): EvAdoptionItem[] {
  // 5 mid-window years with non-trivial counts — enough to draw two
  // distinct line curves (BEV + Hybrid).
  return [
    { year: 2022, bev_count: 1, hybrid_count: 4 },
    { year: 2023, bev_count: 3, hybrid_count: 6 },
    { year: 2024, bev_count: 5, hybrid_count: 8 },
    { year: 2025, bev_count: 8, hybrid_count: 10 },
    { year: 2026, bev_count: 12, hybrid_count: 14 },
  ]
}

describe("EvAdoptionChart — T08", () => {
  it("renders the LineChart primitive with TWO line curves (BEV + Hybrid)", () => {
    const { container } = renderWithProviders(<EvAdoptionChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    // Two `<Line>` series -> two `.recharts-line-curve` paths.
    expect(container.querySelectorAll(".recharts-line-curve")).toHaveLength(2)
  })

  it("attaches data-testid='chart-ev-adoption' to the Card.Root", () => {
    const { container } = renderWithProviders(<EvAdoptionChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='chart-ev-adoption']")).not.toBeNull()
  })

  it("renders without crashing on an empty data array (zero curves still mounted)", () => {
    const { container } = renderWithProviders(<EvAdoptionChart data={[]} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
  })

  it("renders the Hybrid line with a neutral gray stroke (not ui.secondary)", () => {
    // Design-review iter 1 fix #7: demote the Hybrid line from the
    // saturated `ui.secondary` cyan to a neutral gray so the single-accent
    // `ui.primary` storyline lands on BEV alone (rubric §11 #4). The
    // Recharts `<Line>` element ends up with a `stroke` attribute that
    // references the resolved theme token via CSS var(); after the fix
    // the Hybrid stroke MUST reference `colors-gray` (and MUST NOT
    // reference `colors-ui-secondary`).
    const { container } = renderWithProviders(<EvAdoptionChart data={makeFixture()} />)
    const lineCurves = Array.from(container.querySelectorAll(".recharts-line-curve"))
    const strokes = lineCurves.map((node) => (node as SVGPathElement).getAttribute("stroke") ?? "")
    // Two `<Line>` elements: BEV uses `ui.primary`, Hybrid uses gray.400.
    // The combined stroke list must include a `gray` reference and must
    // NOT include a `ui-secondary` reference anywhere.
    const joined = strokes.join("|")
    expect(joined).toMatch(/colors-gray/i)
    expect(joined).not.toMatch(/colors-ui-secondary/i)
  })

  it("applies the compact-number Y-axis tickFormatter (1.5M / 550k / 0)", () => {
    // Design-review iter 1 fix #1: collapse 7-digit Y-axis tick labels to
    // `1.5M` / `550k` / `0` so they fit within the card's left gutter.
    // Render a fixture that triggers ticks in the millions range and
    // assert at least one rendered tick text matches the compact format.
    const data: EvAdoptionItem[] = [
      { year: 2022, bev_count: 0, hybrid_count: 0 },
      { year: 2023, bev_count: 1_500_000, hybrid_count: 0 },
    ]
    const { container } = renderWithProviders(<EvAdoptionChart data={data} />)
    const tickTexts = Array.from(container.querySelectorAll(".recharts-cartesian-axis-tick-value"))
      .map((node) => node.textContent ?? "")
      .join("|")
    // Compact format produces `1.5M` (or `1.0M`/`750k` etc.) — assert the
    // rendered ticks contain the compact suffix M or k for non-zero ticks.
    expect(/\d(\.\d)?M|\d+k/.test(tickTexts)).toBe(true)
  })
})
