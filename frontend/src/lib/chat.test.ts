// Tests for the AI fleet-chat NDJSON parser + `streamChat` carve-out.
//
// Mirrors `lib/dashboard.test.ts` shape: hand-rolled `vi.spyOn(global, "fetch")`,
// no openapi-ts client. Exercises four surfaces:
//
//   1. `parseNdjson(buffer)` — pure parser. Multi-frame buffer, partial-line
//      preservation across chunks, empty-line skip, malformed-JSON
//      diagnostic throw.
//   2. `streamChat(req, opts)` — fetch + ReadableStream + parser composed.
//      Wire format anchor: build the bytes via `frame_to_ndjson(...)` parity
//      (the exact byte sequence the backend's
//      `test_t05_ndjson_wire_format_is_byte_stable` asserts) and assert the
//      parser yields each frame in order.
//   3. AbortController propagation: `signal.abort()` causes the iterator
//      to stop and the underlying fetch to be aborted.
//   4. Error mapping: 401 raises `ChatUnauthorizedError`; non-200 / non-401
//      raises a generic `Error` with the status code in the message;
//      network rejection raises `ChatNetworkError`.

import { afterEach, describe, expect, it, vi } from "vitest"

import { AuthUnauthorizedError } from "./auth"
import {
  ChatNetworkError,
  ChatUnauthorizedError,
  parseNdjson,
  streamChat,
  type ChatFrame,
} from "./chat"

afterEach(() => {
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// parseNdjson — pure parser
// ---------------------------------------------------------------------------

describe("parseNdjson", () => {
  it("returns each newline-terminated JSON object as a frame and clears the remainder", () => {
    const buffer =
      '{"type":"reasoning","value":"Calling get_total"}\n{"type":"text","value":"Hello"}\n'

    const { frames, remainder } = parseNdjson(buffer)

    expect(frames).toEqual<ChatFrame[]>([
      { type: "reasoning", value: "Calling get_total" },
      { type: "text", value: "Hello" },
    ])
    expect(remainder).toBe("")
  })

  it("preserves a partial trailing line as remainder for the next chunk", () => {
    const buffer = '{"type":"text","value":"abc"}\n{"type":"tex'

    const { frames, remainder } = parseNdjson(buffer)

    expect(frames).toEqual<ChatFrame[]>([{ type: "text", value: "abc" }])
    expect(remainder).toBe('{"type":"tex')
  })

  it("re-assembles a frame split across two parser calls via the remainder", () => {
    const first = parseNdjson('{"type":"text","value":"hel')
    expect(first.frames).toEqual([])
    expect(first.remainder).toBe('{"type":"text","value":"hel')

    const second = parseNdjson(`${first.remainder}lo"}\n`)
    expect(second.frames).toEqual<ChatFrame[]>([{ type: "text", value: "hello" }])
    expect(second.remainder).toBe("")
  })

  it("skips empty lines silently (NDJSON allows blank padding)", () => {
    const buffer = '\n{"type":"done"}\n\n'

    const { frames, remainder } = parseNdjson(buffer)

    expect(frames).toEqual<ChatFrame[]>([{ type: "done" }])
    expect(remainder).toBe("")
  })

  it("throws a diagnostic Error when a non-empty line is not valid JSON", () => {
    const buffer = "not-json\n"

    expect(() => parseNdjson(buffer)).toThrow(/parseNdjson.*malformed/i)
  })

  it("parses a chart frame round-trip mirroring the backend wire format", () => {
    // Byte-stable parity: this is the exact line the backend's
    // `frame_to_ndjson(ChartFrame(value=spec))` would emit, verified via
    // `test_t05_ndjson_wire_format_is_byte_stable`.
    const line =
      '{"type":"chart","value":{"type":"bar","title":"Top brands",' +
      '"data":[{"brand":"BMW","count":100}],"x_key":"brand","y_keys":["count"],' +
      '"x_label":null,"y_label":null,"stacked":false}}\n'

    const { frames, remainder } = parseNdjson(line)

    expect(remainder).toBe("")
    expect(frames).toHaveLength(1)
    const frame = frames[0]!
    expect(frame.type).toBe("chart")
    if (frame.type === "chart") {
      expect(frame.value.type).toBe("bar")
      expect(frame.value.title).toBe("Top brands")
      expect(frame.value.data).toEqual([{ brand: "BMW", count: 100 }])
      expect(frame.value.x_key).toBe("brand")
      expect(frame.value.y_keys).toEqual(["count"])
    }
  })
})

// ---------------------------------------------------------------------------
// streamChat — fetch + ReadableStream + parser
// ---------------------------------------------------------------------------

function makeNdjsonStream(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk))
      }
      controller.close()
    },
  })
}

