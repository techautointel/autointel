// T08 unit tests for `<ChatDrawer>` — the right-side Chakra v3 Drawer
// that hosts the chat experience (REQ-7 / REQ-8 / REQ-9 / REQ-10 /
// REQ-11). Tests prime the `ChatContext` via a synthetic provider so we
// can drive the drawer's UI states deterministically without firing
// real network requests.
//
// Coverage:
//   - drawer closed by default (when `isOpen=false`, body not rendered)
//   - drawer renders when context flag is open + welcome empty state
//   - close button calls `closeDrawer`
//   - empty-state example prompts seed sendMessage on click
//   - typing + Enter triggers `sendMessage` with the typed text
//   - typing + Send button click triggers `sendMessage`
//   - while streaming: input disabled + Stop button visible
//   - clicking Stop calls `cancelStream`
//   - reasoning trail renders inside an assistant bubble (collapsed by default)
//   - chart frame renders a `<InlineChart>` (data-testid="inline-chart")
//   - error bubble renders with retry button; clicking retry resends last user message
//   - clear-conversation button calls `clearConversation`
//   - frozen strings are sourced from the module top (smoke import check)
//   - no hex literals appear in the rendered DOM (theme-token discipline)
//
// jsdom + Recharts compat: we polyfill ResizeObserver + getBoundingClientRect
// the same way `InlineChart.test.tsx` does, since one test renders an
// assistant bubble carrying a `ChartSpec`.

