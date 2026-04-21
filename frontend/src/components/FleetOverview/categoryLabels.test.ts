// Pure-function unit tests for categoryLabels.ts.
//
// Realises:
// - REQ-3: 18-key set equality + byte-stable per-row label assertion.
// - REQ-1: known-code formatters return byte-exact strings, em-dash is U+2014,
//   `≤`-bearing labels preserve U+2264.
// - REQ-2: unknown-code formatters fall back to the raw code (no em-dash, no
//   parentheses-wrapped code on the tooltip).

import { describe, expect, it } from "vitest"

import { CATEGORY_LABELS_EN, formatCategoryTick, formatCategoryTooltip } from "./categoryLabels"

describe("categoryLabels — REQ-3 (label table)", () => {
  it("contains exactly the 18 spec codes (set equality)", () => {
    const expected = [
      "L1",
      "L2",
      "L3",
      "L4",
      "L5",
      "L6",
      "L7",
      "M1",
      "M2",
      "M3",
      "N1",
      "N2",
      "N3",
      "O1",
      "O2",
      "O3",
      "O4",
      "T",
    ]
    expect(Object.keys(CATEGORY_LABELS_EN).slice().sort()).toEqual(expected)
  })

  it("maps every code to the byte-stable spec label string (inline per-row)", () => {
    expect(CATEGORY_LABELS_EN.M1).toBe("Passenger car (≤8 seats)")
    expect(CATEGORY_LABELS_EN.M2).toBe("Minibus (≤5t)")
    expect(CATEGORY_LABELS_EN.M3).toBe("Bus (>5t)")
    expect(CATEGORY_LABELS_EN.N1).toBe("Light commercial (≤3.5t)")
    expect(CATEGORY_LABELS_EN.N2).toBe("Medium goods (3.5–12t)")
    expect(CATEGORY_LABELS_EN.N3).toBe("Heavy goods (>12t)")
    expect(CATEGORY_LABELS_EN.O1).toBe("Light trailer (≤0.75t)")
    expect(CATEGORY_LABELS_EN.O2).toBe("Trailer (0.75–3.5t)")
    expect(CATEGORY_LABELS_EN.O3).toBe("Trailer (3.5–10t)")
    expect(CATEGORY_LABELS_EN.O4).toBe("Heavy trailer (>10t)")
    expect(CATEGORY_LABELS_EN.L1).toBe("Moped (≤50 cm³, ≤45 km/h)")
    expect(CATEGORY_LABELS_EN.L2).toBe("3-wheel moped")
    expect(CATEGORY_LABELS_EN.L3).toBe("Motorcycle")
    expect(CATEGORY_LABELS_EN.L4).toBe("Motorcycle with sidecar")
    expect(CATEGORY_LABELS_EN.L5).toBe("Motor tricycle")
    expect(CATEGORY_LABELS_EN.L6).toBe("Light quadricycle")
    expect(CATEGORY_LABELS_EN.L7).toBe("Heavy quadricycle")
    expect(CATEGORY_LABELS_EN.T).toBe("Tractor")
  })

  it("preserves U+2264 (`≤`) inside the L1 label byte-for-byte", () => {
    const l1 = CATEGORY_LABELS_EN.L1
    // First `≤` lives at position 6: "Moped ("
    expect(l1.indexOf("≤")).toBeGreaterThanOrEqual(0)
    // Both `≤` occurrences are present (length-engine count).
    const matches = l1.match(/≤/g)
    expect(matches).not.toBeNull()
    expect(matches!.length).toBe(2)
  })
})

describe("categoryLabels — REQ-1 (known-code formatters)", () => {
  it('formatCategoryTick("M1") returns the byte-exact `Code — Label` string', () => {
    const result = formatCategoryTick("M1")
    expect(result).toBe("M1 — Passenger car (≤8 seats)")
  })

  it("formatCategoryTick separator code-point is U+2014 EM DASH", () => {
    const result = formatCategoryTick("M1")
    // Layout: 'M' '1' ' ' '—' ' ' 'P' …  → index 3 is the em-dash.
    expect(result.charCodeAt(3)).toBe(0x2014)
  })

  it("formatCategoryTick preserves U+2264 inside the `L1` label", () => {
    const result = formatCategoryTick("L1")
    expect(result).toBe("L1 — Moped (≤50 cm³, ≤45 km/h)")
    expect(result.includes("≤")).toBe(true)
  })

  it('formatCategoryTooltip("M1", 1234) returns `Label (Code): n,nnn` with en-US grouping', () => {
    expect(formatCategoryTooltip("M1", 1234)).toBe("Passenger car (≤8 seats) (M1): 1,234")
  })
})

describe("categoryLabels — REQ-2 (unknown-code fallback)", () => {
  it('formatCategoryTick("Z9") returns the raw code with no em-dash or padding', () => {
    const result = formatCategoryTick("Z9")
    expect(result).toBe("Z9")
    expect(result.includes("—")).toBe(false)
    expect(result.includes(" ")).toBe(false)
  })

  it('formatCategoryTooltip("Z9", 42) returns `Code: count` with no parenthesised code', () => {
    expect(formatCategoryTooltip("Z9", 42)).toBe("Z9: 42")
  })

  it("formatCategoryTooltip groups unknown-code counts via en-US too", () => {
    expect(formatCategoryTooltip("Z9", 12345)).toBe("Z9: 12,345")
  })
})
