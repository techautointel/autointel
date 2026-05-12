// T14: regression tests for `EvFilterModal` (REQ-13 acceptance — filter
// dimensions + URL search-param round-trip).
//
// The modal mirrors `FleetDatabase/FilterModal` shape — controlled
// component (parent owns `isOpen` + `initialSpec`; modal owns "pending"
// state and emits `onApply(spec)` when Apply is clicked).
//
// EV filter dimensions (spec REQ-13 + § "Frozen UI strings"):
//   1. Operator         — multi-select
//   2. Municipality     — multi-select
//   3. County           — multi-select
//   4. Connector Type   — multi-select
//   5. Current Type     — radio (AC / DC / Both)
//   6. Status           — multi-select (5-value enum)
//
// URL encoding choice (surfaced in notes.md): a single `evFilter` URL
// search-param key carries a base64-encoded JSON snapshot of the
// structured `EvFilterSpec`. This keeps the existing `/analytics`
// route's search-param surface uncluttered (only ONE EV-scoped key)
// and lets the round-trip stay losslessly identical for arbitrarily
// long multi-select lists. The codec functions live in
// `./evFilterSpec.ts` and are exercised here via the modal's apply
// path + the `encodeEvFilterToSearchParams` / `decodeEvFilterFromSearchParams`
// pair.

import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import {
  EvFilterModal,
  decodeEvFilterFromSearchParams,
  encodeEvFilterToSearchParams,
  EV_FILTER_SEARCH_PARAM,
  type EvFilterSpec,
} from "./EvFilterModal"
import {
  FILTER_CONNECTOR_TYPE,
  FILTER_COUNTY,
  FILTER_CURRENT_TYPE,
  FILTER_MUNICIPALITY,
  FILTER_OPERATOR,
  FILTER_STATUS,
} from "./strings"

// jsdom does not ship `ResizeObserver`, but the Ark/Zag Dialog machine
// probes it on mount and can throw an uncaught exception otherwise.
// Mirror the per-test-file polyfill convention from
// `FleetDatabase/FilterModal.test.tsx`.
let originalResizeObserver: typeof globalThis.ResizeObserver | undefined

