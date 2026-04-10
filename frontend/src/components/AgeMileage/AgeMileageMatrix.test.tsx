// T13 unit tests for AgeMileageMatrix — Chakra-Grid heatmap of the
// 7 age buckets × 6 non-Unknown mileage buckets = 42 cells (REQ-4).
//
// jsdom does NOT compute reliable CSS colors so we cannot assert the
// actual rendered fill; the component encodes its single-hue ramp tier as
// a bucketed integer 0..4 in `data-color-tier` and we assert against that
// instead.
import { describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { AgeMileageMatrix } from "./AgeMileageMatrix"
import type { StatsAgeMileageMatrix } from "@/lib/dashboard"

const AGE_BUCKETS_ORDER = [
  "<3 yrs",
  "3-5",
  "6-10",
  "11-15",
  "16-20",
  ">20",
  "unknown",
] as const

const MILEAGE_BUCKETS_VISIBLE = [
  "<50k",
  "50-100k",
  "100-200k",
  "200-300k",
  "300-500k",
  ">500k",
] as const

function makeFixture(maxCellAge = "16-20", maxCellMileage = "200-300k"): StatsAgeMileageMatrix {
  // Build the full 7×7 wire shape (backend always emits the Unknown mileage
  // column too — the component drops it visually). One cell carries the
  // peak count so we can assert tier saturation.
  const items: StatsAgeMileageMatrix["items"] = []
  for (const age of AGE_BUCKETS_ORDER) {
    for (const mileage of [...MILEAGE_BUCKETS_VISIBLE, "Unknown"] as const) {
      const isPeak = age === maxCellAge && mileage === maxCellMileage
      items.push({
        age_bucket: age,
        mileage_bucket: mileage,
        count: isPeak ? 9999 : 1,
      })
    }
  }
  return { snapshot_date: "2026-01-01", items }
}

describe("AgeMileageMatrix — T13", () => {
  it("renders a Grid with data-testid='age-mileage-matrix' as root", () => {
    const { container } = renderWithProviders(<AgeMileageMatrix data={makeFixture()} />)

    const root = container.querySelector("[data-testid='age-mileage-matrix']")
    expect(root).not.toBeNull()
  })

  it("renders exactly 42 cells with both data-age-bucket and data-mileage-bucket", () => {
    const { container } = renderWithProviders(<AgeMileageMatrix data={makeFixture()} />)

    const cells = container.querySelectorAll("[data-age-bucket]")
    expect(cells.length).toBe(42)
    cells.forEach((cell) => {
      expect(cell.getAttribute("data-age-bucket")).not.toBeNull()
      expect(cell.getAttribute("data-mileage-bucket")).not.toBeNull()
    })
  })

  it("covers the Cartesian product of 7 age × 6 mileage buckets exactly once", () => {
    const { container } = renderWithProviders(<AgeMileageMatrix data={makeFixture()} />)

    const pairs = new Set<string>()
    container.querySelectorAll("[data-age-bucket]").forEach((cell) => {
      pairs.add(
        `${cell.getAttribute("data-age-bucket")}|${cell.getAttribute("data-mileage-bucket")}`,
      )
    })

    const expected = new Set<string>()
    for (const age of AGE_BUCKETS_ORDER) {
      for (const mileage of MILEAGE_BUCKETS_VISIBLE) {
        expected.add(`${age}|${mileage}`)
      }
    }

    expect(pairs).toEqual(expected)
  })

  it("renders 7 distinct age-bucket values and 6 distinct mileage-bucket values", () => {
    const { container } = renderWithProviders(<AgeMileageMatrix data={makeFixture()} />)

    const ageSet = new Set<string>()
    const mileageSet = new Set<string>()
    container.querySelectorAll("[data-age-bucket]").forEach((cell) => {
      ageSet.add(cell.getAttribute("data-age-bucket")!)
      mileageSet.add(cell.getAttribute("data-mileage-bucket")!)
    })

    expect(ageSet.size).toBe(7)
    expect(mileageSet.size).toBe(6)
  })

  it("encodes the highest-count cell with the most-saturated data-color-tier", () => {
    const { container } = renderWithProviders(
      <AgeMileageMatrix data={makeFixture("11-15", "100-200k")} />,
    )

    const peak = container.querySelector(
      "[data-age-bucket='11-15'][data-mileage-bucket='100-200k']",
    )
    expect(peak).not.toBeNull()
    const tier = peak!.getAttribute("data-color-tier")
    expect(tier).not.toBeNull()
    const tierInt = Number(tier)

    // Compare against every other cell — none should exceed the peak's tier.
    container.querySelectorAll("[data-age-bucket]").forEach((cell) => {
      const otherTier = Number(cell.getAttribute("data-color-tier"))
      expect(otherTier).toBeLessThanOrEqual(tierInt)
    })

    // Single-hue ramp into N=5 tiers (0..4); the peak must be the top tier.
    expect(tierInt).toBe(4)
  })
})
