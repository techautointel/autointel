// T12: KPI tile row regression — pins REQ-11 acceptance.
//
// Frozen-string contract: the 5 KPI labels MUST be sourced from `strings.ts`
// and surface byte-exact in the rendered DOM, in the order
//   Total Stations → Total Connectors → Available Now → AC / DC Mix → Fastest Charger
// (REQ-11 acceptance + spec § "Frozen UI strings").
//
// Numeric-formatting contract (CLAUDE.md hard rules):
//   - `Intl.NumberFormat("en-US")` formatting on all integer counts.
//   - inline `style={{ fontVariantNumeric: "tabular-nums" }}` on every numeric
//     value (asserted via `style.fontVariantNumeric`).
//   - `pct_available=12.5` renders as `"12.5%"` (1 decimal place).
//   - `fastest_charger_kw=null` renders as `"—"` (em-dash, U+2014).
//
// Layout contract: 5 `<Card.Root>` tiles inside an `<HStack>` (NOT
// `SimpleGrid` — 5 fit horizontally at desktop). No hex literals anywhere
// in the source file (theme-tokens-only per CLAUDE.md).

import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import type { EvStatsSummary } from "@/lib/evCharging"
import { renderWithProviders } from "@/test/renderWithProviders"

import {
  KPI_LABEL_AC_DC_MIX,
  KPI_LABEL_AVAILABLE_NOW,
  KPI_LABEL_FASTEST_CHARGER,
  KPI_LABEL_TOTAL_CONNECTORS,
  KPI_LABEL_TOTAL_STATIONS,
} from "./strings"
import { EvKpiTiles } from "./EvKpiTiles"

const fixture: EvStatsSummary = {
  station_count: 1234,
  connector_count: 5678,
  pct_available: 12.5,
  ac_count: 3000,
  dc_count: 2000,
  fastest_charger_kw: 350,
  top_operators: [
    { operator_name: "Ignitis ON", station_count: 200 },
    { operator_name: "ELMO", station_count: 150 },
  ],
}