import { fireEvent, screen, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import type { ChatErrorPayload, ChartSpec } from "@/lib/chat"
import { renderWithProviders } from "@/test/renderWithProviders"

import { ChatDrawer } from "./ChatDrawer"
import * as ChatContextModule from "@/contexts/ChatContext"
import {
  CLEAR_BUTTON_LABEL,
  CLOSE_BUTTON_LABEL,
  DRAWER_TITLE,
  EMPTY_STATE_HEADING,
  ERROR_TITLES,
  EXAMPLE_PROMPTS,
  INPUT_PLACEHOLDER,
  REASONING_TOGGLE_LABEL,
  RETRY_BUTTON_LABEL,
  SEND_BUTTON_LABEL,
  STOP_BUTTON_LABEL,
} from "./strings"

// ---------------------------------------------------------------------------
// jsdom polyfills (same pattern as InlineChart.test.tsx)
// ---------------------------------------------------------------------------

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
      width: 600,
      height: 400,
      top: 0,
      left: 0,
      right: 600,
      bottom: 400,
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

// jsdom doesn't implement Element.prototype.scrollIntoView; the
// `<MessageList>` auto-scroll calls it on every render. Keep a no-op
// at the prototype level for every test so the call is harmless;
// the auto-scroll describe block re-spies on its own copy when it
// needs to assert call counts.
const originalScrollIntoView = Element.prototype.scrollIntoView

beforeEach(() => {
  originalResizeObserver = globalThis.ResizeObserver
  globalThis.ResizeObserver = ResizeObserverPolyfill as unknown as typeof globalThis.ResizeObserver
  originalGetBoundingClientRect = Element.prototype.getBoundingClientRect
  Element.prototype.getBoundingClientRect = function () {
    return {
      x: 0,
      y: 0,
      width: 600,
      height: 400,
      top: 0,
      left: 0,
      right: 600,
      bottom: 400,
      toJSON() {},
    }
  }
  Element.prototype.scrollIntoView = vi.fn() as unknown as typeof Element.prototype.scrollIntoView
})

afterEach(() => {
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
  Element.prototype.scrollIntoView = originalScrollIntoView
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// Test harness — prime ChatContext via spied `useChatContext`
// ---------------------------------------------------------------------------

type ChatContextValue = ReturnType<typeof ChatContextModule.useChatContext>
type Bubble = ChatContextValue["messages"][number]

interface ChatContextOverrides {
  messages?: Bubble[]
  isStreaming?: boolean
  currentReasoning?: string[]
  lastError?: ChatErrorPayload | null
  isOpen?: boolean
}

function buildContextValue(overrides: ChatContextOverrides = {}) {
  return {
    messages: overrides.messages ?? [],
    isStreaming: overrides.isStreaming ?? false,
    currentReasoning: overrides.currentReasoning ?? [],
    lastError: overrides.lastError ?? null,
    isOpen: overrides.isOpen ?? false,
    sendMessage: vi.fn().mockResolvedValue(undefined),
    clearConversation: vi.fn(),
    cancelStream: vi.fn(),
    openDrawer: vi.fn(),
    closeDrawer: vi.fn(),
    toggleDrawer: vi.fn(),
  }
}

function renderDrawer(overrides: ChatContextOverrides = {}) {
  const ctx = buildContextValue(overrides)
  vi.spyOn(ChatContextModule, "useChatContext").mockReturnValue(ctx)
  const result = renderWithProviders(<ChatDrawer />)
  return { ...result, ctx }
}

// ---------------------------------------------------------------------------
// Sample fixtures
// ---------------------------------------------------------------------------

const SAMPLE_CHART: ChartSpec = {
  type: "bar",
  title: "Top brands",
  data: [
    { brand: "BMW", count: 100 },
    { brand: "Audi", count: 80 },
  ],
  x_key: "brand",
  y_keys: ["count"],
  x_label: null,
  y_label: null,
  stacked: false,
}

// ---------------------------------------------------------------------------
// Drawer open/close
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — open/close", () => {
  it("does not render the drawer body when `isOpen=false`", () => {
    renderDrawer({ isOpen: false })

    // The drawer title is the canonical anchor for "drawer body is mounted".
    expect(screen.queryByText(DRAWER_TITLE)).toBeNull()
  })

  it("renders the drawer body when `isOpen=true`", () => {
    renderDrawer({ isOpen: true })

    expect(screen.getByText(DRAWER_TITLE)).toBeTruthy()
  })

  it("clicking the close button calls `closeDrawer`", () => {
    const { ctx } = renderDrawer({ isOpen: true })

    const closeBtn = screen.getByRole("button", { name: CLOSE_BUTTON_LABEL })
    fireEvent.click(closeBtn)

    expect(ctx.closeDrawer).toHaveBeenCalledTimes(1)
  })
})

// ---------------------------------------------------------------------------
// Empty state
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — empty state", () => {
  it("renders the welcome heading + example prompts when no messages", () => {
    renderDrawer({ isOpen: true, messages: [] })

    expect(screen.getByText(EMPTY_STATE_HEADING)).toBeTruthy()
    for (const prompt of EXAMPLE_PROMPTS) {
      expect(screen.getByRole("button", { name: prompt })).toBeTruthy()
    }
  })

  it("clicking an example prompt calls sendMessage with that prompt text", () => {
    const { ctx } = renderDrawer({ isOpen: true, messages: [] })

    const firstPrompt = EXAMPLE_PROMPTS[0]!
    fireEvent.click(screen.getByRole("button", { name: firstPrompt }))

    expect(ctx.sendMessage).toHaveBeenCalledWith(firstPrompt)
  })

  it("does NOT render the empty state when `messages.length > 0`", () => {
    renderDrawer({
      isOpen: true,
      messages: [{ role: "user", content: "Hi" }],
    })

    expect(screen.queryByText(EMPTY_STATE_HEADING)).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Sending messages
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — sending messages", () => {
  it("typing + Enter calls sendMessage", () => {
    const { ctx } = renderDrawer({ isOpen: true })

    const input = screen.getByPlaceholderText(INPUT_PLACEHOLDER) as HTMLTextAreaElement
    fireEvent.change(input, { target: { value: "How big is the fleet?" } })
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false })

    expect(ctx.sendMessage).toHaveBeenCalledWith("How big is the fleet?")
  })

  it("typing + Shift+Enter does NOT send (newline behavior)", () => {
    const { ctx } = renderDrawer({ isOpen: true })

    const input = screen.getByPlaceholderText(INPUT_PLACEHOLDER) as HTMLTextAreaElement
    fireEvent.change(input, { target: { value: "first line" } })
    fireEvent.keyDown(input, { key: "Enter", shiftKey: true })

    expect(ctx.sendMessage).not.toHaveBeenCalled()
  })

  it("typing + clicking the Send button calls sendMessage", () => {
    const { ctx } = renderDrawer({ isOpen: true })

    const input = screen.getByPlaceholderText(INPUT_PLACEHOLDER) as HTMLTextAreaElement
    fireEvent.change(input, { target: { value: "Show top brands" } })

    const sendBtn = screen.getByRole("button", { name: SEND_BUTTON_LABEL })
    fireEvent.click(sendBtn)

    expect(ctx.sendMessage).toHaveBeenCalledWith("Show top brands")
  })

  it("does not send when the input is empty / whitespace", () => {
    const { ctx } = renderDrawer({ isOpen: true })

    const input = screen.getByPlaceholderText(INPUT_PLACEHOLDER) as HTMLTextAreaElement
    fireEvent.change(input, { target: { value: "    " } })
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false })

    expect(ctx.sendMessage).not.toHaveBeenCalled()
  })
})