class ResizeObserverPolyfill {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeAll(() => {
  originalResizeObserver = globalThis.ResizeObserver
  globalThis.ResizeObserver = ResizeObserverPolyfill as unknown as typeof globalThis.ResizeObserver
})

afterAll(() => {
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  } else {
    delete (globalThis as { ResizeObserver?: typeof globalThis.ResizeObserver }).ResizeObserver
  }
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

// --- helpers ---------------------------------------------------------------

function renderModal(
  overrides: Partial<{
    isOpen: boolean
    initialSpec: EvFilterSpec
    operatorOptions: readonly string[]
    municipalityOptions: readonly string[]
    countyOptions: readonly string[]
    connectorTypeOptions: readonly string[]
  }> = {},
) {
  const onApply = vi.fn<(spec: EvFilterSpec) => void>()
  const onClose = vi.fn<() => void>()
  const result = renderWithProviders(
    <EvFilterModal
      isOpen={overrides.isOpen ?? true}
      initialSpec={overrides.initialSpec ?? {}}
      operatorOptions={overrides.operatorOptions ?? ["Ignitis ON", "ELMO", "Eurowag"]}
      municipalityOptions={overrides.municipalityOptions ?? ["Vilnius", "Kaunas", "Klaipėda"]}
      countyOptions={overrides.countyOptions ?? ["Vilnius", "Kaunas", "Klaipėda"]}
      connectorTypeOptions={overrides.connectorTypeOptions ?? ["Type 2", "CCS", "CHAdeMO"]}
      onApply={onApply}
      onClose={onClose}
    />,
  )
  return { ...result, onApply, onClose }
}

async function clickCheckbox(name: RegExp | string) {
  await act(async () => {
    fireEvent.click(screen.getByRole("checkbox", { name }))
  })
}

function clickByName(name: RegExp | string) {
  fireEvent.click(screen.getByRole("button", { name }))
}

// --- 1. 6 filter labels render byte-exact ----------------------------------

describe("EvFilterModal — 6 filter labels render byte-exact (REQ-13)", () => {
  it("renders all 6 filter section labels byte-exact from strings.ts", () => {
    renderModal({ isOpen: true })

    // Each filter label MUST appear in the modal — sourced from strings.ts.
    expect(screen.getByText(FILTER_OPERATOR)).toBeInTheDocument()
    expect(screen.getByText(FILTER_MUNICIPALITY)).toBeInTheDocument()
    expect(screen.getByText(FILTER_COUNTY)).toBeInTheDocument()
    expect(screen.getByText(FILTER_CONNECTOR_TYPE)).toBeInTheDocument()
    expect(screen.getByText(FILTER_CURRENT_TYPE)).toBeInTheDocument()
    expect(screen.getByText(FILTER_STATUS)).toBeInTheDocument()
  })

  it("frozen labels are the exact strings from the spec § Frozen UI strings", () => {
    // Byte-exact assertions against the spec's "Frozen UI strings" section.
    expect(FILTER_OPERATOR).toBe("Operator")
    expect(FILTER_MUNICIPALITY).toBe("Municipality")
    expect(FILTER_COUNTY).toBe("County")
    expect(FILTER_CONNECTOR_TYPE).toBe("Connector Type")
    expect(FILTER_CURRENT_TYPE).toBe("Current Type")
    expect(FILTER_STATUS).toBe("Status")
  })
})

// --- 2. URL search-param round-trip ----------------------------------------

describe("EvFilterModal — URL search-param round-trip (REQ-13 + ADR-0026)", () => {
  it("encodes a populated EvFilterSpec to a single URL param and decodes back identically", () => {
    const spec: EvFilterSpec = {
      operator: { in: ["Ignitis ON", "ELMO"] },
      municipality: { in: ["Vilnius"] },
      county: { in: ["Vilnius", "Kaunas"] },
      connector_type: { in: ["Type 2"] },
      current_type: { eq: "AC" },
      status: { in: ["AVAILABLE", "OCCUPIED"] },
    }

    const params = encodeEvFilterToSearchParams(spec)

    // Single URL key only (ADR-0026 + task hint "scope under an `evFilter`
    // search-param key").
    const keys = Object.keys(params)
    expect(keys).toEqual([EV_FILTER_SEARCH_PARAM])

    const decoded = decodeEvFilterFromSearchParams(params)
    expect(decoded).toEqual(spec)
  })

  it("empty EvFilterSpec encodes to empty URL params (no evFilter key)", () => {
    const params = encodeEvFilterToSearchParams({})
    expect(params).toEqual({})
    expect(params[EV_FILTER_SEARCH_PARAM]).toBeUndefined()
  })

  it("decoding empty URL params yields an empty spec (round-trip identity)", () => {
    const decoded = decodeEvFilterFromSearchParams({})
    expect(decoded).toEqual({})
  })

  it("decoding malformed evFilter URL param yields an empty spec (defensive)", () => {
    // Garbled base64 → JSON.parse throws → decoder returns {}.
    const decoded = decodeEvFilterFromSearchParams({ [EV_FILTER_SEARCH_PARAM]: "!!!not-base64!!!" })
    expect(decoded).toEqual({})
  })

  it("applying the modal with filters set emits a spec the codec round-trips", async () => {
    const { onApply } = renderModal({ isOpen: true })

    await clickCheckbox(/^Ignitis ON$/)
    await clickCheckbox(/^Type 2$/)

    clickByName(/^apply$/i)

    expect(onApply).toHaveBeenCalledTimes(1)
    const applied = onApply.mock.calls[0][0] as EvFilterSpec
    expect(applied.operator?.in.slice().sort()).toEqual(["Ignitis ON"])
    expect(applied.connector_type?.in.slice().sort()).toEqual(["Type 2"])

    // Round-trip through the codec returns the same spec.
    const params = encodeEvFilterToSearchParams(applied)
    expect(params[EV_FILTER_SEARCH_PARAM]).toBeDefined()
    const decoded = decodeEvFilterFromSearchParams(params)
    expect(decoded).toEqual(applied)
  })

  it("modal reopened with the SAME initialSpec from a URL round-trip pre-populates correctly", () => {
    // Simulate a page reload: decode a URL into a spec, then re-open the
    // modal with that spec; the checkboxes should reflect the decoded state.
    const sourceSpec: EvFilterSpec = {
      operator: { in: ["ELMO"] },
      connector_type: { in: ["CCS"] },
    }
    const params = encodeEvFilterToSearchParams(sourceSpec)
    const decoded = decodeEvFilterFromSearchParams(params)

    renderModal({ isOpen: true, initialSpec: decoded })

    // The ELMO + CCS checkboxes are checked; Ignitis ON / Type 2 are NOT.
    expect(screen.getByRole("checkbox", { name: /^ELMO$/ })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: /^CCS$/ })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: /^Ignitis ON$/ })).not.toBeChecked()
    expect(screen.getByRole("checkbox", { name: /^Type 2$/ })).not.toBeChecked()
  })
})

