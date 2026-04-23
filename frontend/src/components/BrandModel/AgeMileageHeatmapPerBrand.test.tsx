// `<AgeMileageHeatmapPerBrand>` test (T11) — lean coverage:
// - Renders 42 cells with aria-label when items present.
// - Empty items → byte-exact D3 empty-state copy.

import { render, screen } from "@testing-library/react"
import { beforeAll, describe, expect, it } from "vitest"

import { CustomProvider } from "@/components/ui/provider"
import type { StatsAgeMileageHeatmapPerBrand } from "@/lib/brand-model"

import { AgeMileageHeatmapPerBrand, EMPTY_COPY } from "./AgeMileageHeatmapPerBrand"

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

const AGE_AXIS = ["<3 yrs", "3-5", "6-10", "11-15", "16-20", ">20", "unknown"]
const MILEAGE_AXIS = ["<50k", "50-100k", "100-200k", "200-300k", "300-500k", ">500k"]

function fixturePayload(): StatsAgeMileageHeatmapPerBrand {
  const items = []
  for (const age of AGE_AXIS) {
    for (const m of MILEAGE_AXIS) {
      items.push({ age_bucket: age, mileage_bucket: m, count: Math.floor(Math.random() * 100) })
    }
  }
  return {
    snapshot_date: "2026-01-01",
    brand: "BMW",
    items,
  }
}

describe("<AgeMileageHeatmapPerBrand>", () => {
  it("renders 42 cells with aria-labels", () => {
    const data = fixturePayload()
    const { container } = render(
      <CustomProvider>
        <AgeMileageHeatmapPerBrand data={data} />
      </CustomProvider>,
    )
    const cells = container.querySelectorAll("[aria-label*='vehicles']")
    expect(cells.length).toBe(42)
  })

  it("renders the byte-exact empty-state copy when items=[]", () => {
    const data: StatsAgeMileageHeatmapPerBrand = {
      snapshot_date: "2026-01-01",
      brand: null,
      items: [],
    }
    render(
      <CustomProvider>
        <AgeMileageHeatmapPerBrand data={data} />
      </CustomProvider>,
    )
    expect(screen.getByText(EMPTY_COPY)).toBeDefined()
  })
})
