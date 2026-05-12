// T17: canonical byte-exact pin for REQ-17 — every named export in
// `strings.ts` MUST equal the byte-exact string from
// `docs/specs/ev-charging-infrastructure/spec.md` § "Frozen UI strings".
//
// Why this file exists separately from `EvKpiTiles.test.tsx` /
// `StationsMap.test.tsx` / etc.: the per-component tests assert that the
// strings appear in the rendered DOM. This file asserts that the
// `strings.ts` module itself carries the byte-exact values, independent
// of any component render. Any copy edit MUST update both
// `spec.md` (Frozen UI strings section) AND this file in the same diff
// per REQ-17 acceptance.
//
// Coverage (28 named exports — matches the spec's Frozen UI strings list):
//   - 2 tab labels      (TAB_LABEL_*)
//   - 5 KPI labels      (KPI_LABEL_*)
//   - 6 section headings (SECTION_*)
//   - 7 table columns   (COLUMN_*)
//   - 6 filter labels   (FILTER_*)
//   - 2 drawer headings (DRAWER_*)

import { describe, expect, it } from "vitest"

import {
  COLUMN_CONNECTORS,
  COLUMN_COUNTY,
  COLUMN_MAX_POWER,
  COLUMN_MUNICIPALITY,
  COLUMN_OPERATOR,
  COLUMN_STATION,
  COLUMN_STATUS,
  DRAWER_CONNECTORS,
  DRAWER_RECENT_STATUS,
  FILTER_CONNECTOR_TYPE,
  FILTER_COUNTY,
  FILTER_CURRENT_TYPE,
  FILTER_MUNICIPALITY,
  FILTER_OPERATOR,
  FILTER_STATUS,
  KPI_LABEL_AC_DC_MIX,
  KPI_LABEL_AVAILABLE_NOW,
  KPI_LABEL_FASTEST_CHARGER,
  KPI_LABEL_TOTAL_CONNECTORS,
  KPI_LABEL_TOTAL_STATIONS,
  SECTION_AC_VS_DC,
  SECTION_CHARGING_BY_MUNICIPALITY,
  SECTION_CHARGING_BY_OPERATOR,
  SECTION_CONNECTOR_TYPES,
  SECTION_STATIONS,
  SECTION_STATIONS_MAP,
  TAB_LABEL_AI,
  TAB_LABEL_EV_CHARGING,
} from "./strings"

describe("REQ-17 — Frozen UI strings byte-exact pin", () => {
  describe("Tab labels (`/analytics`)", () => {
    it("TAB_LABEL_AI === 'AI'", () => {
      expect(TAB_LABEL_AI).toBe("AI")
    })

    it("TAB_LABEL_EV_CHARGING === 'EV Charging'", () => {
      expect(TAB_LABEL_EV_CHARGING).toBe("EV Charging")
    })
  })

  describe("KPI tile labels (EV Charging tab)", () => {
    it("KPI_LABEL_TOTAL_STATIONS === 'Total Stations'", () => {
      expect(KPI_LABEL_TOTAL_STATIONS).toBe("Total Stations")
    })

    it("KPI_LABEL_TOTAL_CONNECTORS === 'Total Connectors'", () => {
      expect(KPI_LABEL_TOTAL_CONNECTORS).toBe("Total Connectors")
    })

    it("KPI_LABEL_AVAILABLE_NOW === 'Available Now'", () => {
      expect(KPI_LABEL_AVAILABLE_NOW).toBe("Available Now")
    })

    it("KPI_LABEL_AC_DC_MIX === 'AC / DC Mix'", () => {
      expect(KPI_LABEL_AC_DC_MIX).toBe("AC / DC Mix")
    })

    it("KPI_LABEL_FASTEST_CHARGER === 'Fastest Charger'", () => {
      expect(KPI_LABEL_FASTEST_CHARGER).toBe("Fastest Charger")
    })
  })

  describe("Section headings (EV Charging tab)", () => {
    it("SECTION_STATIONS_MAP === 'Stations Map'", () => {
      expect(SECTION_STATIONS_MAP).toBe("Stations Map")
    })

    it("SECTION_STATIONS === 'Stations'", () => {
      expect(SECTION_STATIONS).toBe("Stations")
    })

    it("SECTION_CHARGING_BY_OPERATOR === 'Charging by Operator'", () => {
      expect(SECTION_CHARGING_BY_OPERATOR).toBe("Charging by Operator")
    })

    it("SECTION_CHARGING_BY_MUNICIPALITY === 'Charging by Municipality'", () => {
      expect(SECTION_CHARGING_BY_MUNICIPALITY).toBe("Charging by Municipality")
    })

    it("SECTION_AC_VS_DC === 'AC vs DC'", () => {
      expect(SECTION_AC_VS_DC).toBe("AC vs DC")
    })

    it("SECTION_CONNECTOR_TYPES === 'Connector Types'", () => {
      expect(SECTION_CONNECTOR_TYPES).toBe("Connector Types")
    })
  })

  describe("Table column headers (Stations table)", () => {
    it("COLUMN_OPERATOR === 'Operator'", () => {
      expect(COLUMN_OPERATOR).toBe("Operator")
    })

    it("COLUMN_STATION === 'Station'", () => {
      expect(COLUMN_STATION).toBe("Station")
    })

    it("COLUMN_MUNICIPALITY === 'Municipality'", () => {
      expect(COLUMN_MUNICIPALITY).toBe("Municipality")
    })

    it("COLUMN_COUNTY === 'County'", () => {
      expect(COLUMN_COUNTY).toBe("County")
    })

    it("COLUMN_CONNECTORS === 'Connectors'", () => {
      expect(COLUMN_CONNECTORS).toBe("Connectors")
    })

    it("COLUMN_MAX_POWER === 'Max Power'", () => {
      expect(COLUMN_MAX_POWER).toBe("Max Power")
    })

    it("COLUMN_STATUS === 'Status'", () => {
      expect(COLUMN_STATUS).toBe("Status")
    })
  })

  describe("Filter labels (FilterModal on the Stations table)", () => {
    it("FILTER_OPERATOR === 'Operator'", () => {
      expect(FILTER_OPERATOR).toBe("Operator")
    })

    it("FILTER_MUNICIPALITY === 'Municipality'", () => {
      expect(FILTER_MUNICIPALITY).toBe("Municipality")
    })

    it("FILTER_COUNTY === 'County'", () => {
      expect(FILTER_COUNTY).toBe("County")
    })

    it("FILTER_CONNECTOR_TYPE === 'Connector Type'", () => {
      expect(FILTER_CONNECTOR_TYPE).toBe("Connector Type")
    })

    it("FILTER_CURRENT_TYPE === 'Current Type'", () => {
      expect(FILTER_CURRENT_TYPE).toBe("Current Type")
    })

    it("FILTER_STATUS === 'Status'", () => {
      expect(FILTER_STATUS).toBe("Status")
    })
  })

  describe("Station-detail drawer headings", () => {
    it("DRAWER_CONNECTORS === 'Connectors'", () => {
      expect(DRAWER_CONNECTORS).toBe("Connectors")
    })

    it("DRAWER_RECENT_STATUS === 'Recent Status'", () => {
      expect(DRAWER_RECENT_STATUS).toBe("Recent Status")
    })
  })
})
