// T10 — AI fleet-chat cross-page-navigation integration test.
//
// Proves REQ-13 end-to-end: the chat thread + drawer state survive SPA
// route changes. The provider is mounted at the root in `routes/__root.tsx`,
// so navigating between routes never unmounts it. This test mounts a
// synthetic router that mirrors the production root tree (`<ChatProvider>`
// + `<ChatDrawer />` + `<Outlet />`) and exercises:
//
//   1. Send → assistant frames render → close drawer → navigate → reopen →
//      transcript still present.
//   2. Drawer left open across navigation stays open + transcript visible.
//   3. `clearConversation()` resets state and the empty state survives
//      navigation.
//   4. Mid-stream navigation: streaming continues while route changes
//      (the provider lives at root; navigation does not unmount it nor
//      cancel its in-flight `AbortController`). The test documents this
//      exact behaviour the implementation exhibits.
//
// File-naming: `ChatIntegration.test.tsx` lives in `components/Chat/`,
// outside the `routes/` tree, so the TanStack Router vite plugin's
// `routeFileIgnorePrefix` rule does NOT apply — no leading `-` is needed.
//
// Mocking pattern:
//   - `vi.mock("@/lib/chat", ...)` swaps the module-level `streamChat`
//     export for a controllable async-iterable factory the tests can
//     re-arm per scenario. Wire types are re-exported from the real
//     module so other consumers (the provider, the wire types) stay
//     real.
//   - The real `<ChatProvider>` is used — this is a true integration
//     test asserting the provider survives navigation. Mocking the
//     provider would defeat the test's purpose.
//   - Auth: not exercised. The synthetic router does NOT mount the real
//     `_layout` (which would require a `currentUser` query); the route
//     tree carries stub `/regional` and `/import-origins` components
//     directly under the synthetic root.
//
// jsdom + Recharts caveat: the chart frame in the happy path triggers
// `<InlineChart>` rendering, which uses `<ResponsiveContainer>` (Recharts).
// jsdom returns 0×0 for `getBoundingClientRect` + lacks `ResizeObserver`,
// so we install the same polyfills the route flow tests use to keep the
// chart from collapsing to zero size.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import {
  Outlet,
  RouterProvider,
  createMemoryHistory,
  createRootRouteWithContext,
  createRoute,
  createRouter,
} from "@tanstack/react-router"
import { act, fireEvent, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { ChatDrawer } from "@/components/Chat/ChatDrawer"
import {
  CLEAR_BUTTON_LABEL,
  CLOSE_BUTTON_LABEL,
  SEND_BUTTON_LABEL,
  SIDEBAR_AI_LABEL,
} from "@/components/Chat/strings"
import { ChatProvider, useChatContext } from "@/contexts/ChatContext"
import type { ChatFrame, ChatRequest } from "@/lib/chat"
import { renderWithProviders } from "@/test/renderWithProviders"

// ---------------------------------------------------------------------------
// jsdom polyfills for Recharts ResponsiveContainer (chart frame branch)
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

// ---------------------------------------------------------------------------
// Mock @/lib/chat — swap `streamChat` for a controllable async-iterable
// factory; keep all other exports (ChatRequest types, error classes, …)
// real so the wire-level types stay anchored to the production module.
// ---------------------------------------------------------------------------

const streamChatMock =
  vi.fn<(request: ChatRequest, opts?: { signal?: AbortSignal }) => AsyncIterable<ChatFrame>>()

vi.mock("@/lib/chat", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/chat")>()
  return {
    ...actual,
    streamChat: (req: ChatRequest, opts?: { signal?: AbortSignal }) => streamChatMock(req, opts),
  }
})

// Build an async-iterable from a static list of frames. Mirrors the helper
// in `ChatContext.test.tsx`.
function asyncIterableFromFrames(frames: ChatFrame[]): AsyncIterable<ChatFrame> {
  return {
    async *[Symbol.asyncIterator]() {
      for (const frame of frames) yield frame
    },
  }
}

// Build a "blocking" async-iterable that yields the given prefix frames,
// then awaits `release` before yielding the trailer. Lets a test step in
// mid-stream and observe the partial bubble + drive navigation while the
// stream is still in flight.
function buildBlockingIterable(
  prefix: ChatFrame[],
  trailer: ChatFrame[],
): { iterable: AsyncIterable<ChatFrame>; release: () => void } {
  let releaseFn: (() => void) | null = null
  const releasePromise = new Promise<void>((resolve) => {
    releaseFn = resolve
  })
  return {
    iterable: {
      async *[Symbol.asyncIterator]() {
        for (const frame of prefix) yield frame
        await releasePromise
        for (const frame of trailer) yield frame
      },
    },
    release: () => {
      // Cast through `as` because TS's control-flow analysis can't see
      // that the closure above assigned `releaseFn`.
      const fn = releaseFn as (() => void) | null
      if (fn) fn()
    },
  }
}

