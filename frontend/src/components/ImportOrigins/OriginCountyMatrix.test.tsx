// T12 unit tests for OriginCountyMatrix — Chakra-Grid heatmap of the
// top-10 origins x ≤10 counties = up to 100 cells (REQ-3).
//
// Mirrors the test discipline established by `AgeMileage/AgeMileageMatrix`:
// jsdom does NOT compute reliable CSS colors so we cannot assert the
// actual rendered fill; the component encodes its single-hue ramp tier as
// a bucketed integer 0..4 in `data-color-tier` and we assert against that
// instead. Cells absent from `items` (REQ-3 zero-omission) must render
// with `0` (defensive zero-fill).

import { describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { OriginCountyMatrix } from "./OriginCountyMatrix"
import type { StatsOriginByCounty } from "@/lib/importOrigins"

const TOP_ORIGINS = ["DEU", "USA", "JPN", "GBR", "FRA", "ITA", "POL", "SWE", "NLD", "ESP"] as const

const COUNTIES = [
  { apskritis_code: "10", apskritis_description_en: "Vilnius" },
  { apskritis_code: "20", apskritis_description_en: "Alytus" },
  { apskritis_code: "30", apskritis_description_en: "Kaunas" },
  { apskritis_code: "40", apskritis_description_en: "Klaipeda" },
  { apskritis_code: "50", apskritis_description_en: "Marijampole" },
  { apskritis_code: "60", apskritis_description_en: "Panevezys" },
  { apskritis_code: "70", apskritis_description_en: "Siauliai" },
  { apskritis_code: "80", apskritis_description_en: "Taurage" },
  { apskritis_code: "90", apskritis_description_en: "Telsiai" },
  { apskritis_code: "91", apskritis_description_en: "Utena" },
] as const

function makeFullFixture(): StatsOriginByCounty {
  // 10 counties × 10 origins = 100 non-zero cells; one cell is the peak.
  const items: StatsOriginByCounty["items"] = []
  for (const county of COUNTIES) {
    for (const origin of TOP_ORIGINS) {
      const isPeak = county.apskritis_code === "10" && origin === "DEU"
      items.push({
        apskritis_code: county.apskritis_code,
        kilmes_salis_code: origin,
        count: isPeak ? 9999 : 1,
      })
    }
  }
  return {
    snapshot_date: "2026-01-01",
    top_origins: [...TOP_ORIGINS],
    counties: [...COUNTIES],
    items,
  }
}

function makeSparseFixture(): StatsOriginByCounty {
  // Omit a deterministic subset of (county, origin) tuples so the
  // defensive zero-fill is exercised. We keep DEU x Vilnius as the peak.
  const items: StatsOriginByCounty["items"] = [
    { apskritis_code: "10", kilmes_salis_code: "DEU", count: 9999 },
    { apskritis_code: "20", kilmes_salis_code: "USA", count: 5 },
    { apskritis_code: "30", kilmes_salis_code: "JPN", count: 3 },
  ]
  return {
    snapshot_date: "2026-01-01",
    top_origins: [...TOP_ORIGINS],
    counties: [...COUNTIES],
    items,
  }
}

describe("OriginCountyMatrix — T12", () => {
  it("renders a Grid with data-testid='origin-county-matrix' as root", () => {
    const { container } = renderWithProviders(<OriginCountyMatrix data={makeFullFixture()} />)

    const root = container.querySelector("[data-testid='origin-county-matrix']")
    expect(root).not.toBeNull()
  })

  it("renders exactly 100 data cells (10 counties x 10 origins)", () => {
    const { container } = renderWithProviders(<OriginCountyMatrix data={makeFullFixture()} />)

    const cells = container.querySelectorAll("[data-county-code][data-origin-code]")
    expect(cells.length).toBe(100)
  })

  it("queries each cell by data-testid={`cell-${countyCode}-${originCode}`}", () => {
    const { container } = renderWithProviders(<OriginCountyMatrix data={makeFullFixture()} />)

    for (const county of COUNTIES) {
      for (const origin of TOP_ORIGINS) {
        const cell = container.querySelector(
          `[data-testid='cell-${county.apskritis_code}-${origin}']`,
        )
        expect(cell, `cell-${county.apskritis_code}-${origin} missing`).not.toBeNull()
      }
    }
  })

  it("covers the Cartesian product exactly once with both county+origin attrs", () => {
    const { container } = renderWithProviders(<OriginCountyMatrix data={makeFullFixture()} />)

    const pairs = new Set<string>()
    container.querySelectorAll("[data-county-code][data-origin-code]").forEach((cell) => {
      pairs.add(`${cell.getAttribute("data-county-code")}|${cell.getAttribute("data-origin-code")}`)
    })

    const expected = new Set<string>()
    for (const county of COUNTIES) {
      for (const origin of TOP_ORIGINS) {
        expected.add(`${county.apskritis_code}|${origin}`)
      }
    }

    expect(pairs).toEqual(expected)
  })

  it("encodes the highest-count cell with the most-saturated data-color-tier", () => {
    const { container } = renderWithProviders(<OriginCountyMatrix data={makeFullFixture()} />)

    const peak = container.querySelector("[data-testid='cell-10-DEU']")
    expect(peak).not.toBeNull()
    const tierInt = Number(peak!.getAttribute("data-color-tier"))

    container.querySelectorAll("[data-county-code][data-origin-code]").forEach((cell) => {
      const otherTier = Number(cell.getAttribute("data-color-tier"))
      expect(otherTier).toBeLessThanOrEqual(tierInt)
    })

    expect(tierInt).toBe(4)
  })

  it("renders absent (county, origin) tuples as 0 (REQ-3 zero-omission)", () => {
    const { container } = renderWithProviders(<OriginCountyMatrix data={makeSparseFixture()} />)

    // Pick a few cells that were definitely not in `items` and assert they
    // render literal `0` text content.
    const omitted: Array<[string, string]> = [
      ["10", "USA"],
      ["20", "DEU"],
      ["91", "ESP"],
      ["80", "SWE"],
    ]

    for (const [county, origin] of omitted) {
      const cell = container.querySelector(`[data-testid='cell-${county}-${origin}']`)
      expect(cell, `cell-${county}-${origin} missing`).not.toBeNull()
      expect(cell!.textContent).toBe("0")
      // And tier must collapse to the lowest bucket.
      expect(Number(cell!.getAttribute("data-color-tier"))).toBe(0)
    }

    // The 100-cell shape is preserved even when items is sparse.
    const cells = container.querySelectorAll("[data-county-code][data-origin-code]")
    expect(cells.length).toBe(100)
  })
})
