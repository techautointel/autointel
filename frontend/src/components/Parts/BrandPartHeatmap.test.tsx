import { screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import type { DemandRow } from "@/lib/parts"
import { renderWithProviders } from "@/test/renderWithProviders"

import { BRAND_PART_HEATMAP_TITLE, BrandPartHeatmap } from "./BrandPartHeatmap"

function row(brand: string, partId: number, partName: string, eligible: number): DemandRow {
  return {
    snapshot_date: "2026-04-01",
    marke: brand,
    komercinis_pav: "MODEL",
    region_code: "VIL",
    part_id: partId,
    code: partName.toLowerCase(),
    name_en: partName,
    eligible_now: eligible,
    projected_3mo: eligible,
    projected_6mo: eligible,
    projected_12mo: eligible,
    mean_age_years: 10,
    mean_mileage_km: 200_000,
    confidence_lower: Math.floor(eligible * 0.85),
    confidence_upper: Math.ceil(eligible * 1.15),
    projected_3mo_lower: null,
    projected_3mo_upper: null,
    projected_6mo_lower: null,
    projected_6mo_upper: null,
    projected_12mo_lower: null,
    projected_12mo_upper: null,
  }
}

describe("BrandPartHeatmap", () => {
  it("renders the frozen title", () => {
    const rows = [row("TOYOTA", 1, "Oil filter", 100)]
    renderWithProviders(<BrandPartHeatmap rows={rows} />)
    expect(screen.getByText(BRAND_PART_HEATMAP_TITLE)).toBeInTheDocument()
  })

  it("renders the matrix when given data", () => {
    const rows = [
      row("TOYOTA", 1, "Oil filter", 100),
      row("VOLKSWAGEN", 1, "Oil filter", 80),
      row("TOYOTA", 2, "Brake pads", 50),
    ]
    renderWithProviders(<BrandPartHeatmap rows={rows} />)
    expect(screen.getByTestId("brand-part-heatmap-grid")).toBeInTheDocument()
    expect(screen.getByText("TOYOTA")).toBeInTheDocument()
    expect(screen.getByText("Oil filter")).toBeInTheDocument()
  })

  it("renders the empty-state when rows are empty", () => {
    renderWithProviders(<BrandPartHeatmap rows={[]} />)
    expect(screen.getByText("No demand data to display.")).toBeInTheDocument()
  })

  it("does not contain hex color literals (theme-token discipline)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "BrandPartHeatmap.tsx"), "utf8")
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })
})
