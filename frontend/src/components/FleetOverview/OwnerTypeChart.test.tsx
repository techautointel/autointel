// T06 unit tests for the OwnerTypeChart Recharts component.
//
// REQ-10 acceptance: "by-owner-type (pie, 2 slices)" — Fizinis vs Juridinis.
// The unit test asserts the `<PieChart>` primitive renders with one
// `recharts-pie-sector` per row.
//
// jsdom + Recharts polyfills follow the same pattern as
// `CategoryChart.test.tsx`.
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { renderWithProviders } from "@/test/renderWithProviders"

import { OwnerTypeChart } from "./OwnerTypeChart"
import type { OwnerTypeStatItem } from "@/lib/dashboard"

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
})

describe("OwnerTypeChart — T06", () => {
  it("renders a Recharts PieChart with 2 slices for the Fizinis vs Juridinis split", () => {
    const data: OwnerTypeStatItem[] = [
      { vald_tipas_code: "Fizinis", count: 80 },
      { vald_tipas_code: "Juridinis", count: 20 },
    ]
    const { container } = renderWithProviders(<OwnerTypeChart data={data} />)

    expect(container.querySelector(".recharts-surface")).toBeInTheDocument()
    expect(container.querySelectorAll(".recharts-pie-sector")).toHaveLength(2)
  })
})
