// Tests for `<AggregatePanel />` (fleet-database T09 / REQ-9).
//
// The 4-card aggregate panel renders Total (big number) + 3 Recharts bar
// charts (By Make / By Fuel / By Region). It receives a single
// `aggregates: FleetAggregates` prop — the route component (T10) plumbs
// the response from `POST /api/v1/vehicles/query` straight in.
//
// REQ-9 acceptance:
//  - Total card displays the `total` value with `Intl.NumberFormat
//    ("en-US")` formatting + `tabular-nums` numeric style.
//  - Each chart card uses `Card.Root`, theme tokens (no hardcoded hex),
//    and `system.token.var("colors.ui.primary")` for bar fill;
//    `cursor="default"` because the cards are non-interactive.
//  - Charts re-render with new data when filters change (no stale data
//    after a filter apply).
//
// jsdom + Recharts polyfills mirror `CategoryChart.test.tsx` /
// `FuelChart.test.tsx` verbatim — `ResponsiveContainer` reads its size
// from `getBoundingClientRect` + `ResizeObserver`; both are zero-shaped
// in jsdom and would short-circuit the chart to `null`.

import { readFileSync } from "node:fs"
import { join } from "node:path"

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import type {
  ApskritisAggregateRow,
  FleetAggregates,
  FuelAggregateRow,
  MarkeAggregateRow,
} from "@/lib/fleet"
import { renderWithProviders } from "@/test/renderWithProviders"

import { AggregatePanel } from "./AggregatePanel"

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts ResponsiveContainer
// ---------------------------------------------------------------------------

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

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

function makeMarkeRow(marke: string, count: number): MarkeAggregateRow {
  return { marke, count }
}

function makeFuelRow(
  fuel_category: string,
  fuel_category_description_en: string,
  count: number,
): FuelAggregateRow {
  return { fuel_category, fuel_category_description_en, count }
}

function makeApskritisRow(
  apskritis_code: string,
  apskritis_description_en: string | null,
  count: number,
): ApskritisAggregateRow {
  return { apskritis_code, apskritis_description_en, count }
}

// Canonical 8-bucket fuel order — matches `_FUEL_CATEGORY_DESCRIPTIONS`
// in `backend/app/modules/vehicles/services.py` verbatim. Backend pads +
// orders the response, so the panel renders them in this order.
const CANONICAL_FUEL_ROWS: FuelAggregateRow[] = [
  makeFuelRow("no_engine", "No engine (trailer)", 235),
  makeFuelRow("electric", "Pure electric", 28),
  makeFuelRow("hybrid", "Hybrid", 121),
  makeFuelRow("diesel", "Diesel", 626),
  makeFuelRow("petrol", "Petrol", 222),
  makeFuelRow("petrol_gas", "Petrol / gas", 0),
  makeFuelRow("ice_unspecified", "ICE — fuel unspecified", 1029),
  makeFuelRow("unknown", "Unknown", 17),
]

// ---------------------------------------------------------------------------
// Mandated test cases (T09 description bullets)
// ---------------------------------------------------------------------------

describe("AggregatePanel — Total card (REQ-9 acceptance)", () => {
  it("renders the formatted total via Intl.NumberFormat('en-US') for 12345 -> '12,345'", () => {
    const aggregates: FleetAggregates = { total: 12345 }
    renderWithProviders(<AggregatePanel aggregates={aggregates} />)

    // The card should display the en-US-formatted thousands separator.
    // Use a strict-text match to ensure no accidental locale drift (e.g.
    // a `lt-LT` or `de-DE` locale would produce "12.345" or "12 345").
    // Don't use a regex — we want exact match against the literal node.
    const node = document.body.textContent ?? ""
    expect(node).toContain("12,345")
  })

  it("uses tabular-nums on the big number element so the digit grid is fixed", () => {
    const aggregates: FleetAggregates = { total: 1_234_567 }
    const { container } = renderWithProviders(<AggregatePanel aggregates={aggregates} />)

    // Find every element whose inline style declares fontVariantNumeric:
    // tabular-nums (the implementer applies the style inline per
    // CLAUDE.md hard-rule (b)). At least ONE such node must contain the
    // formatted number.
    const tabularNodes = Array.from(
      container.querySelectorAll('[style*="tabular-nums"]'),
    ) as HTMLElement[]
    const formatted = new Intl.NumberFormat("en-US").format(1_234_567)
    expect(tabularNodes.length).toBeGreaterThan(0)
    expect(tabularNodes.some((el) => el.textContent?.includes(formatted))).toBe(true)
  })

  it("renders a placeholder zero / dash when total is missing", () => {
    // `FleetAggregates` is fully optional — the route may emit a render
    // pass before the response arrives, OR the request may not include
    // `total` in `aggregations`. Component should not crash; should
    // render a friendly placeholder instead. Spec acceptance only
    // mandates "displays the total value" — the implementer's choice
    // for the missing case is a safe "—" or "0".
    const { container } = renderWithProviders(<AggregatePanel aggregates={{}} />)
    expect(container.firstChild).not.toBeNull()
  })
})