// ---------------------------------------------------------------------------
// Synthetic router — mirrors `routes/__root.tsx` shape:
//   - Root route renders `<ChatProvider>{ <Outlet /> + <ChatDrawer /> }</…>`
//   - Two child routes: `/regional` + `/import-origins`. Stub components.
//   - A small inline "AI" trigger button + "Go to <route>" links inside
//     the root layout so the test can drive open/close + navigation
//     without pulling in the production sidebar (which would force a
//     `Sidebar.tsx` dependency on the auth `_layout` guard).
// ---------------------------------------------------------------------------

interface RouterTestContext {
  queryClient: QueryClient
}

function buildRouter({ initialPath }: { initialPath: string }) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  })

  const rootRoute = createRootRouteWithContext<RouterTestContext>()({
    component: () => (
      <ChatProvider>
        <RootLayout />
        <ChatDrawer />
      </ChatProvider>
    ),
  })

  const regionalRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/regional",
    component: function RegionalStub() {
      return <div data-testid="route-regional">regional stub</div>
    },
  })

  const importOriginsRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/import-origins",
    component: function ImportOriginsStub() {
      return <div data-testid="route-import-origins">import-origins stub</div>
    },
  })

  const routeTree = rootRoute.addChildren([regionalRoute, importOriginsRoute])

  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [initialPath] }),
    context: { queryClient },
  })

  return { router, queryClient }
}

// Top-of-tree layout: a small toolbar that mimics the sidebar's "AI" button
// (so the test can open the drawer with a click, like a real user would)
// plus the route `<Outlet />`. Kept inside this file (not pulled from
// `Sidebar.tsx`) to avoid the layout-route auth dependency.
function RootLayout() {
  const ctx = useChatContext()
  return (
    <div>
      <button
        type="button"
        aria-label={SIDEBAR_AI_LABEL}
        onClick={() => ctx.toggleDrawer()}
        data-testid="sidebar-ai-button"
      >
        {SIDEBAR_AI_LABEL}
      </button>
      <Outlet />
    </div>
  )
}

// ---------------------------------------------------------------------------
// Render helper — wraps the router in `renderWithProviders` (Chakra) +
// a fresh QueryClientProvider matching the router context. Returns the
// router so tests can drive `router.navigate(...)`.
// ---------------------------------------------------------------------------

function renderRouter({ initialPath }: { initialPath: string }) {
  const { router, queryClient } = buildRouter({ initialPath })
  const result = renderWithProviders(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
    { queryClient },
  )
  return { ...result, router, queryClient }
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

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
    } as DOMRect
  }
})

