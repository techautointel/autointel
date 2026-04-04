// Tests for `<FilterModal />` (fleet-database T07 / REQ-7).
//
// Boundary mandates 6 mandatory cases + extras the spec implies but does
// not enumerate (re-open reseed, debounce, a11y `aria-labelledby`).
//
// The modal is a CONTROLLED component (caller owns `isOpen` + `initialSpec`).
// "Apply" fires `onApply(currentPendingSpec)` then `onClose()`. "Cancel"
// fires `onClose()` only — pending edits discarded. "Clear all" zeroes the
// in-modal pending state but does NOT call `onApply` (Apply must follow).
//
// Why `vi.useFakeTimers` for the debounce case: the `komercinis_pav` text
// input feeds `useDebouncedValue(input, 300)`; with real timers the test
// has to wait 300ms wall-clock and would race React's state-update cycle.
// Fake-timer + `vi.advanceTimersByTime(300)` mirrors the existing
// `useDebouncedValue.test.ts` discipline — and we wrap the timer advance
// in `act()` so React flushes the resulting setState before assertions.

import { act, fireEvent, screen, within } from "@testing-library/react"
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest"

import type { FilterSpec } from "@/lib/fleet"
import { renderWithProviders } from "@/test/renderWithProviders"

import { FilterModal } from "./FilterModal"

// jsdom does not ship `ResizeObserver`, but the Ark/Zag Slider machine
// (used by the Power / Mileage / Production-Year ranges in this modal)
// probes it on mount and throws `win.ResizeObserver is not a
// constructor` as an uncaught exception that breaks subsequent
// assertions. The repo's per-test-file polyfill convention (see
// `FleetOverview/AgeChart.test.tsx`, `FuelEmissions/*Chart.test.tsx`)
// is mirrored here verbatim — install on `beforeAll`, restore on
// `afterAll`. Noop methods are sufficient: none of these tests assert
// on size-change side effects.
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
    initialSpec: FilterSpec
  }> = {},
) {
  // The two callbacks are always `vi.fn()` so tests can inspect
  // `.mock.calls` without a union-narrowing cast on each access. If a
  // test needs a concrete callback, it can call `renderWithProviders`
  // directly (see the re-open-reseed test).
  const onApply = vi.fn<(spec: FilterSpec) => void>()
  const onClose = vi.fn<() => void>()
  const result = renderWithProviders(
    <FilterModal
      isOpen={overrides.isOpen ?? true}
      initialSpec={overrides.initialSpec ?? {}}
      onApply={onApply}
      onClose={onClose}
    />,
  )
  return { ...result, onApply, onClose }
}

// `fireEvent.click` is enough for chip / button toggles in the modal —
// `userEvent` would add a peer-dep we don't currently install (see
// `package.json` devDependencies). The DataTable test suite mirrors this.
function clickByName(name: RegExp | string) {
  fireEvent.click(screen.getByRole("button", { name }))
}

// Click an Ark/Zag-controlled checkbox (or any element whose state-update
// flows through the @zag-js machine). Wrapping in `act(async)` lets React
// flush the machine's queued state-set before the test continues — without
// it, the controlled `checked` prop never updates between fireEvent calls
// (verified via `probe7` — the bare `fireEvent.click` triggered the Ark
// `onCheckedChange` callback synchronously, but the parent React state set
// inside it was lost because the machine queues through `useMachine`'s
// effect chain). 1-frame microtask flush per click.
async function clickCheckbox(name: RegExp | string) {
  await act(async () => {
    fireEvent.click(screen.getByRole("checkbox", { name }))
  })
}

// --- 1. open + close (Cancel + Esc) ---------------------------------------

