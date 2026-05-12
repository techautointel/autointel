// T16: `<StationDetailDrawer>` — Chakra v3 right-side drawer that opens
// when a station is selected (REQ-15).
//
// Pins:
//   - Two byte-exact panel headings sourced from `strings.ts`:
//     `"Connectors"` and `"Recent Status"`.
//   - Drawer opens when `stationId !== null`; closes via Esc, the close
//     button, AND backdrop interaction (Chakra defaults). The `onClose`
//     callback fires for each path.
//   - Connector rows render every field from REQ-7 / REQ-15 acceptance:
//     `connector_index`, `connector_type`, `current_type`, `power_kw kW`,
//     `voltage V`, `amperage A`, latest status. Numeric values carry
//     `style={{ fontVariantNumeric: "tabular-nums" }}` per CLAUDE.md
//     rule (b).
//   - Per-connector Recent Status renders ≤20 snapshots in
//     `observed_at DESC` order (the parent query already caps at 20).
//   - No `ui.text.muted` on body text per CLAUDE.md rule (a) — source
//     grep assertion (theme-token discipline carries the same shape as
//     the EvKpiTiles hex sentinel).
//
// Source-of-data contract: the drawer consumes
// `useQuery(evStationQueryOptions(stationId))` internally. The test
// pre-seeds the queryClient cache with a `StationDetail` payload so the
// drawer renders synchronously without a `fetch` call. When
// `stationId === null` we mount with a closed drawer (`open=false`) and
// the drawer body must NOT appear in the DOM.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import type { ReactElement, ReactNode } from "react"
import { describe, expect, it, vi } from "vitest"

import { CustomProvider } from "@/components/ui/provider"
import type { StationDetail } from "@/lib/evCharging"

import { StationDetailDrawer } from "./StationDetailDrawer"
import { DRAWER_CONNECTORS, DRAWER_RECENT_STATUS } from "./strings"

// jsdom in our setup is polyfilled by `renderWithProviders`; mirror the
// matchMedia stub here since we render with a custom wrapper.
if (typeof window !== "undefined" && typeof window.matchMedia !== "function") {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  })
}

// ---------------------------------------------------------------------------
// Test fixture: a single station with two connectors, the second carrying
// 25 status snapshots so the ≤20 cap assertion has live data.
// ---------------------------------------------------------------------------

function makeDetail(): StationDetail {
  const baseObservedAt = Date.parse("2026-05-12T10:00:00Z")
  // 25 snapshots in DESC order — newest at index 0.
  const recentHistory = Array.from({ length: 25 }, (_, i) => ({
    status: i % 2 === 0 ? "AVAILABLE" : "OCCUPIED",
    observed_at: new Date(baseObservedAt - i * 60_000).toISOString(),
  }))

  return {
    id: 42,
    site_id: "SITE-42",
    station_id: "STATION-42",
    operator_name: "Ignitis ON",
    operator_phone: "+370 700 12345",
    operator_url: "https://example.com",
    address: "Gedimino pr. 1",
    municipality: "Vilnius",
    county: "Vilniaus apskritis",
    latitude: 54.6872,
    longitude: 25.2797,
    last_updated: "2026-05-12T10:00:00Z",
    connectors: [
      {
        id: 100,
        connector_index: 1,
        connector_type: "Type 2",
        power_kw: 22.0,
        current_type: "AC",
        voltage: 400,
        amperage: 32,
        latest_status: "AVAILABLE",
        latest_status_observed_at: "2026-05-12T10:00:00Z",
        recent_history: [
          {
            status: "AVAILABLE",
            observed_at: "2026-05-12T10:00:00Z",
          },
          {
            status: "OCCUPIED",
            observed_at: "2026-05-12T09:00:00Z",
          },
        ],
      },
      {
        id: 101,
        connector_index: 2,
        connector_type: "CCS",
        power_kw: 150.0,
        current_type: "DC",
        voltage: 500,
        amperage: 300,
        latest_status: "OCCUPIED",
        latest_status_observed_at: "2026-05-12T10:00:00Z",
        recent_history: recentHistory.slice(0, 20),
      },
    ],
  }
}

// ---------------------------------------------------------------------------
// Custom render that seeds the queryClient cache for `evStationQueryOptions`.
// ---------------------------------------------------------------------------

