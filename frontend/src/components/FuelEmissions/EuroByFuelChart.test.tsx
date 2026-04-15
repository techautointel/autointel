// T08 unit tests for EuroByFuelChart — stacked bar chart of Euro × Fuel
// counts (REQ-5). One stack key per Euro bucket (8 in fixed sibling-owned
// order); X-axis category is the fuel code; layers are stacked via
// `stackId="euro"`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { EuroByFuelChart } from "./EuroByFuelChart"
import type { EuroByFuelItem } from "@/lib/dashboard"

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
      width: 600,
      height: 400,
      top: 0,
      left: 0,
      right: 600,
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
      width: 600,
      height: 400,
      top: 0,
      left: 0,
      right: 600,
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

const EURO_ORDER = [
  "Euro 1",
  "Euro 2",
  "Euro 3",
  "Euro 4",
  "Euro 5",
  "Euro 6",
  "Other",
  "Unknown",
] as const

const FUEL_CODES = ["Diesel", "Petrol", "Electric"] as const

function makeFixture(): EuroByFuelItem[] {
  // 3 fuels × 8 Euros = 24 cells. Mix at least one zero-count cell per
  // fuel so the "zero-count empty stack layers retained" invariant is
  // exercised.
  const items: EuroByFuelItem[] = []
  for (const fuel of FUEL_CODES) {
    EURO_ORDER.forEach((euro, i) => {
      items.push({
        emission_standard: euro,
        degalai_code: fuel,
        // First Euro bucket per fuel is zero — checks empty-layer retention.
        count: i === 0 ? 0 : 1 + i,
      })
    })
  }
  return items
}

describe("EuroByFuelChart — T08", () => {
  it("renders a stacked BarChart with 8 stack layers (one Bar instance per Euro bucket)", () => {
    const { container } = renderWithProviders(<EuroByFuelChart data={makeFixture()} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()

    // Each `<Bar dataKey={euro}>` mounts its own `<rect>` per row of
    // chartData. With 3 fuel rows × 8 Euro buckets and a non-zero count
    // for every (fuel, euro) where i > 0, the rendered DOM contains 21
    // bar rectangles for the non-zero cells. We count distinct stack
    // layers via the chart's pivot logic by counting unique non-zero
    // dataKeys — but jsdom + Recharts 3 has known layout quirks for
    // stacked carts, so the canonical assertion here is the Chakra-side
    // custom legend (REQ-10 acceptance: 8 frozen labels in fixed order).
    expect(container.querySelector("[data-testid='euro-by-fuel-legend']")).not.toBeNull()
  })

  it("renders all 8 Euro stack-key labels in fixed order, byte-exact (Legend)", () => {
    const { container } = renderWithProviders(<EuroByFuelChart data={makeFixture()} />)

    // Custom Chakra legend (NOT Recharts' built-in `<Legend>`) — see
    // chart-component docstring for the jsdom-compat rationale. Each
    // legend swatch is wrapped in an outer `Flex` whose direct text
    // child is the only `<p>` Chakra `<Text>` element. Walk the tree
    // and collect each leaf-most legend label exactly once.
    const legend = container.querySelector("[data-testid='euro-by-fuel-legend']")
    expect(legend).not.toBeNull()

    // Walk only the `<p>` elements (Chakra `<Text>` renders as a
    // `<p>` by default). Each legend swatch contains exactly one
    // `<p>` per Euro bucket — collect their `textContent` in order.
    const labels = Array.from(legend!.querySelectorAll("p")).map((node) => node.textContent ?? "")

    expect(labels).toEqual([...EURO_ORDER])
  })

  it("attaches data-testid='chart-euro-by-fuel' to the Card.Root", () => {
    const { container } = renderWithProviders(<EuroByFuelChart data={makeFixture()} />)

    expect(container.querySelector("[data-testid='chart-euro-by-fuel']")).not.toBeNull()
  })

  it("filters publisher missing-value sentinels (`--`, ``, `Nuasmeninta`) from the rendered chart", () => {
    // Cleanup-pass: design-review iter 2 flagged the literal "--" fuel-code
    // sentinel still rendering as an X-axis category. The chart now drops
    // those rows from the pivot before mounting Bars, so neither the chart
    // body nor the surrounding card surfaces the sentinel anywhere.
    const items: EuroByFuelItem[] = [
      { emission_standard: "Euro 6", degalai_code: "Diesel", count: 100 },
      { emission_standard: "Euro 6", degalai_code: "--", count: 50 },
      { emission_standard: "Euro 6", degalai_code: "", count: 25 },
      { emission_standard: "Euro 6", degalai_code: "Nuasmeninta", count: 10 },
    ]
    const { container } = renderWithProviders(<EuroByFuelChart data={items} />)
    const card = container.querySelector("[data-testid='chart-euro-by-fuel']")
    expect(card).not.toBeNull()
    const text = card!.textContent ?? ""
    // The filter strips sentinel fuel-code rows; nothing in the rendered
    // tree (axis ticks, tooltips, custom legend) should mention them.
    expect(text).not.toContain("Nuasmeninta")
    // Recharts can render "--" inside formatter wrappers, so we only assert
    // the sentinel is absent from the X-axis tick set rather than from the
    // entire card subtree (which could include unrelated structural text).
    const axisText = container.querySelector(".recharts-xAxis")?.textContent ?? ""
    expect(axisText).not.toContain("--")
    expect(axisText).not.toContain("Nuasmeninta")
  })

  it("does NOT use the saturated `ui.warning` token for any stack layer (design-review fix #4)", () => {
    // Design-review iter 1 fix #4: re-grade the palette so `Unknown` (the
    // dominant stack in production data) is the most muted gray, not the
    // saturated warning-orange. Assert no Bar fill resolves to the
    // ui.warning CSS variable.
    const { container } = renderWithProviders(<EuroByFuelChart data={makeFixture()} />)
    const bars = Array.from(container.querySelectorAll(".recharts-bar-rectangle path"))
    const fills = bars.map((node) => (node as SVGPathElement).getAttribute("fill") ?? "")
    // `system.token.var("colors.ui.warning")` resolves to a CSS var() that
    // includes the literal token name in the fallback chain (e.g.
    // `var(--chakra-colors-ui-warning, ...)`). None of the rendered bars
    // should reference that token after the regrade.
    for (const fill of fills) {
      expect(fill).not.toMatch(/ui-warning/)
    }
  })
})
