// Tests for ChatContext: the React context provider that owns the chat
// transcript + drawer state across route navigation (REQ-13).
//
// The provider is mounted at app root in `routes/__root.tsx`, so navigation
// between routes never unmounts it (T10 verifies this end-to-end). Here we
// exercise the imperative API (`sendMessage`, `clearConversation`,
// `cancelStream`, drawer toggles) by mocking `streamChat` to yield a
// deterministic frame sequence and asserting the state transitions.

import { act, renderHook, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"

import type { ChatFrame, ChatRequest } from "@/lib/chat"

import { ChatProvider, useChatContext } from "./ChatContext"

// ---------------------------------------------------------------------------
// Test harness — mock `streamChat` from `@/lib/chat`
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

afterEach(() => {
  streamChatMock.mockReset()
})

function asyncIterableFromFrames(frames: ChatFrame[]): AsyncIterable<ChatFrame> {
  return {
    async *[Symbol.asyncIterator]() {
      for (const frame of frames) yield frame
    },
  }
}

function Wrapper({ children }: { children: ReactNode }) {
  return <ChatProvider>{children}</ChatProvider>
}

// ---------------------------------------------------------------------------
// useChatContext — initial state
// ---------------------------------------------------------------------------

describe("ChatContext initial state", () => {
  it("starts with empty messages, drawer closed, no error, not streaming", () => {
    const { result } = renderHook(() => useChatContext(), { wrapper: Wrapper })

    expect(result.current.messages).toEqual([])
    expect(result.current.isOpen).toBe(false)
    expect(result.current.isStreaming).toBe(false)
    expect(result.current.lastError).toBeNull()
    expect(result.current.currentReasoning).toEqual([])
  })
})

// ---------------------------------------------------------------------------
// Drawer state
// ---------------------------------------------------------------------------

describe("ChatContext drawer state", () => {
  it("openDrawer / closeDrawer / toggleDrawer mutate isOpen", () => {
    const { result } = renderHook(() => useChatContext(), { wrapper: Wrapper })

    act(() => result.current.openDrawer())
    expect(result.current.isOpen).toBe(true)

    act(() => result.current.closeDrawer())
    expect(result.current.isOpen).toBe(false)

    act(() => result.current.toggleDrawer())
    expect(result.current.isOpen).toBe(true)
    act(() => result.current.toggleDrawer())
    expect(result.current.isOpen).toBe(false)
  })
})

// ---------------------------------------------------------------------------
// sendMessage — happy path: reasoning → chart → text deltas → done
// ---------------------------------------------------------------------------

describe("ChatContext sendMessage", () => {
  it("appends a user message, then streams reasoning + chart + text deltas + done into the assistant message", async () => {
    streamChatMock.mockReturnValueOnce(
      asyncIterableFromFrames([
        { type: "reasoning", value: "Calling get_top_brands" },
        {
          type: "chart",
          value: {
            type: "bar",
            title: "Top brands",
            data: [{ brand: "BMW", count: 100 }],
            x_key: "brand",
            y_keys: ["count"],
          },
        },
        { type: "text", value: "BMW " },
        { type: "text", value: "leads " },
        { type: "text", value: "with 100." },
        { type: "done" },
      ]),
    )

    const { result } = renderHook(() => useChatContext(), { wrapper: Wrapper })

    await act(async () => {
      await result.current.sendMessage("Top brands?")
    })

    // After completion: not streaming, no error, both bubbles present.
    expect(result.current.isStreaming).toBe(false)
    expect(result.current.lastError).toBeNull()

    // Two messages: user + assistant.
    expect(result.current.messages).toHaveLength(2)
    expect(result.current.messages[0]).toEqual({ role: "user", content: "Top brands?" })

    const assistant = result.current.messages[1]!
    expect(assistant.role).toBe("assistant")
    expect(assistant.content).toBe("BMW leads with 100.")
    expect(assistant.reasoning).toEqual(["Calling get_top_brands"])
    expect(assistant.charts).toHaveLength(1)
    expect(assistant.charts![0]!.title).toBe("Top brands")

    // streamChat was called with the new message + an empty history (the
    // user bubble is appended *before* the agent runs, but the wire
    // `message_history` carries the prior turn(s), not the just-sent one).
    expect(streamChatMock).toHaveBeenCalledTimes(1)
    const [request] = streamChatMock.mock.calls[0]!
    expect(request).toEqual({ message: "Top brands?", message_history: [] })
  })

  it("forwards the prior transcript as message_history on a follow-up turn (REQ-12)", async () => {
    streamChatMock.mockReturnValueOnce(
      asyncIterableFromFrames([{ type: "text", value: "First answer." }, { type: "done" }]),
    )
    streamChatMock.mockReturnValueOnce(
      asyncIterableFromFrames([{ type: "text", value: "Follow-up answer." }, { type: "done" }]),
    )

    const { result } = renderHook(() => useChatContext(), { wrapper: Wrapper })

    await act(async () => {
      await result.current.sendMessage("turn 1")
    })
    await act(async () => {
      await result.current.sendMessage("turn 2")
    })

    expect(streamChatMock).toHaveBeenCalledTimes(2)
    const secondCallRequest = streamChatMock.mock.calls[1]![0]
    expect(secondCallRequest).toEqual({
      message: "turn 2",
      message_history: [
        { role: "user", content: "turn 1" },
        { role: "assistant", content: "First answer." },
      ],
    })
  })

  it("renders an error frame as `lastError` and stops streaming", async () => {
    streamChatMock.mockReturnValueOnce(
      asyncIterableFromFrames([
        {
          type: "error",
          value: { code: "vertex_unauthenticated", message: "ADC missing." },
        },
        { type: "done" },
      ]),
    )

    const { result } = renderHook(() => useChatContext(), { wrapper: Wrapper })

    await act(async () => {
      await result.current.sendMessage("hi")
    })

    expect(result.current.lastError).toEqual({
      code: "vertex_unauthenticated",
      message: "ADC missing.",
    })
    expect(result.current.isStreaming).toBe(false)
  })

  it("toggles isStreaming = true while frames are arriving", async () => {
    let releaseFirstFrame: (() => void) | null = null
    const blocking: AsyncIterable<ChatFrame> = {
      async *[Symbol.asyncIterator]() {
        await new Promise<void>((resolve) => {
          releaseFirstFrame = resolve
        })
        yield { type: "text", value: "ok" }
        yield { type: "done" }
      },
    }
    streamChatMock.mockReturnValueOnce(blocking)

    const { result } = renderHook(() => useChatContext(), { wrapper: Wrapper })

    let sendPromise: Promise<void> | undefined
    act(() => {
      sendPromise = result.current.sendMessage("hi")
    })

    // While the iterable is awaiting, isStreaming must be true.
    await waitFor(() => {
      expect(result.current.isStreaming).toBe(true)
    })

    // Release + drain.
    releaseFirstFrame!()
    await act(async () => {
      await sendPromise
    })

    expect(result.current.isStreaming).toBe(false)
  })
})

// ---------------------------------------------------------------------------
// clearConversation
// ---------------------------------------------------------------------------

describe("ChatContext clearConversation", () => {
  it("empties messages, currentReasoning, and lastError", async () => {
    streamChatMock.mockReturnValueOnce(
      asyncIterableFromFrames([
        { type: "reasoning", value: "thinking" },
        { type: "text", value: "ok" },
        {
          type: "error",
          value: { code: "vertex_internal", message: "boom" },
        },
        { type: "done" },
      ]),
    )

    const { result } = renderHook(() => useChatContext(), { wrapper: Wrapper })

    await act(async () => {
      await result.current.sendMessage("hi")
    })

    expect(result.current.messages.length).toBeGreaterThan(0)
    expect(result.current.lastError).not.toBeNull()

    act(() => result.current.clearConversation())

    expect(result.current.messages).toEqual([])
    expect(result.current.lastError).toBeNull()
    expect(result.current.currentReasoning).toEqual([])
  })
})

// ---------------------------------------------------------------------------
// cancelStream
// ---------------------------------------------------------------------------

describe("ChatContext cancelStream", () => {
  it("aborts the in-flight signal, stops streaming, leaves the partial assistant content in place", async () => {
    let resolveBlock: (() => void) | null = null
    let receivedSignal: AbortSignal | undefined

    const blocking: AsyncIterable<ChatFrame> = {
      async *[Symbol.asyncIterator]() {
        yield { type: "text", value: "partial" }
        await new Promise<void>((resolve, reject) => {
          resolveBlock = resolve
          if (receivedSignal) {
            receivedSignal.addEventListener("abort", () => {
              reject(new DOMException("aborted", "AbortError"))
            })
          }
        })
        yield { type: "done" }
      },
    }
    streamChatMock.mockImplementationOnce((_req, opts) => {
      receivedSignal = opts?.signal
      return blocking
    })

    const { result } = renderHook(() => useChatContext(), { wrapper: Wrapper })

    let sendPromise: Promise<void> | undefined
    act(() => {
      sendPromise = result.current.sendMessage("hi")
    })

    // Wait until partial content has landed.
    await waitFor(() => {
      const last = result.current.messages.at(-1)
      expect(last?.role).toBe("assistant")
      expect(last?.content).toBe("partial")
    })

    // Cancel.
    act(() => {
      result.current.cancelStream()
    })

    expect(receivedSignal?.aborted).toBe(true)

    // Resolve any straggler so the awaited promise settles. Cast through
    // `as` because TS's control-flow analysis can't see that the closure
    // above assigned `resolveBlock`.
    const releaser = resolveBlock as (() => void) | null
    if (releaser) releaser()
    await act(async () => {
      try {
        await sendPromise
      } catch {
        // sendMessage swallows AbortError internally; defensive try/catch
        // here in case the implementation rethrows.
      }
    })

    // After cancel: not streaming; partial assistant content preserved.
    expect(result.current.isStreaming).toBe(false)
    const last = result.current.messages.at(-1)
    expect(last?.content).toBe("partial")
  })
})
