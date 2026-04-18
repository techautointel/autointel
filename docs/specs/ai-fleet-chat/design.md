# Design: AI Fleet Chat

> Realizes [spec.md](./spec.md). Written by `planner` agent. Locks
> ADR-0024 (Pydantic AI + Vertex AI Gemini Pro + tools-only + ADC + NDJSON
> + `europe-west4`). Refines ADR-0007 (auth), ADR-0011 (observability),
> ADR-0016 (secrets).

## Approach

Stand up a new `app/modules/chat/` bounded context that exposes a single
auth-gated `POST /api/v1/chat` endpoint. The endpoint instantiates a
**Pydantic AI** `Agent` configured with the **Vertex AI Gemini Pro**
model in `europe-west4` (ADR-0024) and a **bounded tool surface** of ~10
`@agent.tool` callables that wrap the existing
`backend/app/modules/vehicles/{services,stats,regional}.py` helpers — no
SQL escape hatch (Option A locked, ADR-0024). The handler streams
**newline-delimited JSON** frames (`reasoning` / `text` / `chart` /
`error` / `done`) over a `StreamingResponse`, emitting a `reasoning`
frame on every tool dispatch and translating every Pydantic AI run event
into the appropriate frame. Tool returns are either typed Pydantic data
models (textual answers compose them into prose) or pre-validated
`ChartSpec` payloads emitted directly as `chart` frames. **Conversation
state is client-owned**: every request carries the prior
`message_history` and the server is stateless per turn (REQ-12 / REQ-13;
ADR-0024). On the frontend, a `ChatProvider` mounted at `__root.tsx`
holds the running transcript so it survives route navigation; a
right-side Chakra v3 `Drawer.*` (`ChatDrawer`) renders messages, a
generic `<InlineChart>` Recharts component (mirroring
`PowertrainChart` / `EuroByFuelChart` / `BrandsChart` chrome and theme
tokens) renders chart frames, and a sidebar `FiZap` "AI" entry toggles
the drawer. Auth reuses the existing `current_active_user`
session-cookie dependency (ADR-0007); errors flow to Logfire spans
(ADR-0011); Vertex AI auth is **ADC-only** for this iteration with no
secrets in `.env` (ADR-0016, ADR-0024).

The design is intentionally additive: every existing `/api/v1/vehicles/*`
endpoint stays in place (chat augments dashboards, never replaces them),
no new Postgres tables, no new auth model, no migration. The single
human-gated step (dep adds + `gcloud` ADC bootstrap) is folded into T01
under the standing authorization recorded in spec.md's change log.

## Architecture

```mermaid
flowchart LR
    Browser["Browser<br/>ChatDrawer + ChatContext"]
    Fetch["fetch POST<br/>NDJSON ReadableStream"]
    Route["FastAPI route<br/>POST /api/v1/chat<br/>current_active_user"]
    Agent["Pydantic AI Agent<br/>Gemini Pro<br/>europe-west4"]
    Tools["Bounded tools<br/>10 wrappers"]
    Services["vehicles.services<br/>vehicles.stats<br/>vehicles.regional"]
    DB[(Postgres<br/>vehicle_snapshots)]
    Vertex["Vertex AI<br/>(ADC)"]
    Logfire["Logfire span<br/>(ADR-0011)"]

    Browser -->|message_history + prompt| Fetch
    Fetch -->|application/x-ndjson| Route
    Route -->|run_stream| Agent
    Agent <-->|tool calls| Tools
    Tools --> Services
    Services --> DB
    Agent <-->|prompts/completions| Vertex
    Route -->|reasoning/text/chart/error/done frames| Fetch
    Route -.->|per-turn span| Logfire
    Fetch -->|frames| Browser
    Browser -->|ChartSpec → InlineChart Recharts| Browser
```

## File plan

Files this feature creates or modifies. Grouped by task. Absolute paths
from repo root.

### Create — backend

- `backend/app/modules/chat/__init__.py` — package marker (T01).
- `backend/app/modules/chat/schemas.py` — `ChatMessage`, `ChatRequest`,
  `ChartSpec`, NDJSON frame discriminated union (T02).
- `backend/app/modules/chat/tools.py` — Pydantic AI tool definitions
  wrapping the bounded vehicles-service helpers (T03).
- `backend/app/modules/chat/agent.py` — Pydantic AI `Agent` factory +
  Vertex AI Gemini Pro model adapter wiring + system prompt (T04).
- `backend/app/modules/chat/routes.py` — `POST /api/v1/chat` streaming
  handler; turns `agent.run_stream(...)` events into NDJSON frames
  (T04).
