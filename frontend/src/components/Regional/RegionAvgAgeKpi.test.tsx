// T13 unit test — `<RegionAvgAgeKpi>` (REQ-5 widget side).

import { describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { RegionAvgAgeKpi, REGION_AVG_AGE_LABEL } from "./RegionAvgAgeKpi"
import type { StatsRegionAvgAge } from "@/lib/regional"

describe("RegionAvgAgeKpi — T13", () => {
  it("renders the byte-exact label 'Average vehicle age (years)' + the formatted value", () => {
    const data: StatsRegionAvgAge = {
      snapshot_date: "2026-01-01",
      region_code: "VIL",
      region_name: "Vilnius",
      granularity: "county",
      avg_age_years: 8.4,
      count: 1234,
    }
    const { getByText, getByTestId } = renderWithProviders(<RegionAvgAgeKpi data={data} />)

    expect(getByText("Average vehicle age (years)")).toBeInTheDocument()
    expect(REGION_AVG_AGE_LABEL).toBe("Average vehicle age (years)")
    expect(getByTestId("region-avg-age-value").textContent).toBe("8.4")
    // Sample-size caption uses Intl.NumberFormat("en-US") for thousands.
    expect(getByText("1,234 vehicles")).toBeInTheDocument()
  })

  it("renders an em-dash placeholder when avg_age_years is null", () => {
    const data: StatsRegionAvgAge = {
      snapshot_date: "2026-01-01",
      region_code: "VIL",
      region_name: "Vilnius",
      granularity: "county",
      avg_age_years: null,
      count: 0,
    }
    const { getByTestId } = renderWithProviders(<RegionAvgAgeKpi data={data} />)
    expect(getByTestId("region-avg-age-value").textContent).toBe("—")
  })
})