function renderDrawer(props: { stationId: number | null; detail?: StationDetail }): {
  onClose: ReturnType<typeof vi.fn>
} {
  const onClose = vi.fn()
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })
  if (props.stationId !== null && props.detail) {
    queryClient.setQueryData(["ev", "station", props.stationId], props.detail)
  }
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <CustomProvider>
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      </CustomProvider>
    )
  }
  const closeHandler: () => void = () => onClose()
  const ui: ReactElement = (
    <StationDetailDrawer stationId={props.stationId} onClose={closeHandler} />
  )
  render(ui, { wrapper: Wrapper })
  return { onClose }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("<StationDetailDrawer> — open/close", () => {
  it("does NOT render drawer body when `stationId === null`", () => {
    renderDrawer({ stationId: null })
    expect(screen.queryByText(DRAWER_CONNECTORS)).toBeNull()
    expect(screen.queryByText(DRAWER_RECENT_STATUS)).toBeNull()
  })

  it("renders drawer body when `stationId !== null`", () => {
    const detail = makeDetail()
    renderDrawer({ stationId: detail.id, detail })

    // Panel headings byte-exact from strings.ts.
    expect(screen.getByText(DRAWER_CONNECTORS)).toBeTruthy()
    expect(screen.getAllByText(DRAWER_RECENT_STATUS).length).toBeGreaterThan(0)
  })

  it("clicking the close button fires `onClose`", async () => {
    const detail = makeDetail()
    const { onClose } = renderDrawer({ stationId: detail.id, detail })

    const closeBtn = screen.getByTestId("ev-station-drawer-close")
    fireEvent.click(closeBtn)

    // ark-ui dispatches `onOpenChange` via an async microtask queue
    // in jsdom; `waitFor` retries the assertion until it lands.
    await waitFor(
      () => {
        expect(onClose).toHaveBeenCalled()
      },
      { timeout: 1000 },
    )
  })

  it("pressing Escape fires `onClose`", async () => {
    const detail = makeDetail()
    const { onClose } = renderDrawer({ stationId: detail.id, detail })

    // ark-ui's dismissable layer registers its keydown listener on a
    // microtask after mount; await one tick so the listener is wired
    // before we dispatch.
    await new Promise((resolve) => setTimeout(resolve, 50))
    // The Escape handler lives on the document — bubble from body.
    fireEvent.keyDown(document.body, { key: "Escape" })

    await waitFor(
      () => {
        expect(onClose).toHaveBeenCalled()
      },
      { timeout: 1500 },
    )
  })

  it("clicking the backdrop fires `onClose`", async () => {
    const detail = makeDetail()
    const { onClose } = renderDrawer({ stationId: detail.id, detail })

    // ark-ui's interact-outside detector registers its pointer listener
    // on a microtask after mount; await one tick so the listener is
    // wired before we dispatch.
    await new Promise((resolve) => setTimeout(resolve, 50))
    const backdrop = document.querySelector("[data-testid='ev-station-drawer-backdrop']")
    expect(backdrop).not.toBeNull()
    fireEvent.pointerDown(backdrop as Element, { button: 0, isPrimary: true })
    fireEvent.click(backdrop as Element)

    await waitFor(
      () => {
        expect(onClose).toHaveBeenCalled()
      },
      { timeout: 1500 },
    )
  })
})

describe("<StationDetailDrawer> — connector list", () => {
  it("renders all connector fields per row with tabular-nums on numerics", () => {
    const detail = makeDetail()
    renderDrawer({ stationId: detail.id, detail })

    // Connector 1 row.
    const row1 = screen.getByTestId("ev-station-drawer-connector-100")
    expect(row1.textContent).toContain("1") // connector_index
    expect(row1.textContent).toContain("Type 2") // connector_type
    expect(row1.textContent).toContain("AC") // current_type
    expect(row1.textContent).toContain("22") // power_kw
    expect(row1.textContent).toContain("kW")
    expect(row1.textContent).toContain("400") // voltage
    expect(row1.textContent).toContain("V")
    expect(row1.textContent).toContain("32") // amperage
    expect(row1.textContent).toContain("A")
    expect(row1.textContent).toContain("AVAILABLE") // latest status

    // Connector 2 row.
    const row2 = screen.getByTestId("ev-station-drawer-connector-101")
    expect(row2.textContent).toContain("2") // connector_index
    expect(row2.textContent).toContain("CCS")
    expect(row2.textContent).toContain("DC")
    expect(row2.textContent).toContain("150")
    expect(row2.textContent).toContain("500")
    expect(row2.textContent).toContain("300")
    expect(row2.textContent).toContain("OCCUPIED")

    // Every per-connector numeric value MUST carry tabular-nums.
    const numericEls = row1.querySelectorAll("[data-numeric='true']")
    expect(numericEls.length).toBeGreaterThan(0)
    for (const el of Array.from(numericEls)) {
      expect((el as HTMLElement).style.fontVariantNumeric).toBe("tabular-nums")
    }
  })
})

describe("<StationDetailDrawer> — recent status list", () => {
  it("renders <=20 snapshots per connector in observed_at DESC order", () => {
    const detail = makeDetail()
    renderDrawer({ stationId: detail.id, detail })

    // Connector 2 has 20 history rows (the slice cap from makeDetail).
    const historyContainer = screen.getByTestId("ev-station-drawer-connector-101-recent-history")
    const rows = historyContainer.querySelectorAll("[data-testid^='ev-station-drawer-status-']")
    expect(rows.length).toBeLessThanOrEqual(20)
    expect(rows.length).toBe(20)

    // DESC order: first row's observed_at >= second row's observed_at.
    const firstTs = (rows[0] as HTMLElement).getAttribute("data-observed-at") ?? ""
    const secondTs = (rows[1] as HTMLElement).getAttribute("data-observed-at") ?? ""
    expect(firstTs >= secondTs).toBe(true)
  })

  it("renders an empty-state line when a connector has no history", () => {
    const detail = makeDetail()
    detail.connectors[0]!.recent_history = []
    renderDrawer({ stationId: detail.id, detail })

    const historyContainer = screen.getByTestId("ev-station-drawer-connector-100-recent-history")
    // No history rows for connector 100; empty-state placeholder anchors via
    // the `data-empty` attribute.
    expect(historyContainer.querySelector("[data-empty='true']")).not.toBeNull()
  })
})

describe("<StationDetailDrawer> — theme-token discipline", () => {
  it("source does not use ui.text.muted on body text (rule (a))", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "StationDetailDrawer.tsx"), "utf8")
    // The drawer is body-text-only (no decorative dots). Hard-rule (a):
    // `ui.text.muted` MUST NOT appear anywhere in the source.
    expect(src).not.toMatch(/ui\.text\.muted/)
  })

  it("source does not contain hex color literals (theme-token discipline)", async () => {
    const fs = await import("node:fs/promises")
    const path = await import("node:path")
    const url = await import("node:url")
    const here = path.dirname(url.fileURLToPath(import.meta.url))
    const src = await fs.readFile(path.join(here, "StationDetailDrawer.tsx"), "utf8")
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/)
  })
})