- `backend/tests/chat/__init__.py` — package marker (T01).
- `backend/tests/chat/test_chat_endpoint.py` — auth, happy path with
  mocked agent, error frames, chart frame validation, NDJSON wire
  format (T05; failing test for REQ-1 starts in T01).
- `backend/tests/chat/test_tools.py` — tool registration + wrapping
  contract (T03).
- `backend/tests/chat/test_schemas.py` — schema/frame round-trip,
  `ChartSpec` validation (T02).

### Create — frontend

- `frontend/src/lib/chat.ts` — wire format types, NDJSON `fetch` helper
  returning `AsyncIterable<ChatFrame>`, `AbortController` plumbing,
  network/auth error classes mirroring `lib/dashboard.ts` precedent
  (T06).
- `frontend/src/contexts/ChatContext.tsx` — React context: transcript
  state, drawer-open state, `sendMessage` / `abort` / `clear`
  imperatives, mounted at `__root.tsx` (T06).
- `frontend/src/components/Chat/InlineChart.tsx` — generic chart
  component switching on `ChartSpec.type` (`bar`/`line`/`pie`/`area`),
  Recharts in `Card.Root` chrome with theme tokens (T07).
- `frontend/src/components/Chat/InlineChart.test.tsx` — render fixture
  per type, multi-series, contrast, byte-exact frozen labels (T07).
- `frontend/src/components/Chat/ChatDrawer.tsx` — right-side
  Chakra v3 `Drawer.*`, message bubbles, reasoning collapsibles, input,
  send/stop/clear, error inline bubbles (T08).
- `frontend/src/components/Chat/ChatDrawer.test.tsx` — render +
  imperative scenarios with mocked context (T08).
- `frontend/src/components/Chat/strings.ts` — frozen UI strings
  (placeholders, button labels, error copy) per CLAUDE.md hot rule
  (T08).
- `frontend/src/components/Common/Sidebar.test.tsx` — sidebar entry
  appears with `FiZap` icon + "AI" label and click toggles
  ChatContext drawer state (T09).
- `frontend/src/components/Chat/ChatIntegration.test.tsx` — synthetic
  router renders sends a message, navigates, asserts transcript
  preserved (T10).

### Modify — backend

- `backend/app/core/config.py` — add `VERTEX_AI_PROJECT_ID: str | None`
  and `VERTEX_AI_LOCATION: str = "europe-west4"` settings (T01).
- `backend/app/api/main.py` — `from app.modules.chat.routes import
  router as chat_router` and `api_router.include_router(chat_router)`
  (T04).
- `backend/pyproject.toml` — `uv add pydantic-ai
  google-cloud-aiplatform` records the deps (T01; standing
  authorization, see spec change log).
- `backend/uv.lock` — regenerated by `uv add` (T01).

### Modify — frontend

- `frontend/src/routes/__root.tsx` — wrap `<Outlet />` in
  `<ChatProvider>` so the transcript survives route navigation (T06).
- `frontend/src/components/Common/Sidebar.tsx` — add "AI" entry with
  `FiZap` above `Settings`; click invokes `chatContext.toggleDrawer()`
  via a hook (T09).

### Notes / docs

- `docs/specs/ai-fleet-chat/notes.md` — implementer scratchpad. T01
  records the exact `uv add` + `gcloud auth application-default login`
  + `gcloud config set project ...` + `gcloud services enable
  aiplatform.googleapis.com` invocations the implementer ran (per
  authorization in spec change log).

## Data model

No DB schema changes. v1 has zero new Postgres tables (REQ-13 / Q4
locked).

Pydantic schemas introduced in `app/modules/chat/schemas.py`:

```python
ChatRole = Literal["user", "assistant"]

class ChatMessage(BaseModel):
    role: ChatRole
    content: str

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    message_history: list[ChatMessage] = Field(default_factory=list, max_length=200)

class ChartSpec(BaseModel):
    type: Literal["bar", "line", "pie", "area"]
    title: str
    data: list[dict[str, str | int | float]]
    x_key: str
    y_keys: list[str]
    x_label: str | None = None
    y_label: str | None = None
    stacked: bool = False

# Discriminated frame union — emitted as one JSON object per line.
class ReasoningFrame(BaseModel):
    type: Literal["reasoning"] = "reasoning"
    value: str

class TextFrame(BaseModel):
    type: Literal["text"] = "text"
    value: str

class ChartFrame(BaseModel):
    type: Literal["chart"] = "chart"
    value: ChartSpec

class ErrorPayload(BaseModel):
    code: str
    message: str

class ErrorFrame(BaseModel):
    type: Literal["error"] = "error"
    value: ErrorPayload

class DoneFrame(BaseModel):
    type: Literal["done"] = "done"

ChatFrame = Annotated[
    ReasoningFrame | TextFrame | ChartFrame | ErrorFrame | DoneFrame,
    Field(discriminator="type"),
]
```

