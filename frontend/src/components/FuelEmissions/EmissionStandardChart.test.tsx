/// <reference types="node" />
// T08 unit tests for FuelEmissions/EmissionStandardChart (widget #3 — REQ-11
// sibling-hook reuse).
//
// Acceptance:
// 1. The component imports `dashboardStatsByEmissionStandardQueryOptions`
//    from `@/lib/dashboard` (string-match against this file's source).
// 2. Rendered inside `QueryClientProvider` with mocked `fetch`, the
//    component issues exactly one GET to `/api/v1/vehicles/stats/by-emission-standard`.
// 3. All 8 byte-exact Euro labels render in fixed sibling order.
// 4. NO local `fetch(.*by-emission-standard)` literal exists anywhere
//    under `frontend/src/components/FuelEmissions/` (glob + readFileSync +
//    regex; fails if a duplicate fetcher is introduced).
//
// Node-types note: this test file uses the `node:fs` / `node:path` APIs
// for the source-file grep assertions (REQ-11 cross-stack invariant
// check). The triple-slash reference above pulls in `@types/node` (the
// package is already installed; the project tsconfig opts in via vitest's
// runtime, so we just have to opt in for the type-checker explicitly).

import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { EmissionStandardChart } from "./EmissionStandardChart"

// Resolve absolute paths relative to this test file so the assertions are
// stable regardless of cwd at run-time. Uses ESM-friendly
// `import.meta.url` -> filesystem path conversion (the file ships under
// vite's ESM bundler; `__dirname` is not a global in this environment).
const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const CHART_FILE = path.resolve(__dirname, "EmissionStandardChart.tsx")
const FUEL_EMISSIONS_DIR = path.resolve(__dirname)

let originalResizeObserver: typeof globalThis.ResizeObserver | undefined
let originalGetBoundingClientRect: typeof Element.prototype.getBoundingClientRect

class ResizeObserverPolyfill {
  private callback: ResizeObserverCallback
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback
  }
  observe(target: Element) {
    const rect = {
      x: 0,
      y: 0,
      width: 400,
      height: 300,
      top: 0,
      left: 0,
      right: 400,
      bottom: 300,
      toJSON() {},
    }
    this.callback(
      [
        {
          target,
          contentRect: rect as DOMRectReadOnly,
          borderBoxSize: [],
          contentBoxSize: [],
          devicePixelContentBoxSize: [],
        },
      ],
      this as unknown as ResizeObserver,
    )
  }
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  originalResizeObserver = globalThis.ResizeObserver
  globalThis.ResizeObserver = ResizeObserverPolyfill as unknown as typeof globalThis.ResizeObserver

  originalGetBoundingClientRect = Element.prototype.getBoundingClientRect
  Element.prototype.getBoundingClientRect = function () {
    return {
      x: 0,
      y: 0,
      width: 400,
      height: 300,
      top: 0,
      left: 0,
      right: 400,
      bottom: 300,
      toJSON() {},
    }
  }
})

afterEach(() => {
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
  vi.restoreAllMocks()
})

const FIXED_ORDER = [
  "Euro 1",
  "Euro 2",
  "Euro 3",
  "Euro 4",
  "Euro 5",
  "Euro 6",
  "Other",
  "Unknown",
] as const

function makeOkResponse(): Response {
  return new Response(
    JSON.stringify({
      snapshot_date: "2026-01-01",
      items: FIXED_ORDER.map((emission_standard, i) => ({
        emission_standard,
        // Mix at least one zero count so the "8 bars including zero-count"
        // invariant is exercised.
        count: i === 1 ? 0 : 5 + i,
      })),
    }),
    { status: 200, headers: { "content-type": "application/json" } },
  )
}

