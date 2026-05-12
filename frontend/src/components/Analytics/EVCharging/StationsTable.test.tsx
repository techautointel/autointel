// T14: regression tests for `StationsTable` (REQ-13).
//
// Composition contract:
//   - Section heading `"Stations"` byte-exact from `strings.ts`.
//   - 7 column headers byte-exact from `strings.ts` (Operator · Station ·
//     Municipality · County · Connectors · Max Power · Status).
//   - Numeric cells (`Connectors`, `Max Power`) carry inline
//     `style={{ fontVariantNumeric: "tabular-nums" }}`.
//   - Clicking a row fires `onStationSelect(stationId)` callback.
//   - `<ActiveFilterChips>` row renders ABOVE the table when filters are set.
//
// The component takes `stations` + `onStationSelect` + `filterSpec` +
// `onRemoveFilter` + `onClearAllFilters` + `onOpenFilters` as props. The
// parent (EVChargingPanel) owns the URL ↔ spec sync and feeds the
// resolved StationSummary list (already fetched via
// `useQuery(evStationsQueryOptions(spec))`) into the table.

import { fireEvent, screen, within } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

import type { StationSummary } from "@/lib/evCharging"
import { renderWithProviders } from "@/test/renderWithProviders"

import {
  COLUMN_CONNECTORS,
  COLUMN_COUNTY,
  COLUMN_MAX_POWER,
  COLUMN_MUNICIPALITY,
  COLUMN_OPERATOR,
  COLUMN_STATION,
  COLUMN_STATUS,
  SECTION_STATIONS,
} from "./strings"
import { StationsTable } from "./StationsTable"
import type { EvFilterSpec } from "./EvFilterModal"

const stationsFixture: StationSummary[] = [
  {
    id: 1,
    site_id: "site-a",
    operator_name: "Ignitis ON",
    address: "Gedimino pr. 1",
    municipality: "Vilnius",
    county: "Vilnius",
    latitude: 54.687,
    longitude: 25.279,
    connector_count: 4,
    available_count: 2,
    latest_status_observed_at: "2026-05-12T10:00:00Z",
  },
  {
    id: 2,
    site_id: "site-b",
    operator_name: "ELMO",
    address: "Laisvės al. 5",
    municipality: "Kaunas",
    county: "Kaunas",
    latitude: 54.898,
    longitude: 23.904,
    connector_count: 2,
    available_count: 0,
    latest_status_observed_at: "2026-05-12T09:30:00Z",
  },
  {
    id: 3,
    site_id: "site-c",
    operator_name: "Eurowag",
    address: "Klaipėdos g. 7",
    municipality: "Klaipėda",
    county: "Klaipėda",
    latitude: 55.703,
    longitude: 21.144,
    connector_count: 6,
    available_count: 1,
    latest_status_observed_at: null,
  },
]

function renderTable(
  overrides: Partial<{
    stations: StationSummary[]
    filterSpec: EvFilterSpec
    onStationSelect: (id: number) => void
    onRemoveFilter: (dim: string) => void
    onClearAllFilters: () => void
    onOpenFilters: () => void
  }> = {},
) {
  const onStationSelect = overrides.onStationSelect ?? vi.fn<(id: number) => void>()
  const onRemoveFilter = overrides.onRemoveFilter ?? vi.fn<(dim: string) => void>()
  const onClearAllFilters = overrides.onClearAllFilters ?? vi.fn<() => void>()
  const onOpenFilters = overrides.onOpenFilters ?? vi.fn<() => void>()
  const result = renderWithProviders(
    <StationsTable
      stations={overrides.stations ?? stationsFixture}
      filterSpec={overrides.filterSpec ?? {}}
      onStationSelect={onStationSelect}
      onRemoveFilter={onRemoveFilter}
      onClearAllFilters={onClearAllFilters}
      onOpenFilters={onOpenFilters}
    />,
  )
  return { ...result, onStationSelect, onRemoveFilter, onClearAllFilters, onOpenFilters }
}

// --- 1. 7 column headers byte-exact ---------------------------------------

