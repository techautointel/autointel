// T12 unit tests for the AvgAgeRanking Recharts widget (REQ-9 ranking
// pair — right half).
//
// Consumes the `StatsRegionalComposition` payload (REQ-5; one query, two
// charts — no N+1). Sorts items by `avg_vehicle_age_years` desc
// client-side, SKIPPING items with `avg_vehicle_age_years === null` (the
// backend returns null when the bucket has no rows with non-null
// `vehicle_age_years` — those buckets MUST NOT appear in the ranking).
// Title byte-exact: `Average vehicle age (years)` (hoisted as
// `AVG_AGE_TITLE` in the source for drift-protection — re-imported here
// so the test fails if the constant drifts even slightly).
//
// jsdom + Recharts polyfills follow the same pattern used by every other
// chart unit test in this repo.

import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { AVG_AGE_TITLE, AvgAgeRanking } from "./AvgAgeRanking"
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
// Fixtures — includes a null `avg_vehicle_age_years` row that MUST be
// skipped, plus rows out-of-order so the sort assertion is real.
// ---------------------------------------------------------------------------

function makeCompositionDataWithNullAge(): StatsRegionalComposition {
  return {
    snapshot_date: "2026-04-28",
    granularity: "county",
    items: [
      // Out-of-order on age; PAN row has null age and MUST be skipped.
      {
        region_code: "KLA",
        region_description_en: "Klaipėda County",
        total: 100,
        juridinis: 20,
        juridinis_pct: 0.2,
        avg_vehicle_age_years: 11.0,
      },
      {
        region_code: "KAU",
        region_description_en: "Kaunas County",
        total: 200,
        juridinis: 90,
        juridinis_pct: 0.45,
        avg_vehicle_age_years: 13.5,
      },
      {
        region_code: "PAN",
        region_description_en: "Panevėžys County",
        total: 0,
        juridinis: 0,
        juridinis_pct: 0,
        avg_vehicle_age_years: null,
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

describe("AvgAgeRanking — T12", () => {
  it("renders the byte-exact title 'Average vehicle age (years)'", () => {
    const data = makeCompositionDataWithNullAge()
    const { getByText, getByTestId } = renderWithProviders(<AvgAgeRanking data={data} />)

    expect(AVG_AGE_TITLE).toBe("Average vehicle age (years)")
    expect(getByText("Average vehicle age (years)")).toBeInTheDocument()
    expect(getByTestId("widget-avg-age-ranking")).toBeInTheDocument()
  })

  it("skips items with null avg_vehicle_age_years (4 fixture rows, 1 null -> 3 bars)", () => {
    const data = makeCompositionDataWithNullAge()
    const { container } = renderWithProviders(<AvgAgeRanking data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-bar-rectangle")).toHaveLength(3)
  })

  it("sorts non-null items by avg_vehicle_age_years desc (KAU 13.5 > KLA 11.0 > VIL 9.8; PAN null skipped)", () => {
    const data = makeCompositionDataWithNullAge()
    const { container } = renderWithProviders(<AvgAgeRanking data={data} />)

    // jsdom strips inter-word whitespace from multi-tspan SVG text. Normalise.
    const tickTexts = Array.from(container.querySelectorAll(".recharts-cartesian-axis-tick-value"))
      .map((el) => (el.textContent ?? "").replace(/\s+/g, ""))
      .filter((t) => t.includes("County"))

    expect(tickTexts).toEqual(["KaunasCounty", "KlaipėdaCounty", "VilniusCounty"])
    // Panevėžys (null age) MUST NOT appear.
    expect(tickTexts).not.toContain("PanevėžysCounty")
  })
})