describe("FuelEmissions/EmissionStandardChart (widget #3) — T08", () => {
  it("imports the sibling-owned query factory from `@/lib/dashboard`", () => {
    // REQ-11: the component MUST consume the sibling factory (not a local
    // fetcher). Assert the literal import in the source file so a future
    // edit that inlines a fetcher fails the gate.
    const source = fs.readFileSync(CHART_FILE, "utf-8")
    expect(source).toMatch(/from\s+["']@\/lib\/dashboard["']/)
    expect(source).toContain("dashboardStatsByEmissionStandardQueryOptions")
  })

  it("does NOT define a duplicate fetcher under `components/FuelEmissions/`", () => {
    // REQ-11 grep-test: scan every non-test .ts(x) file in this folder
    // for a literal `fetch(...by-emission-standard...)` *string-literal
    // URL* — i.e. a duplicate fetcher passing the URL inside quotes. If
    // found, the gate must fail.
    //
    // Strip line + block comments before matching so the rule only fires
    // on actual code (the comment block in the source files documenting
    // the rule is allowed).
    const stripComments = (text: string): string =>
      text
        .replace(/\/\*[\s\S]*?\*\//g, "") // /* block comments */
        .replace(/^\s*\/\/.*$/gm, "") // // line comments

    const entries: fs.Dirent[] = fs.readdirSync(FUEL_EMISSIONS_DIR, { withFileTypes: true })
    const sourceFiles = entries
      .filter(
        (d: fs.Dirent) => d.isFile() && /\.tsx?$/.test(d.name) && !/\.test\.tsx?$/.test(d.name),
      )
      .map((d: fs.Dirent) => path.join(FUEL_EMISSIONS_DIR, d.name))

    const offenders: string[] = []
    for (const file of sourceFiles) {
      const text = stripComments(fs.readFileSync(file, "utf-8"))
      // Match `fetch("...by-emission-standard...")` or
      // `fetch('...by-emission-standard...')` (any quote style) —
      // requires the URL to appear inside a string literal so it's an
      // actual GET, not a documentation reference.
      if (/fetch\(\s*[`'"][^`'"]*by-emission-standard/i.test(text)) {
        offenders.push(file)
      }
    }
    expect(offenders).toEqual([])
  })

  // Helper: wait for the post-fetch render. Recharts' `<XAxis>` tick text
  // is wrapped in `<tspan>` children that jsdom does NOT concatenate into
  // a flat `textContent`, so `findByText("Euro 1")` returns nothing. We
  // instead poll for the 8 `<path name=...>` per-bar attributes that
  // Recharts emits as soon as `useQuery`'s `data` resolves — the same
  // canonical approach used by `FleetOverview/EmissionStandardChart.test.tsx`.
  const waitForBars = async (container: HTMLElement) => {
    const { waitFor } = await import("@testing-library/react")
    return waitFor(() => {
      const rects = container.querySelectorAll(".recharts-bar-rectangle path")
      expect(rects.length).toBe(8)
      return rects
    })
  }

  it("fetches `/api/v1/vehicles/stats/by-emission-standard` exactly once", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(() => Promise.resolve(makeOkResponse()))

    const { container } = renderWithProviders(<EmissionStandardChart />)
    await waitForBars(container)

    const calls = fetchSpy.mock.calls.map(([input]) =>
      typeof input === "string" ? input : (input as Request).url,
    )
    const targetCalls = calls.filter((u) =>
      u.includes("/api/v1/vehicles/stats/by-emission-standard"),
    )
    expect(targetCalls).toHaveLength(1)
    expect(targetCalls[0]).toBe("/api/v1/vehicles/stats/by-emission-standard")
  })

  it("renders all 8 Euro labels in fixed order, byte-exact", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => Promise.resolve(makeOkResponse()))

    const { container } = renderWithProviders(<EmissionStandardChart />)
    await waitForBars(container)

    // Each Recharts `<Bar>` rectangle wraps a `<path>` with the dataKey
    // value preserved verbatim on the `name` attribute — the canonical
    // way to assert byte-exact per-bar labels in jsdom (mirrors the
    // sibling spec's pattern in `FleetOverview/EmissionStandardChart.test.tsx`).
    const barRects = Array.from(
      container.querySelectorAll(".recharts-bar-rectangle path"),
    ) as SVGPathElement[]
    const barNames = barRects.map((node) => node.getAttribute("name") ?? "")

    expect(barNames).toEqual([...FIXED_ORDER])
  })

  it("attaches data-testid='chart-emission-standard' to the Card.Root", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => Promise.resolve(makeOkResponse()))

    const { container } = renderWithProviders(<EmissionStandardChart />)
    await waitForBars(container)

    expect(container.querySelector("[data-testid='chart-emission-standard']")).not.toBeNull()
  })
})