// --- 3. Empty modal → cleared filters → empty query -------------------------

describe("EvFilterModal — empty modal yields empty spec / empty query", () => {
  it("Clear all wipes pending state; subsequent Apply emits an empty EvFilterSpec", async () => {
    const { onApply, onClose } = renderModal({
      isOpen: true,
      initialSpec: { operator: { in: ["Ignitis ON"] } },
    })

    expect(screen.getByRole("checkbox", { name: /^Ignitis ON$/ })).toBeChecked()

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /^clear all$/i }))
    })

    expect(screen.getByRole("checkbox", { name: /^Ignitis ON$/ })).not.toBeChecked()

    clickByName(/^apply$/i)
    expect(onApply).toHaveBeenCalledTimes(1)
    expect(onApply).toHaveBeenCalledWith({})
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it("encoding an empty spec produces empty params (no evFilter key)", () => {
    const params = encodeEvFilterToSearchParams({})
    expect(Object.keys(params)).toHaveLength(0)
  })
})

// --- 4. Cancel discards pending state --------------------------------------

describe("EvFilterModal — cancel / close", () => {
  it("Cancel button fires onClose without onApply", () => {
    const { onApply, onClose } = renderModal({ isOpen: true })

    clickByName(/^cancel$/i)

    expect(onClose).toHaveBeenCalledTimes(1)
    expect(onApply).not.toHaveBeenCalled()
  })

  it("does NOT render the dialog when isOpen=false", () => {
    renderModal({ isOpen: false })
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  // --- Tdesign-1 Fix 7 — visible X close button ---------------------------
  it("renders a visible `<Dialog.CloseTrigger>` with aria-label='Close filters'", () => {
    renderModal({ isOpen: true })
    const closeBtn = screen.getByLabelText("Close filters")
    expect(closeBtn).toBeInTheDocument()
    // The close button is associated with the modal's header.
    expect(closeBtn.getAttribute("data-testid")).toBe("ev-filter-modal-close")
  })

  it("clicking the X close button fires onClose without onApply", async () => {
    const { onApply, onClose } = renderModal({ isOpen: true })
    const closeBtn = screen.getByLabelText("Close filters")

    act(() => {
      fireEvent.click(closeBtn)
    })

    // ark-ui dispatches the dialog `onOpenChange` via an async microtask
    // queue in jsdom — mirror the StationDetailDrawer close-button
    // pattern and `waitFor` the assertion.
    await waitFor(
      () => {
        expect(onClose).toHaveBeenCalled()
      },
      { timeout: 1000 },
    )
    expect(onApply).not.toHaveBeenCalled()
  })
})