describe("FilterModal — open / close (REQ-7 acceptance bullet 1)", () => {
  it("renders the dialog when isOpen=true (Chakra Dialog mounts in a portal)", () => {
    renderModal({ isOpen: true })

    // Chakra/Ark dialog mounts content under role=dialog with the title
    // wired as aria-labelledby.
    const dialog = screen.getByRole("dialog")
    expect(dialog).toBeInTheDocument()
  })

  it("does NOT render the dialog content when isOpen=false", () => {
    renderModal({ isOpen: false })

    // When `open={false}` Ark Dialog skips rendering the positioned content.
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("fires onClose when Cancel is clicked (and does NOT fire onApply)", () => {
    const { onApply, onClose } = renderModal({ isOpen: true })

    clickByName(/^cancel$/i)

    expect(onClose).toHaveBeenCalledTimes(1)
    expect(onApply).not.toHaveBeenCalled()
  })

  it("fires onClose when Esc is pressed (Chakra default a11y)", async () => {
    const { onApply, onClose } = renderModal({ isOpen: true })

    // Ark/Zag Dialog uses `@zag-js/dismissable` with `defer: true`, which
    // schedules the document-level keydown listener inside a
    // `requestAnimationFrame` after mount (see
    // `node_modules/@zag-js/dismissable/dist/dismissable-layer.mjs`
    // `trackDismissableElement`'s `func = defer ? raf : ...`). Without
    // flushing one rAF tick, fireEvent.keyDown(document, ...) lands
    // before the listener attaches and `onOpenChange` never fires.
    await act(async () => {
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))
    })

    await act(async () => {
      fireEvent.keyDown(document, { key: "Escape" })
    })

    expect(onClose).toHaveBeenCalled()
    expect(onApply).not.toHaveBeenCalled()
  })
})

// --- 2. all 5 section headers render ---------------------------------------

describe("FilterModal — 5 sections render (REQ-7 acceptance bullet 2)", () => {
  it("renders the 5 locked section headers in spec order", () => {
    renderModal({ isOpen: true })

    // Use byRole=heading to anchor on real header elements (each section's
    // <Heading>); the order is asserted by reading them in DOM order.
    const headings = screen.getAllByRole("heading").map((h) => h.textContent?.trim() ?? "")
    expect(headings).toEqual(
      expect.arrayContaining(["Vehicle Identity", "Engine + Fuel", "Geography", "Owner", "Dates"]),
    )
    // And the order matches the spec § "Modal sections (locked)".
    const fiveSections = headings.filter((h) =>
      ["Vehicle Identity", "Engine + Fuel", "Geography", "Owner", "Dates"].includes(h),
    )
    expect(fiveSections).toEqual([
      "Vehicle Identity",
      "Engine + Fuel",
      "Geography",
      "Owner",
      "Dates",
    ])
  })
})

// --- 3. pending edits don't fire onApply --------------------------------

describe("FilterModal — pending edits stay local (REQ-7 acceptance bullet 3)", () => {
  it("does NOT fire onApply when a Make checkbox toggles in the modal", async () => {
    const { onApply } = renderModal({ isOpen: true })

    // The Make multi-select renders BMW + AUDI + … as labelled checkboxes.
    await clickCheckbox(/^BMW$/)
    await clickCheckbox(/^AUDI$/)

    expect(onApply).not.toHaveBeenCalled()
  })
})

// --- 4. Cancel discards pending state ------------------------------------

describe("FilterModal — Cancel discards (REQ-7 acceptance bullet 4)", () => {
  it("calls onClose without onApply when Cancel is clicked after pending edits", async () => {
    const { onApply, onClose } = renderModal({ isOpen: true })

    await clickCheckbox(/^BMW$/)
    clickByName(/^cancel$/i)

    expect(onApply).not.toHaveBeenCalled()
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})

// --- 5. Clear all empties everything; Apply emits {} ---------------------

describe("FilterModal — Clear all (REQ-7 acceptance bullet 5)", () => {
  it("Clear all wipes pending state; subsequent Apply emits an empty FilterSpec", async () => {
    const { onApply, onClose } = renderModal({
      isOpen: true,
      initialSpec: { marke: { in: ["BMW", "AUDI"] } },
    })

    // Initial state: BMW + AUDI checkboxes are CHECKED.
    expect(screen.getByRole("checkbox", { name: /^BMW$/ })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: /^AUDI$/ })).toBeChecked()

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /^clear all$/i }))
    })

    // After Clear all, the BMW + AUDI checkboxes are UN-checked.
    expect(screen.getByRole("checkbox", { name: /^BMW$/ })).not.toBeChecked()
    expect(screen.getByRole("checkbox", { name: /^AUDI$/ })).not.toBeChecked()

    // Apply now fires onApply({}).
    clickByName(/^apply$/i)
    expect(onApply).toHaveBeenCalledTimes(1)
    expect(onApply).toHaveBeenCalledWith({})
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})

// --- 6. Apply with populated spec emits the right shape -----------------

