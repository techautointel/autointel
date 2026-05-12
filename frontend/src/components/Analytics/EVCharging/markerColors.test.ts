// T13: pure `markerColors` aggregate-availability → Chakra-token-name function
// (REQ-12 acceptance). The function returns a Chakra theme TOKEN NAME (e.g.
// `"ui.success"`, NOT a hex literal); the StationsMap component is responsible
// for resolving the token to a CSS var via `system.token.var(...)`.
//
// Spec contract:
//   available_count > 0                                    → "ui.success"
//   all connectors OCCUPIED                                → "ui.warning"
//   all connectors in {OUT_OF_SERVICE, REMOVED}            → "ui.error"
//   otherwise (no status, mixed unknown, empty connectors) → "ui.text.muted"
//
// `ui.text.muted` is decorative-only per CLAUDE.md rule (a). Marker dots
// qualify as decorative; body text does NOT. The component MUST NOT pipe this
// token name into any body-text path.

import { describe, expect, it } from "vitest"

import { markerColorForStation, type StationStatusAggregate } from "./markerColors"

describe("markerColorForStation", () => {
  it("returns ui.success when available_count > 0", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 1,
      latest_statuses: ["AVAILABLE", "OCCUPIED"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.success")
  })

  it("returns ui.success when all connectors are AVAILABLE", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 3,
      latest_statuses: ["AVAILABLE", "AVAILABLE", "AVAILABLE"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.success")
  })

  it("returns ui.warning when all connectors are OCCUPIED (none available)", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 0,
      latest_statuses: ["OCCUPIED", "OCCUPIED"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.warning")
  })

  it("returns ui.error when all connectors are OUT_OF_SERVICE", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 0,
      latest_statuses: ["OUT_OF_SERVICE", "OUT_OF_SERVICE"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.error")
  })

  it("returns ui.error when all connectors are REMOVED", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 0,
      latest_statuses: ["REMOVED", "REMOVED"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.error")
  })

  it("returns ui.error when connectors are a mix of OUT_OF_SERVICE and REMOVED", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 0,
      latest_statuses: ["OUT_OF_SERVICE", "REMOVED"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.error")
  })

  it("returns ui.text.muted when there are no status rows yet (empty latest_statuses)", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 0,
      latest_statuses: [],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.text.muted")
  })

  it("returns ui.text.muted when statuses are mixed across non-matching buckets (e.g. OCCUPIED + REMOVED)", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 0,
      latest_statuses: ["OCCUPIED", "REMOVED"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.text.muted")
  })

  it("returns ui.text.muted when an UNKNOWN status appears in the mix", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 0,
      latest_statuses: ["UNKNOWN", "OCCUPIED"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.text.muted")
  })

  it("treats unseen status values as unknown (decorative grey fallback)", () => {
    const aggregate: StationStatusAggregate = {
      available_count: 0,
      latest_statuses: ["BUSY", "MAINTENANCE"],
    }
    expect(markerColorForStation(aggregate)).toBe("ui.text.muted")
  })
})
