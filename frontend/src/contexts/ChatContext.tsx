// React context provider for the AI fleet-chat surface.
//
// Mounted at app root in `routes/__root.tsx` so the transcript survives
// route navigation (REQ-13). Owns:
//
// - `messages`: the running transcript (user + assistant bubbles).
//   Assistant bubbles carry an extended shape (`reasoning[]`, `charts[]`)
//   beyond the wire-level `ChatMessage` so we can render the "Thinking…"
//   trail above the answer and inline charts inside the bubble (REQ-9 +
//   REQ-5). The wire-level history we ship back to the server is
//   reconstructed via `toWireHistory(...)` — `role` + `content` only.
// - `isStreaming`: true between the moment `sendMessage` opens the
//   request and the moment a `done` frame (or error / abort) closes it.
// - `currentReasoning`: the active turn's reasoning trail (also
//   appended to the assistant message's `reasoning[]`). Mostly an
//   optimisation hook for the drawer UI; the canonical store is on
//   the assistant message itself.
// - `lastError`: the most recent `error` frame's payload, or `null`.
// - `isOpen`: drawer open/closed. Persists across navigation by virtue
//   of the provider being mounted at `__root.tsx`.
//
// The provider stores an `AbortController` in a ref so `cancelStream()`
// can fire the signal from any component without re-render dependency on
// the controller identity.

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react"

import {
  streamChat as defaultStreamChat,
  type ChartSpec,
  type ChatErrorPayload,
  type ChatFrame,
  type ChatMessage,
} from "@/lib/chat"

// ---------------------------------------------------------------------------
// Bubble shape — extends wire-level ChatMessage with reasoning + charts
// ---------------------------------------------------------------------------

/**
 * UI-level chat message — a superset of the wire-level `ChatMessage`. The
 * extra fields are local to the rendering layer; `toWireHistory(...)` strips
 * them when shipping `message_history` back to the server.
 *
 * Not exported yet (knip would flag it as unused); T08's `<ChatDrawer>`
 * will re-export this when it lands.
 */
interface ChatBubble {
  role: ChatMessage["role"]
  content: string
  /** Reasoning frames captured during this assistant turn (REQ-9). User
   *  bubbles never carry reasoning. */
  reasoning?: string[]
  /** Inline chart specs emitted as `chart` frames during this assistant
   *  turn (REQ-5). User bubbles never carry charts. */
  charts?: ChartSpec[]
}

function toWireHistory(messages: ChatBubble[]): ChatMessage[] {
  return messages.map(({ role, content }) => ({ role, content }))
}

// ---------------------------------------------------------------------------
// Context value
// ---------------------------------------------------------------------------

interface ChatContextValue {
  messages: ChatBubble[]
  isStreaming: boolean
  currentReasoning: string[]
  lastError: ChatErrorPayload | null
  isOpen: boolean

  sendMessage: (text: string) => Promise<void>
  clearConversation: () => void
  cancelStream: () => void
  openDrawer: () => void
  closeDrawer: () => void
  toggleDrawer: () => void
}

/**
 * Underlying React context handle. Exported so consumers that need to
 * gracefully degrade when no `<ChatProvider>` is mounted (e.g. the
 * sidebar in synthetic-router integration test harnesses) can call
 * `useContext(ChatContext)` directly and null-check the result, instead
 * of going through the strict `useChatContext()` hook that throws.
 *
 * Application-code call sites should still prefer `useChatContext()` —
 * the strict variant — to surface a misconfigured tree at render time.
 */
export const ChatContext = createContext<ChatContextValue | null>(null)

// ---------------------------------------------------------------------------
// Provider
// ---------------------------------------------------------------------------

interface ChatProviderProps {
  children: ReactNode
  /** Optional override for tests / story harness — defaults to the real
   *  `streamChat` from `@/lib/chat`. */
  streamChat?: typeof defaultStreamChat
}

