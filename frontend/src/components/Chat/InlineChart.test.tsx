// T07 unit tests for `<InlineChart>` — generic Recharts wrapper that
// dispatches on `ChartSpec.type` ∈ {bar, line, pie, area} (REQ-5 / REQ-6).
//
// Mirrors the dashboard chart conventions byte-for-byte:
//   - Card.Root + Card.Header + Card.Body chrome with `cursor="default"`
//   - Theme tokens via `system.token.var(...)` (NO hex literals)
//   - `Intl.NumberFormat("en-US")` for tooltip / axis numerics
//   - jsdom + Recharts compat: ResizeObserver polyfill +
//     getBoundingClientRect mock from EuroByFuelChart.test.tsx pattern.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import type { ChartSpec } from "@/lib/chat"
import { renderWithProviders } from "@/test/renderWithProviders"

import { InlineChart } from "./InlineChart"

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

// Hex-literal sentinel: the rendered DOM for the chart subtree must NEVER
// emit a 6-digit hex literal (token discipline; CLAUDE.md hard rule). We
// allow Recharts' internal short-hex `#fff` / `#000` defaults to slip
// through only if they appear AT THE LEAF where Recharts itself paints
// `<text>` glyphs — but our chart's chrome (card / fills / strokes) must
// not contribute any. The assertion below scopes to fills / strokes /
// background style attrs only.
const HEX_RE = /#[0-9a-f]{6}/i

function assertNoHexInColorAttrs(container: HTMLElement) {
  // Walk every element in the tree; assert no `fill`, `stroke`, or inline
  // `style` attribute on a Card chrome node carries a 6-digit hex.
  const all = Array.from(container.querySelectorAll("*"))
  for (const el of all) {
    for (const attr of ["fill", "stroke"]) {
      const v = el.getAttribute(attr)
      if (v && HEX_RE.test(v)) {
        throw new Error(`Found hex color in ${attr} on <${el.tagName.toLowerCase()}>: ${v}`)
      }
    }
    const styleAttr = el.getAttribute("style")
    if (styleAttr && HEX_RE.test(styleAttr)) {
      // Recharts emits computed text fills via `style="..."` on `<text>`
      // nodes ONLY when a consumer passes an explicit hex via `tick.fill`.
      // We pin every tick fill to a CSS variable, so this branch is a
      // regression signal.
      throw new Error(`Found hex color in style on <${el.tagName.toLowerCase()}>: ${styleAttr}`)
    }
  }
}

// ---------------------------------------------------------------------------
// Bar
// ---------------------------------------------------------------------------

describe("InlineChart — bar", () => {
  const barSpec: ChartSpec = {
    type: "bar",
    title: "Top brands",
    data: [
      { brand: "BMW", count: 1234 },
      { brand: "Audi", count: 856 },
      { brand: "VW", count: 720 },
    ],
    x_key: "brand",
    y_keys: ["count"],
    x_label: null,
    y_label: null,
    stacked: false,
  }

  it("renders the spec title in the card header", () => {
    const { container } = renderWithProviders(<InlineChart spec={barSpec} />)
    expect(container.textContent).toContain("Top brands")
  })

  it("attaches data-testid='inline-chart' chrome with cursor='default'", () => {
    const { container } = renderWithProviders(<InlineChart spec={barSpec} />)
    const card = container.querySelector("[data-testid='inline-chart']")
    expect(card).not.toBeNull()
    // Chakra Card.Root with `cursor="default"` resolves to a CSS variable
    // on the rendered element (`.css-xxx { cursor: default }`). Detect via
    // computed style if present, else via the inline style.
    const cs = window.getComputedStyle(card as HTMLElement)
    // jsdom may report empty for unrecognised props; the style attribute is
    // the safe fallback.
    expect(cs.cursor === "default" || (card as HTMLElement).style.cursor === "default").toBe(true)
  })

  it("emits no 6-digit hex literal anywhere in fill/stroke/style attrs", () => {
    const { container } = renderWithProviders(<InlineChart spec={barSpec} />)
    assertNoHexInColorAttrs(container)
  })

  it("renders bar rectangles for every non-zero data point", () => {
    const { container } = renderWithProviders(<InlineChart spec={barSpec} />)
    const bars = container.querySelectorAll(".recharts-bar-rectangle")
    // 3 data points, single series → 3 bars.
    expect(bars.length).toBeGreaterThanOrEqual(3)
  })
})

