// `<CountyByTopModelsMatrix>` test (T13) — lean coverage.

import { render, screen } from "@testing-library/react"
import { beforeAll, describe, expect, it } from "vitest"

import { CustomProvider } from "@/components/ui/provider"
import type { StatsCountyByTopModels } from "@/lib/brand-model"

import { CountyByTopModelsMatrix, EMPTY_COPY } from "./CountyByTopModelsMatrix"

beforeAll(() => {
  if (typeof window !== "undefined" && typeof window.matchMedia !== "function") {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: (query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }),
    })
  }
})

describe("<CountyByTopModelsMatrix>", () => {
  it("renders cell aria-labels for populated items", () => {
    const data: StatsCountyByTopModels = {
      snapshot_date: "2026-01-01",
      items: [
        { marke: "BMW", komercinis_pav: "X5", apskritis_code: "VIL", count: 50 },
        { marke: "BMW", komercinis_pav: "X5", apskritis_code: "KAU", count: 30 },
      ],
    }
    const { container } = render(
      <CustomProvider>
        <CountyByTopModelsMatrix data={data} />
      </CustomProvider>,
    )
    const cells = container.querySelectorAll("[aria-label*='vehicles']")
    expect(cells.length).toBeGreaterThanOrEqual(2)
  })

  it("renders the byte-exact empty-state copy when items=[]", () => {
    const data: StatsCountyByTopModels = { snapshot_date: "2026-01-01", items: [] }
    render(
      <CustomProvider>
        <CountyByTopModelsMatrix data={data} />
      </CustomProvider>,
    )
    expect(screen.getByText(EMPTY_COPY)).toBeDefined()
  })
})
