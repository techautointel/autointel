// `<BrandFuelMixOverTimeArea>` test (T15) — lean coverage.

import { render, screen } from "@testing-library/react"
import { beforeAll, describe, expect, it } from "vitest"

import { CustomProvider } from "@/components/ui/provider"
import type { StatsBrandFuelMixOverTime } from "@/lib/brand-model"

import { BrandFuelMixOverTimeArea, EMPTY_COPY } from "./BrandFuelMixOverTimeArea"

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

describe("<BrandFuelMixOverTimeArea>", () => {
  it("renders the chart card when items present", () => {
    const data: StatsBrandFuelMixOverTime = {
      snapshot_date: "2026-01-01",
      brand: "BMW",
      items: [
        { year: 2020, fuel_category: "diesel", share: 0.6, count: 60 },
        { year: 2020, fuel_category: "petrol", share: 0.4, count: 40 },
      ],
    }
    render(
      <CustomProvider>
        <BrandFuelMixOverTimeArea data={data} />
      </CustomProvider>,
    )
    expect(screen.getByLabelText("Brand fuel mix over time")).toBeDefined()
  })

  it("renders empty-state copy when items=[]", () => {
    const data: StatsBrandFuelMixOverTime = {
      snapshot_date: "2026-01-01",
      brand: null,
      items: [],
    }
    render(
      <CustomProvider>
        <BrandFuelMixOverTimeArea data={data} />
      </CustomProvider>,
    )
    expect(screen.getByText(EMPTY_COPY)).toBeDefined()
  })
})
