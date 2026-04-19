// `<ChatDrawer>` — right-side Chakra v3 Drawer that hosts the AI fleet
// chat experience (T08, REQ-7 / REQ-8 / REQ-9 / REQ-10 / REQ-11).
//
// Mounted (T09) in the sidebar; consumes `useChatContext()` for state
// + actions. The provider lives at `__root.tsx` (T06) so the drawer's
// transcript survives route navigation.
//
// Layout (single-file by choice — see notes.md decision log):
//
//   ┌──────────────────────────────────────────────────────┐
//   │ Drawer.Header                                        │
//   │   Fleet AI                       [Clear] [Close ✕]   │
//   ├──────────────────────────────────────────────────────┤
//   │ Drawer.Body  (scrollable)                            │
//   │                                                      │
//   │   <Empty state>  OR  <Message list>                  │
//   │                       ├─ user bubble (right, primary)│
//   │                       ├─ assistant bubble            │
//   │                       │   ├─ <details> Thinking…     │
//   │                       │   ├─ prose text              │
//   │                       │   └─ <InlineChart /> (×N)    │
//   │                       └─ error bubble + Retry        │
//   │                                                      │
//   ├──────────────────────────────────────────────────────┤
//   │ Drawer.Footer  (sticky input row)                    │
//   │   <textarea>           [Send ▶]  OR  [Stop ✕]        │
//   └──────────────────────────────────────────────────────┘
//
// Hot rules from CLAUDE.md applied verbatim:
//   - Theme tokens only — no hex literals (test sentinel `theme tokens`).
//   - Body text uses `ui.text.primary` / `ui.text.secondary` ONLY; never
//     `ui.text.muted` (decorative-only).
//   - Desktop-only — fixed drawer width (no mobile breakpoints).
//   - Numeric formatting (when used) goes through a hoisted
//     `Intl.NumberFormat("en-US")` + `tabular-nums` style attr.
//   - All UI strings hoisted as frozen `as const` in `./strings.ts`.
//
// Layout decision (see ai-fleet-chat notes.md § T08 notes): single-file.
// Component complexity is moderate (~6 logical regions); the test file
// asserts every region as a single rendered tree, so splitting into
// `ChatBubble.tsx` / `MessageList.tsx` / `InputRow.tsx` would only
// fragment a single render path that's already easy to read. If a
// future task adds ChatBubble variants (e.g. tool-call drill-down),
// the split-out then makes sense.
//
// Send / Stop button mutual exclusion: while `isStreaming === true`
// the Send button is replaced (NOT just hidden) by a Stop button so a
// keyboard-only user always has a single primary action.

import { Box, Button, Drawer, Flex, IconButton, Portal, Text, Textarea } from "@chakra-ui/react"
import { useCallback, useEffect, useRef, useState } from "react"
import type { KeyboardEvent } from "react"
import { FiMessageCircle, FiSend, FiTrash2, FiX, FiXCircle } from "react-icons/fi"

import { useChatContext } from "@/contexts/ChatContext"
import type { ChatErrorPayload, ChatMessage, ChartSpec } from "@/lib/chat"

import { InlineChart } from "./InlineChart"
import {
  CLEAR_BUTTON_LABEL,
  CLOSE_BUTTON_LABEL,
  DRAWER_TITLE,
  EMPTY_STATE_HEADING,
  ERROR_TITLES,
  ERROR_TITLE_DEFAULT,
  EXAMPLE_PROMPTS,
  INPUT_PLACEHOLDER,
  REASONING_TOGGLE_LABEL,
  RETRY_BUTTON_LABEL,
  SEND_BUTTON_LABEL,
  STOP_BUTTON_LABEL,
  THINKING_INDICATOR_LABEL,
} from "./strings"

// ---------------------------------------------------------------------------
// UI-extended bubble shape — the ChatContext stores user/assistant bubbles
// with optional `reasoning[]` and `charts[]` per the T06 decision (single-
// bubble + arrays). We narrow here for render-side typing only; the wire
// types live in `lib/chat.ts`.
// ---------------------------------------------------------------------------

interface ChatBubble {
  role: ChatMessage["role"]
  content: string
  reasoning?: string[]
  charts?: ChartSpec[]
}

