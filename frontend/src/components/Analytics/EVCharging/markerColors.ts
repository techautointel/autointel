// T13: pure aggregate-availability → Chakra-token-name function (REQ-12).
//
// The function returns a Chakra theme TOKEN NAME (e.g. `"ui.success"`),
// NOT a hex literal. The `StationsMap` component is responsible for
// resolving the token to a CSS var via `system.token.var(...)` before
// feeding it to Leaflet's marker primitives — Leaflet/leaflet.markercluster
// only understand CSS color strings (`var(--chakra-colors-ui-success, …)`),
// not token names, so the resolution boundary lives in the component, not
// here.
//
// `ui.text.muted` is decorative-only per CLAUDE.md rule (a). Marker dots
// qualify as decorative; body text does NOT. Callers MUST NOT pipe the
// returned token name into a body-text path.

/** Theme token names the station-marker render path may resolve. */
export type StationMarkerToken = "ui.success" | "ui.warning" | "ui.error" | "ui.text.muted"

/**
 * Minimal aggregate the `markerColorForStation` function reads. The
 * production caller derives `latest_statuses` from each connector's
 * latest snapshot; the count of `AVAILABLE` entries also lives on the
 * `StationSummary.available_count` field so the no-status edge case
 * collapses cleanly.
 */
export interface StationStatusAggregate {
  /** Number of connectors whose LATEST status is `"AVAILABLE"`. */
  available_count: number
  /**
   * Latest status string per connector, in any order. Empty array
   * means no status snapshots have landed for this station yet.
   */
  latest_statuses: readonly string[]
}

const TERMINAL_STATUSES = new Set(["OUT_OF_SERVICE", "REMOVED"])

/**
 * Map a station's aggregate availability to a Chakra theme token name.
 *
 * Decision order (first match wins):
 *   1. `available_count > 0` → `ui.success` (at least one connector free)
 *   2. every latest status is `OCCUPIED` (and there is at least one) → `ui.warning`
 *   3. every latest status is `OUT_OF_SERVICE` or `REMOVED` (and there is
 *      at least one) → `ui.error`
 *   4. anything else (no status rows, mixed bucket, unknown values) →
 *      `ui.text.muted` (decorative grey)
 */
export function markerColorForStation(aggregate: StationStatusAggregate): StationMarkerToken {
  if (aggregate.available_count > 0) return "ui.success"
  if (aggregate.latest_statuses.length === 0) return "ui.text.muted"

  if (aggregate.latest_statuses.every((status) => status === "OCCUPIED")) {
    return "ui.warning"
  }
  if (aggregate.latest_statuses.every((status) => TERMINAL_STATUSES.has(status))) {
    return "ui.error"
  }
  return "ui.text.muted"
}
