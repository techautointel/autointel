# Tasks: AI Fleet Chat

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered.
> Each task: owned by one implementer invocation. Lean Tier 1 protocol
> applies (`feedback_lean_mode_protocol`):
>
> - Skip reviewer for ≤2-file non-hot-spot tasks.
> - Reviewer required on **T03** (tool registry hot spot), **T04**
>   (agent endpoint hot spot), **T08** (ChatDrawer — biggest UI surface).
> - Auto-commit per task with message
>   `ai-fleet-chat: T<N> <short summary>` +
>   `Co-Authored-By: Claude <noreply@anthropic.com>`.
> - Drop browser-probe (qa-engineer); T10 covers integration via vitest,
>   T11 covers via manual smoke.
> - Per-task gate = scoped tests only; full `make check-backend` +
>   `make check-frontend` runs once at end-of-spec (T11).

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task
  (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Backend bootstrap + failing REQ-1 happy-path test

- **Status**: ✅ done
- **Boundary**:
  - `backend/pyproject.toml`
  - `backend/uv.lock`
  - `backend/app/core/config.py`
  - `backend/app/modules/chat/__init__.py`
  - `backend/app/modules/chat/routes.py`
  - `backend/app/modules/chat/agent.py`
  - `backend/app/modules/chat/tools.py`
  - `backend/app/modules/chat/schemas.py`
  - `backend/tests/chat/__init__.py`
  - `backend/tests/chat/test_chat_endpoint.py`
  - `docs/specs/ai-fleet-chat/notes.md`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/chat/test_chat_endpoint.py::test_post_chat_streams_text_frame -v`
  fails for the right reason (handler exists but emits placeholder
  frames; assertion mismatch on body content) AND `cd backend && uv run
  python -c "import pydantic_ai, google.cloud.aiplatform; print('ok')"`
  prints `ok`.
- **Description**:
  - **First**: write the failing TDD test
    `test_post_chat_streams_text_frame` that POSTs an authenticated
    `ChatRequest` to `/api/v1/chat`, reads the NDJSON stream into a
    list of frames, and asserts at least one `{"type":"text"}` frame
    appears followed by a `{"type":"done"}` terminator. Use the
    existing auth fixture pattern from `backend/tests/conftest.py`.
  - Per the standing authorization in spec.md's change log, run
    `cd backend && uv add pydantic-ai google-cloud-aiplatform`, then
    `gcloud auth application-default login`, then `gcloud config set
    project <gcp-project-id>` (use the active project from
    `project_gcp` memory if set; surface for confirmation otherwise),
    then `gcloud services enable aiplatform.googleapis.com`. Record
    the exact invocations + outputs in
    `docs/specs/ai-fleet-chat/notes.md`.
  - Add `VERTEX_AI_PROJECT_ID: str | None = None` and
    `VERTEX_AI_LOCATION: str = "europe-west4"` to `Settings` in
    `core/config.py`. Both are non-secret (read from env directly per
    ADR-0016). Default location pins `europe-west4` per ADR-0024.
  - Stub the new module: `__init__.py` (empty), `schemas.py` (empty
    placeholder — populated in T02), `tools.py` (empty placeholder —
    populated in T03), `agent.py` (empty placeholder — populated in
    T04), `routes.py` with a minimum `POST /api/v1/chat` handler
    behind `current_active_user` that yields a single placeholder
    `text` frame + `done` so the test fails on content not on import
    error. Do NOT yet wire the router into `api.main`; that lands in
    T04 alongside the real handler.
  - Skip reviewer (lean Tier 1 — bootstrap-only, all deltas are
    scaffold).

## T02 — Pydantic schemas + NDJSON frame contract

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/chat/schemas.py`
  - `backend/tests/chat/test_schemas.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/chat/test_schemas.py -v` —
  all green.
- **Description**:
  - **First**: write the failing tests covering: `ChatRequest`
    accepts a non-empty message and a list of `ChatMessage`;
    `ChartSpec` rejects `type` outside `{bar,line,pie,area}`;
    `ChartSpec` accepts multi-key `y_keys`; the discriminated-union
    `ChatFrame` round-trips each variant via
    `ChatFrame.model_validate_json(frame.model_dump_json())`; an
    NDJSON serialization helper `frame_to_ndjson(frame) -> bytes`
    returns exactly `frame.model_dump_json().encode() + b"\n"`.
  - Implement the schemas verbatim per design.md "Data model".
    `ChatRequest.message_history: list[ChatMessage] =
    Field(default_factory=list, max_length=200)` enforces the v1
    thread-length cap (risk mitigation per design.md).
  - Implement `frame_to_ndjson` as a tiny pure helper so T04 + T05
    can share it. Pydantic's `model_dump_json()` is the canonical
    serializer (no custom JSON-encoding code).
  - Skip reviewer (lean Tier 1 — schema-only, single test file).

## T03 — Tool registry: 10 bounded tools wrapping vehicles services

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/chat/tools.py`
  - `backend/tests/chat/test_tools.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/chat/test_tools.py -v` —
  all green.
- **Description**:
  - **First**: write the failing tests covering each of the 10 tools
    (table in design.md): per-tool `assert
    callable(tool.function)`, per-tool `assert
    tool.function.__doc__ is not None and len(tool.function.__doc__) >
    20` (LLM hint must exist), and per-tool a parametrized fixture
    that calls the wrapper against a populated `async_db_session`
    fixture and asserts the return shape matches either the documented
    Pydantic data model OR a `ChartSpec`.
  - Implement each tool as an async function taking
    `RunContext[ChatDeps]` (where `ChatDeps` is a small dataclass
    holding the `AsyncSession`) plus typed scalar / `list[str]` args.
    Wrap the corresponding helper from
    `app/modules/vehicles/{services,stats,regional}.py` per the table
    in design.md. Tools that return charts construct
    `ChartSpec.model_validate(...)` inside the tool body so any
    drift fails *inside* the tool (caught by the route's error
    ladder, T04) instead of at the wire.
  - Tool docstrings are the LLM's only signal for *when* to call;
    write them as crisp imperative one-liners ("Return the top brands
    in the fleet, optionally narrowed by region / year / fuel /
    owner type.").
  - Skip the SQL escape hatch entirely (Q2 Option A locked, ADR-0024).
    If a tool needs a filter axis the underlying helper does not
    expose, surface a TODO comment in `tools.py` and decline the
    tool addition — do NOT widen the helper.
  - **Reviewer required** (hot spot — biggest semantic surface;
    drift here changes what questions the agent can answer).

## T04 — Pydantic AI Agent + streaming `POST /api/v1/chat` handler

- **Status**: ✅ done
- **Boundary**:
  - `backend/app/modules/chat/agent.py`
  - `backend/app/modules/chat/routes.py`
  - `backend/app/api/main.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/chat/test_chat_endpoint.py::test_post_chat_streams_text_frame -v` —
  green (the test that was failing in T01 now passes).
- **Description**:
  - **First**: re-run the T01 failing test to confirm it still fails
    in the expected way (placeholder body) before any agent wiring
    lands; the test will flip green when this task is complete.
  - In `agent.py`: implement `build_agent() -> Agent` constructing
    a Pydantic AI `Agent` with the Vertex AI Gemini Pro adapter
    (`google-cloud-aiplatform`), pinned to
    `settings.VERTEX_AI_LOCATION` ("europe-west4"). Register the 10
    tools from `tools.py`. Set a system prompt that (a) declines
    off-topic questions politely (REQ-2 acceptance) and (b) instructs
    the model to call tools rather than fabricate numbers.
  - In `routes.py`: implement `POST /api/v1/chat` behind
    `current_active_user` (ADR-0007). Return a `StreamingResponse`
    with `media_type="application/x-ndjson"`. The async generator
    inside calls `agent.run_stream(message,
    message_history=request.message_history, deps=ChatDeps(session))`,
    iterates events, and emits one NDJSON line per event:
    - tool-call event → `ReasoningFrame(value=f"Calling
      {tool_name}…")`
    - text delta → `TextFrame(value=delta)`
    - tool result that is a `ChartSpec` → `ChartFrame(value=spec)`
    - generic exception ladder mapping
      `google.api_core.exceptions.{Unauthenticated, DeadlineExceeded,
      ResourceExhausted, GoogleAPIError}` → `ErrorFrame(value=
      ErrorPayload(code="vertex_<reason>", message=str(exc)))`; tool
      `ValidationError` → `ErrorFrame(code="tool_<name>_validation"
      …)`; any other exception →
      `ErrorFrame(code="vertex_internal", …)`.
    - Always emit a final `DoneFrame` even after an error frame.
    - On `asyncio.CancelledError` (client disconnect),
      `agent.run_stream` is cancelled per its documented contract; do
      NOT swallow the exception, but DO close the response cleanly.
  - Wrap the per-turn body in `logfire.span("chat.turn", user_id=...,
    history_len=...)` (ADR-0011); record `prompt_tokens`,
    `completion_tokens`, `tool_calls` as span attributes when the
    agent reports them.
  - Wire the router into `app/api/main.py`: `from
    app.modules.chat.routes import router as chat_router` +
    `api_router.include_router(chat_router)` (mirroring the existing
    block).
  - **Reviewer required** (hot spot — the streaming + error +
    cancellation semantics are the load-bearing spine of the
    feature).

## T05 — Backend integration tests: auth, happy path, errors, NDJSON

- **Status**: ✅ done
- **Boundary**:
  - `backend/tests/chat/test_chat_endpoint.py`
  - `backend/tests/chat/conftest.py` (new — fake-agent fixture only)
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/chat -v` —
  all green.
- **Description**:
  - **First**: extend the test file with the failing scenarios
    enumerated below; implement enough fake-agent plumbing in
    `tests/chat/conftest.py` so each test can drive a deterministic
    event sequence into the route without ever calling Vertex AI.
  - Test cases:
    - `test_unauthenticated_returns_401` — POST without session
      cookie → 401.
    - `test_happy_path_emits_canonical_frames` — fake agent emits
      `text → tool_call → tool_result(ChartSpec) → text → end`; the
      response body parses into the byte-exact frame sequence
      `reasoning → text → chart → text → done`.
    - `test_vertex_unauthenticated_emits_error_frame` — fake agent
      raises `google.api_core.exceptions.Unauthenticated`; response
      body emits `{"type":"error","value":{"code":"vertex_unauthenticated",
      ...}}` then `{"type":"done"}`. Status code is 200 (errors are
      in-stream).
    - `test_vertex_quota_emits_error_frame` — same pattern with
      `ResourceExhausted` → `code="vertex_quota"` (naming
      reconciliation; see design.md error-code table).
    - `test_tool_validation_failure_emits_error_frame` — tool
      returns a malformed dict that fails `ChartSpec.model_validate`;
      response emits `code="tool_<name>_validation"`.
    - `test_message_history_passed_to_agent` — request carries a
      2-message `message_history`; assert the fake agent received
      that exact list (REQ-12).
    - `test_abort_cancels_agent_run` — test client aborts mid-stream;
      assert the fake agent's mock `cancel()` was awaited exactly
      once (REQ-1 cancellation).
    - `test_ndjson_wire_format_is_byte_stable` — every emitted frame
      ends with `b"\n"` and is exactly one JSON object per line.
  - Skip reviewer (lean Tier 1 — pure test work, T04 already passed
    reviewer on the production logic).

## T06 — Frontend chat lib + ChatProvider mounted at root

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/lib/chat.ts`
  - `frontend/src/lib/chat.test.ts`
  - `frontend/src/contexts/ChatContext.tsx`
  - `frontend/src/contexts/ChatContext.test.tsx`
  - `frontend/src/routes/__root.tsx`
- **Depends**: T05
- **Accept**: `cd frontend && npm test -- src/lib/chat.test.ts src/contexts/ChatContext.test.tsx` —
  all green.
- **Description**:
  - **First**: write failing tests for: `streamChat({message,
    message_history}, signal)` returns an `AsyncIterable<ChatFrame>`;
    NDJSON parser handles partial chunks (a chunk that splits a
    frame mid-line buffers correctly); `signal.abort()` causes the
    iterator to stop and the underlying `fetch` to be aborted; 401
    raises `ChatUnauthorizedError` (re-export of
    `AuthUnauthorizedError`).
  - Mirror the `lib/dashboard.ts` carve-out conventions: hand-rolled
    `fetch` with `credentials: "include"`, snake_case wire format
    preserved, error classes extending the auth-side wrappers.
  - Implement `ChatContext` per design.md "Frontend integration".
    Reasoning frames append to `currentReasoningTrail`; text frames
    append to the active assistant bubble's content; chart frames
    append a `{role:"assistant", content:"", chart:ChartSpec}` entry
    (or split-bubble equivalent — pick one and document in
    `notes.md`); error frames set `error` and stop streaming; done
    frames set `isStreaming=false`.
  - Wrap `<Outlet />` in `<ChatProvider>` inside
    `frontend/src/routes/__root.tsx` so the transcript survives
    route navigation (REQ-13).
  - Skip reviewer (lean Tier 1 — typed mirroring of locked backend
    contract; tests cover the parser edge cases).

## T07 — Generic `<InlineChart>` Recharts component

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/Chat/InlineChart.tsx`
  - `frontend/src/components/Chat/InlineChart.test.tsx`
- **Depends**: T06
- **Accept**: `cd frontend && npm test -- src/components/Chat/InlineChart.test.tsx` —
  all green.
- **Description**:
  - **First**: write failing tests covering: bar chart renders with
    title from spec; line chart with `y_keys.length === 2` renders
    two series; pie chart filters zero-count slices; area chart
    with `stacked=true` renders stacked layers; numeric values >999
    render with thousands separators; theme tokens come from
    `system.token.var(...)` (no hex literals — assert via
    `expect(JSON.stringify(...)).not.toMatch(/#[0-9a-f]{6}/i)`).
  - Implement as a switch on `spec.type` dispatching to
    `<RechartsBarChart>`, `<RechartsLineChart>`, `<PieChart>`, or
    `<AreaChart>` inside `<Card.Root>` chrome with
    `cursor="default"`, theme tokens only, and the same custom
    Chakra-side legend pattern as `EuroByFuelChart.tsx` (jsdom
    workaround). Multi-series colors: focal series gets
    `ui.primary`; remaining series walk the `gray.{500,400,300,200}`
    ladder.
  - Number formatting: shared `Intl.NumberFormat("en-US")` instance
    + `style={{ fontVariantNumeric: "tabular-nums" }}` on every
    numeric tick / tooltip / legend (CLAUDE.md hot rule (b)).
  - Skip reviewer (lean Tier 1 — single component + test file,
    follows the existing chart patterns verbatim).

## T08 — `<ChatDrawer>` UI

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/Chat/ChatDrawer.tsx`
  - `frontend/src/components/Chat/ChatDrawer.test.tsx`
  - `frontend/src/components/Chat/strings.ts`
- **Depends**: T07
- **Accept**: `cd frontend && npm test -- src/components/Chat/ChatDrawer.test.tsx` —
  all green.
- **Description**:
  - **First**: write failing tests covering: drawer opens / closes
    via `ChatContext.toggleDrawer()`; user message bubble appears
    with `bg="ui.primary"` after `sendMessage`; reasoning trail is
    rendered above the answer in `ui.text.secondary`, collapsed by
    default, expandable on click; input is disabled during stream;
    "Stop" button calls `chatContext.abort()`; "Clear conversation"
    button empties `messages`; `error` frame renders an inline
    error bubble (using `ui.error` token) with a "Retry" control
    that re-sends the last user message; `<InlineChart>` renders
    inside an assistant bubble when a `chart` frame arrives.
  - Implement using Chakra v3 `Drawer.*` (right side, `width={420}`,
    desktop-only — no mobile-responsive layout per CLAUDE.md hard
    rule). All UI strings (placeholder, button labels, "Thinking…"
    summary text, error copy) hoisted as a frozen
    `as const` object in `strings.ts`.
  - Body text uses `ui.text.primary` / `ui.text.secondary` only —
    NEVER `ui.text.muted` (CLAUDE.md hot rule (a)). Numeric values
    use `Intl.NumberFormat("en-US")` + `fontVariantNumeric:
    tabular-nums` (hot rule (b)).
  - **Reviewer required** (largest UI surface; design rubric
    compliance is hard to spot-check without an independent pass).

## T09 — Sidebar entry wiring

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/Common/Sidebar.tsx`
  - `frontend/src/components/Common/Sidebar.test.tsx`
- **Depends**: T08
- **Accept**: `cd frontend && npm test -- src/components/Common/Sidebar.test.tsx` —
  all green.
- **Description**:
  - **First**: write the failing test asserting an "AI" entry exists
    (`screen.getByRole("button", { name: /AI/i })`), uses
    `FiZap` (assert via `data-icon="FiZap"` or equivalent), is
    placed *above* the existing "Settings" entry, and that clicking
    it calls `ChatContext.toggleDrawer()` (mock the context).
  - Convert the existing "Settings" `Link` row pattern to a sibling
    `<button>`-styled row that calls `useChatContext().toggleDrawer()`
    instead of navigating. Place it *above* `Settings` in
    `navItems` (REQ-7 acceptance: "above Settings or the existing
    tools group"). Icon: `FiZap` from `react-icons/fi`. Label: `"AI"`
    (frozen string, sourced from `Chat/strings.ts`).
  - Skip reviewer (lean Tier 1 — single-file UI delta + dedicated
    test).

## T10 — Cross-page-navigation integration test

- **Status**: ⬜ pending
- **Boundary**:
  - `frontend/src/components/Chat/ChatIntegration.test.tsx`
- **Depends**: T09
- **Accept**: `cd frontend && npm test -- src/components/Chat/ChatIntegration.test.tsx` —
  green.
- **Description**:
  - **First**: write the failing test that mounts a synthetic
    TanStack router with stub `/regional` and `/import-origins`
    routes underneath `<ChatProvider>`. Mock `streamChat` to yield
    a deterministic frame sequence (`reasoning → text → chart →
    done`).
  - Send a message via the `ChatContext` API; assert the user
    message + assistant reply + chart all render in the drawer.
  - Programmatically navigate to `/regional`, then to
    `/import-origins`. After each navigation, assert
    `screen.getByText(prior-user-message)` is still present in
    the drawer (closed by default after navigation; reopen the
    drawer in the test before asserting).
  - Skip reviewer (lean Tier 1 — pure integration test).

## T11 — Manual smoke + end-of-spec gate

- **Status**: ⬜ pending
- **Boundary**:
  - `docs/specs/ai-fleet-chat/notes.md`
- **Depends**: T10
- **Accept**: `make check-backend && make check-frontend` — both
  green; `notes.md` records the manual-smoke transcript proving the
  three example questions from the spec all returned reasoning +
  text + chart frames.
- **Description**:
  - Run `make backend-dev` and `make frontend-dev` against a
    populated dev DB.
  - Open the browser, log in, click the sidebar "AI" entry. Ask:
    1. "How many BMWs were registered in Kaunas in January 2026?"
    2. "Narrow it down to electric vehicles only."
    3. "Show me a trend of EV adoption per year."
  - For each, confirm: reasoning frames render in the collapsed
    "Thinking…" trail, text streams progressively, the chart
    renders inline using `<InlineChart>`, follow-up #2 carries
    context from #1 (REQ-12), #3 emits a multi-series line chart.
  - Run `make check-backend` then `make check-frontend`; both must
    be green. Append the transcript + the gate output to
    `docs/specs/ai-fleet-chat/notes.md` under a `## T11 manual
    smoke (<date>)` heading.
  - Skip reviewer (lean Tier 1 — gate task; production code is
    locked from earlier reviewers).

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- See `docs/specs/ai-fleet-chat/notes.md` § "T01 notes" for the full
  implementer log: deps added (`pydantic-ai==1.87.0`,
  `google-cloud-aiplatform`), gcloud / ADC verified
  (`tech@autointel.lt` on `project-9a612317-f581-462d-8ec`),
  `gemini-1.5-pro` → `gemini-2.5-pro` discovery (1.5 not in
  `europe-west4` anymore; T04 must pin 2.5), live curl smoke test
  recorded, settings choice (separate `VERTEX_AI_*` fields, no
  `GCP_PROJECT_ID` alias because `.env` doesn't have it).
- Test fails on content (`<T01 placeholder — populated in T04>`
  doesn't satisfy the natural-English-marker assertion); wiring
  passes. T04 flips it green.
- Single attempt; no debugger needed.

### T02 notes

- See `docs/specs/ai-fleet-chat/notes.md` § "T02 notes" for the full
  implementer log: 28 tests across `ChatMessage` / `ChatRequest` /
  `ChartSpec` / discriminated frame union / `frame_to_ndjson`. RED
  on import (schemas.py was empty placeholder), GREEN after one
  implementation pass.
- Discriminated union exposed via `ChatFrameAdapter` (a `TypeAdapter`)
  — Pydantic 2.13 does not put `model_validate_json` on a bare
  `Annotated[Union[...]]` alias, so the adapter is the validator
  handle. Frame *emission* uses concrete subclasses directly
  (`TextFrame(value=...)`); only parsing goes through the adapter.
  T05 will reuse this same adapter when verifying the wire bytes.
- `frame_to_ndjson` is a 1-line helper backed by Pydantic's
  `model_dump_json` — no custom encoder. Scoped ruff / format / mypy
  all green on the two boundary files.
- Single attempt; no debugger needed.

### T04 notes

- See `docs/specs/ai-fleet-chat/notes.md` § "T04 notes" for the full
  implementer log: lazy `build_agent()` singleton; system prompt
  pinned in `SYSTEM_PROMPT`; `agent.iter` graph-walk pattern emitting
  `ReasoningFrame` per `FunctionToolCallEvent`, `ChartFrame` per
  chart-shaped `FunctionToolResultEvent`, `TextFrame` per
  `PartStartEvent` / `PartDeltaEvent`; full exception ladder mapping
  Vertex AI + tool errors to typed in-band `error` frames followed by
  always-`done`; Logfire `chat.turn` span with token + tool-call
  attributes.
- Tests: T01's failing test flipped GREEN. Added 7 new tests covering
  the auth gate (401), chart-frame ordering, empty-DB error path
  (`no_snapshots_available`), tool-validation path (`tool_error`),
  done-always-last, abort-mid-stream cleanup, and message_history
  round-trip. All 8 chat-endpoint tests pass; the full chat module
  (schemas + tools + endpoint) ships 56/56 green.
- Singleton seam for tests: `get_chat_agent()` FastAPI dependency that
  defers to `build_agent()` in production; tests override it via
  `app.dependency_overrides[get_chat_agent]` to inject a
  `pydantic_ai.models.function.FunctionModel`-backed agent (no real
  Vertex AI call in CI).
- Model: `gemini-2.5-pro` via `GoogleProvider(project=...,
  location=...)` (NOT `gemini-1.5-pro`; T01 notes record the regional
  deprecation).
- Single attempt; reviewer required next per Lean Tier 1 carve-out.