// ---------------------------------------------------------------------------
// Public component
// ---------------------------------------------------------------------------

export function ChatDrawer() {
  const ctx = useChatContext()
  const {
    messages,
    isStreaming,
    isOpen,
    lastError,
    sendMessage,
    cancelStream,
    clearConversation,
    closeDrawer,
  } = ctx

  return (
    <Drawer.Root
      open={isOpen}
      onOpenChange={(details) => {
        if (!details.open) closeDrawer()
      }}
      // `placement="end"` puts the panel on the right edge in LTR layouts
      // (Chakra v3 idiom — `right` is not a v3 placement value).
      placement="end"
      // Keep the drawer mounted only when open so AbortControllers tied to
      // streaming do not leak across open/close cycles.
      closeOnEscape
      closeOnInteractOutside
    >
      <Portal>
        <Drawer.Backdrop bg="blackAlpha.500" />
        <Drawer.Positioner>
          <Drawer.Content
            bg="ui.surface"
            borderLeftWidth="1px"
            borderLeftColor="ui.border"
            // Soft left-edge shadow so the drawer reads as "lifted up"
            // off the dimmed page rather than "stuck on" via the scrim
            // alone (design-review iter 1 polish #5).
            boxShadow="-4px 0 16px rgba(15, 23, 42, 0.08)"
            // UX feedback: chat needs the horizontal real estate to
            // render multi-series charts + multi-paragraph reasoning
            // trails comfortably. Pinned to 45vw with a 720px floor so
            // the drawer stays usable on narrower desktop monitors.
            // Project is desktop-only per CLAUDE.md hard rule, no
            // mobile responsive variants.
            w="45vw"
            minW="720px"
            maxW="45vw"
            display="flex"
            flexDirection="column"
            data-testid="chat-drawer-content"
          >
            <DrawerHeader
              onClear={clearConversation}
              onClose={closeDrawer}
              clearDisabled={messages.length === 0 && lastError === null}
            />
            <Drawer.Body p={4} overflowY="auto" bg="ui.surface">
              {messages.length === 0 ? (
                <EmptyState onSelectPrompt={(prompt) => void sendMessage(prompt)} />
              ) : (
                <MessageList messages={messages as ChatBubble[]} />
              )}
              {lastError !== null ? (
                <ErrorBubble
                  error={lastError}
                  onRetry={() => {
                    const lastUser = findLastUserMessage(messages as ChatBubble[])
                    if (lastUser !== null) void sendMessage(lastUser)
                  }}
                />
              ) : null}
            </Drawer.Body>
            <Drawer.Footer borderTopWidth="1px" borderTopColor="ui.border" p={3} bg="ui.surface">
              <InputRow
                isStreaming={isStreaming}
                onSend={(text) => void sendMessage(text)}
                onStop={cancelStream}
              />
            </Drawer.Footer>
          </Drawer.Content>
        </Drawer.Positioner>
      </Portal>
    </Drawer.Root>
  )
}

// ---------------------------------------------------------------------------
// Header — title + clear + close
// ---------------------------------------------------------------------------

interface DrawerHeaderProps {
  onClear: () => void
  onClose: () => void
  clearDisabled: boolean
}

function DrawerHeader({ onClear, onClose, clearDisabled }: DrawerHeaderProps) {
  return (
    <Drawer.Header
      borderBottomWidth="1px"
      borderBottomColor="ui.border"
      px={4}
      py={3}
      bg="ui.surface"
    >
      <Flex align="center" justify="space-between" gap={2}>
        <Drawer.Title fontSize="md" fontWeight="semibold" color="ui.text.primary">
          {DRAWER_TITLE}
        </Drawer.Title>
        <Flex gap={1}>
          <IconButton
            aria-label={CLEAR_BUTTON_LABEL}
            size="sm"
            variant="ghost"
            color="ui.text.secondary"
            disabled={clearDisabled}
            onClick={onClear}
          >
            <FiTrash2 />
          </IconButton>
          <IconButton
            aria-label={CLOSE_BUTTON_LABEL}
            size="sm"
            variant="ghost"
            color="ui.text.secondary"
            onClick={onClose}
          >
            <FiX />
          </IconButton>
        </Flex>
      </Flex>
    </Drawer.Header>
  )
}

