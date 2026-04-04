// Tests for `<ActiveFilterChips />` (fleet-database T08 / REQ-8).
//
// The chip strip renders one chip per active filter dimension on the
// caller-supplied `FilterSpec`. Each chip shows `<HumanLabel>: <values> ✕`
// and clicking ✕ fires `onRemove(dimension)`. A "Clear all" button is
// rendered ONLY when at least one chip is visible; clicking it fires
// `onClearAll()`.
//
// Range chips are SUPPRESSED when both bounds equal the dimension's full
// defaults (T07 reviewer's optional follow-up — captured in
// `notes.md` § "T07 review notes" lines 1381-1386). This avoids
// chip-noise for default-position sliders that the modal opens with.
//
// Numeric formatting: years stay bare (no thousands separator); kW /
// km values use `Intl.NumberFormat("en-US")` (e.g. `1,000 km`). The
// helper `formatChipLabel` is module-private — tested via the rendered
// DOM.

import { fireEvent, screen } from "@testing-library/react"
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { describe, expect, it, vi } from "vitest"

import type { FilterSpec } from "@/lib/fleet"
import { renderWithProviders } from "@/test/renderWithProviders"

import { ActiveFilterChips } from "./ActiveFilterChips"

// --- helpers ---------------------------------------------------------------

function renderChips(spec: FilterSpec) {
  const onRemove = vi.fn<(dim: string) => void>()
  const onClearAll = vi.fn<() => void>()
  const result = renderWithProviders(
    <ActiveFilterChips spec={spec} onRemove={onRemove} onClearAll={onClearAll} />,
  )
  return { ...result, onRemove, onClearAll }
}

// Locate a chip by the visible label text (the "<Make>: <values>" part).
// Each chip is a `Tag.Root` (rendered as a <span> by Chakra v3 default)
// with a child `Tag.Label`. We look up by text and walk to the parent
// chip container so we can scope the ✕ button query to one chip.
function getChipByLabel(text: RegExp | string): HTMLElement {
  const labelNode = screen.getByText(text)
  // Walk up to the nearest element that contains both the label and the
  // ✕ trigger. Since we don't know the exact DOM nesting Chakra picks,
  // we use the label's ancestor up to two levels.
  const parent = labelNode.parentElement
  if (!parent) throw new Error(`Chip label "${String(text)}" has no parent`)
  return parent
}

// --- mandated test cases ---------------------------------------------------

describe("ActiveFilterChips — empty spec", () => {
  it("renders no chips and no Clear all button when spec is empty", () => {
    renderChips({})

    // No chip text from any of the human labels we know about.
    expect(screen.queryByText(/Make:/i)).toBeNull()
    expect(screen.queryByText(/Year:/i)).toBeNull()
    expect(screen.queryByText(/County:/i)).toBeNull()
    // No "Clear all" affordance.
    expect(screen.queryByRole("button", { name: /clear all/i })).toBeNull()
  })
})