describe("streamChat", () => {
  it("yields each NDJSON frame in order from a multi-chunk ReadableStream", async () => {
    // Split the canonical T05 frame sequence across two chunks so the parser
    // has to bridge a chunk boundary inside the chart frame.
    const line1 = '{"type":"reasoning","value":"Calling get_top_brands"}\n'
    const line2 =
      '{"type":"chart","value":{"type":"bar","title":"Top","data":[{"brand":"BMW","count":100}],' +
      '"x_key":"brand","y_keys":["count"],"x_label":null,"y_label":null,"stacked":false}}\n'
    const line3 = '{"type":"text","value":"BMW leads."}\n{"type":"done"}\n'

    // Chunk #1 ends mid-chart-frame; chunk #2 finishes it + delivers text + done.
    const splitAt = 40
    const chunkA = line1 + line2.slice(0, splitAt)
    const chunkB = line2.slice(splitAt) + line3

    const stream = makeNdjsonStream([chunkA, chunkB])
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(stream, {
        status: 200,
        headers: { "Content-Type": "application/x-ndjson" },
      }),
    )

    const collected: ChatFrame[] = []
    for await (const frame of streamChat({
      message: "Top brands?",
      message_history: [],
    })) {
      collected.push(frame)
    }

    // Verify the request shape.
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0] as [string, RequestInit]
    expect(url).toBe("/api/v1/chat")
    expect(init.method).toBe("POST")
    expect(init.credentials).toBe("include")
    expect(init.headers).toMatchObject({
      "Content-Type": "application/json",
      Accept: "application/x-ndjson",
    })
    expect(JSON.parse(init.body as string)).toEqual({
      message: "Top brands?",
      message_history: [],
    })

    // And the parsed frame sequence is reasoning → chart → text → done.
    expect(collected.map((f) => f.type)).toEqual(["reasoning", "chart", "text", "done"])
    if (collected[1]!.type === "chart") {
      expect(collected[1]!.value.title).toBe("Top")
    }
  })

  it("aborts the underlying fetch when the AbortSignal fires mid-stream", async () => {
    const controller = new AbortController()

    // ReadableStream that emits one frame, then awaits cancellation indefinitely.
    let pendingResolve: ((value: void) => void) | null = null
    const stream = new ReadableStream<Uint8Array>({
      async start(streamController) {
        const encoder = new TextEncoder()
        streamController.enqueue(encoder.encode('{"type":"reasoning","value":"Calling…"}\n'))
        // Block indefinitely so the consumer has to abort to escape.
        await new Promise<void>((resolve) => {
          pendingResolve = resolve
        })
        streamController.close()
      },
      cancel() {
        // Released when the consumer aborts.
        if (pendingResolve) pendingResolve()
      },
    })

    let receivedSignal: AbortSignal | undefined
    vi.spyOn(globalThis, "fetch").mockImplementationOnce(async (_url, init) => {
      receivedSignal = init?.signal as AbortSignal | undefined
      return new Response(stream, {
        status: 200,
        headers: { "Content-Type": "application/x-ndjson" },
      })
    })

    const iterator = streamChat(
      { message: "hi", message_history: [] },
      { signal: controller.signal },
    )[Symbol.asyncIterator]()

    // Pull the first frame to confirm the stream is live.
    const first = await iterator.next()
    expect(first.done).toBe(false)
    expect(first.value!.type).toBe("reasoning")

    // Now abort. The async iterator should terminate with an error, and the
    // fetch's signal must reflect the abort.
    controller.abort()

    await expect(iterator.next()).rejects.toThrow()
    expect(receivedSignal?.aborted).toBe(true)
  })

  it("raises ChatUnauthorizedError on a 401 response (re-export of AuthUnauthorizedError)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))

    const iterator = streamChat({ message: "hi", message_history: [] })[Symbol.asyncIterator]()

    await expect(iterator.next()).rejects.toBeInstanceOf(ChatUnauthorizedError)

    // And the same error is also an `instanceof AuthUnauthorizedError` (the
    // class objects are aliased — same identity).
    let caught: unknown
    try {
      const it2 = streamChat({ message: "hi", message_history: [] })[Symbol.asyncIterator]()
      vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 401 }))
      await it2.next()
    } catch (e) {
      caught = e
    }
    expect(caught).toBeInstanceOf(AuthUnauthorizedError)
  })

  it("raises ChatNetworkError when fetch itself rejects", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("connection refused"))

    const iterator = streamChat({ message: "hi", message_history: [] })[Symbol.asyncIterator]()

    await expect(iterator.next()).rejects.toBeInstanceOf(ChatNetworkError)
  })

  it("raises a generic Error on an unexpected non-200/401 status", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(null, { status: 503 }))

    const iterator = streamChat({ message: "hi", message_history: [] })[Symbol.asyncIterator]()

    await expect(iterator.next()).rejects.toThrow(/503/)
  })
})