describe("StationsTable — 7 column headers byte-exact (REQ-13)", () => {
  it("renders all 7 column headers from strings.ts in spec order", () => {
    renderTable()

    const table = screen.getByTestId("ev-stations-table")
    const headers = within(table).getAllByRole("columnheader")
    const headerTexts = headers.map((h) => h.textContent?.trim() ?? "")

    expect(headerTexts).toEqual([
      COLUMN_OPERATOR,
      COLUMN_STATION,
      COLUMN_MUNICIPALITY,
      COLUMN_COUNTY,
      COLUMN_CONNECTORS,
      COLUMN_MAX_POWER,
      COLUMN_STATUS,
    ])
  })

  it("frozen column labels are the exact strings from the spec § Frozen UI strings", () => {
    expect(COLUMN_OPERATOR).toBe("Operator")
    expect(COLUMN_STATION).toBe("Station")
    expect(COLUMN_MUNICIPALITY).toBe("Municipality")
    expect(COLUMN_COUNTY).toBe("County")
    expect(COLUMN_CONNECTORS).toBe("Connectors")
    expect(COLUMN_MAX_POWER).toBe("Max Power")
    expect(COLUMN_STATUS).toBe("Status")
  })

  it("renders the section heading 'Stations' byte-exact from strings.ts", () => {
    renderTable()
    expect(screen.getByRole("heading", { name: SECTION_STATIONS })).toBeInTheDocument()
    expect(SECTION_STATIONS).toBe("Stations")
  })
})

// --- 2. Numeric cells carry tabular-nums ----------------------------------

