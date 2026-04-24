import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import type { DemandSummaryResponse } from "@/lib/parts"
import { renderWithProviders } from "@/test/renderWithProviders"

import {
  KPI_LABEL_TOP_PART,
  KPI_LABEL_TOP_REGION,
  KPI_LABEL_TOTAL_FLEET,
  KPI_LABEL_VEHICLES_OVERDUE,
  PartsKpiTiles,
} from "./PartsKpiTiles"

const fixture: DemandSummaryResponse = {
  snapshot_date: "2026-04-01",
  total_fleet_count: 2_400_000,
  total_vehicles_overdue: 120_000,
  top_part: { part_id: 1, code: "oil_filter", name_en: "Oil filter", count: 500_000 },
  top_region: { region_code: "VIL", region_name: "Vilnius", count: 80_000 },
}

describe("PartsKpiTiles", () => {
  it("renders 4 tiles with byte-exact frozen labels", () => {
    renderWithProviders(<PartsKpiTiles summary={fixture} />)
    expect(screen.getByText(KPI_LABEL_TOTAL_FLEET)).toBeInTheDocument()
    expect(screen.getByText(KPI_LABEL_VEHICLES_OVERDUE)).toBeInTheDocument()
    expect(screen.getByText(KPI_LABEL_TOP_PART)).toBeInTheDocument()
    expect(screen.getByText(KPI_LABEL_TOP_REGION)).toBeInTheDocument()
  })

  it("formats numeric KPI values via Intl.NumberFormat with tabular-nums", () => {
    renderWithProviders(<PartsKpiTiles summary={fixture} />)
    const fleetTile = screen.getByTestId("kpi-total-fleet")
    expect(fleetTile.textContent).toContain("2,400,000")

    // Locate the numeric value element + verify tabular-nums style.
    const fleetValueEl = Array.from(fleetTile.querySelectorAll("*")).find(
      (el) => el.textContent === "2,400,000",
    )
    expect(fleetValueEl).toBeDefined()
    expect((fleetValueEl as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")
  })

  it("falls back to em-dash when top_part is null", () => {
    const empty: DemandSummaryResponse = {
      ...fixture,
      total_fleet_count: 0,
      total_vehicles_overdue: 0,
      top_part: null,
      top_region: null,
    }
    renderWithProviders(<PartsKpiTiles summary={empty} />)
    const topPartTile = screen.getByTestId("kpi-top-part")
    expect(topPartTile.textContent).toContain("—")
  })

  it("does not contain hex color literals (theme-token discipline)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "PartsKpiTiles.tsx"), "utf8")
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })

  // Bind the bare-import linter — render() is exported for vitest-typing
  // smoke imports to keep knip from flagging.
  it("imports render", () => {
    expect(typeof render).toBe("function")
  })
})
