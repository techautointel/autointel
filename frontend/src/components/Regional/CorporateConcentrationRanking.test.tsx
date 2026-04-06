// T12 unit tests for the CorporateConcentrationRanking Recharts widget
// (REQ-9 ranking pair — left half).
//
// Consumes the `StatsRegionalComposition` payload (REQ-5; one query, two
// charts — no N+1). Sorts items by `juridinis_pct` desc client-side.
// Title byte-exact: `Corporate fleet concentration (% legal-entity owners)`
// (hoisted as `CORPORATE_CONCENTRATION_TITLE` in the source for
// drift-protection — re-imported here so the test fails if the constant
// drifts even slightly).
//
// jsdom + Recharts polyfills follow the same pattern used by every other
// chart unit test in this repo (CategoryChart / OwnerTypeChart /
// BrandsChart / RegionBar) — see comments in `RegionBar.test.tsx` for the
// rationale (ResponsiveContainer reads 0×0 from getBoundingClientRect in
// jsdom and refuses to render).

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import {
  CORPORATE_CONCENTRATION_TITLE,
  CorporateConcentrationRanking,
} from "./CorporateConcentrationRanking"
import type { StatsRegionalComposition } from "@/lib/regional"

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
// Fixtures — out-of-order on `juridinis_pct` so the sort assertion is real.
// ---------------------------------------------------------------------------

function makeCompositionData(): StatsRegionalComposition {
  return {
    snapshot_date: "2026-04-28",
    granularity: "county",
    items: [
      // KAU has the highest juridinis_pct (0.45); fixture-order is
      // alphabetical-by-region_code so the chart MUST re-sort.
      {
        region_code: "KAU",
        region_description_en: "Kaunas County",
        total: 200,
        juridinis: 90,
        juridinis_pct: 0.45,
        avg_vehicle_age_years: 12.5,
      },
      {
        region_code: "KLA",
        region_description_en: "Klaipėda County",
        total: 100,
        juridinis: 20,
        juridinis_pct: 0.2,
        avg_vehicle_age_years: 11.0,
      },
      {
        region_code: "VIL",
        region_description_en: "Vilnius County",
        total: 500,
        juridinis: 175,
        juridinis_pct: 0.35,
        avg_vehicle_age_years: 9.8,
      },
    ],
  }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("CorporateConcentrationRanking — T12", () => {
  it("renders the byte-exact title 'Corporate fleet concentration (% legal-entity owners)'", () => {
    const data = makeCompositionData()
    const { getByText, getByTestId } = renderWithProviders(
      <CorporateConcentrationRanking data={data} />,
    )

    expect(CORPORATE_CONCENTRATION_TITLE).toBe(
      "Corporate fleet concentration (% legal-entity owners)",
    )
    expect(getByText("Corporate fleet concentration (% legal-entity owners)")).toBeInTheDocument()
    expect(getByTestId("widget-corporate-concentration")).toBeInTheDocument()
  })

  it("renders a Recharts BarChart with one bar per item", () => {
    const data = makeCompositionData()
    const { container } = renderWithProviders(<CorporateConcentrationRanking data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(3)
  })

  it("sorts items by juridinis_pct desc client-side (KAU 0.45 > VIL 0.35 > KLA 0.20)", () => {
    const data = makeCompositionData()
    const { container } = renderWithProviders(<CorporateConcentrationRanking data={data} />)

    // jsdom doesn't class-tag axes reliably under `layout="vertical"`,
    // and concatenates multi-word `<tspan>` text without spaces. Normalise.
    const tickTexts = Array.from(container.querySelectorAll(".recharts-cartesian-axis-tick-value"))
      .map((el) => (el.textContent ?? "").replace(/\s+/g, ""))
      .filter((t) => t.includes("County"))

    expect(tickTexts).toEqual(["KaunasCounty", "VilniusCounty", "KlaipėdaCounty"])
  })
})