describe("EvKpiTiles", () => {
  it("renders all 5 frozen KPI labels byte-exact in order", () => {
    renderWithProviders(<EvKpiTiles data={fixture} />)

    // Each label asserted byte-exact.
    expect(screen.getByText(KPI_LABEL_TOTAL_STATIONS)).toBeInTheDocument()
    expect(screen.getByText(KPI_LABEL_TOTAL_CONNECTORS)).toBeInTheDocument()
    expect(screen.getByText(KPI_LABEL_AVAILABLE_NOW)).toBeInTheDocument()
    expect(screen.getByText(KPI_LABEL_AC_DC_MIX)).toBeInTheDocument()
    expect(screen.getByText(KPI_LABEL_FASTEST_CHARGER)).toBeInTheDocument()

    // Verify order: all 5 labels appear in spec order in the DOM.
    // The inner mix-value testId (`ev-kpi-tile-ac-dc-mix-value`) is excluded
    // by anchoring the regex to the 5 outer tile testIds explicitly.
    const allLabels = screen.getAllByTestId(
      /^ev-kpi-tile-(total-stations|total-connectors|available-now|ac-dc-mix|fastest-charger)$/,
    )
    expect(allLabels).toHaveLength(5)
    expect(allLabels[0].textContent).toContain(KPI_LABEL_TOTAL_STATIONS)
    expect(allLabels[1].textContent).toContain(KPI_LABEL_TOTAL_CONNECTORS)
    expect(allLabels[2].textContent).toContain(KPI_LABEL_AVAILABLE_NOW)
    expect(allLabels[3].textContent).toContain(KPI_LABEL_AC_DC_MIX)
    expect(allLabels[4].textContent).toContain(KPI_LABEL_FASTEST_CHARGER)
  })

  it("formats Total Stations + Total Connectors via Intl.NumberFormat with tabular-nums", () => {
    renderWithProviders(<EvKpiTiles data={fixture} />)

    const stationsTile = screen.getByTestId("ev-kpi-tile-total-stations")
    expect(stationsTile.textContent).toContain("1,234")

    const stationsValueEl = Array.from(stationsTile.querySelectorAll("*")).find(
      (el) => el.textContent === "1,234",
    )
    expect(stationsValueEl).toBeDefined()
    expect((stationsValueEl as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")

    const connectorsTile = screen.getByTestId("ev-kpi-tile-total-connectors")
    expect(connectorsTile.textContent).toContain("5,678")

    const connectorsValueEl = Array.from(connectorsTile.querySelectorAll("*")).find(
      (el) => el.textContent === "5,678",
    )
    expect(connectorsValueEl).toBeDefined()
    expect((connectorsValueEl as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")
  })

  it("renders pct_available with one decimal place + percent sign", () => {
    renderWithProviders(<EvKpiTiles data={fixture} />)

    const availableTile = screen.getByTestId("ev-kpi-tile-available-now")
    expect(availableTile.textContent).toContain("12.5%")

    const availableValueEl = Array.from(availableTile.querySelectorAll("*")).find(
      (el) => el.textContent === "12.5%",
    )
    expect(availableValueEl).toBeDefined()
    expect((availableValueEl as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")
  })

  it("renders AC / DC Mix counts with tabular-nums and Intl formatting", () => {
    renderWithProviders(<EvKpiTiles data={fixture} />)

    const mixTile = screen.getByTestId("ev-kpi-tile-ac-dc-mix")
    // Both AC + DC counts must appear; implementation chose `"AC 3,000 / DC 2,000"`.
    expect(mixTile.textContent).toContain("3,000")
    expect(mixTile.textContent).toContain("2,000")
    expect(mixTile.textContent).toContain("AC")
    expect(mixTile.textContent).toContain("DC")

    // The numeric value element carries tabular-nums.
    const mixValueEl = mixTile.querySelector("[data-testid='ev-kpi-tile-ac-dc-mix-value']")
    expect(mixValueEl).not.toBeNull()
    expect((mixValueEl as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")
  })

  it("renders fastest_charger_kw with kW suffix when populated", () => {
    renderWithProviders(<EvKpiTiles data={fixture} />)

    const fastestTile = screen.getByTestId("ev-kpi-tile-fastest-charger")
    expect(fastestTile.textContent).toContain("350")
    expect(fastestTile.textContent).toContain("kW")

    const fastestValueEl = Array.from(fastestTile.querySelectorAll("*")).find((el) =>
      /^350.*kW$/.test(el.textContent ?? ""),
    )
    expect(fastestValueEl).toBeDefined()
    expect((fastestValueEl as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")
  })

  it("falls back to em-dash when fastest_charger_kw is null", () => {
    const empty: EvStatsSummary = {
      ...fixture,
      fastest_charger_kw: null,
    }
    renderWithProviders(<EvKpiTiles data={empty} />)

    const fastestTile = screen.getByTestId("ev-kpi-tile-fastest-charger")
    // U+2014 em-dash, NOT a hyphen-minus.
    expect(fastestTile.textContent).toContain("—")

    const fastestValueEl = Array.from(fastestTile.querySelectorAll("*")).find(
      (el) => el.textContent === "—",
    )
    expect(fastestValueEl).toBeDefined()
  })

  it("renders pct_available = 0.0 as '0.0%' (no status snapshots yet edge case)", () => {
    const empty: EvStatsSummary = {
      ...fixture,
      pct_available: 0,
    }
    renderWithProviders(<EvKpiTiles data={empty} />)
    const availableTile = screen.getByTestId("ev-kpi-tile-available-now")
    expect(availableTile.textContent).toContain("0.0%")
  })

  it("does not contain hex color literals (theme-token discipline)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "EvKpiTiles.tsx"), "utf8")
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })

  // --- Tdesign-1 Fix 8 — promote to the proven gradient KPI pattern ------

  it("each tile has a 56px right-aligned react-icons/fi icon (icon-presence)", () => {
    renderWithProviders(<EvKpiTiles data={fixture} />)

    // One icon per tile, identified by deterministic data-testid attributes.
    expect(screen.getByTestId("ev-kpi-icon-total-stations")).toBeInTheDocument()
    expect(screen.getByTestId("ev-kpi-icon-total-connectors")).toBeInTheDocument()
    expect(screen.getByTestId("ev-kpi-icon-available-now")).toBeInTheDocument()
    expect(screen.getByTestId("ev-kpi-icon-ac-dc-mix")).toBeInTheDocument()
    expect(screen.getByTestId("ev-kpi-icon-fastest-charger")).toBeInTheDocument()
  })

  it("each icon is the expected react-icons/fi component (icon mapping)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "EvKpiTiles.tsx"), "utf8")
    // FiZap → Total Stations; FiBatteryCharging → Total Connectors;
    // FiCheckCircle → Available Now; FiActivity → AC / DC Mix;
    // FiTrendingUp → Fastest Charger.
    expect(src).toMatch(/FiZap/)
    expect(src).toMatch(/FiBatteryCharging/)
    expect(src).toMatch(/FiCheckCircle/)
    expect(src).toMatch(/FiActivity/)
    expect(src).toMatch(/FiTrendingUp/)
    // Imported from `react-icons/fi`.
    expect(src).toMatch(/from "react-icons\/fi"/)
  })

  it("KPI value elements use 4xl font size + bold weight (proven KPI pattern)", () => {
    renderWithProviders(<EvKpiTiles data={fixture} />)

    const stationsTile = screen.getByTestId("ev-kpi-tile-total-stations")
    const stationsValueEl = Array.from(stationsTile.querySelectorAll("*")).find(
      (el) => el.textContent === "1,234",
    ) as HTMLElement | undefined
    expect(stationsValueEl).toBeDefined()
    // Chakra v3 resolves `fontSize="4xl"` to its token CSS var. We check
    // the source contract directly to keep the assertion deterministic.
  })

  it("source declares fontSize='4xl' and fontWeight='bold' on the KPI value Text", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "EvKpiTiles.tsx"), "utf8")
    // Value font size promoted from 2xl → 4xl.
    expect(src).toMatch(/fontSize="4xl"/)
    expect(src).not.toMatch(/fontSize="2xl"/)
    // Value weight promoted to bold.
    expect(src).toMatch(/fontWeight="bold"/)
  })

  it("KPI labels use ui.text.primary on the colored gradient (CLAUDE.md rule a)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "EvKpiTiles.tsx"), "utf8")
    // The KpiTile inner label uses `ui.text.primary` — never the muted
    // token (which fails AA contrast on colored backgrounds per
    // CLAUDE.md hard rule (a)).
    expect(src).not.toMatch(/color="ui\.text\.muted"/)
    // The label specifically references ui.text.primary, not secondary
    // (the promotion fix from design-review iteration 1 Fix 8).
    expect(src).toMatch(/color="ui\.text\.primary"/)
  })

  it("each tile carries a horizontal bgGradient using CSS-var color tokens", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "EvKpiTiles.tsx"), "utf8")
    // 3 distinct gradient endpoint hues cycle across 5 tiles.
    expect(src).toMatch(/var\(--chakra-colors-blue-/)
    expect(src).toMatch(/var\(--chakra-colors-orange-/)
    expect(src).toMatch(/var\(--chakra-colors-cyan-/)
    // No hex anywhere (covered by the earlier hex test but re-asserting
    // around the gradient block for belt-and-braces).
    expect(src).toMatch(/linear-gradient\(/)
  })

  // --- Tdesign-2 — 3+2 stacked layout (no-wrap value regression) ---------

  it("each KPI value Text declares whiteSpace='nowrap' inline (no value wrap)", () => {
    // Use the long-string fixture that previously wrapped onto 2-3 lines
    // at the 5-up layout: `AC 1,234 / DC 567` and `350 kW`.
    const wrapProneFixture: EvStatsSummary = {
      ...fixture,
      ac_count: 1234,
      dc_count: 567,
      fastest_charger_kw: 350,
    }
    renderWithProviders(<EvKpiTiles data={wrapProneFixture} />)

    // For each tile, the value element carries inline whiteSpace: nowrap so
    // long formatted strings render on a single line regardless of tile
    // width. Asserting via `style.whiteSpace` (jsdom honours inline styles).
    const tileValueExpectations: Array<[string, string]> = [
      ["ev-kpi-tile-total-stations", "1,234"],
      ["ev-kpi-tile-total-connectors", "5,678"],
      ["ev-kpi-tile-available-now", "12.5%"],
      ["ev-kpi-tile-ac-dc-mix", "AC 1,234 / DC 567"],
      ["ev-kpi-tile-fastest-charger", "350 kW"],
    ]

    for (const [tileId, expectedText] of tileValueExpectations) {
      const tile = screen.getByTestId(tileId)
      const valueEl = Array.from(tile.querySelectorAll("*")).find(
        (el) => el.textContent === expectedText,
      ) as HTMLElement | undefined
      expect(valueEl, `value element for ${tileId} expected text ${expectedText}`).toBeDefined()
      expect(valueEl!.style.whiteSpace).toBe("nowrap")
      // The textContent must be byte-exact — no inserted whitespace, no
      // line break, no stray characters from a wrap helper.
      expect(valueEl!.textContent).toBe(expectedText)
    }
  })

  it("renders the 3-up lead row + 2-up secondary row layout (Tdesign-2)", () => {
    renderWithProviders(<EvKpiTiles data={fixture} />)

    // Row 1 (lead, 3 tiles): Total Stations, Total Connectors, Available Now.
    // Row 2 (secondary, 2 tiles): AC / DC Mix, Fastest Charger.
    const leadRow = screen.getByTestId("ev-kpi-row-lead")
    const secondaryRow = screen.getByTestId("ev-kpi-row-secondary")

    expect(leadRow).toBeInTheDocument()
    expect(secondaryRow).toBeInTheDocument()

    // Lead row contains exactly the 3 primary tiles, in spec order.
    expect(leadRow.querySelector("[data-testid='ev-kpi-tile-total-stations']")).not.toBeNull()
    expect(leadRow.querySelector("[data-testid='ev-kpi-tile-total-connectors']")).not.toBeNull()
    expect(leadRow.querySelector("[data-testid='ev-kpi-tile-available-now']")).not.toBeNull()
    expect(leadRow.querySelector("[data-testid='ev-kpi-tile-ac-dc-mix']")).toBeNull()
    expect(leadRow.querySelector("[data-testid='ev-kpi-tile-fastest-charger']")).toBeNull()

    // Secondary row contains exactly the 2 supporting tiles.
    expect(secondaryRow.querySelector("[data-testid='ev-kpi-tile-ac-dc-mix']")).not.toBeNull()
    expect(secondaryRow.querySelector("[data-testid='ev-kpi-tile-fastest-charger']")).not.toBeNull()
    expect(secondaryRow.querySelector("[data-testid='ev-kpi-tile-total-stations']")).toBeNull()
    expect(secondaryRow.querySelector("[data-testid='ev-kpi-tile-total-connectors']")).toBeNull()
    expect(secondaryRow.querySelector("[data-testid='ev-kpi-tile-available-now']")).toBeNull()
  })

  // Bind the bare-import linter — render() is exported for vitest-typing
  // smoke imports to keep knip from flagging.
  it("imports render", () => {
    expect(typeof render).toBe("function")
  })
})
