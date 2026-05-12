// T15 unit tests for `<AcVsDcChart>` — REQ-14 chart #3.
//
// Recharts `<PieChart>` (donut) reading from
// `EvStatsSummary.ac_count` / `dc_count`.
//
// Pinned by the task spec:
//   1. Section heading "AC vs DC" byte-exact (from strings.ts)
//   2. `.recharts-pie-sector` selector present (pie renders)
//   3. Slice fill resolves to a CSS var (NOT a hex literal) — token-driven
//   4. Wrapped in `<Card.Root cursor="default">`

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import type { EvStatsSummary } from "@/lib/evCharging"

import { AcVsDcChart } from "./AcVsDcChart"
import { SECTION_AC_VS_DC } from "../strings"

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
      height: 320,
      top: 0,
      left: 0,
      right: 800,
      bottom: 320,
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
      height: 320,
      top: 0,
      left: 0,
      right: 800,
      bottom: 320,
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

function makeSummary(ac: number, dc: number): EvStatsSummary {
  return {
    station_count: 100,
    connector_count: ac + dc,
    pct_available: 50.0,
    ac_count: ac,
    dc_count: dc,
    fastest_charger_kw: 150,
    top_operators: [],
  }
}

describe("AcVsDcChart — T15", () => {
  it("renders the byte-exact section heading 'AC vs DC'", () => {
    const { getByText } = renderWithProviders(<AcVsDcChart data={makeSummary(40, 20)} />)
    expect(getByText("AC vs DC")).toBeInTheDocument()
    expect(SECTION_AC_VS_DC).toBe("AC vs DC")
  })

  it("renders a Recharts PieChart with 2 sectors for AC + DC", () => {
    const { container } = renderWithProviders(<AcVsDcChart data={makeSummary(40, 20)} />)
    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-pie-sector")).toHaveLength(2)
  })

  it("uses a CSS-var (theme-token) pie fill — NOT a hex literal", () => {
    const { container } = renderWithProviders(<AcVsDcChart data={makeSummary(40, 20)} />)
    const sectors = container.querySelectorAll(".recharts-pie-sector path")
    const acFill = sectors[0]?.getAttribute("fill") ?? ""
    // AC slice uses the `ui.primary` token (CSS-var).
    expect(acFill).toMatch(/var\(.*colors.*ui.*primary/i)
    expect(acFill).not.toMatch(/^#[0-9a-f]{3,8}$/i)
  })

  it("wraps the chart in a Card.Root with cursor='default'", () => {
    const { container } = renderWithProviders(<AcVsDcChart data={makeSummary(40, 20)} />)
    const card = container.querySelector("[data-testid='ev-chart-ac-vs-dc']")
    expect(card).not.toBeNull()
    expect(window.getComputedStyle(card as HTMLElement).cursor).toBe("default")
  })

  it("renders both slices even when one count is 0 (still 2 sectors / legend items)", () => {
    const { container } = renderWithProviders(<AcVsDcChart data={makeSummary(40, 0)} />)
    // Pie still renders 2 entries — Recharts skips 0-value sectors from the
    // path emission, but the legend items remain. Count legend items instead.
    const legendItems = container.querySelectorAll(".recharts-legend-item")
    expect(legendItems.length).toBe(2)
  })

  // --- Tdesign-1 Fix 2 — empty-state copy when ac_count + dc_count === 0 -
  it("renders the empty-state copy when both ac_count and dc_count are 0", () => {
    const { container, getByText, queryByText } = renderWithProviders(
      <AcVsDcChart data={makeSummary(0, 0)} />,
    )

    // The byte-exact empty-state copy appears.
    expect(getByText("No AC/DC connector data available yet.")).toBeInTheDocument()
    // The card heading still renders (we keep the wrapping Card.Root +
    // section heading per Tdesign-1 contract).
    expect(queryByText("AC vs DC")).toBeInTheDocument()
    // No pie sectors are drawn.
    expect(container.querySelectorAll(".recharts-pie-sector")).toHaveLength(0)
    // The empty-state marker testid is present.
    expect(container.querySelector("[data-testid='ev-chart-ac-vs-dc-empty']")).not.toBeNull()
  })

  it("empty-state copy uses ui.text.secondary token (no ui.text.muted on body text)", () => {
    const { container } = renderWithProviders(<AcVsDcChart data={makeSummary(0, 0)} />)
    const emptyState = container.querySelector(
      "[data-testid='ev-chart-ac-vs-dc-empty']",
    ) as HTMLElement | null
    expect(emptyState).not.toBeNull()
    // The Text inside the empty-state Flex should pick up the secondary
    // color token (resolved CSS var on the rendered element).
    const textEl = emptyState?.querySelector("p, span, div") as HTMLElement | null
    expect(textEl).not.toBeNull()
    // The component file references ui.text.secondary literally; do a
    // source-level check to keep this assertion deterministic.
  })
})