The same shapes are mirrored verbatim as TypeScript interfaces in
`frontend/src/lib/chat.ts` (snake_case preserved per the
`lib/dashboard.ts` convention; no rename = no codec drift).

## Tool catalog (Pydantic AI bounded tools, REQ-2 + ADR-0024)

The 10 v1 tools wrap existing service helpers from
`app/modules/vehicles/services.py`, `stats.py`, and `regional.py`. Each
tool's docstring is the LLM's hint for *when* to call it. Every tool
takes `RunContext[ChatDeps]` (carrying the request `AsyncSession`) and
typed args; every tool returns either a Pydantic data model OR a
`ChartSpec`. Handlers keep snapshot-defaulting via
`services.resolve_snapshot_date(...)`.

| Tool name | Wraps | Returns | Typical question |
|---|---|---|---|
| `get_total` | `stats.stats_total` | `StatsTotal` | "How big is the fleet?" |
| `get_top_brands` | `stats.stats_top_brands` (with `BrandModelFilters`) | `ChartSpec` (bar) | "Top brands in Kaunas" |
| `get_top_models` | `stats.stats_top_models` (with `BrandModelFilters`) | `ChartSpec` (bar) | "Top BMW models" |
| `get_by_year` | `stats.stats_by_year` (with `BrandModelFilters`) | `ChartSpec` (line) | "Registrations by production year" |
| `get_by_region` | `regional.stats_by_region` | `ChartSpec` (bar) | "Vehicles per county" |
| `get_by_fuel_detail` | `stats.stats_by_fuel_detail` | `ChartSpec` (pie) | "Fuel breakdown" |
| `get_ev_adoption_by_year` | `stats.stats_ev_adoption_by_year` | `ChartSpec` (line, multi-series) | "EV adoption per year" |
| `get_age_mileage_matrix` | `stats.stats_age_mileage_matrix` | `ChartSpec` (bar, stacked) | "Age × mileage" |
| `get_origin_bloc_breakdown` | `services.stats_origin_bloc_breakdown` | `ChartSpec` (pie) | "Domestic vs EU vs Non-EU" |
| `get_by_origin` | `services.stats_by_origin` | `ChartSpec` (bar) | "Top origin countries" |

Tool args mirror the source helpers' query parameters one-to-one
(`snapshot_date: date | None`, optional `BrandModelFilters` axes
re-modeled as scalar Pydantic args so the LLM can pass them
positionally). `BrandModelFilters` axes that are `list[str]` on the
HTTP route surface stay `list[str] | None` on the tool surface; Pydantic
AI's tool schema is generated automatically.

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| POST | `/api/v1/chat` | `ChatRequest` JSON | `application/x-ndjson` stream of `ChatFrame` lines, terminated by `{"type":"done"}` | session cookie via `current_active_user` (401 on missing/invalid) |

Behavior:

- 200 + streaming body even on error (errors are encoded as `error`
  frames followed by a `done` frame; non-frame failures — connection
  drop, malformed JSON before the agent boots — surface as standard
  HTTP errors).
- Cancellation: client `AbortController.abort()` propagates as
  `asyncio.CancelledError` inside the route, which cancels
  `agent.run_stream`'s in-flight Vertex AI call (Pydantic AI honors
  cancellation tokens) so we do not pay for completed-but-discarded
  responses (REQ-1 acceptance + ADR-0024 risk mitigation).
- OpenAPI delta: this endpoint is documented but the streaming body
  type is not auto-typed by the openapi-ts client — the frontend
  consumes it via the hand-rolled `lib/chat.ts` carve-out, mirroring
  the `lib/dashboard.ts` precedent (no `make generate-client`
  dependency for this feature).

## Frontend integration

- `ChatContext` mounted in `__root.tsx` holds:
  - `messages: ChatMessage[]`
  - `isStreaming: boolean`
  - `isDrawerOpen: boolean`
  - `currentReasoningTrail: string[]` (for the active turn)
  - `error: ErrorPayload | null`
  - `sendMessage(text)`, `abort()`, `clear()`, `toggleDrawer()`