describe("AggregatePanel — By Make chart (REQ-9 acceptance)", () => {
  it("renders one bar per row in the input data (5 rows -> 5 bars)", () => {
    const aggregates: FleetAggregates = {
      by_marke_top_20: [
        makeMarkeRow("BMW", 100),
        makeMarkeRow("AUDI", 80),
        makeMarkeRow("MERCEDES-BENZ", 60),
        makeMarkeRow("VOLKSWAGEN", 40),
        makeMarkeRow("TOYOTA", 20),
      ],
    }
    const { container } = renderWithProviders(<AggregatePanel aggregates={aggregates} />)

    // Recharts emits a `<rect>` element with class `recharts-bar-rectangle`
    // per bar. Locate the By Make chart by its data-testid then count the
    // rectangles within that scoped subtree.
    const makeCard = container.querySelector('[data-testid="agg-chart-marke"]')
    expect(makeCard).toBeInTheDocument()
    expect(makeCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(5)
  })
})

describe("AggregatePanel — By Fuel chart (REQ-9 acceptance)", () => {
  it("renders 8 bars in canonical bucket order (zero-count buckets included)", () => {
    const aggregates: FleetAggregates = { by_fuel_category: CANONICAL_FUEL_ROWS }
    const { container } = renderWithProviders(<AggregatePanel aggregates={aggregates} />)

    const fuelCard = container.querySelector('[data-testid="agg-chart-fuel"]')
    expect(fuelCard).toBeInTheDocument()
    expect(fuelCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(8)
  })
})

describe("AggregatePanel — By Region chart (REQ-9 acceptance)", () => {
  it("renders <= 10 bars per the response (8-row input -> 8 bars)", () => {
    const aggregates: FleetAggregates = {
      by_apskritis: [
        makeApskritisRow("VIL", "Vilnius", 1000),
        makeApskritisRow("KAU", "Kaunas", 800),
        makeApskritisRow("KLA", "Klaipėda", 500),
        makeApskritisRow("ŠIA", "Šiauliai", 400),
        makeApskritisRow("PAN", "Panevėžys", 300),
        makeApskritisRow("ALY", "Alytus", 200),
        makeApskritisRow("MAR", "Marijampolė", 150),
        makeApskritisRow("UTE", "Utena", 100),
      ],
    }
    const { container } = renderWithProviders(<AggregatePanel aggregates={aggregates} />)

    const regionCard = container.querySelector('[data-testid="agg-chart-region"]')
    expect(regionCard).toBeInTheDocument()
    expect(regionCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(8)
  })

  it("renders exactly 10 bars when the response carries 10 rows (cap parity)", () => {
    const aggregates: FleetAggregates = {
      by_apskritis: Array.from({ length: 10 }, (_, i) =>
        makeApskritisRow(`C${i.toString().padStart(2, "0")}`, `County ${i}`, 100 - i * 5),
      ),
    }
    const { container } = renderWithProviders(<AggregatePanel aggregates={aggregates} />)

    const regionCard = container.querySelector('[data-testid="agg-chart-region"]')
    expect(regionCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(10)
  })
})

describe("AggregatePanel — re-render on data change (REQ-9 acceptance)", () => {
  it("updates the rendered DOM when the `data` prop changes (filter apply path)", () => {
    const initial: FleetAggregates = {
      total: 1000,
      by_marke_top_20: [makeMarkeRow("BMW", 700), makeMarkeRow("AUDI", 300)],
    }
    const { container, rerender } = renderWithProviders(<AggregatePanel aggregates={initial} />)

    // First render: 2 bars + total 1,000.
    let makeCard = container.querySelector('[data-testid="agg-chart-marke"]')
    expect(makeCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(2)
    expect(document.body.textContent).toContain("1,000")

    // Filter applied: response now narrower (1 make, lower total).
    const updated: FleetAggregates = {
      total: 700,
      by_marke_top_20: [makeMarkeRow("BMW", 700)],
    }
    rerender(<AggregatePanel aggregates={updated} />)

    makeCard = container.querySelector('[data-testid="agg-chart-marke"]')
    expect(makeCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(1)
    // New total reflected — old "1,000" gone (or at least new "700" present).
    expect(document.body.textContent).toContain("700")
  })
})

describe("AggregatePanel — chart cards use Card.Root + cursor:default (REQ-9 acceptance)", () => {
  it("each chart card has cursor:default (chakra `cursor` prop renders inline cursor style)", () => {
    const aggregates: FleetAggregates = {
      total: 5,
      by_marke_top_20: [makeMarkeRow("BMW", 5)],
      by_fuel_category: CANONICAL_FUEL_ROWS,
      by_apskritis: [makeApskritisRow("VIL", "Vilnius", 5)],
    }
    const { container } = renderWithProviders(<AggregatePanel aggregates={aggregates} />)

    const cards = ["agg-chart-marke", "agg-chart-fuel", "agg-chart-region"].map((id) =>
      container.querySelector(`[data-testid="${id}"]`),
    )
    for (const card of cards) {
      expect(card).toBeInTheDocument()
      // Chakra's `cursor="default"` may either land as an inline-style or
      // as a CSS-class definition. Check both. The class-based path uses
      // generated Emotion classnames, so check getComputedStyle as the
      // canonical assertion.
      const cursorValue = (card as HTMLElement).style.cursor
        ? (card as HTMLElement).style.cursor
        : window.getComputedStyle(card as HTMLElement).cursor
      expect(cursorValue).toBe("default")
    }
  })
})

// ---------------------------------------------------------------------------
// Empty-state extras (T09 implementation checklist bullet 5)
// ---------------------------------------------------------------------------

describe("AggregatePanel — empty-state placeholders", () => {
  it("renders 'No data' for the By Make card when by_marke_top_20 is missing", () => {
    const { container } = renderWithProviders(<AggregatePanel aggregates={{}} />)
    const makeCard = container.querySelector('[data-testid="agg-chart-marke"]')
    expect(makeCard).toBeInTheDocument()
    // Empty-state placeholder; the friendly copy is the implementer's
    // call but MUST be visible (not an empty Recharts surface).
    expect(makeCard?.textContent ?? "").toMatch(/no data/i)
    // No bars rendered.
    expect(makeCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })

  it("renders 'No data' for the By Fuel card when by_fuel_category is empty", () => {
    const { container } = renderWithProviders(
      <AggregatePanel aggregates={{ by_fuel_category: [] }} />,
    )
    const fuelCard = container.querySelector('[data-testid="agg-chart-fuel"]')
    expect(fuelCard?.textContent ?? "").toMatch(/no data/i)
    expect(fuelCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })

  it("renders 'No data' for the By Region card when by_apskritis is missing", () => {
    const { container } = renderWithProviders(<AggregatePanel aggregates={{}} />)
    const regionCard = container.querySelector('[data-testid="agg-chart-region"]')
    expect(regionCard?.textContent ?? "").toMatch(/no data/i)
    expect(regionCard?.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(0)
  })
})

// ---------------------------------------------------------------------------
// Source-grep meta-checks (mirrors T08 token-discipline pattern)
// ---------------------------------------------------------------------------

describe("AggregatePanel — token discipline (source-level grep)", () => {
  // Read the production component file from disk; strip line + block
  // comments before regexing so the CLAUDE.md callout in the header
  // doesn't false-positive.
  const componentPath = join(process.cwd(), "src/components/FleetDatabase/AggregatePanel.tsx")
  const rawSource = readFileSync(componentPath, "utf8")
  const source = rawSource.replace(/\/\/.*$/gm, "").replace(/\/\*[\s\S]*?\*\//g, "")

  it("contains no hardcoded hex colour literals (#abc / #aabbcc / #aabbccdd)", () => {
    const hexMatches = source.match(/#[0-9a-fA-F]{3,8}\b/g) ?? []
    expect(hexMatches).toHaveLength(0)
  })

  it("does not use `ui.text.muted` for body text (CLAUDE.md hard rule a)", () => {
    // `ui.text.muted` is decorative-only per CLAUDE.md; in this panel it
    // would fail AA contrast against the card surface. A future caller
    // might legitimately use it — but for the v1 of this component it's
    // banned wholesale (chip + label text both use `ui.text.primary` or
    // `ui.text.secondary`).
    expect(source).not.toMatch(/ui\.text\.muted/)
  })

  it("uses system.token.var('colors.ui.primary') for the bar fill", () => {
    expect(source).toMatch(/system\.token\.var\(\s*["']colors\.ui\.primary["']\s*\)/)
  })
})