describe("StationsTable — numeric cells carry tabular-nums (CLAUDE.md rule b)", () => {
  it("the Connectors cell carries inline style fontVariantNumeric=tabular-nums", () => {
    renderTable()

    const connectorsCell = screen.getByTestId("ev-stations-cell-connectors-1")
    expect((connectorsCell as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")
  })

  it("the Max Power cell carries inline style fontVariantNumeric=tabular-nums", () => {
    renderTable()

    const maxPowerCell = screen.getByTestId("ev-stations-cell-max-power-1")
    expect((maxPowerCell as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")
  })
})

// --- 3. Clicking a row fires onStationSelect ------------------------------

describe("StationsTable — row click fires onStationSelect(stationId)", () => {
  it("clicking a row fires onStationSelect with the station id", () => {
    const onStationSelect = vi.fn<(id: number) => void>()
    renderTable({ onStationSelect })

    const row = screen.getByTestId("ev-stations-row-2")
    fireEvent.click(row)

    expect(onStationSelect).toHaveBeenCalledTimes(1)
    expect(onStationSelect).toHaveBeenCalledWith(2)
  })

  it("each row is associated with its stationId via data-station-id attribute", () => {
    renderTable()

    for (const station of stationsFixture) {
      const row = screen.getByTestId(`ev-stations-row-${station.id}`)
      expect(row).toHaveAttribute("data-station-id", String(station.id))
    }
  })
})

// --- 4. ActiveFilterChips renders above the table when filters are set ----

describe("StationsTable — ActiveFilterChips renders above the table when filters are set", () => {
  it("does NOT render the chips strip when filterSpec is empty", () => {
    renderTable({ filterSpec: {} })
    // No chips container expected on an empty spec.
    expect(screen.queryByTestId("ev-active-filter-chips")).toBeNull()
  })

  it("renders the chips strip ABOVE the table when at least one filter is set", () => {
    renderTable({
      filterSpec: { operator: { in: ["Ignitis ON"] } },
    })

    const chips = screen.getByTestId("ev-active-filter-chips")
    const table = screen.getByTestId("ev-stations-table")

    // Chips strip is in the document AND appears before the table in DOM order.
    expect(chips).toBeInTheDocument()
    expect(table).toBeInTheDocument()

    // `compareDocumentPosition` returns DOCUMENT_POSITION_FOLLOWING (4)
    // when `chips` comes BEFORE `table` in tree order. We assert chips
    // precedes table.
    const relation = chips.compareDocumentPosition(table)
    expect(relation & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it("the chips strip renders one chip per active dimension", () => {
    renderTable({
      filterSpec: {
        operator: { in: ["Ignitis ON", "ELMO"] },
        connector_type: { in: ["Type 2"] },
        current_type: { eq: "AC" },
      },
    })

    const chips = screen.getByTestId("ev-active-filter-chips")
    expect(within(chips).getByText(/Operator:/)).toBeInTheDocument()
    expect(within(chips).getByText(/Connector Type:/)).toBeInTheDocument()
    expect(within(chips).getByText(/Current Type:/)).toBeInTheDocument()
  })

  it("Clear all on the chips strip fires onClearAllFilters", () => {
    const onClearAllFilters = vi.fn<() => void>()
    renderTable({
      filterSpec: { operator: { in: ["Ignitis ON"] } },
      onClearAllFilters,
    })

    fireEvent.click(screen.getByRole("button", { name: /^clear all$/i }))
    expect(onClearAllFilters).toHaveBeenCalledTimes(1)
  })
})

// --- 5. Filters button opens the modal -----------------------------------

describe("StationsTable — Filters button fires onOpenFilters", () => {
  it("clicking the Filters button fires onOpenFilters", () => {
    const onOpenFilters = vi.fn<() => void>()
    renderTable({ onOpenFilters })

    fireEvent.click(screen.getByRole("button", { name: /^filters$/i }))
    expect(onOpenFilters).toHaveBeenCalledTimes(1)
  })
})

// --- 6. Tdesign-1 Fix 4 — banner when all visible rows have null fields --

describe("StationsTable — unpopulated-banner (Tdesign-1 Fix 4)", () => {
  const unpopulatedStations: StationSummary[] = [
    {
      id: 10,
      site_id: "site-x",
      operator_name: "Ignitis ON",
      address: null,
      municipality: null,
      county: null,
      latitude: 54.7,
      longitude: 25.3,
      connector_count: 2,
      available_count: 1,
      latest_status_observed_at: null,
    },
    {
      id: 11,
      site_id: "site-y",
      operator_name: "ELMO",
      address: null,
      municipality: null,
      county: null,
      latitude: 54.9,
      longitude: 23.9,
      connector_count: 1,
      available_count: 0,
      latest_status_observed_at: null,
    },
  ]

  it("renders the byte-exact banner copy when all visible rows have null Municipality + County", () => {
    renderTable({ stations: unpopulatedStations })

    const banner = screen.getByTestId("ev-stations-table-unpopulated-banner")
    expect(banner).toBeInTheDocument()
    expect(banner.textContent).toBe(
      "Municipality, County, and Max Power are not provided by the current upstream feed.",
    )
  })

  it("renders the banner ABOVE the table body (DOM order)", () => {
    renderTable({ stations: unpopulatedStations })

    const banner = screen.getByTestId("ev-stations-table-unpopulated-banner")
    const table = screen.getByTestId("ev-stations-table")

    // DOCUMENT_POSITION_FOLLOWING (4) bit set on the comparison from
    // banner → table means banner precedes table in tree order.
    const relation = banner.compareDocumentPosition(table)
    expect(relation & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it("does NOT render the banner when some rows carry Municipality / County", () => {
    renderTable() // default fixture has populated Municipality + County.
    expect(screen.queryByTestId("ev-stations-table-unpopulated-banner")).toBeNull()
  })

  it("does NOT render the banner when there are no rows (empty list)", () => {
    renderTable({ stations: [] })
    expect(screen.queryByTestId("ev-stations-table-unpopulated-banner")).toBeNull()
  })

  it("keeps all 7 frozen-string column headers when the banner shows", () => {
    renderTable({ stations: unpopulatedStations })

    const table = screen.getByTestId("ev-stations-table")
    const headers = within(table).getAllByRole("columnheader")
    expect(headers.map((h) => h.textContent?.trim() ?? "")).toEqual([
      COLUMN_OPERATOR,
      COLUMN_STATION,
      COLUMN_MUNICIPALITY,
      COLUMN_COUNTY,
      COLUMN_CONNECTORS,
      COLUMN_MAX_POWER,
      COLUMN_STATUS,
    ])
  })
})

// --- 7. No hex literals ---------------------------------------------------

describe("StationsTable — theme-token discipline", () => {
  it("does not contain hex color literals (CLAUDE.md hard rule)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "StationsTable.tsx"), "utf8")
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })
})