// ---------------------------------------------------------------------------
// Streaming state
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — streaming state", () => {
  it("disables the input while `isStreaming=true`", () => {
    renderDrawer({ isOpen: true, isStreaming: true })

    const input = screen.getByPlaceholderText(INPUT_PLACEHOLDER) as HTMLTextAreaElement
    expect(input.disabled).toBe(true)
  })

  it("renders the Stop button while streaming and hides the Send button", () => {
    renderDrawer({ isOpen: true, isStreaming: true })

    expect(screen.getByRole("button", { name: STOP_BUTTON_LABEL })).toBeTruthy()
    expect(screen.queryByRole("button", { name: SEND_BUTTON_LABEL })).toBeNull()
  })

  it("clicking Stop calls `cancelStream`", () => {
    const { ctx } = renderDrawer({ isOpen: true, isStreaming: true })

    fireEvent.click(screen.getByRole("button", { name: STOP_BUTTON_LABEL }))

    expect(ctx.cancelStream).toHaveBeenCalledTimes(1)
  })

  it("renders the Send button (not Stop) when not streaming", () => {
    renderDrawer({ isOpen: true, isStreaming: false })

    expect(screen.getByRole("button", { name: SEND_BUTTON_LABEL })).toBeTruthy()
    expect(screen.queryByRole("button", { name: STOP_BUTTON_LABEL })).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Thinking indicator (loader for in-flight assistant turn)
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — thinking indicator", () => {
  it("renders <ThinkingIndicator> in place of an empty assistant bubble", () => {
    renderDrawer({
      isOpen: true,
      isStreaming: true,
      messages: [
        { role: "user", content: "How many BMWs?" },
        // Assistant turn just spawned — no text + no charts yet.
        { role: "assistant", content: "", reasoning: [], charts: [] },
      ],
    })

    expect(screen.getByTestId("chat-thinking-indicator")).toBeInTheDocument()
    // Empty assistant bubble should NOT also render — the indicator
    // replaces the bubble entirely while waiting for content.
    expect(screen.queryByTestId("chat-assistant-bubble")).toBeNull()
  })

  it("swaps the indicator for a real <AssistantBubble> once content arrives", () => {
    renderDrawer({
      isOpen: true,
      isStreaming: true,
      messages: [
        { role: "user", content: "How many BMWs?" },
        {
          role: "assistant",
          content: "There are 35,132 BMWs in Kaunas.",
          reasoning: [],
          charts: [],
        },
      ],
    })

    expect(screen.queryByTestId("chat-thinking-indicator")).toBeNull()
    expect(screen.getByTestId("chat-assistant-bubble")).toBeInTheDocument()
  })

  it("indicator replaces the bubble even when reasoning has streamed in (only text/charts count)", () => {
    renderDrawer({
      isOpen: true,
      isStreaming: true,
      messages: [
        { role: "user", content: "How many BMWs?" },
        // Reasoning frames have arrived but text hasn't yet — this is
        // still the "thinking" state.
        {
          role: "assistant",
          content: "",
          reasoning: ["Calling get_top_brands(marke=BMW)"],
          charts: [],
        },
      ],
    })

    expect(screen.getByTestId("chat-thinking-indicator")).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Reasoning trail
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — reasoning trail", () => {
  it("renders a collapsible reasoning trail above the answer in an assistant bubble", () => {
    renderDrawer({
      isOpen: true,
      messages: [
        { role: "user", content: "How many BMWs?" },
        {
          role: "assistant",
          content: "There are 1,234 BMWs in the fleet.",
          reasoning: ["Calling get_top_brands(marke=BMW, year_from=2026)"],
          charts: [],
        },
      ],
    })

    // The trail is a `<details>` element with the `REASONING_TOGGLE_LABEL`
    // summary. Collapsed by default → the inner reasoning lines are present
    // in the DOM but the details element is not `open`.
    const summaries = screen.getAllByText(REASONING_TOGGLE_LABEL)
    expect(summaries.length).toBeGreaterThan(0)
    const details = summaries[0]!.closest("details")
    expect(details).toBeTruthy()
    expect((details as HTMLDetailsElement).open).toBe(false)

    // Reasoning text is in the DOM (just hidden by the closed <details>).
    expect(screen.getByText(/Calling get_top_brands/)).toBeTruthy()
  })

  it("does NOT render the reasoning toggle when an assistant bubble has no reasoning", () => {
    renderDrawer({
      isOpen: true,
      messages: [
        { role: "user", content: "Hi" },
        { role: "assistant", content: "Hello.", reasoning: [], charts: [] },
      ],
    })

    expect(screen.queryByText(REASONING_TOGGLE_LABEL)).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Inline charts
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — inline charts", () => {
  it("renders an <InlineChart> inside an assistant bubble carrying a chart spec", () => {
    renderDrawer({
      isOpen: true,
      messages: [
        { role: "user", content: "Show top brands" },
        {
          role: "assistant",
          content: "Here are the top brands.",
          reasoning: [],
          charts: [SAMPLE_CHART],
        },
      ],
    })

    // `InlineChart` exposes `data-testid="inline-chart"` on its outer card.
    const charts = screen.getAllByTestId("inline-chart")
    expect(charts.length).toBeGreaterThan(0)
    expect(within(charts[0]!).getByText("Top brands")).toBeTruthy()
  })
})

// ---------------------------------------------------------------------------
// Error bubble + retry
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — error bubble + retry", () => {
  it("renders an inline error bubble with the mapped title when `lastError` is set", () => {
    renderDrawer({
      isOpen: true,
      messages: [{ role: "user", content: "What is going on?" }],
      lastError: { code: "vertex_quota", message: "Quota exceeded." } satisfies ChatErrorPayload,
    })

    expect(screen.getByText(ERROR_TITLES.vertex_quota)).toBeTruthy()
    expect(screen.getByText("Quota exceeded.")).toBeTruthy()
  })

  it("renders the retry control alongside the error bubble", () => {
    renderDrawer({
      isOpen: true,
      messages: [{ role: "user", content: "Hi" }],
      lastError: { code: "vertex_internal", message: "boom" } satisfies ChatErrorPayload,
    })

    expect(screen.getByRole("button", { name: RETRY_BUTTON_LABEL })).toBeTruthy()
  })

  it("clicking Retry resends the last user message", () => {
    const { ctx } = renderDrawer({
      isOpen: true,
      messages: [
        { role: "user", content: "First question" },
        { role: "assistant", content: "", reasoning: [], charts: [] },
        { role: "user", content: "Second question" },
      ],
      lastError: { code: "vertex_internal", message: "oops" } satisfies ChatErrorPayload,
    })

    fireEvent.click(screen.getByRole("button", { name: RETRY_BUTTON_LABEL }))

    expect(ctx.sendMessage).toHaveBeenCalledWith("Second question")
  })

  it("does NOT render the error bubble when `lastError` is null", () => {
    renderDrawer({ isOpen: true })

    expect(screen.queryByRole("button", { name: RETRY_BUTTON_LABEL })).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Clear conversation
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — auto-scroll", () => {
  // jsdom doesn't implement layout, so we spy on Element.prototype.scrollIntoView
  // and assert it was invoked when content arrives. The sentinel
  // `<div data-testid="chat-message-list-end" />` at the tail of MessageList
  // is the element scrollIntoView is called on; we verify the sentinel
  // exists and that scrollIntoView fires on initial mount + on subsequent
  // content growth (streaming text deltas, new messages).

  it("renders a tail sentinel and calls scrollIntoView on initial mount with messages", () => {
    const scrollSpy = vi.fn()
    Element.prototype.scrollIntoView =
      scrollSpy as unknown as typeof Element.prototype.scrollIntoView

    renderDrawer({
      isOpen: true,
      messages: [
        { role: "user", content: "Hi" },
        { role: "assistant", content: "Hello." },
      ],
    })

    // Sentinel mounted as last child of the message list.
    const sentinel = screen.getByTestId("chat-message-list-end")
    expect(sentinel).toBeInTheDocument()
    // scrollIntoView fired on initial render — at least once.
    expect(scrollSpy).toHaveBeenCalled()
  })

  it("calls scrollIntoView again when streaming text grows the last assistant message", () => {
    const scrollSpy = vi.fn()
    Element.prototype.scrollIntoView =
      scrollSpy as unknown as typeof Element.prototype.scrollIntoView

    const ctx1 = buildContextValue({
      isOpen: true,
      messages: [
        { role: "user", content: "Hi" },
        { role: "assistant", content: "Partial" },
      ],
    })
    const spy = vi.spyOn(ChatContextModule, "useChatContext").mockReturnValue(ctx1)
    const { rerender } = renderWithProviders(<ChatDrawer />)

    const callsAfterInitial = scrollSpy.mock.calls.length
    expect(callsAfterInitial).toBeGreaterThan(0)

    // Simulate a text-delta arriving — swap the mocked context for the
    // grown-content state and re-render.
    spy.mockReturnValue(
      buildContextValue({
        isOpen: true,
        messages: [
          { role: "user", content: "Hi" },
          { role: "assistant", content: "Partial-then-completed." },
        ],
      }),
    )
    rerender(<ChatDrawer />)

    expect(scrollSpy.mock.calls.length).toBeGreaterThan(callsAfterInitial)
  })
})

describe("<ChatDrawer> — clear conversation", () => {
  it("clicking Clear calls `clearConversation`", () => {
    const { ctx } = renderDrawer({
      isOpen: true,
      messages: [{ role: "user", content: "Hi" }],
    })

    fireEvent.click(screen.getByRole("button", { name: CLEAR_BUTTON_LABEL }))

    expect(ctx.clearConversation).toHaveBeenCalledTimes(1)
  })
})

// ---------------------------------------------------------------------------
// Theme-token discipline (no hex literals in the rendered DOM)
// ---------------------------------------------------------------------------

describe("<ChatDrawer> — theme tokens", () => {
  it("does not render any 6-digit hex literals as inline color/style attributes", () => {
    const { container } = renderDrawer({
      isOpen: true,
      messages: [
        { role: "user", content: "Hi" },
        {
          role: "assistant",
          content: "Hello.",
          reasoning: ["thinking"],
          charts: [],
        },
      ],
      lastError: { code: "vertex_internal", message: "x" } satisfies ChatErrorPayload,
    })

    // Walk every element's `style` attr and color-related attrs (`fill`,
    // `stroke`) and refuse 6-digit hex sequences. The dashboard-side
    // chart components apply this same regex sentinel.
    const elements = container.querySelectorAll<HTMLElement>("*")
    for (const el of elements) {
      const style = el.getAttribute("style") ?? ""
      const fill = el.getAttribute("fill") ?? ""
      const stroke = el.getAttribute("stroke") ?? ""
      const blob = `${style};${fill};${stroke}`
      expect(blob).not.toMatch(/#[0-9a-f]{6}/i)
    }
  })
})
