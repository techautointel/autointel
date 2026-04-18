# Spec: AI Fleet Chat

> **Slug:** `ai-fleet-chat`  **Priority:** P0  **Source:** `docs/features.md#ai-2-market-insights-p0` · `docs/roadmap.md#5-recommended-spec-sequence` row 18 (`market-insights-llm`)

## Summary

Authenticated users open a right-side chat drawer from the sidebar and ask
natural-language questions about the Lithuanian vehicle fleet (e.g. "How many
new BMWs were registered in 2026 January in Kaunas?", "Narrow it down to
electric vehicles only", "Show me a trend of EV adoption per year"). An LLM
agent (Vertex AI Gemini Pro via Pydantic AI) answers with streamed prose plus
inline Recharts visualizations when the response carries chart-shaped data. The
feature delivers v1 of the AI-2 ("market-insights-llm") row in the roadmap and
satisfies F2 (advanced analytics) + F3 (visualization) in `docs/scope.md`.

This is the platform's first AI-driven user-facing surface. All architectural
questions are now resolved (see **Resolved decisions**); the spec is ready for
`/plan` once **ADR-0024** ("AI agent stack: Pydantic AI + Vertex AI Gemini
Pro") is authored via `/decide` (a recorded dependency, not a blocker for
spec acceptance).

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

> Note: REQ-4 (per-user rate / cost cap) was removed during refine — see
> Resolved decision Q5. Remaining REQ ids are kept contiguous-with-gap to
> avoid churn for downstream test references; the test plan must skip REQ-4.

### Backend — chat endpoint

- **REQ-1**: WHEN an authenticated user `POST`s a chat message to the new
  AI chat endpoint, THE SYSTEM SHALL stream a response containing the
  assistant's textual reply, optional reasoning trail frames, and
  (optionally) one or more `ChartSpec` payloads.
  - **Acceptance**:
    - Endpoint lives at `POST /api/v1/chat` in a new module
      `backend/app/modules/chat/` (Q1) and is auth-gated via
      `current_active_user` (ADR-0007 session cookies).
    - A request with no/invalid session cookie returns HTTP 401.
    - A request with a valid session and non-empty user message returns
      HTTP 200 with a streaming body delivered as **newline-delimited JSON
      (NDJSON)** frames (one JSON object per line, flushed progressively;
      content-type `application/x-ndjson`).
    - Frame protocol (each frame is a single-line JSON object):
      - `{"type":"reasoning","value":"<string>"}` — agent thinking / tool
        call narration; rendered above the answer in a muted style.
      - `{"type":"text","value":"<string>"}` — answer tokens, appended in
        order to the active assistant bubble.
      - `{"type":"chart","value":<ChartSpec>}` — see REQ-5.
      - `{"type":"error","value":{"code":"<string>","message":"<string>"}}`
        — see REQ-3.
      - `{"type":"done"}` — final frame; the server closes the response
        after writing it.
    - Example sequence (illustrative, not exhaustive):
      ```
      {"type":"reasoning","value":"Calling stats_by_region tool…"}
      {"type":"text","value":"In Kaunas, "}
      {"type":"text","value":"2,341 new BMWs were registered in Jan 2026."}
      {"type":"chart","value":{"type":"bar","title":"…","data":[…],"x_key":"month","y_keys":["count"]}}
      {"type":"done"}
      ```
    - Cancellation: the server honors client-side `AbortController`
      disconnects via Pydantic AI's cancellation token; an aborted stream
      does not leak Vertex AI tokens beyond the in-flight request.

- **REQ-2**: WHEN the LLM agent decides to fetch fleet data to answer a
  question, THE SYSTEM SHALL execute the data lookup through a bounded
  Pydantic AI tool surface and return only aggregate / non-PII data.
  - **Acceptance**:
    - **Option A (Pydantic AI tools)** is locked (Q2). Tool functions wrap
      the existing stats endpoints across the fleet-overview, regional,
      brand-model, age-mileage, and import-origins surfaces (e.g.
      `stats_by_fuel_detail`, `stats_by_region`, `stats_top_brands`,
      `stats_top_models`, `stats_by_year`, `stats_ev_adoption_by_year`,
      `regional_by_region`, `regional_composition`,
      `region_brands(code)`, `region_composition(code)`,
      `stats_by_origin`, `stats_origin_bloc`, `stats_origin_by_year`,
      `stats_origin_by_county`, `stats_age_mileage_matrix`,
      `stats_by_age`, `stats_by_mileage`). The exact tool catalog is
      enumerated in `design.md`.
    - **No SQL escape hatch in v1** — the agent cannot run arbitrary
      `SELECT` queries; if no tool fits, the agent must say so.
    - Anonymized records (`Nuasmeninta`, `findings.md`) are surfaced as
      aggregates only; no row-level drill-down to individual vehicles is
      exposed in v1 (Q9).
    - The agent cannot reach data outside the fleet/vehicle domain (no
      arbitrary internet, no cross-table joins beyond what the bound
      tools allow). Off-topic prompts trigger a polite refusal.

- **REQ-3**: WHEN the LLM call or a tool call fails, THE SYSTEM SHALL emit a
  structured `error` frame in the stream and end the response gracefully
  (followed by a `done` frame).
  - **Acceptance**:
    - Vertex AI errors (timeout, quota, auth) are caught; the stream emits
      `{"type":"error","value":{"code":"vertex_<reason>","message":"…"}}`.
    - Tool execution errors (DB error, Pydantic validation, no-result)
      emit `{"type":"error","value":{"code":"tool_<name>_<reason>","message":"…"}}`.
    - The frontend can render either as an inline error bubble (REQ-11).
    - All errors are logged through Logfire (ADR-0011) with the
      conversation / message id correlation key.

### Backend — chart payload contract

- **REQ-5**: WHEN a tool result is chart-shaped, THE SYSTEM SHALL emit it as
  a typed `ChartSpec` payload inside a `chart` frame so the frontend can
  render it generically via the `InlineChart` component (named in
  `design.md`).
  - **Acceptance**:
    - `ChartSpec` Pydantic model (Q6 locked):
      ```python
      class ChartSpec(BaseModel):
          type: Literal["bar", "line", "pie", "area"]
          title: str
          data: list[dict[str, str | int | float]]
          x_key: str
          y_keys: list[str]              # supports multi-series (e.g. EV vs hybrid lines)
          x_label: str | None = None
          y_label: str | None = None
          stacked: bool = False
      ```
    - v1 supports four chart types: `bar`, `line`, `pie`, `area`. Multi-
      series rendering is required (`y_keys` is a list).
    - Each `ChartSpec` validates against the model on the server before
      being streamed; validation failure is surfaced via REQ-3.

### Backend — Vertex AI auth

- **REQ-6**: WHEN running locally, THE SYSTEM SHALL authenticate to Vertex
  AI via Application Default Credentials (ADC). Cloud Run / runtime-SA
  binding is **deferred to a future deploy spec** (Q11) and is out of
  scope for v1.
  - **Acceptance**:
    - No Vertex AI credentials are committed to the repo or `.env`
      (ADR-0016).
    - Local dev uses ADC. The implementer will run (no human gate per the
      authorization note in the change log):
      ```sh
      gcloud auth application-default login
      gcloud config set project <gcp-project-id>   # see project_gcp memory
      gcloud services enable aiplatform.googleapis.com
      ```
      The exact project id and any per-developer setup are documented in a
      quickstart note added by `/plan`.
    - Vertex AI region is **`europe-west4`** (Q12 locked, matches
      ADR-0010 infra). Gemini Pro availability in this region is verified
      at implement time.

### Frontend — sidebar entry + drawer shell

- **REQ-7**: WHEN the user is on any authenticated route, THE SYSTEM SHALL
  show an "AI" entry in the sidebar that opens a right-side chat drawer.
  - **Acceptance**:
    - Entry added to `frontend/src/components/Common/Sidebar.tsx` with
      icon **`FiZap`** (Q7 locked) and label **"AI"**, placed at the
      bottom of the sidebar above `Settings` (or the existing "tools"
      group, whichever the file shows).
    - Clicking the entry opens a Chakra v3 `Drawer.*` placed on the right
      edge of the viewport.
    - The drawer is desktop-only (no mobile-responsive behaviour, per
      `CLAUDE.md` hard rule).
    - All UI strings (label, tooltips, placeholder, error copy) are
      hoisted as module-level frozen `const` objects per project
      convention.

- **REQ-8**: WHEN the drawer is open, THE SYSTEM SHALL show a scrollable
  message list, an input box with a send button, and a "clear conversation"
  control.
  - **Acceptance**:
    - Message list renders user and assistant messages as visually
      distinguishable bubbles using theme tokens only (no hardcoded hex,
      `CLAUDE.md` UI hot-rules).
    - Input is disabled while a response is streaming; a visible
      stop/cancel control aborts the in-flight `fetch` via
      `AbortController` (which propagates to the server per REQ-1).
    - "Clear conversation" resets the client-owned message history (see
      REQ-12/REQ-13). Since v1 has no server-side persistence, no
      server call is required for clear.

### Frontend — streaming + inline charts

- **REQ-9**: WHEN the assistant response streams in, THE SYSTEM SHALL render
  text tokens progressively into the active assistant bubble.
  - **Acceptance**:
    - Streaming protocol is **`fetch` + `ReadableStream` reading NDJSON
      frames** (Q8 locked) — *not* SSE. Rationale recorded in Resolved
      decisions Q8.
    - Tokens become visible as they arrive (no wait for end-of-stream).
    - Reasoning frames (REQ-1) render *above* the answer text inside the
      same assistant bubble as a collapsible "Thinking…" / "Tool call"
      trail, styled with `ui.text.secondary` so they do not compete with
      the final answer (Q13 locked: always shown).
    - Stream interruption (network drop, user navigation, `AbortController`
      abort) does not leave the UI in a permanent "loading" state; the
      bubble settles into either a partial-result state with a retry or an
      error bubble per REQ-11.

- **REQ-10**: WHEN a `ChartSpec` arrives in the stream, THE SYSTEM SHALL
  render the chart inline in the assistant message via a generic
  `InlineChart` component (named in `design.md`) using Recharts and the
  project's existing chart conventions.
  - **Acceptance**:
    - Chart is wrapped in `Card.Root` chrome matching
      `frontend/src/components/FleetOverview/PowertrainChart.tsx`,
      `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx`, and
      `frontend/src/components/BrandModel/BrandsChart.tsx`.
    - Chart colors come from theme tokens via
      `system.token.var("colors.ui.primary")` etc. — zero hex literals.
    - Chart card has `cursor="default"` (charts are non-clickable, per
      `CLAUDE.md`).
    - Numeric values >999 use `Intl.NumberFormat("en-US")` with
      `style={{ fontVariantNumeric: "tabular-nums" }}`.
    - Body text uses `ui.text.primary` or `ui.text.secondary`; never
      `ui.text.muted` (decorative-only per `CLAUDE.md`).
    - All four `ChartSpec.type` values render correctly; multi-series
      (`y_keys.length > 1`) renders distinct series for `bar`, `line`,
      `area` (and is ignored / first key wins for `pie`).

- **REQ-11**: WHEN an error frame arrives in the stream, THE SYSTEM SHALL
  render it as an inline error bubble with a retry control.
  - **Acceptance**:
    - Error bubble visually distinct from assistant bubble (uses
      `ui.error` token) but still inside the conversation thread.
    - Retry re-sends the user's last message (does not edit it) using the
      same client-owned message history (REQ-12).

### Conversation state

- **REQ-12**: WHEN the user asks a follow-up question (e.g. "narrow it down
  to electric only"), THE SYSTEM SHALL carry prior conversation context
  forward so the agent can interpret the refinement.
  - **Acceptance**:
    - Mechanism (Q3 locked): **threaded — client-owned message history**
      sent with each request. The frontend stores the running transcript
      in a React context / Zustand store mounted at the SPA root and
      passes it as Pydantic AI's `message_history` parameter on each
      `POST /api/v1/chat`. The server is **stateless per turn**.
    - The example follow-up flow ("How many BMWs in Kaunas?" → "narrow to
      EV only" → "show EV adoption per year") produces coherent answers
      in a manual smoke test.

- **REQ-13**: WHEN the user navigates between SPA routes (e.g.
  `/regional` → `/import-origins`) or closes/reopens the drawer within
  the same browser tab, THE SYSTEM SHALL preserve the chat thread.
  - **Acceptance**:
    - Persistence policy (Q4 locked): **no server-side persistence in
      v1**. The conversation lives in a client-owned store mounted at the
      SPA root so it survives route changes and drawer
      open/close. Closing the tab discards the thread (acceptable for v1).
    - No new Postgres tables (`chat_threads` / `chat_messages`) are
      created in v1; persistence is reconsidered in a follow-up spec if
      users need cross-session history.
    - The store is not shared across users / tabs; an unauthenticated
      visitor never sees a prior user's transcript (auth gate at REQ-1
      already enforces this since the server holds no history).

## Non-goals

The following are explicitly out of scope for v1:

- **Voice / audio input or output.** Text-only.
- **Multi-modal attachments.** No file upload, no image input.
- **Row-level vehicle drill-down through chat.** Aggregate-only (Q9).
- **Cross-domain questions.** No questions about non-fleet topics; if asked,
  the agent declines politely. (Exact scope-guard prompt: in `design.md`.)
- **Chat sharing / export.** No "share this conversation" link, no PDF
  export. (Could land later as part of AI-3 stocking-report.)
- **Public / unauthenticated access.** Auth-gated like the rest of the API.
- **Fine-tuning a custom model.** Use stock Gemini Pro via Vertex AI; no
  training, no LoRA.
- **Realtime collaboration.** No multi-user shared chats.
- **Mobile / responsive layout.** Desktop-only, per `CLAUDE.md`.
- **Server-side persistence.** No Postgres `chat_*` tables in v1.
- **Cross-tab / cross-session continuity.** Closing the tab discards the
  thread.
- **Per-user rate / cost caps.** Dropped in v1 (Resolved Q5); telemetry
  remains as observability only.
- **Cloud Run / production deploy of the chat endpoint.** Local dev only;
  deploy concerns are deferred to a separate spec.
- **SQL escape hatch.** Tools-only (Resolved Q2 = Option A).
- **Replacing existing dashboards.** Chat augments dashboards; existing
  `/api/v1/vehicles/stats/*` endpoints continue to power dashboard pages.

## Constraints

- **Stack — backend**: FastAPI module at `backend/app/modules/chat/`;
  Pydantic AI as agent framework; Vertex AI Gemini Pro as model in
  `europe-west4`. The implementer **will run `uv add pydantic-ai
  google-cloud-aiplatform`** in `backend/`; this is normally human-gated
  per `CLAUDE.md` "Autonomous loop safety" but is **explicitly authorized
  for this feature** in the change-log authorization note below.
- **Stack — frontend**: Chakra v3 `Drawer.*` for the panel; Recharts for
  inline charts (via the new `InlineChart` component, named in
  `design.md`); theme tokens only (no hex); desktop-only; UI strings as
  module-level frozen consts.
- **Auth**: reuses ADR-0007 server-side session cookies via
  `current_active_user`. No new auth model. No per-user rate limiting in
  v1.
- **Observability**: every chat turn emits a Logfire span (ADR-0011) with
  user id, prompt-token count, completion-token count, tool-call count,
  and final status. Errors flow to Sentry. Token counts are recorded as a
  **soft observability concern**, not an enforcement gate.
- **Secrets**: Vertex AI auth via ADC locally; runtime SA / Cloud Run
  binding deferred to deploy spec (Q11). No API keys in `.env` or repo.
- **Performance**: <2s first-token / <8s end-to-end median are
  **informational targets only**, not binding (Resolved Q14). The
  implementer should not add latency-shaping code on the basis of these
  numbers.
- **Data**: fleet data shape per `docs/findings.md`; the `Nuasmeninta`
  anonymization rule is preserved end-to-end.
- **Streaming**: NDJSON frames over `POST` (REQ-1). Not SSE.
- **Conversation state**: client-owned message history; server stateless
  per turn (REQ-12, REQ-13).
- **Language**: English only in v1 (Resolved Q10).
- **Testing gate**: `make check-backend` and `make check-frontend` must be
  green; the streaming endpoint requires a unit test that asserts auth
  rejection, a happy-path test using a mocked LLM client (no real Vertex
  AI calls in CI), a tool-error test, and a chart-frame validation test.

## Resolved decisions

All open questions from the initial spec are resolved or explicitly
deferred. Numbering matches the original Q ids; gaps reflect the spec's
prior structure, not unresolved items.

- **Q1 — Module + route path.** Module `backend/app/modules/chat/`;
  endpoint `POST /api/v1/chat`.
- **Q2 — LLM tooling strategy.** **Option A — Pydantic AI tools.** Wrap
  the existing `/api/v1/vehicles/stats/*` endpoints (and their regional,
  brand-model, age-mileage, import-origins variants) as Pydantic AI Tool
  functions. **No SQL escape hatch in v1.**
- **Q3 — Conversation state.** **Threaded.** The agent carries prior turns
  forward via Pydantic AI's `message_history`; client sends the running
  transcript on each request.
- **Q4 — Persistence.** **None in v1.** Client-owned message history in a
  React context / Zustand store mounted at the SPA root preserves the
  thread across route changes and drawer open/close. Tab close = thread
  lost. No Postgres tables.
- **Q5 — Rate limiting.** **None in v1.** REQ-4 removed. Token counts
  remain as Logfire telemetry, not as a 429 gate.
- **Q6 — `ChartSpec` contract.** Locked to the Pydantic model shown in
  REQ-5; v1 supports `bar` / `line` / `pie` / `area`; multi-series via
  `y_keys: list[str]`.
- **Q7 — Sidebar icon + label.** Icon `FiZap`; label `"AI"`; bottom of
  sidebar above `Settings`.
- **Q8 — Streaming protocol.** `fetch` + `ReadableStream` over `POST`,
  NDJSON frames (`application/x-ndjson`). Not SSE. Cancel via
  `AbortController`. Frame protocol documented in REQ-1.
- **Q9 — Row-level access.** Aggregate-only confirmed.
- **Q10 — Language.** English only.
- **Q11 — Cloud Run SA / IAM.** **Deferred to deploy spec.** v1 is
  local-dev only. The runtime-SA acceptance bullet is dropped from REQ-6.
- **Q12 — Vertex AI region.** `europe-west4` (matches ADR-0010).
- **Q13 — Reasoning transparency.** **Always shown.** Reasoning frames
  stream into the assistant bubble as a collapsible "Thinking…" / "Tool
  call" trail above the final answer, styled in `ui.text.secondary`.
- **Q14 — Performance SLO.** **Informational only.** <2s first-token /
  <8s median are targets, not binding constraints.
- **Q15 — ADR scope.** **Single ADR — ADR-0024: "AI agent stack
  (Pydantic AI + Vertex AI Gemini Pro)"**, authored separately via
  `/decide` before `/plan`. Captures: Pydantic AI as agent framework,
  Vertex AI Gemini Pro as model, Option A tools strategy, ADC for local
  dev (deploy auth deferred), `europe-west4` region, NDJSON frame
  protocol.

## Open questions

None. All 15 prior questions are resolved or explicitly deferred above.

## References

- `CLAUDE.md` — stack constraints, frontend hot-rules, autonomous-loop
  safety. Note: the authorization in the change log below pauses the
  "human-gated" defaults (dep adds, gcloud, IAM) for this feature thread.
- `docs/scope.md` §F2 (advanced analytics), §F3 (visualization).
- `docs/features.md#AI-2` — Market Insights (P0).
- `docs/roadmap.md` §5 row 18 — `market-insights-llm` AI-2 v1.
- `docs/findings.md` — vehicle data schema, `Nuasmeninta` anonymization rule.
- `docs/decisions/0007-*` — server-side session cookies (auth model the new
  endpoint inherits).
- `docs/decisions/0010-*` — Cloud Run + GCE + Cloud SQL deployment
  (`europe-west4`).
- `docs/decisions/0011-*` — observability (Sentry + Logfire).
- `docs/decisions/0016-*` — secrets via GCP Secret Manager + ADC; `.env`
  for local only.
- **ADR-0024 (planned)** — "AI agent stack: Pydantic AI + Vertex AI
  Gemini Pro". Authored via `/decide` before `/plan`. Captures the
  framework, model, region, auth model, tools-only strategy, and NDJSON
  frame protocol decisions resolved in this refine.
- `frontend/src/lib/dashboard.ts`, `frontend/src/lib/regional.ts`,
  `frontend/src/lib/brand-model.ts`, `frontend/src/lib/importOrigins.ts`,
  `frontend/src/lib/age-mileage.ts` — the existing stats endpoints whose
  underlying services the AI tools will wrap (Q2 Option A).
- `frontend/src/components/FleetOverview/PowertrainChart.tsx`,
  `frontend/src/components/FuelEmissions/EuroByFuelChart.tsx`,
  `frontend/src/components/BrandModel/BrandsChart.tsx` — Recharts
  styling conventions inline AI charts must match.
- `frontend/src/components/Common/Sidebar.tsx` — sidebar entry insertion
  point.
- `backend/app/modules/auth/` — `current_active_user` dependency to reuse.
- `backend/pyproject.toml` — `pydantic-ai` and `google-cloud-aiplatform`
  added by the implementer via `uv add` (authorized in change log).

## Change log

- 2026-04-28 — initial spec; 13 REQs, 15 open questions covering LLM
  tooling strategy (A/B/C), conversation state, persistence, rate/cost
  cap, chart contract, sidebar icon, streaming protocol, row-level
  access, language, IAM/SA, region, SLO, ADR scope, module/route
  naming, reasoning transparency. All open questions blocked `/plan`.
- 2026-04-28 — refined; all 15 open questions resolved; Q5 dropped REQ-4;
  Q11 deferred (local dev only, no Cloud Run in v1); ADR-0024 scope set;
  spec ready for /plan.

<!--
Authorization note (recorded per refine instructions):

User explicitly granted full autonomous execution authority for this
feature thread on 2026-04-28: dep adds (`uv add pydantic-ai
google-cloud-aiplatform`), alembic migrations, gcloud CLI calls
(`gcloud auth application-default login`, `gcloud config set project …`,
`gcloud services enable aiplatform.googleapis.com`), IAM (when
applicable), etc. — proceed without per-step approval. CLAUDE.md
"human-gated" defaults are paused for ai-fleet-chat work.
-->
