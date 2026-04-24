import { screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import type { DemandRow } from "@/lib/parts"
import { renderWithProviders } from "@/test/renderWithProviders"

import { TOP15_BAR_TITLE, TOP15_BAR_TOOLTIP_NOTE, Top15PartsBarChart } from "./Top15PartsBarChart"

function makeRow(part_id: number, name_en: string, eligible: number): DemandRow {
  return {
    snapshot_date: "2026-04-01",
    marke: "TOYOTA",
    komercinis_pav: "COROLLA",
    region_code: "VIL",
    part_id,
    code: name_en.toLowerCase().replace(/\s/g, "_"),
    name_en,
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

describe("Top15PartsBarChart", () => {
  it("renders the frozen title + tooltip note", () => {
    const rows = [makeRow(1, "Oil filter", 50)]
    renderWithProviders(<Top15PartsBarChart rows={rows} window="3mo" />)
    expect(screen.getByText(TOP15_BAR_TITLE)).toBeInTheDocument()
    expect(screen.getByText(TOP15_BAR_TOOLTIP_NOTE)).toBeInTheDocument()
  })

  it("renders without throwing when rows are empty", () => {
    renderWithProviders(<Top15PartsBarChart rows={[]} window="3mo" />)
    expect(screen.getByTestId("widget-top15-parts")).toBeInTheDocument()
  })

  it("does not contain hex color literals (theme-token discipline)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "Top15PartsBarChart.tsx"), "utf8")
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })
})