describe("FilterModal — Apply emits FilterSpec (REQ-7 acceptance bullet 6)", () => {
  it("emits onApply({ marke: { in: ['BMW', 'AUDI'] } }) after picking two makes", async () => {
    const { onApply, onClose } = renderModal({ isOpen: true })

    await clickCheckbox(/^BMW$/)
    await clickCheckbox(/^AUDI$/)

    clickByName(/^apply$/i)

    expect(onApply).toHaveBeenCalledTimes(1)
    const applied = onApply.mock.calls[0][0] as FilterSpec
    // The spec is { marke: { in: ["BMW", "AUDI"] } } — order is insertion
    // order on the spec; we sort for assert stability.
    expect(applied.marke?.in.slice().sort()).toEqual(["AUDI", "BMW"])
    // No other dim is set.
    expect(Object.keys(applied)).toEqual(["marke"])
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})

// --- extras (spec-implied): re-open reseeds, debounce, aria-labelledby ----

describe("FilterModal — re-open reseeds pending state from initialSpec", () => {
  it("opening with a new initialSpec replaces stale pending state", async () => {
    const onApply = vi.fn()
    const onClose = vi.fn()
    const { rerender } = renderWithProviders(
      <FilterModal
        isOpen={true}
        initialSpec={{ marke: { in: ["BMW"] } }}
        onApply={onApply}
        onClose={onClose}
      />,
    )

    // Pending state mirrors initial: BMW checked.
    expect(screen.getByRole("checkbox", { name: /^BMW$/ })).toBeChecked()

    // User edits — toggles AUDI on. Then closes WITHOUT applying.
    await clickCheckbox(/^AUDI$/)
    expect(screen.getByRole("checkbox", { name: /^AUDI$/ })).toBeChecked()

    rerender(
      <FilterModal
        isOpen={false}
        initialSpec={{ marke: { in: ["BMW"] } }}
        onApply={onApply}
        onClose={onClose}
      />,
    )

    // Re-open with a DIFFERENT initialSpec.
    rerender(
      <FilterModal
        isOpen={true}
        initialSpec={{ marke: { in: ["AUDI"] } }}
        onApply={onApply}
        onClose={onClose}
      />,
    )

    // Pending state must reflect the new initialSpec — BMW UN-checked,
    // AUDI checked. The stale "AUDI was toggled by the user before close"
    // pending state is gone.
    expect(screen.getByRole("checkbox", { name: /^BMW$/ })).not.toBeChecked()
    expect(screen.getByRole("checkbox", { name: /^AUDI$/ })).toBeChecked()
  })
})

describe("FilterModal — komercinis_pav debounce (300ms)", () => {
  it("typing in the Model input does NOT update pending komercinis_pav until 300ms have elapsed", () => {
    vi.useFakeTimers()

    const onApply = vi.fn()
    renderWithProviders(
      <FilterModal isOpen={true} initialSpec={{}} onApply={onApply} onClose={vi.fn()} />,
    )

    // The Model input is a free-text input labelled "Model".
    const input = screen.getByLabelText(/^model$/i) as HTMLInputElement
    fireEvent.change(input, { target: { value: "M3" } })

    // Apply immediately — the debounce window has NOT elapsed; pending
    // komercinis_pav must still be empty.
    fireEvent.click(screen.getByRole("button", { name: /^apply$/i }))

    expect(onApply).toHaveBeenCalledTimes(1)
    const before = onApply.mock.calls[0][0] as FilterSpec
    expect(before.komercinis_pav).toBeUndefined()

    onApply.mockClear()

    // Now type again, advance past the debounce window, then Apply — the
    // pending value should land in the spec.
    fireEvent.change(input, { target: { value: "M3" } })
    act(() => {
      vi.advanceTimersByTime(300)
    })
    fireEvent.click(screen.getByRole("button", { name: /^apply$/i }))

    expect(onApply).toHaveBeenCalledTimes(1)
    const after = onApply.mock.calls[0][0] as FilterSpec
    expect(after.komercinis_pav).toEqual({ contains: "M3" })
  })
})

describe("FilterModal — a11y aria-labelledby on the dialog", () => {
  it("the dialog title is associated with the dialog via aria-labelledby", () => {
    renderModal({ isOpen: true })

    const dialog = screen.getByRole("dialog")
    const labelledBy = dialog.getAttribute("aria-labelledby")
    expect(labelledBy).toBeTruthy()

    const titleEl = document.getElementById(labelledBy!)
    expect(titleEl).not.toBeNull()
    // The title text matches the modal's purpose ("Filters").
    expect(within(titleEl as HTMLElement).getByText(/filters/i)).toBeInTheDocument()
  })
})