describe("ActiveFilterChips — single dimension chips", () => {
  it("renders a chip for marke ∈ {BMW, AUDI} with the REQ-8 label format", () => {
    renderChips({ marke: { in: ["BMW", "AUDI"] } })

    // Spec acceptance: chip text reads "Make: BMW, AUDI" (the ✕ is the
    // close trigger button — not part of the label text node).
    expect(screen.getByText("Make: BMW, AUDI")).toBeInTheDocument()
  })

  it("renders a range chip for gamybos_metai [2020, 2026] as 'Year: 2020-2026'", () => {
    renderChips({ gamybos_metai: { gte: 2020, lte: 2026 } })
    expect(screen.getByText("Year: 2020-2026")).toBeInTheDocument()
  })

  it("renders a one-sided range chip 'Year: 2020+' when only gte is set", () => {
    renderChips({ gamybos_metai: { gte: 2020 } })
    expect(screen.getByText("Year: 2020+")).toBeInTheDocument()
  })

  it("renders a one-sided range chip 'Year: ≤2026' when only lte is set", () => {
    renderChips({ gamybos_metai: { lte: 2026 } })
    expect(screen.getByText("Year: ≤2026")).toBeInTheDocument()
  })

  it("renders an eq chip for dae_statusas_code = T as 'Status: Active'", () => {
    renderChips({ dae_statusas_code: { eq: "T" } })
    expect(screen.getByText("Status: Active")).toBeInTheDocument()
  })

  it("renders an eq chip for dae_statusas_code = N as 'Status: Deregistered'", () => {
    renderChips({ dae_statusas_code: { eq: "N" } })
    expect(screen.getByText("Status: Deregistered")).toBeInTheDocument()
  })

  it("renders a contains chip for komercinis_pav with quoted value", () => {
    renderChips({ komercinis_pav: { contains: "M3" } })
    expect(screen.getByText('Model: contains "M3"')).toBeInTheDocument()
  })
})

describe("ActiveFilterChips — range-chip suppression at full bounds", () => {
  it("suppresses gamybos_metai chip when at full bounds (1900..2100)", () => {
    renderChips({ gamybos_metai: { gte: 1900, lte: 2100 } })
    // Year chip MUST NOT render — this is "no filter applied".
    expect(screen.queryByText(/Year:/)).toBeNull()
    expect(screen.queryByRole("button", { name: /clear all/i })).toBeNull()
  })

  it("suppresses galia chip when at full bounds (0..750)", () => {
    renderChips({ galia: { gte: 0, lte: 750 } })
    expect(screen.queryByText(/Power:/)).toBeNull()
  })

  it("suppresses rida chip when at full bounds (0..1_000_000)", () => {
    renderChips({ rida: { gte: 0, lte: 1_000_000 } })
    expect(screen.queryByText(/Mileage:/)).toBeNull()
  })

  it("does NOT suppress range chip when only one bound matches the default", () => {
    // gte at default 1900, but lte narrowed to 2024 → still narrows the
    // universe → chip renders.
    renderChips({ gamybos_metai: { gte: 1900, lte: 2024 } })
    expect(screen.getByText("Year: 1900-2024")).toBeInTheDocument()
  })
})

describe("ActiveFilterChips — multiple dimensions + Clear all", () => {
  it("renders multiple chips and a Clear all button when ≥2 dimensions are active", () => {
    renderChips({
      marke: { in: ["BMW"] },
      gamybos_metai: { gte: 2020, lte: 2026 },
      apskritis_code: { in: ["KAU"] },
    })
    expect(screen.getByText("Make: BMW")).toBeInTheDocument()
    expect(screen.getByText("Year: 2020-2026")).toBeInTheDocument()
    expect(screen.getByText("County: KAU")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /clear all/i })).toBeInTheDocument()
  })

  it("renders a Clear all button even when only one chip is active (chips.length > 0)", () => {
    renderChips({ marke: { in: ["BMW"] } })
    expect(screen.getByRole("button", { name: /clear all/i })).toBeInTheDocument()
  })
})

