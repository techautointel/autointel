// `<AvgMileageByRegYearLine>` test (T14) — lean coverage.

import { render, screen } from "@testing-library/react"
import { beforeAll, describe, expect, it } from "vitest"

import { CustomProvider } from "@/components/ui/provider"
import type { StatsAvgMileageByRegYear } from "@/lib/brand-model"

import { AvgMileageByRegYearLine, EMPTY_COPY } from "./AvgMileageByRegYearLine"

beforeAll(() => {
  if (typeof window !== "undefined" && typeof window.matchMedia !== "function") {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: () => ({
        matches: false,
        media: "",
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }),
    })
  }
  if (typeof globalThis.ResizeObserver === "undefined") {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as never
  }
})

describe("<AvgMileageByRegYearLine>", () => {
  it("renders chart container when items present", () => {
    const data: StatsAvgMileageByRegYear = {
      snapshot_date: "2026-01-01",
      items: [
        { reg_year: 2020, avg_rida_km: 40000, count_with_rida: 10 },
        { reg_year: 2021, avg_rida_km: 30000, count_with_rida: 12 },
      ],
    }
    render(
      <CustomProvider>
        <AvgMileageByRegYearLine data={data} />
      </CustomProvider>,
    )
    expect(screen.getByLabelText("Average mileage by registration year")).toBeDefined()
  })

  it("renders empty-state copy when items=[]", () => {
    const data: StatsAvgMileageByRegYear = { snapshot_date: "2026-01-01", items: [] }
    render(
      <CustomProvider>
        <AvgMileageByRegYearLine data={data} />
      </CustomProvider>,
    )
    expect(screen.getByText(EMPTY_COPY)).toBeDefined()
  })
})