export function ChatProvider({ children, streamChat = defaultStreamChat }: ChatProviderProps) {
  const [messages, setMessages] = useState<ChatBubble[]>([])
  const [isStreaming, setIsStreaming] = useState(false)
  const [currentReasoning, setCurrentReasoning] = useState<string[]>([])
  const [lastError, setLastError] = useState<ChatErrorPayload | null>(null)
  const [isOpen, setIsOpen] = useState(false)

  const abortRef = useRef<AbortController | null>(null)
  // Mirror of `messages` so `sendMessage` can build a wire-history snapshot
  // synchronously (the React state setter callback runs in a batch context
  // that does not reliably write back to a closure-bound `let`).
  const messagesRef = useRef<ChatBubble[]>([])
  messagesRef.current = messages

  const sendMessage = useCallback(
    async (text: string) => {
      const trimmed = text.trim()
      if (trimmed.length === 0) return

      // Snapshot of the prior wire-history (excluding the just-typed user
      // bubble) — this is what the server expects per REQ-12.
      const wireHistory: ChatMessage[] = toWireHistory(messagesRef.current)
      setMessages((prev) => [
        ...prev,
        { role: "user", content: trimmed },
        { role: "assistant", content: "", reasoning: [], charts: [] },
      ])

      const controller = new AbortController()
      abortRef.current = controller
      setIsStreaming(true)
      setCurrentReasoning([])
      setLastError(null)

      try {
        const iterable = streamChat(
          { message: trimmed, message_history: wireHistory },
          { signal: controller.signal },
        )
        for await (const frame of iterable) {
          applyFrame(frame, {
            setMessages,
            setCurrentReasoning,
            setLastError,
          })
          if (frame.type === "done") break
        }
      } catch (cause) {
        // AbortError is expected when `cancelStream()` fired; swallow it.
        if (cause instanceof DOMException && cause.name === "AbortError") {
          return
        }
        // Any other error surfaces as a synthetic error frame so the UI
        // renders an inline error bubble (REQ-3 / REQ-11).
        const message = cause instanceof Error ? cause.message : "Unknown error."
        setLastError({ code: "vertex_internal", message })
      } finally {
        setIsStreaming(false)
        if (abortRef.current === controller) {
          abortRef.current = null
        }
      }
    },
    [streamChat],
  )

  const clearConversation = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setMessages([])
    setCurrentReasoning([])
    setLastError(null)
    setIsStreaming(false)
  }, [])

  const cancelStream = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setIsStreaming(false)
  }, [])

  const openDrawer = useCallback(() => setIsOpen(true), [])
  const closeDrawer = useCallback(() => setIsOpen(false), [])
  const toggleDrawer = useCallback(() => setIsOpen((prev) => !prev), [])

  const value = useMemo<ChatContextValue>(
    () => ({
      messages,
      isStreaming,
      currentReasoning,
      lastError,
      isOpen,
      sendMessage,
      clearConversation,
      cancelStream,
      openDrawer,
      closeDrawer,
      toggleDrawer,
    }),
    [
      messages,
      isStreaming,
      currentReasoning,
      lastError,
      isOpen,
      sendMessage,
      clearConversation,
      cancelStream,
      openDrawer,
      closeDrawer,
      toggleDrawer,
    ],
  )

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>
}

// ---------------------------------------------------------------------------
// Frame reducer — applied per incoming frame
// ---------------------------------------------------------------------------

interface FrameAppliers {
  setMessages: React.Dispatch<React.SetStateAction<ChatBubble[]>>
  setCurrentReasoning: React.Dispatch<React.SetStateAction<string[]>>
  setLastError: React.Dispatch<React.SetStateAction<ChatErrorPayload | null>>
}

function applyFrame(
  frame: ChatFrame,
  { setMessages, setCurrentReasoning, setLastError }: FrameAppliers,
): void {
  switch (frame.type) {
    case "reasoning":
      // Reasoning lands both on the active turn's trail (UI optimisation)
      // and on the assistant bubble (canonical store).
      setCurrentReasoning((prev) => [...prev, frame.value])
      setMessages((prev) =>
        updateLastAssistant(prev, (msg) => ({
          ...msg,
          reasoning: [...(msg.reasoning ?? []), frame.value],
        })),
      )
      return
    case "text":
      setMessages((prev) =>
        updateLastAssistant(prev, (msg) => ({
          ...msg,
          content: msg.content + frame.value,
        })),
      )
      return
    case "chart":
      setMessages((prev) =>
        updateLastAssistant(prev, (msg) => ({
          ...msg,
          charts: [...(msg.charts ?? []), frame.value],
        })),
      )
      return
    case "error":
      setLastError(frame.value)
      return
    case "done":
      return
  }
}

function updateLastAssistant(
  messages: ChatBubble[],
  updater: (msg: ChatBubble) => ChatBubble,
): ChatBubble[] {
  // Find the last assistant bubble and update it. If none exists (defensive
  // — `sendMessage` always appends one), append a fresh assistant bubble.
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i]!.role === "assistant") {
      const next = messages.slice()
      next[i] = updater(messages[i]!)
      return next
    }
  }
  return [...messages, updater({ role: "assistant", content: "", reasoning: [], charts: [] })]
}

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

export function useChatContext(): ChatContextValue {
  const ctx = useContext(ChatContext)
  if (ctx === null) {
    throw new Error("useChatContext must be used inside <ChatProvider>")
  }
  return ctx
}

/**
 * Non-strict variant — returns the context value if a `<ChatProvider>` is
 * mounted upstream, or `null` otherwise. Use this from components that
 * may legitimately render outside the chat root (e.g. the global Sidebar
 * which is also mounted by synthetic-router integration test harnesses
 * that intentionally skip the `__root.tsx` chat provider). Application
 * code that requires the chat surface should still prefer the strict
 * `useChatContext()`.
 */
export function useOptionalChatContext(): ChatContextValue | null {
  return useContext(ChatContext)
}