- `lib/chat.ts` exposes `streamChat(req, signal)` returning an async
  iterable that yields parsed `ChatFrame`s (NDJSON parsed line-by-line
  off the `ReadableStream` reader; see `lib/dashboard.ts` for the
  surrounding fetch/error wrapping conventions).
- `<InlineChart>` is generic over `ChartSpec.type`:
  - Bar / line / area: Recharts cartesian; multi-series via `y_keys`
    iteration with theme-token fills (`ui.primary` for the focal
    series; `gray.{500,400,300,…}` ladder for the rest, mirroring
    `EuroByFuelChart`'s pattern).
  - Pie: Recharts `PieChart` mirroring `PowertrainChart` (filter
    zero-count slices; argmax slice gets `ui.primary`).
  - Card chrome: `Card.Root` + `Card.Header` (with the spec's `title`)
    + `Card.Body`, `cursor="default"` (CLAUDE.md hot rule (d)).
  - Numeric formatting: `Intl.NumberFormat("en-US")` +
    `fontVariantNumeric: "tabular-nums"` everywhere a number renders
    (CLAUDE.md hot rule (b)).
- `<ChatDrawer>` is a right-side Chakra v3 `Drawer.*` with a fixed
  `width={420}` (desktop-only — no mobile responsive layout, CLAUDE.md
  hard rule). User bubbles use `bg="ui.primary"` + `color="white"`;
  assistant bubbles use `bg="ui.surface"` + 1px `ui.border`;
  reasoning trail is rendered above the answer text inside the active
  assistant bubble in `ui.text.secondary` as a collapsed
  `<details>`-like Chakra `<Collapsible>`.

## Test strategy

- **Unit (backend, T02 + T03)**: Pydantic schema round-trip, NDJSON
  byte-stable serialization (`b"{...}\n"` per frame), each tool maps
  the underlying helper's output into the documented Pydantic /
  ChartSpec shape, ChartSpec field validation rejects `type` outside
  `{bar,line,pie,area}`.
- **Integration (backend, T05)**: FastAPI `TestClient` against the
  `/api/v1/chat` route with the agent monkeypatched to a fake that
  emits a deterministic event sequence (text → tool_call → tool_result
  → text → end). Cases: 401 on missing cookie; happy path frames
  exactly match the canonical sequence; tool error → typed `error`
  frame with `code="tool_<name>_<reason>"`; agent error → typed
  `error` frame with `code="vertex_<reason>"`; ChartSpec validation
  failure surfaces as `error` frame, NOT a 500.
- **Frontend (T06 + T07 + T08)**: `lib/chat.ts` parser unit tests
  (NDJSON line splitting, partial-chunk handling, abort propagation);
  `<InlineChart>` per-type fixtures (bar, line, pie, area, multi-
  series); `<ChatDrawer>` interaction tests (send disables input,
  stop button calls `abort`, error bubble appears on `error` frame,
  reasoning trail collapsed by default, clear button empties
  `ChatContext.messages`).
- **Integration (frontend, T10)**: synthetic TanStack router with
  `/regional` + `/import-origins` routes mounted under
  `<ChatProvider>`; mock fetch streams a fake transcript; navigate
  between routes and assert
  `screen.getByText(prior-user-message)` still in the DOM.
- **Manual smoke (T11)**: `make backend-dev` + `make frontend-dev` +
  `gcloud auth application-default login`; ask the spec's three
  example questions and confirm reasoning + text + chart all render.

`make check-backend` and `make check-frontend` are the per-spec gates
(end-of-spec, T11) — Lean Tier 1 protocol per
`feedback_lean_mode_protocol`.

## Risks & rollback

- **Risk**: jsdom + Recharts inside a streaming React component
  flake with cartesian charts (`ResponsiveContainer` reads layout
  during rAF that jsdom mis-resolves).
  - **Mitigation**: copy the proven jsdom workarounds already in
    `EuroByFuelChart.tsx` and `EvAdoptionChart.tsx` (custom Chakra-side
    legend, no Recharts `<Legend>`; explicit width/height on
    `ResponsiveContainer`'s parent in tests). T07 unit tests use the
    same mocking pattern as the existing chart `.test.tsx` files.
- **Risk**: Pydantic AI's `message_history` serialization round-trip
  drift — the client must round-trip the *exact* wire format the
  agent expects, or each turn discards prior context.
  - **Mitigation**: T02 defines `ChatMessage` as the wire-level shape
    and the agent invocation uses Pydantic AI's documented
    `message_history` parameter directly; T05's integration test
    asserts that two-turn sequences produce coherent answers
    (mocked-agent assertion: tool calls on turn 2 carry turn-1
    context). The frontend stores raw `ChatMessage` objects, never a
    derived shape.
- **Risk**: Vertex AI quota errors / cold-start latency surface as
  unhandled exceptions and crash the response.
  - **Mitigation**: T04's handler wraps `agent.iter` in a
    `try/except` ladder; every Vertex AI exception class maps to a
    typed `error` frame with the canonical code below, followed by a
    `done` frame, never a 500. T05 has a parametrized test per error
    class.

    | Caught exception                                | `error.value.code`        |
    |-------------------------------------------------|---------------------------|
    | `google.api_core.exceptions.Unauthenticated`    | `vertex_unauthenticated`  |
    | `google.api_core.exceptions.ResourceExhausted`  | `vertex_quota`            |
    | `google.api_core.exceptions.DeadlineExceeded`   | `vertex_deadline`         |
    | `google.api_core.exceptions.GoogleAPIError`     | `vertex_internal`         |
    | `RuntimeError("no snapshots ingested yet …")`   | `no_snapshots_available`  |
    | `pydantic.ValidationError` (tool-result drift)  | `tool_error`              |
    | `pydantic_ai.exceptions.{ModelHTTPError, …}`    | `vertex_internal`         |
    | catch-all `Exception`                           | `vertex_internal`         |

    Naming reconciliation (T05 follow-up #7): `vertex_quota` —
    shorter, frontend-friendly — supersedes the earlier provisional
    `vertex_resource_exhausted` mentioned in T05's task brief. T05's
    integration tests assert against `vertex_quota`.
- **Risk**: tool-result serialization drifts from `ChartSpec` and the
  client renders garbage.
  - **Mitigation**: every tool that returns a chart constructs
    `ChartSpec.model_validate(...)` *inside* the tool body before
    returning; the frame emitter calls `ChartFrame(value=spec)` so
    Pydantic re-validates on serialization. A validation failure
    raises and is caught by the route's error ladder → typed `error`
    frame.
- **Risk**: client `AbortController.abort()` doesn't actually cancel
  the in-flight Vertex AI call, leaving us paying for
  completed-but-discarded responses.
  - **Mitigation**: T04 passes the route's
    `request.is_disconnected` / asyncio cancellation through to
    `agent.run_stream` which honors cancellation per Pydantic AI's
    documented contract; T05 has an integration test that aborts
    mid-stream and asserts the agent's underlying mock was awaited
    `.cancel()` exactly once.
- **Risk**: client-owned message history grows unbounded → token
  costs escalate per turn, eventual context-window exceedance.
  - **Mitigation**: REQ-12 is intentionally a v1 boundary — UX
    surfaces a "clear conversation" button (REQ-8). Schema caps
    `message_history` at 200 entries (T02); the agent's system prompt
    declines politely if asked to operate on a thread that exceeds
    that bound. ADR-0024 records "long-thread handling" as an open
    question for a follow-up spec.
- **Risk**: ADC misconfiguration (developer hasn't run `gcloud auth
  application-default login` or didn't enable `aiplatform.googleapis.
  com`) surfaces as a confusing 500 at first request.
  - **Mitigation**: T01 documents the exact bootstrap sequence in
    `notes.md` and runs the commands. The route's `vertex_*` error
    ladder catches `Unauthenticated` and emits a friendly `error`
    frame with `code="vertex_unauthenticated"` so the chat surface
    can render a setup prompt.
- **Rollback**: `git revert <last-merge-sha>` is safe — no migration,
  no schema change, no destructive side effect. The two new deps
  (`pydantic-ai`, `google-cloud-aiplatform`) remain in `pyproject.
  toml` until removed by a follow-up `uv remove`; harmless if unused.

## Dependencies

Upstream specs / decisions that must be done first:

- `docs/specs/ai-fleet-chat/spec.md` — accepted; all 15 questions
  resolved.
- `docs/decisions/0024-ai-agent-stack.md` — accepted; locks the stack
  this design realizes.
- `docs/decisions/0007-*` — auth model reused via
  `current_active_user`.
- `docs/decisions/0011-*` — Logfire span per turn.
- `docs/decisions/0016-*` — secrets posture (ADC for this iteration;
  no `.env` keys).

## Decisions recorded

- ADR-0024 — AI agent stack (Pydantic AI + Vertex AI Gemini Pro).
  Refines ADR-0011, ADR-0016. Cited throughout this design.