afterEach(() => {
  streamChatMock.mockReset()
  if (originalResizeObserver) {
    globalThis.ResizeObserver = originalResizeObserver
  }
  Element.prototype.getBoundingClientRect = originalGetBoundingClientRect
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// Helpers — drive the drawer via the same path a real user would
// ---------------------------------------------------------------------------

function getAiSidebarButton() {
  return screen.getByTestId("sidebar-ai-button")
}

async function openDrawer() {
  // The drawer body is rendered inside a Chakra `<Portal>` so it lives
  // outside the test root; either way `screen` queries against
  // `document.body` so it remains discoverable.
  fireEvent.click(getAiSidebarButton())
  await screen.findByTestId("chat-drawer-content")
}

function closeDrawer() {
  const closeBtn = screen.getByLabelText(CLOSE_BUTTON_LABEL)
  fireEvent.click(closeBtn)
}

async function sendMessageViaInput(text: string) {
  const input = (await screen.findByTestId("chat-input")) as HTMLTextAreaElement
  fireEvent.change(input, { target: { value: text } })
  const sendBtn = screen.getByLabelText(SEND_BUTTON_LABEL)
  fireEvent.click(sendBtn)
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("AI fleet-chat — cross-page-navigation integration (T10 / REQ-13)", () => {
  it("preserves the prior user message + assistant bubble when navigating between routes after the drawer is closed", async () => {
    // Arrange — deterministic frame sequence: reasoning → text → done.
    streamChatMock.mockReturnValueOnce(
      asyncIterableFromFrames([
        { type: "reasoning", value: "Calling stats_top_brands…" },
        { type: "text", value: "BMW leads in Kaunas." },
        { type: "done" },
      ]),
    )

    const { router } = renderRouter({ initialPath: "/regional" })

    // Confirm we're on /regional first.
    await screen.findByTestId("route-regional")

    // Act — open drawer, send a message, wait for the assistant bubble.
    await openDrawer()
    await sendMessageViaInput("Top brands in Kaunas?")

    await waitFor(() => {
      // User bubble carries the byte-exact prompt text.
      expect(screen.getByText("Top brands in Kaunas?")).toBeInTheDocument()
      // Assistant bubble carries the streamed text.
      expect(screen.getByText("BMW leads in Kaunas.")).toBeInTheDocument()
    })

    // Close the drawer.
    closeDrawer()
    await waitFor(() => {
      expect(screen.queryByTestId("chat-drawer-content")).toBeNull()
    })

    // Navigate to /import-origins.
    await act(async () => {
      await router.navigate({ to: "/import-origins" })
    })
    await screen.findByTestId("route-import-origins")

    // Reopen the drawer.
    await openDrawer()

    // Assert — prior user message + assistant bubble still present in the
    // transcript. This proves the provider survived navigation (REQ-13).
    expect(screen.getByText("Top brands in Kaunas?")).toBeInTheDocument()
    expect(screen.getByText("BMW leads in Kaunas.")).toBeInTheDocument()
  })

  it("keeps the drawer open + transcript visible across navigation when the drawer is left open", async () => {
    streamChatMock.mockReturnValueOnce(
      asyncIterableFromFrames([{ type: "text", value: "Answer 1." }, { type: "done" }]),
    )

    const { router } = renderRouter({ initialPath: "/regional" })
    await screen.findByTestId("route-regional")

    await openDrawer()
    await sendMessageViaInput("Question 1?")

    await waitFor(() => {
      expect(screen.getByText("Answer 1.")).toBeInTheDocument()
    })

    // Navigate WITHOUT closing the drawer.
    await act(async () => {
      await router.navigate({ to: "/import-origins" })
    })
    await screen.findByTestId("route-import-origins")

    // Drawer is still mounted; transcript is still visible.
    expect(screen.getByTestId("chat-drawer-content")).toBeInTheDocument()
    expect(screen.getByText("Question 1?")).toBeInTheDocument()
    expect(screen.getByText("Answer 1.")).toBeInTheDocument()

    // Navigate again, drawer state is still preserved.
    await act(async () => {
      await router.navigate({ to: "/regional" })
    })
    await screen.findByTestId("route-regional")
    expect(screen.getByTestId("chat-drawer-content")).toBeInTheDocument()
    expect(screen.getByText("Answer 1.")).toBeInTheDocument()
  })

  it("clearConversation empties the transcript and the empty state survives navigation", async () => {
    streamChatMock.mockReturnValueOnce(
      asyncIterableFromFrames([{ type: "text", value: "Answer body." }, { type: "done" }]),
    )

    const { router } = renderRouter({ initialPath: "/regional" })
    await screen.findByTestId("route-regional")

    await openDrawer()
    await sendMessageViaInput("First question?")

    await waitFor(() => {
      expect(screen.getByText("Answer body.")).toBeInTheDocument()
    })

    // Click "Clear conversation".
    const clearBtn = screen.getByLabelText(CLEAR_BUTTON_LABEL)
    fireEvent.click(clearBtn)

    // Assistant + user bubbles are gone; empty state appears.
    await waitFor(() => {
      expect(screen.queryByText("First question?")).toBeNull()
      expect(screen.queryByText("Answer body.")).toBeNull()
      expect(screen.getByTestId("chat-empty-state")).toBeInTheDocument()
    })

    // Navigate; empty state still shown.
    await act(async () => {
      await router.navigate({ to: "/import-origins" })
    })
    await screen.findByTestId("route-import-origins")

    expect(screen.getByTestId("chat-empty-state")).toBeInTheDocument()
    expect(screen.queryByText("First question?")).toBeNull()
    expect(screen.queryByText("Answer body.")).toBeNull()
  })

  it("streaming continues across mid-stream navigation — partial content is preserved and the trailer eventually lands", async () => {
    // Document the implementation's actual mid-stream-navigation behaviour:
    // the `<ChatProvider>` lives at the synthetic root and is NOT unmounted
    // by `router.navigate`, so the in-flight async iterator + AbortController
    // both survive. Streaming therefore CONTINUES to completion and the
    // trailing frames land on the original assistant bubble after the route
    // has changed. Tab close (provider unmount) is the only event that
    // discards the thread — explicitly out of scope for v1.
    const { iterable, release } = buildBlockingIterable(
      [{ type: "text", value: "partial " }],
      [{ type: "text", value: "completed." }, { type: "done" }],
    )
    streamChatMock.mockReturnValueOnce(iterable)

    const { router } = renderRouter({ initialPath: "/regional" })
    await screen.findByTestId("route-regional")

    await openDrawer()
    await sendMessageViaInput("Long question?")

    // Wait for the first (partial) frame to land.
    await waitFor(() => {
      expect(screen.getByText("partial")).toBeInTheDocument()
    })

    // Navigate mid-stream — drawer state + partial assistant content
    // persist across the route change.
    await act(async () => {
      await router.navigate({ to: "/import-origins" })
    })
    await screen.findByTestId("route-import-origins")

    expect(screen.getByTestId("chat-drawer-content")).toBeInTheDocument()
    // Partial text still on the original assistant bubble.
    expect(screen.getByText("partial")).toBeInTheDocument()

    // Release the trailer; assert streaming completes and the joined
    // assistant content lands. The bubble's text is split across two text
    // nodes ("partial " + "completed."), so query by the joined text via a
    // function matcher against the bubble container.
    await act(async () => {
      release()
      // Yield the microtask queue so the awaited generator resumes.
      await Promise.resolve()
    })

    await waitFor(() => {
      const assistantBubble = screen.getByTestId("chat-assistant-bubble")
      // Use textContent to merge the split text nodes.
      expect(assistantBubble.textContent ?? "").toContain("partial completed.")
    })
  })
})