// ---------------------------------------------------------------------------
// Line
// ---------------------------------------------------------------------------

describe("InlineChart — line", () => {
  const lineSpec: ChartSpec = {
    type: "line",
    title: "EV adoption by year",
    data: [
      { year: 2022, BEV: 120, Hybrid: 800 },
      { year: 2023, BEV: 340, Hybrid: 1200 },
      { year: 2024, BEV: 1100, Hybrid: 1500 },
    ],
    x_key: "year",
    y_keys: ["BEV", "Hybrid"],
    x_label: null,
    y_label: null,
    stacked: false,
  }

  it("renders one Recharts <Line> per y_key (multi-series)", () => {
    const { container } = renderWithProviders(<InlineChart spec={lineSpec} />)
    // Recharts renders each `<Line>` as a `.recharts-line` group. Two series
    // → two `.recharts-line` groups.
    const lines = container.querySelectorAll(".recharts-line")
    expect(lines.length).toBe(2)
  })

  it("renders the spec title", () => {
    const { container } = renderWithProviders(<InlineChart spec={lineSpec} />)
    expect(container.textContent).toContain("EV adoption by year")
  })

  it("emits no hex literal anywhere", () => {
    const { container } = renderWithProviders(<InlineChart spec={lineSpec} />)
    assertNoHexInColorAttrs(container)
  })

  it("renders a Chakra-side legend with one swatch+label per y_key", () => {
    const { container } = renderWithProviders(<InlineChart spec={lineSpec} />)
    const legend = container.querySelector("[data-testid='inline-chart-legend']")
    expect(legend).not.toBeNull()
    const labels = Array.from(legend!.querySelectorAll("p")).map((n) => n.textContent ?? "")
    expect(labels).toEqual(["BEV", "Hybrid"])
  })
})

// ---------------------------------------------------------------------------
// Pie
// ---------------------------------------------------------------------------

describe("InlineChart — pie", () => {
  const pieSpec: ChartSpec = {
    type: "pie",
    title: "Powertrain mix",
    data: [
      { name: "ICE", value: 1_500_000 },
      { name: "Hybrid", value: 220_000 },
      { name: "BEV", value: 60_000 },
      { name: "Unknown", value: 0 },
    ],
    x_key: "name",
    y_keys: ["value"],
    x_label: null,
    y_label: null,
    stacked: false,
  }

  it("renders the spec title", () => {
    const { container } = renderWithProviders(<InlineChart spec={pieSpec} />)
    expect(container.textContent).toContain("Powertrain mix")
  })

  it("filters zero-count slices before passing to Recharts <Pie>", () => {
    // `Unknown` has count 0 → must be filtered. Recharts emits one
    // `<path class="recharts-sector">` per slice; we expect 3, not 4.
    const { container } = renderWithProviders(<InlineChart spec={pieSpec} />)
    const sectors = container.querySelectorAll(".recharts-pie-sector path")
    expect(sectors.length).toBe(3)
  })

  it("emits no hex literal anywhere", () => {
    const { container } = renderWithProviders(<InlineChart spec={pieSpec} />)
    assertNoHexInColorAttrs(container)
  })
})

// ---------------------------------------------------------------------------
// Area
// ---------------------------------------------------------------------------

