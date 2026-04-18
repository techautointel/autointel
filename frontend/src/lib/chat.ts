// Hand-rolled fetch carve-out for the AI fleet-chat NDJSON streaming endpoint.
//
// Mirrors `lib/dashboard.ts` shape (hand-rolled fetch with `credentials: "include"`,
// snake_case wire format preserved, error classes extending the auth-side
// wrappers). The streaming body type is not auto-typed by openapi-ts — the
// frontend consumes it via this carve-out, mirroring the precedent established
// by `lib/dashboard.ts` (see ai-fleet-chat design.md "API contract" /
// "Frontend integration").
//
// The TypeScript types here mirror the backend Pydantic schemas in
// `backend/app/modules/chat/schemas.py` byte-for-byte (`role` ∈
// {"user","assistant"}, all five frame `type` discriminators, ChartSpec field
// shapes including `x_label`/`y_label` nullable + `stacked` default false).
// The byte-stability anchor lives in
// `backend/tests/chat/test_chat_endpoint.py::test_t05_ndjson_wire_format_is_byte_stable`.

import { AuthNetworkError, AuthUnauthorizedError } from "./auth"

// ---------------------------------------------------------------------------
// Wire types — mirror backend Pydantic models verbatim
// ---------------------------------------------------------------------------

/** Chat-message role; mirrors `ChatRole = Literal["user", "assistant"]`. */
export type ChatRole = "user" | "assistant"

/** One element of a client-owned chat transcript (REQ-12). */
export interface ChatMessage {
  role: ChatRole
  content: string
}

/** Body shape for `POST /api/v1/chat` (REQ-1, REQ-12). */
export interface ChatRequest {
  message: string
  message_history: ChatMessage[]
}

/** v1 chart kinds `<InlineChart>` (T07) knows how to render. */
export type ChartType = "bar" | "line" | "pie" | "area"

/** Typed chart payload streamed inside a `chart` frame (REQ-5). */
export interface ChartSpec {
  type: ChartType
  title: string
  data: Array<Record<string, string | number>>
  x_key: string
  y_keys: string[]
  x_label?: string | null
  y_label?: string | null
  stacked?: boolean
}

/** Canonical error codes the route ladder emits inside an `error` frame. */
export type ChatErrorCode =
  | "vertex_unauthenticated"
  | "vertex_quota"
  | "vertex_deadline"
  | "vertex_internal"
  | "no_snapshots_available"
  | "tool_error"

/** Structured error body inside an `error` frame (REQ-3). */
export interface ChatErrorPayload {
  // The route emits one of `ChatErrorCode`; we keep the type open as `string`
  // so a future server-side code never breaks the parser, and consumer code
  // can narrow via `instanceof`-style checks where it cares.
  code: ChatErrorCode | string
  message: string
}

export interface ReasoningFrame {
  type: "reasoning"
  value: string
}

export interface TextFrame {
  type: "text"
  value: string
}

export interface ChartFrame {
  type: "chart"
  value: ChartSpec
}

export interface ErrorFrame {
  type: "error"
  value: ChatErrorPayload
}

export interface DoneFrame {
  type: "done"
}

/** Discriminated union over every frame variant streamed by the route. */
export type ChatFrame = ReasoningFrame | TextFrame | ChartFrame | ErrorFrame | DoneFrame

// ---------------------------------------------------------------------------
// Error classes — re-export the auth tokens so callers `instanceof`-check
// either name. Same identity pattern as `lib/dashboard.ts`.
// ---------------------------------------------------------------------------

/** 401 token. Same class object as `AuthUnauthorizedError` (object identity). */
export const ChatUnauthorizedError = AuthUnauthorizedError
export type ChatUnauthorizedError = AuthUnauthorizedError

/** Network / fetch-rejection wrapper. Mirrors `DashboardNetworkError`. */
export class ChatNetworkError extends AuthNetworkError {
  constructor(message = "Network error.") {
    super(message)
    this.name = "ChatNetworkError"
  }
}

// ---------------------------------------------------------------------------
// NDJSON parser — pure
// ---------------------------------------------------------------------------

/**
 * Parse newline-delimited JSON from a string buffer.
 *
 * Each non-empty line is one JSON object; a trailing partial line is
 * preserved as `remainder` for the caller to prepend to the next chunk.
 * Empty lines (e.g. CRLF padding or zero-length keepalives) are skipped
 * silently.
 *
 * Throws a diagnostic `Error` if any non-empty line fails `JSON.parse`.
 */