// ---------------------------------------------------------------------------
// Empty state
// ---------------------------------------------------------------------------

interface EmptyStateProps {
  onSelectPrompt: (prompt: string) => void
}

function EmptyState({ onSelectPrompt }: EmptyStateProps) {
  return (
    <Flex
      direction="column"
      align="center"
      justify="center"
      gap={4}
      py={8}
      data-testid="chat-empty-state"
    >
      <Text fontSize="md" fontWeight="medium" color="ui.text.primary" textAlign="center" px={4}>
        {EMPTY_STATE_HEADING}
      </Text>
      <Flex direction="column" gap={2} w="100%">
        {EXAMPLE_PROMPTS.map((prompt) => (
          <Button
            key={prompt}
            variant="outline"
            borderColor="ui.border"
            borderRadius="md"
            color="ui.text.primary"
            bg="ui.surface"
            justifyContent="flex-start"
            fontWeight="normal"
            whiteSpace="normal"
            textAlign="left"
            h="auto"
            py={3}
            px={4}
            onClick={() => onSelectPrompt(prompt)}
          >
            <Flex align="center" gap={3} w="100%">
              <Box as="span" color="ui.text.secondary" display="inline-flex" aria-hidden="true">
                <FiMessageCircle size={16} />
              </Box>
              <Text as="span" flex="1">
                {prompt}
              </Text>
            </Flex>
          </Button>
        ))}
      </Flex>
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Thinking indicator — shown in place of an empty assistant bubble
// while the agent is mid-flight (no text/chart frame received yet).
// Three dots scale + fade in sequence with staggered delays so they
// read as the canonical "AI is composing a response" affordance the
// user has seen in every other AI chat product. Honors
// `prefers-reduced-motion` — when reduced, the dots stay at full
// opacity instead of pulsing.
// ---------------------------------------------------------------------------

function ThinkingIndicator() {
  return (
    <Flex
      align="center"
      gap={2}
      data-testid="chat-thinking-indicator"
      aria-live="polite"
      role="status"
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="lg"
      px={4}
      py={3}
      maxW="100%"
      alignSelf="flex-start"
      css={{
        "@keyframes thinking-dot-pulse": {
          "0%, 80%, 100%": { opacity: 0.25, transform: "scale(0.7)" },
          "40%": { opacity: 1, transform: "scale(1)" },
        },
        "@media (prefers-reduced-motion: reduce)": {
          "& [data-thinking-dot]": {
            animation: "none",
            opacity: 0.6,
            transform: "none",
          },
        },
      }}
    >
      <Text fontSize="sm" color="ui.text.secondary" fontStyle="italic">
        {THINKING_INDICATOR_LABEL}
      </Text>
      <Flex gap={1} aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <Box
            key={i}
            data-thinking-dot
            w="6px"
            h="6px"
            borderRadius="full"
            bg="ui.text.secondary"
            style={{
              animation: "thinking-dot-pulse 1.2s ease-in-out infinite",
              animationDelay: `${i * 0.18}s`,
            }}
          />
        ))}
      </Flex>
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Message list
// ---------------------------------------------------------------------------

interface MessageListProps {
  messages: ChatBubble[]
}

function MessageList({ messages }: MessageListProps) {
  // Auto-scroll to bottom whenever new content arrives — both for new
  // messages (length grows) and for streaming text deltas (last
  // message's content / charts / reasoning grows). The scroll signature
  // is a cheap fingerprint of the full transcript size; it changes on
  // every render that adds content, which is exactly when we want to
  // scroll. Using a sentinel div + `scrollIntoView` (rather than
  // setting `scrollTop` on the parent) gracefully no-ops in jsdom and
  // works inside Chakra's `<Drawer.Body overflow="auto">` in the
  // browser without us needing to forward a ref through the Drawer.
  const endRef = useRef<HTMLDivElement | null>(null)
  const scrollSignature = messages
    .map((msg) => {
      const reasoningLen = (msg.reasoning ?? []).reduce((acc, r) => acc + r.length, 0)
      const chartsLen = (msg.charts ?? []).length
      return `${msg.role}:${msg.content.length}:${reasoningLen}:${chartsLen}`
    })
    .join("|")

  useEffect(() => {
    // Guard for jsdom + older browsers without `scrollIntoView`.
    // jsdom doesn't implement layout, so calling this in tests would
    // throw; production browsers all have it.
    if (typeof endRef.current?.scrollIntoView === "function") {
      endRef.current.scrollIntoView({ behavior: "smooth", block: "end" })
    }
  }, [scrollSignature])

  return (
    <Flex direction="column" gap={3} data-testid="chat-message-list">
      {messages.map((msg, idx) => {
        if (msg.role === "user") {
          return <UserBubble key={`user-${idx}`} content={msg.content} />
        }
        // Assistant turn. While the agent is mid-flight (no text + no
        // chart frame received yet), render the `<ThinkingIndicator>`
        // loader instead of an empty assistant bubble. Reasoning
        // frames may already have arrived but they're not surfaced
        // here — the full reasoning trail lands inside the
        // `<AssistantBubble>` once content is available, keeping the
        // pre-answer state visually clean (just "Thinking …").
        const hasContent = msg.content.length > 0 || (msg.charts ?? []).length > 0
        if (!hasContent) {
          return <ThinkingIndicator key={`asst-${idx}`} />
        }
        return (
          <AssistantBubble
            key={`asst-${idx}`}
            content={msg.content}
            reasoning={msg.reasoning ?? []}
            charts={msg.charts ?? []}
          />
        )
      })}
      <Box ref={endRef} aria-hidden="true" data-testid="chat-message-list-end" />
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// User bubble — right-aligned, primary background
// ---------------------------------------------------------------------------

interface UserBubbleProps {
  content: string
}

function UserBubble({ content }: UserBubbleProps) {
  return (
    <Flex justify="flex-end">
      <Box
        bg="ui.primary"
        color="white"
        borderRadius="card"
        px={4}
        py={2}
        maxW="85%"
        data-testid="chat-user-bubble"
      >
        <Text whiteSpace="pre-wrap" fontSize="sm" lineHeight="short">
          {content}
        </Text>
      </Box>
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Assistant bubble — left-aligned, surface background, reasoning + charts
// ---------------------------------------------------------------------------

interface AssistantBubbleProps {
  content: string
  reasoning: string[]
  charts: ChartSpec[]
}

function AssistantBubble({ content, reasoning, charts }: AssistantBubbleProps) {
  const hasReasoning = reasoning.length > 0

  return (
    <Flex justify="flex-start">
      <Box
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.border"
        borderRadius="card"
        px={4}
        py={3}
        maxW="100%"
        w="100%"
        data-testid="chat-assistant-bubble"
      >
        {hasReasoning ? <ReasoningTrail reasoning={reasoning} /> : null}
        {content.length > 0 ? (
          <Text whiteSpace="pre-wrap" fontSize="sm" lineHeight="tall" color="ui.text.primary">
            {content}
          </Text>
        ) : null}
        {charts.length > 0 ? (
          <Flex direction="column" gap={3} mt={3}>
            {charts.map((spec, i) => (
              <InlineChart key={i} spec={spec} />
            ))}
          </Flex>
        ) : null}
      </Box>
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Reasoning trail — collapsible <details> styled with ui.text.secondary
// ---------------------------------------------------------------------------

interface ReasoningTrailProps {
  reasoning: string[]
}

function ReasoningTrail({ reasoning }: ReasoningTrailProps) {
  // Native <details> for the collapsible behavior — Chakra v3 doesn't ship
  // a small, accessible accordion primitive that's a great fit for an
  // inline assistant-bubble subsection. The `summary` element provides
  // the click target + keyboard a11y for free.
  return (
    <Box as="details" mb={reasoning.length > 0 ? 2 : 0} data-testid="chat-reasoning-trail">
      <Box
        as="summary"
        // Inline style to keep the cursor + list-style override deterministic
        // across browsers; Chakra's `cursor` prop targets a different element
        // on `<summary>` because it's a polymorphic-as.
        style={{ cursor: "pointer", listStyle: "none" }}
        color="ui.text.secondary"
        fontSize="xs"
        fontWeight="medium"
      >
        {REASONING_TOGGLE_LABEL}
      </Box>
      <Box mt={2} pl={3} borderLeftWidth="2px" borderLeftColor="ui.border">
        {reasoning.map((line, i) => (
          <Text
            key={i}
            fontSize="xs"
            color="ui.text.secondary"
            whiteSpace="pre-wrap"
            lineHeight="short"
            mb={1}
          >
            {line}
          </Text>
        ))}
      </Box>
    </Box>
  )
}

// ---------------------------------------------------------------------------
// Error bubble — distinct ui.error styling + Retry control
// ---------------------------------------------------------------------------

interface ErrorBubbleProps {
  error: ChatErrorPayload
  onRetry: () => void
}

function ErrorBubble({ error, onRetry }: ErrorBubbleProps) {
  const title = ERROR_TITLES[error.code as keyof typeof ERROR_TITLES] ?? ERROR_TITLE_DEFAULT

  return (
    <Flex justify="flex-start" mt={3}>
      <Box
        // Use `ui.error` token via a Chakra `borderColor` alias (the
        // `bg="red.50"` would be a hex; the rubric requires token-only).
        // We keep the background at `ui.surface` and accent the bubble
        // with a left border tint in `ui.error` for visual distinction.
        bg="ui.surface"
        borderWidth="1px"
        borderColor="ui.error"
        borderLeftWidth="4px"
        borderLeftColor="ui.error"
        borderRadius="card"
        px={4}
        py={3}
        w="100%"
        data-testid="chat-error-bubble"
      >
        <Text fontSize="sm" fontWeight="semibold" color="ui.error">
          {title}
        </Text>
        <Text fontSize="xs" color="ui.text.secondary" mt={1} whiteSpace="pre-wrap">
          {error.message}
        </Text>
        <Box mt={2}>
          <Button
            size="xs"
            variant="outline"
            borderColor="ui.error"
            color="ui.error"
            onClick={onRetry}
          >
            {RETRY_BUTTON_LABEL}
          </Button>
        </Box>
      </Box>
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Input row — auto-resizing textarea + Send (or Stop while streaming)
// ---------------------------------------------------------------------------

interface InputRowProps {
  isStreaming: boolean
  onSend: (text: string) => void
  onStop: () => void
}

function InputRow({ isStreaming, onSend, onStop }: InputRowProps) {
  const [draft, setDraft] = useState("")
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)

  // Auto-resize: grow up to a soft cap of ~6 rows. Resets to scrollHeight
  // each render so deletes shrink back to single-row.
  useEffect(() => {
    const el = textareaRef.current
    if (el === null) return
    el.style.height = "auto"
    el.style.height = `${Math.min(el.scrollHeight, 144)}px`
  }, [draft])

  const handleSend = useCallback(() => {
    const trimmed = draft.trim()
    if (trimmed.length === 0) return
    onSend(trimmed)
    setDraft("")
  }, [draft, onSend])

  const handleKeyDown = useCallback(
    (event: KeyboardEvent<HTMLTextAreaElement>) => {
      if (event.key !== "Enter") return
      if (event.shiftKey) return
      event.preventDefault()
      handleSend()
    },
    [handleSend],
  )

  return (
    <Flex w="100%" gap={2} align="flex-end">
      <Textarea
        ref={textareaRef}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={INPUT_PLACEHOLDER}
        disabled={isStreaming}
        rows={1}
        resize="none"
        bg="ui.surface"
        color="ui.text.primary"
        borderColor="ui.border"
        _placeholder={{ color: "ui.text.secondary" }}
        // Soft cap on growth handled by the effect above.
        maxH="144px"
        minH="40px"
        flex={1}
        fontSize="sm"
        data-testid="chat-input"
      />
      {isStreaming ? (
        <IconButton
          aria-label={STOP_BUTTON_LABEL}
          size="md"
          variant="solid"
          bg="ui.error"
          color="white"
          onClick={onStop}
          data-testid="chat-stop-button"
        >
          <FiXCircle />
        </IconButton>
      ) : (
        <IconButton
          aria-label={SEND_BUTTON_LABEL}
          size="md"
          variant="solid"
          bg="ui.primary"
          color="white"
          onClick={handleSend}
          disabled={draft.trim().length === 0}
          data-testid="chat-send-button"
        >
          <FiSend />
        </IconButton>
      )}
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function findLastUserMessage(messages: ChatBubble[]): string | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const msg = messages[i]
    if (msg !== undefined && msg.role === "user") return msg.content
  }
  return null
}
