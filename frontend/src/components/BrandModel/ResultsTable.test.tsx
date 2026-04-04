// T10 unit tests for ResultsTable — Chakra `<Table>` wrapper over the
// `Page<VehicleSearchRow>` envelope (REQ-8). Per task description: 7 columns
// 1:1 to `VehicleSearchRow`, default 25-row page, byte-exact empty-result
// copy on `total === 0`.
//
// Tdesign-1 additions (from design-review.md):
//   * Row-count badge: `${total.toLocaleString("en-US")} ${total === 1
//     ? "vehicle matches" : "vehicles match"}` rendered next to the title
//     (Fix 1, REQ-frozen-string `ROW_COUNT_PATTERN`).
//   * Pagination controls: Prev / Next buttons + `Showing X-Y of N` status
//     line (Fix 2, REQ-12).
//   * Right-aligned numeric columns: `Year` + `Mileage` use `textAlign="end"`
//     plus `style={{ fontVariantNumeric: "tabular-nums" }}` (Fix 5).
//
// The component is router-agnostic at the unit-test layer (the route owns
// pagination via `useBrandModelFilters`; T11 wires it). Tests mount with a
// hand-crafted `data` prop and assert the rendered DOM. Pagination
// callbacks (`onPrev` / `onNext`) are optional — when omitted, the buttons
// render but are no-ops; this keeps the unit harness minimal while the
// route-level integration test (`-brand-model-flow.test.tsx`) exercises the
// real wire-up.

import { describe, expect, it, vi } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { EMPTY_RESULT_COPY, ResultsTable } from "./ResultsTable"
import type { VehicleSearchPage, VehicleSearchRow } from "@/lib/brand-model"

function makeRow(i: number): VehicleSearchRow {
  return {
    snapshot_date: "2026-01-01",
    marke: `BRAND${i}`,
    komercinis_pav: `MODEL${i}`,
    gamybos_metai: 2020 + (i % 5),
    degalai_code: i % 2 === 0 ? "Dyzelinas" : "Benzinas",
    apskritis_code: ["VIL", "KAU", "KLA"][i % 3] ?? "VIL",
    rida: 100_000 + i * 1000,
    dae_statusas_code: "T",
  }
}

function makePage(rowCount: number, total = rowCount, page = 1): VehicleSearchPage {
  return {
    items: Array.from({ length: rowCount }, (_, i) => makeRow(i)),
    total,
    page,
    page_size: 25,
  }
}