export function parseNdjson(buffer: string): { frames: ChatFrame[]; remainder: string } {
  const frames: ChatFrame[] = []

  let cursor = 0
  while (cursor < buffer.length) {
    const newlineIdx = buffer.indexOf("\n", cursor)
    if (newlineIdx < 0) break
    const line = buffer.slice(cursor, newlineIdx)
    cursor = newlineIdx + 1
    if (line.length === 0) continue
    let parsed: unknown
    try {
      parsed = JSON.parse(line)
    } catch (cause) {
      throw new Error(
        `parseNdjson: malformed JSON line: ${line.slice(0, 120)}${
          line.length > 120 ? "…" : ""
        } (${cause instanceof Error ? cause.message : "parse error"})`,
      )
    }
    frames.push(parsed as ChatFrame)
  }

  return { frames, remainder: buffer.slice(cursor) }
}

// ---------------------------------------------------------------------------
// streamChat — fetch + ReadableStream + parser composed
// ---------------------------------------------------------------------------

const URL_CHAT = "/api/v1/chat"

/**
 * Optional flags for `streamChat`. Not exported yet (knip would flag it as
 * unused); T08's `<ChatDrawer>` consumes the inferred parameter type via
 * `Parameters<typeof streamChat>[1]`.
 */
interface StreamChatOptions {
  /** Optional AbortSignal — when fired the fetch is aborted and the iterator
   *  surfaces the underlying abort error. */
  signal?: AbortSignal
}

/**
 * Stream the agent's response as an `AsyncIterable<ChatFrame>`.
 *
 * Wire format: `application/x-ndjson` per
 * `backend/app/modules/chat/routes.py`. Each line is parsed via
 * `parseNdjson`; the iterator yields each frame in order as it arrives.
 *
 * Errors:
 * - 401 → throws `ChatUnauthorizedError`
 * - non-200 / non-401 → throws a generic `Error` with the status code
 * - network / fetch rejection → throws `ChatNetworkError`
 * - `signal.abort()` → throws an `AbortError` (the standard `DOMException`
 *   the browser raises). Callers can `instanceof` against `DOMException` or
 *   inspect `.name === "AbortError"`.
 *
 * Snake_case is preserved across the boundary (`message_history`,
 * `x_key`, `y_keys`, ...) — same convention as `lib/dashboard.ts`.
 */
export async function* streamChat(
  request: ChatRequest,
  opts: StreamChatOptions = {},
): AsyncGenerator<ChatFrame, void, void> {
  const { signal } = opts

  let response: Response
  try {
    response = await fetch(URL_CHAT, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/x-ndjson",
      },
      body: JSON.stringify(request),
      signal,
    })
  } catch (cause) {
    // `AbortError` is a DOMException; surface it untouched so callers can
    // `instanceof DOMException` / inspect `.name === "AbortError"`. Wrap any
    // other rejection as `ChatNetworkError`.
    if (cause instanceof DOMException && cause.name === "AbortError") {
      throw cause
    }
    throw new ChatNetworkError(cause instanceof Error ? cause.message : "Network error.")
  }

  if (response.status === 401) throw new ChatUnauthorizedError()
  if (response.status !== 200) {
    throw new Error(`Unexpected ${URL_CHAT} response status: ${response.status}`)
  }

  const body = response.body
  if (body === null) {
    throw new Error(`${URL_CHAT} returned a 200 with no body`)
  }

  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ""

  try {
    for (;;) {
      // Manually surface abort: when the signal fires, the underlying
      // ReadableStream is cancelled (because `fetch` was given the signal),
      // but `reader.read()` may resolve with the residual chunk before
      // throwing. We bias towards a fast bail by checking the flag first.
      if (signal?.aborted) {
        throw signal.reason instanceof Error
          ? signal.reason
          : new DOMException("The operation was aborted.", "AbortError")
      }

      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const { frames, remainder } = parseNdjson(buffer)
      buffer = remainder
      for (const frame of frames) {
        yield frame
      }
    }

    // Flush any final partial bytes from the decoder + parser. NDJSON
    // contract requires every frame to end with `\n`, so a non-empty
    // buffer here is a server-side malformed-stream signal — surface it.
    buffer += decoder.decode()
    const { frames, remainder } = parseNdjson(buffer)
    buffer = remainder
    for (const frame of frames) {
      yield frame
    }
    if (buffer.length > 0) {
      throw new Error(
        `streamChat: stream ended with ${buffer.length} unterminated bytes (no trailing \\n)`,
      )
    }
  } finally {
    // Best-effort reader release. If the stream was cancelled by an abort,
    // this is a no-op; if the consumer abandoned the iterator early, it
    // ensures the underlying connection is freed.
    reader.releaseLock()
  }
}
