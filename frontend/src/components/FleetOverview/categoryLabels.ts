// Frontend-owned EN labels for EU vehicle classification codes
// (`KATEGORIJA_KLASE`). Spec: docs/specs/polish-fleet-overview-labels/spec.md
// — see the canonical "Label table" section for the byte-stable strings
// asserted by `categoryLabels.test.ts`.
//
// The backend's `kategorija_klase_description_en` field is intentionally
// ignored: it is Lithuanian-derived and not aligned with the spec's canonical
// EN labels. This module owns the EN copy frontend-side; backend drift on that
// field has no effect on the chart.
//
// Pure module — no React, no Recharts. Helpers exist so the em-dash + en-US
// number formatting are pinned in one place and unit-testable without going
// through Recharts.

const NUMBER_FORMATTER = new Intl.NumberFormat("en-US")

/**
 * EN labels for the 18 EU vehicle classification codes documented in
 * `docs/data-analysis/tp-parko-report.md`. Frozen so accidental mutation
 * (e.g. via `CATEGORY_LABELS_EN.M1 = ...`) throws in strict mode.
 *
 * Code points to preserve byte-exact (asserted in tests):
 * - `≤` U+2264 (range bounds in M1, M2, N1, O1, L1)
 * - `–` U+2013 EN DASH (numeric range separators in N2, O2, O3)
 * - `³` U+00B3 (in `cm³` inside L1)
 */
export const CATEGORY_LABELS_EN: Readonly<Record<string, string>> = Object.freeze({
  M1: "Passenger car (≤8 seats)",
  M2: "Minibus (≤5t)",
  M3: "Bus (>5t)",
  N1: "Light commercial (≤3.5t)",
  N2: "Medium goods (3.5–12t)",
  N3: "Heavy goods (>12t)",
  O1: "Light trailer (≤0.75t)",
  O2: "Trailer (0.75–3.5t)",
  O3: "Trailer (3.5–10t)",
  O4: "Heavy trailer (>10t)",
  L1: "Moped (≤50 cm³, ≤45 km/h)",
  L2: "3-wheel moped",
  L3: "Motorcycle",
  L4: "Motorcycle with sidecar",
  L5: "Motor tricycle",
  L6: "Light quadricycle",
  L7: "Heavy quadricycle",
  T: "Tractor",
})

/**
 * Format a category code as an axis tick: `Code — Label` for known codes
 * (em-dash separator is U+2014), `Code` verbatim for unknown codes.
 */
export function formatCategoryTick(code: string): string {
  const label = CATEGORY_LABELS_EN[code]
  if (label === undefined) {
    return code
  }
  return `${code} — ${label}`
}

/**
 * Format a `(code, count)` pair as a tooltip line: `Label (Code): n,nnn` for
 * known codes, `Code: n,nnn` for unknown codes. `count` is rendered via
 * `Intl.NumberFormat("en-US")` so grouping uses comma separators.
 */
export function formatCategoryTooltip(code: string, count: number): string {
  const formatted = NUMBER_FORMATTER.format(count)
  const label = CATEGORY_LABELS_EN[code]
  if (label === undefined) {
    return `${code}: ${formatted}`
  }
  return `${label} (${code}): ${formatted}`
}