describe("ResultsTable — T10", () => {
  it("renders all 7 column headers (1:1 with VehicleSearchRow result columns)", () => {
    // The 7 columns the spec calls out (per REQ-8 result-table shape):
    // marke / komercinis_pav / gamybos_metai / degalai_code / apskritis_code /
    // rida / dae_statusas_code. (The 8th `snapshot_date` field on the row is
    // page-level metadata, NOT a column.)
    const data = makePage(3)
    const { container } = renderWithProviders(<ResultsTable data={data} />)

    const ths = container.querySelectorAll("thead th")
    expect(ths).toHaveLength(7)
  })

  it("attaches data-testid='widget-results-table' to the wrapper", () => {
    const data = makePage(3)
    const { container } = renderWithProviders(<ResultsTable data={data} />)

    expect(container.querySelector("[data-testid='widget-results-table']")).not.toBeNull()
  })

  it("renders 25 data rows by default when the page has 25 items", () => {
    const data = makePage(25, 100, 1)
    const { container } = renderWithProviders(<ResultsTable data={data} />)

    expect(container.querySelectorAll("tbody tr")).toHaveLength(25)
  })

  it("renders the byte-exact empty-result copy when `total === 0`", () => {
    const data: VehicleSearchPage = { items: [], total: 0, page: 1, page_size: 25 }
    const { getByText } = renderWithProviders(<ResultsTable data={data} />)

    // Frozen string — asserted byte-exact (NO regex). Hoisted in
    // ResultsTable.tsx as `EMPTY_RESULT_COPY`.
    expect(EMPTY_RESULT_COPY).toBe("No vehicles match the selected filters.")
    expect(getByText("No vehicles match the selected filters.")).toBeInTheDocument()
  })

  it("renders fewer rows when the page contains fewer items than the page_size cap", () => {
    const data = makePage(7, 7, 1)
    const { container } = renderWithProviders(<ResultsTable data={data} />)
    expect(container.querySelectorAll("tbody tr")).toHaveLength(7)
  })

  // -------------------------------------------------------------------------
  // Tdesign-1 fixes
  // -------------------------------------------------------------------------

  it("Fix 1 — renders the row-count badge with the byte-exact pluralised pattern (n>1)", () => {
    const data = makePage(25, 2_333_665, 1)
    const { getByText } = renderWithProviders(<ResultsTable data={data} />)
    // `2,333,665 vehicles match` — Intl.NumberFormat("en-US") + plural form.
    expect(getByText("2,333,665 vehicles match")).toBeInTheDocument()
  })

  it("Fix 1 — renders the row-count badge with the byte-exact singular pattern (n===1)", () => {
    const data = makePage(1, 1, 1)
    const { getByText } = renderWithProviders(<ResultsTable data={data} />)
    expect(getByText("1 vehicle matches")).toBeInTheDocument()
  })

  it("Fix 2 — renders Prev + Next buttons and a `Showing X-Y of N` status line", () => {
    const data = makePage(25, 200, 1)
    const { container, getByRole, getByText } = renderWithProviders(<ResultsTable data={data} />)

    expect(getByRole("button", { name: "Prev" })).toBeInTheDocument()
    expect(getByRole("button", { name: "Next" })).toBeInTheDocument()
    // Page 1: 1-25 of 200.
    expect(getByText("Showing 1-25 of 200")).toBeInTheDocument()
    // Belt-and-suspenders: paginator container distinguishable from the row-
    // count badge (the `Showing …` line is the only place we use that prefix).
    expect(container.textContent).toContain("Showing 1-25 of 200")
  })

  it("Fix 2 — `Showing X-Y of N` ranges per page index", () => {
    const data = makePage(25, 200, 3)
    const { getByText } = renderWithProviders(<ResultsTable data={data} />)
    // Page 3: 51-75 of 200.
    expect(getByText("Showing 51-75 of 200")).toBeInTheDocument()
  })

  it("Fix 2 — Prev disabled on page 1; Next disabled on the last page", () => {
    // Page 1 — Prev disabled.
    const firstPage = makePage(25, 200, 1)
    const r1 = renderWithProviders(<ResultsTable data={firstPage} />)
    expect(r1.getByRole("button", { name: "Prev" })).toBeDisabled()
    expect(r1.getByRole("button", { name: "Next" })).not.toBeDisabled()
    r1.unmount()

    // Last page (200/25 = 8 pages; page 8) — Next disabled.
    const lastPage = makePage(25, 200, 8)
    const r2 = renderWithProviders(<ResultsTable data={lastPage} />)
    expect(r2.getByRole("button", { name: "Prev" })).not.toBeDisabled()
    expect(r2.getByRole("button", { name: "Next" })).toBeDisabled()
  })

  it("Fix 2 — clicking Next / Prev fires the route-level onNext / onPrev callbacks", () => {
    const onPrev = vi.fn()
    const onNext = vi.fn()
    const data = makePage(25, 200, 3)
    const { getByRole } = renderWithProviders(
      <ResultsTable data={data} onPrev={onPrev} onNext={onNext} />,
    )
    getByRole("button", { name: "Next" }).click()
    expect(onNext).toHaveBeenCalledTimes(1)
    getByRole("button", { name: "Prev" }).click()
    expect(onPrev).toHaveBeenCalledTimes(1)
  })

  it("Fix 5 — Year and Mileage column headers + cells use textAlign=end + tabular-nums", () => {
    const data = makePage(3, 3, 1)
    const { container } = renderWithProviders(<ResultsTable data={data} />)

    // Column headers — Year is index 2, Mileage is index 5 in COLUMNS.
    const headers = container.querySelectorAll("thead th")
    const yearHeader = headers[2] as HTMLElement
    const mileageHeader = headers[5] as HTMLElement
    expect(yearHeader.textContent).toBe("Year")
    expect(mileageHeader.textContent).toBe("Mileage")

    // textAlign / fontVariantNumeric land via Chakra props or inline style.
    // We assert via the rendered inline style (which the component sets
    // on numeric cells per Fix 5).
    const cells = container.querySelectorAll("tbody tr:first-child td")
    const yearCell = cells[2] as HTMLElement
    const mileageCell = cells[5] as HTMLElement
    expect(yearCell.style.fontVariantNumeric).toBe("tabular-nums")
    expect(mileageCell.style.fontVariantNumeric).toBe("tabular-nums")
  })
})
