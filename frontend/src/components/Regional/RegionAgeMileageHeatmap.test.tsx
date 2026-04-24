// T09 unit test — `<RegionAgeMileageHeatmap>` (REQ-1 widget side).

import { describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { RegionAgeMileageHeatmap, REGION_AGE_MILEAGE_TITLE } from "./RegionAgeMileageHeatmap"
import type { StatsRegionAgeMileage } from "@/lib/regional"

const sampleData: StatsRegionAgeMileage = {
  snapshot_date: "2026-01-01",
  region_code: "VIL",
  granularity: "county",
  items: [
    { age_bucket: "<3 yrs", mileage_bucket: "<50k", count: 5 },
    { age_bucket: "6-10", mileage_bucket: "100-200k", count: 12 },
    { age_bucket: ">20", mileage_bucket: "Unknown", count: 1 },
  ],
}

describe("RegionAgeMileageHeatmap — T09", () => {
  it("renders the byte-exact title 'Age × mileage'", () => {
    const { getByText } = renderWithProviders(<RegionAgeMileageHeatmap data={sampleData} />)
    expect(getByText("Age × mileage")).toBeInTheDocument()
    expect(REGION_AGE_MILEAGE_TITLE).toBe("Age × mileage")
  })

  it("renders a Chakra Grid with the 7×7 matrix (7 age rows × 7 mileage cols incl. Unknown)", () => {
    const { getByTestId, container } = renderWithProviders(
      <RegionAgeMileageHeatmap data={sampleData} />,
    )
    expect(getByTestId("widget-region-age-mileage-heatmap")).toBeInTheDocument()
    expect(getByTestId("region-age-mileage-grid")).toBeInTheDocument()
    // 7 age buckets × 7 mileage labels = 49 data cells, plus a header
    // row of 7 + 1 corner = 57 children. The component generates per-cell
    // aria-label="{age}, {mileage}: {count}" — count those.
    const dataCells = container.querySelectorAll('[aria-label*=":"]')
    expect(dataCells.length).toBe(49)
  })
})