describe("ActiveFilterChips — interaction handlers", () => {
  it("fires onRemove('marke') when the marke chip's ✕ is clicked", () => {
    const { onRemove } = renderChips({ marke: { in: ["BMW", "AUDI"] } })
    const chip = getChipByLabel("Make: BMW, AUDI")
    // The close trigger is the only <button> inside the chip container.
    const closeButton = chip.querySelector("button")
    if (!closeButton) throw new Error("marke chip is missing its ✕ close trigger button")
    fireEvent.click(closeButton)

    expect(onRemove).toHaveBeenCalledTimes(1)
    expect(onRemove).toHaveBeenCalledWith("marke")
  })

  it("fires onClearAll() when the Clear all button is clicked", () => {
    const { onClearAll } = renderChips({
      marke: { in: ["BMW"] },
      gamybos_metai: { gte: 2020, lte: 2026 },
    })
    const clearAll = screen.getByRole("button", { name: /clear all/i })
    fireEvent.click(clearAll)

    expect(onClearAll).toHaveBeenCalledTimes(1)
    expect(onClearAll).toHaveBeenCalledWith()
  })

  it("only the clicked chip's dimension is removed (not the others)", () => {
    const { onRemove } = renderChips({
      marke: { in: ["BMW"] },
      gamybos_metai: { gte: 2020, lte: 2026 },
    })
    const yearChip = getChipByLabel("Year: 2020-2026")
    const closeButton = yearChip.querySelector("button")
    if (!closeButton) throw new Error("year chip is missing its ✕ close trigger button")
    fireEvent.click(closeButton)

    expect(onRemove).toHaveBeenCalledTimes(1)
    expect(onRemove).toHaveBeenCalledWith("gamybos_metai")
  })
})

describe("ActiveFilterChips — token discipline", () => {
  // CLAUDE.md hard rule: chip body text MUST NOT use `ui.text.muted`
  // (fails AA contrast on coloured backgrounds) — promote to
  // `ui.text.primary`. Hardcoded hex literals are forbidden too.
  // Source-level assertion is sufficient — the token resolver in jsdom
  // does not produce the same computed colour values as a real browser
  // and React Testing Library doesn't expose Chakra's resolved tokens.

  const sourcePath = join(__dirname, "ActiveFilterChips.tsx")

  it("source file does not USE ui.text.muted on chip text elements (token-discipline)", () => {
    const source = readFileSync(sourcePath, "utf8")
    // Strip comment lines (// or block-comment bodies) so a CLAUDE.md
    // rule mention in a header docstring doesn't false-positive. The
    // load-bearing rule is "no `color="ui.text.muted"`" or similar
    // JSX-attribute usage on a body-text element. Any token usage
    // would survive comment stripping (it's an attribute value or
    // string literal in JSX — never inside a comment).
    const codeOnly = source
      .split("\n")
      .filter((line) => !line.trimStart().startsWith("//"))
      .join("\n")
      // Remove block comments too (lazy multiline regex over the
      // joined code; sufficient since this file has no docstring-
      // aside that nests).
      .replace(/\/\*[\s\S]*?\*\//g, "")
    expect(codeOnly).not.toMatch(/ui\.text\.muted/)
  })

  it("source file contains no hardcoded hex colour literals", () => {
    const source = readFileSync(sourcePath, "utf8")
    // Match `#RRGGBB` or `#RGB` (3 / 6 hex digits) — the kind that
    // bypass the theme. CSS `none` / `transparent` / theme tokens stay
    // free of `#`.
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })

  it("source file imports from @chakra-ui/react (no raw HTML chip primitives)", () => {
    const source = readFileSync(sourcePath, "utf8")
    expect(source).toMatch(/from "@chakra-ui\/react"/)
  })
})

describe("ActiveFilterChips — formatting details", () => {
  it("formats kW / km range bounds with thousands separators", () => {
    renderChips({ rida: { gte: 0, lte: 250_000 }, galia: { gte: 100, lte: 200 } })
    // Mileage uses Intl.NumberFormat("en-US"). gte 0 is the default
    // bound for rida — but lte=250_000 differs from default 1_000_000,
    // so the chip renders.
    expect(screen.getByText("Mileage: 0-250,000")).toBeInTheDocument()
    // Power: 100..200, no thousands separator needed at this scale.
    expect(screen.getByText("Power: 100-200")).toBeInTheDocument()
  })

  it("formats date-range chips for pirm_reg_data_lt as ISO ranges", () => {
    renderChips({ pirm_reg_data_lt: { gte: "2024-01-01", lte: "2026-04-01" } })
    expect(screen.getByText("LT Import Date: 2024-01-01 to 2026-04-01")).toBeInTheDocument()
  })
})