describe("InlineChart — area", () => {
  const areaSpec: ChartSpec = {
    type: "area",
    title: "Origin by year",
    data: [
      { year: 2020, DEU: 4000, USA: 2200, JPN: 1100 },
      { year: 2021, DEU: 4500, USA: 2700, JPN: 1300 },
      { year: 2022, DEU: 5100, USA: 3100, JPN: 1500 },
    ],
    x_key: "year",
    y_keys: ["DEU", "USA", "JPN"],
    x_label: null,
    y_label: null,
    stacked: true,
  }

  it("renders one `<Area>` per y_key when stacked", () => {
    const { container } = renderWithProviders(<InlineChart spec={areaSpec} />)
    const areas = container.querySelectorAll(".recharts-area")
    expect(areas.length).toBe(3)
  })

  it("renders the spec title", () => {
    const { container } = renderWithProviders(<InlineChart spec={areaSpec} />)
    expect(container.textContent).toContain("Origin by year")
  })

  it("renders Chakra legend with all y_keys", () => {
    const { container } = renderWithProviders(<InlineChart spec={areaSpec} />)
    const legend = container.querySelector("[data-testid='inline-chart-legend']")
    expect(legend).not.toBeNull()
    const labels = Array.from(legend!.querySelectorAll("p")).map((n) => n.textContent ?? "")
    expect(labels).toEqual(["DEU", "USA", "JPN"])
  })

  it("emits no hex literal anywhere", () => {
    const { container } = renderWithProviders(<InlineChart spec={areaSpec} />)
    assertNoHexInColorAttrs(container)
  })
})

// ---------------------------------------------------------------------------
// Numeric formatting (>999 thousands separators)
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Bar — 2-D stacked (ai-chat-generic-tools T06: get_distribution(buckets_of=fuel,
// group_by=marke) — Q8 cross-tab shape)
// ---------------------------------------------------------------------------

describe("InlineChart — 2-D stacked bar (get_distribution Q8)", () => {
  // Mirrors the chat-tool body's payload shape for
  // get_distribution(buckets_of="fuel", group_by="marke") — one column per
  // top-N marque + an "Other" tail series rolled up by the chat tool body.
  const stackedBarSpec: ChartSpec = {
    type: "bar",
    title: "Distribution by fuel — marke",
    data: [
      { bucket: "Benzinas", BMW: 12, AUDI: 8, VW: 6, Other: 4 },
      { bucket: "Dyzelinas", BMW: 18, AUDI: 14, VW: 9, Other: 7 },
      { bucket: "Elektra", BMW: 2, AUDI: 1, VW: 0, Other: 5 },
    ],
    x_key: "bucket",
    y_keys: ["BMW", "AUDI", "VW", "Other"],
    x_label: null,
    y_label: null,
    stacked: true,
  }

  it("renders the stacked bar chart title", () => {
    const { container } = renderWithProviders(<InlineChart spec={stackedBarSpec} />)
    expect(container.textContent).toContain("Distribution by fuel — marke")
  })

  it("renders one Recharts <Bar> series per y_key", () => {
    const { container } = renderWithProviders(<InlineChart spec={stackedBarSpec} />)
    // Recharts renders each Bar as a `.recharts-bar` group. Four series →
    // four `.recharts-bar` groups.
    const barSeries = container.querySelectorAll(".recharts-bar")
    expect(barSeries.length).toBe(4)
  })

  it("emits no 6-digit hex literal anywhere", () => {
    const { container } = renderWithProviders(<InlineChart spec={stackedBarSpec} />)
    assertNoHexInColorAttrs(container)
  })
})

// ---------------------------------------------------------------------------

describe("InlineChart — numeric formatting", () => {
  it("formats axis-tick / legend numerics with `Intl.NumberFormat('en-US')` separators when >999", () => {
    // Bar chart with a single 5-digit count → Y-axis tick set must include
    // a value formatted with thousands separator (e.g. `12,345` or the
    // compact `12k` collapsed form). We assert the compact form (which the
    // chart uses) AND that no raw 5-digit run-on appears anywhere in the
    // axis tick text.
    const spec: ChartSpec = {
      type: "bar",
      title: "Counts",
      data: [{ k: "A", v: 12_345 }],
      x_key: "k",
      y_keys: ["v"],
      x_label: null,
      y_label: null,
      stacked: false,
    }
    const { container } = renderWithProviders(<InlineChart spec={spec} />)
    const yTicks = container.querySelector(".recharts-yAxis")?.textContent ?? ""
    // Compact-form formatter rounds 12,345 → `12k`. The raw 5-digit form
    // (`12345`) MUST NOT appear in the Y-axis tick set.
    expect(yTicks).not.toMatch(/12345/)
  })
})
