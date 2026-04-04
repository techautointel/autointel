// T08 unit tests for TotalCo2Card — indicator card (NOT a Recharts chart).
//
// Per spec REQ-6 + REQ-10 frozen UI strings:
// - byte-exact title: `Total fleet CO₂ proxy`
// - value rendered as `{total_co2_tonnes_per_km.toFixed(2)} t/km`
// - byte-exact disclaimer (single line) and coverage subtext
//
// The 3 frozen strings live as module-level `const`s exported from
// `TotalCo2Card.tsx`; the test imports them by name and asserts byte-exact
// to catch any drift at gate-time.

import { describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { COVERAGE_FMT, DISCLAIMER, TITLE, TotalCo2Card } from "./TotalCo2Card"
import type { StatsCo2Total } from "@/lib/dashboard"

function makeFixture(overrides: Partial<StatsCo2Total> = {}): StatsCo2Total {
  return {
    snapshot_date: "2026-01-01",
    total_co2_g_per_km: 312_456_789,
    total_co2_tonnes_per_km: 312.46,
    active_vehicle_count: 1234567,
    covered_vehicle_count: 987654,
    ...overrides,
  }
}

describe("TotalCo2Card — T08", () => {
  it("renders the byte-exact title and value", () => {
    const { getByText } = renderWithProviders(<TotalCo2Card data={makeFixture()} />)

    expect(getByText(TITLE)).toBeInTheDocument()
    expect(TITLE).toBe("Total fleet CO₂ proxy")
    expect(getByText("312.46 t/km")).toBeInTheDocument()
  })

  it("formats the value with two decimal places (toFixed(2)) — 0.5 -> 0.50", () => {
    const { getByText } = renderWithProviders(
      <TotalCo2Card data={makeFixture({ total_co2_tonnes_per_km: 0.5 })} />,
    )

    expect(getByText("0.50 t/km")).toBeInTheDocument()
  })

  it("renders the byte-exact disclaimer string", () => {
    const { getByText } = renderWithProviders(<TotalCo2Card data={makeFixture()} />)

    // Byte-exact spec assertion (Frozen UI strings):
    expect(DISCLAIMER).toBe(
      "Per-km proxy only — sum of catalogue CO₂ across active vehicles. Not actual emitted CO₂; we do not have annual mileage data.",
    )
    expect(getByText(DISCLAIMER)).toBeInTheDocument()
  })

  it("renders the byte-exact coverage subtext (numbers locale-formatted en-US)", () => {
    const { getByText } = renderWithProviders(<TotalCo2Card data={makeFixture()} />)

    // COVERAGE_FMT(987654, 1234567) -> "Based on 987,654 of 1,234,567 active vehicles with catalogue CO₂."
    const expected = COVERAGE_FMT(987654, 1234567)
    expect(expected).toBe("Based on 987,654 of 1,234,567 active vehicles with catalogue CO₂.")
    expect(getByText(expected)).toBeInTheDocument()
  })

  it("attaches data-testid='card-total-co2' to the Card.Root", () => {
    const { container } = renderWithProviders(<TotalCo2Card data={makeFixture()} />)

    expect(container.querySelector("[data-testid='card-total-co2']")).not.toBeNull()
  })
})
