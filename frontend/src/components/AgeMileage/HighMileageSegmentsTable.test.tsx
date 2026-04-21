// T12 unit tests for HighMileageSegmentsTable — client-side data table of
// the top-20 high-mileage `(MARKE, KOMERCINIS_PAV)` segments (REQ-7).
import { describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import {
  HIGH_MILEAGE_SEGMENTS_SUBTITLE,
  HIGH_MILEAGE_SEGMENTS_TITLE,
  HighMileageSegmentsTable,
} from "./HighMileageSegmentsTable"
import type { StatsHighMileageSegments } from "@/lib/dashboard"

function makeFixture(): StatsHighMileageSegments {
  // 3 rows — enough to assert row count + format choices without bloating
  // the test fixture. Includes one NULL `avg_age_years` to exercise the
  // dash-fallback rendering branch.
  return {
    snapshot_date: "2026-01-01",
    items: [
      {
        marke: "VOLVO",
        komercinis_pav: "V70",
        count_high_mileage: 12,
        avg_rida_km: 510_123.7,
        avg_age_years: 18.4,
      },
      {
        marke: "MERCEDES-BENZ",
        komercinis_pav: "E-CLASS",
        count_high_mileage: 9,
        avg_rida_km: 412_500,
        avg_age_years: 14.0,
      },
      {
        marke: "BMW",
        komercinis_pav: "X5",
        count_high_mileage: 4,
        avg_rida_km: 305_750.2,
        avg_age_years: null,
      },
    ],
  }
}

describe("HighMileageSegmentsTable — T12", () => {
  // ---- polish-age-mileage T05 (REQ-4 + REQ-5) ----
  it("hoists the byte-exact title + subtitle constants to module level", () => {
    // The hoist guarantees byte-parity between source and the route-flow
    // assertions (which match the literal strings) — drift trips the test.
    expect(HIGH_MILEAGE_SEGMENTS_TITLE).toBe(
      "Most common high-mileage models (RIDA > 200,000 km)",
    )
    expect(HIGH_MILEAGE_SEGMENTS_SUBTITLE).toBe(
      "Top 20 (make, model) combinations by count among vehicles with mileage over 200,000 km — useful for parts-trader segment identification.",
    )
    // Em-dash sanity-check: U+2014, NOT a hyphen-minus or ASCII `--`.
    expect(HIGH_MILEAGE_SEGMENTS_SUBTITLE).toContain("—")
  })

  it("renders the REQ-4 byte-exact card title", () => {
    const { getByText } = renderWithProviders(<HighMileageSegmentsTable data={makeFixture()} />)

    expect(getByText("Most common high-mileage models (RIDA > 200,000 km)")).toBeInTheDocument()
  })

  it("renders the REQ-5 byte-exact subtitle (em-dash U+2014)", () => {
    const { getByText } = renderWithProviders(<HighMileageSegmentsTable data={makeFixture()} />)

    expect(
      getByText(
        /Top 20 \(make, model\) combinations by count.*parts-trader segment identification\./,
      ),
    ).toBeInTheDocument()
  })

  it("renders one Table row per fixture item", () => {
    const { container } = renderWithProviders(<HighMileageSegmentsTable data={makeFixture()} />)

    // 3 body rows (the header row sits inside `thead`, body rows inside `tbody`).
    const bodyRows = container.querySelectorAll("tbody tr")
    expect(bodyRows).toHaveLength(3)
  })

  it("attaches data-testid='high-mileage-segments-table' to the Card.Root", () => {
    const { container } = renderWithProviders(<HighMileageSegmentsTable data={makeFixture()} />)

    expect(container.querySelector("[data-testid='high-mileage-segments-table']")).not.toBeNull()
  })

  it("renders avg_rida rounded to integer km and avg_age to 1 decimal; NULL avg_age renders as a dash", () => {
    const { container } = renderWithProviders(<HighMileageSegmentsTable data={makeFixture()} />)

    const text = container.textContent ?? ""
    // Round-half-to-even on 510_123.7 yields 510,124; on 305_750.2 yields 305,750.
    expect(text).toContain("510,124")
    expect(text).toContain("412,500")
    expect(text).toContain("305,750")
    // 1-decimal rendering of `avg_age_years`.
    expect(text).toContain("18.4")
    expect(text).toContain("14.0")
    // NULL fallback dash (em-dash, U+2014) for the BMW X5 row.
    expect(text).toContain("—")
  })
})
