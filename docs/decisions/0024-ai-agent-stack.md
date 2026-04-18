# 0024 — Adopt Pydantic AI + Vertex AI Gemini Pro for the AI fleet-chat agent

> Status: accepted
> Date: 2026-04-28
> Deciders: autonomous loop

## Context

`docs/specs/ai-fleet-chat/spec.md` introduces a conversational interface that lets users ask natural-language questions about the fleet dataset and receive narrated answers, optionally inlined with charts. The platform already exposes ~30 analytical helpers under `/api/v1/vehicles/stats/*` (vehicles, regional, brand-model, age-mileage, import-origins) — fully tested, cached, and bounded. We need to choose (a) an agent framework that is type-safe, integrates cleanly with FastAPI + Pydantic + Logfire (ADR-0011), and supports tool-use loops; (b) an LLM with strong reasoning and tool-calling on a workload that fits the existing GCP footprint (ADR-0010); and (c) a streaming protocol that delivers reasoning, narration, and chart payloads incrementally without re-implementing SSE plumbing. We also need an explicit posture on whether the LLM may reach the database directly — the alternative is to constrain it to the existing service-helper surface, which inherits the current test coverage and Redis caching behavior.

## Decision

Adopt the following AI-agent stack for the `/api/v1/chat` endpoint:

- **Agent framework**: **Pydantic AI** running inside the FastAPI process — model-agnostic, native Pydantic schemas for tool I/O, native Logfire instrumentation, supports streaming and run cancellation.
- **LLM**: **Google Vertex AI — Gemini Pro**, accessed via `google-cloud-aiplatform`. Region pinned to `europe-west4` to match the rest of the GCP footprint (ADR-0010).
- **Authentication (this iteration only)**: **Application Default Credentials (ADC)** for local development — `gcloud auth application-default login` plus the `GOOGLE_CLOUD_PROJECT` env var. **No service account, no Cloud Run identity binding, no API key in `.env`.** The deploy-time identity story (Workload Identity / runtime SA + IAM) is deliberately deferred to a separate deploy-spec ADR.
- **Tooling strategy — Option A, bounded tools only**: each existing `/api/v1/vehicles/stats/*` Python service helper is wrapped as a Pydantic AI tool with typed args and return schemas. The LLM has **no SQL escape hatch** and no direct DB access — its only reach into data is via registered tools. If a question cannot be answered with the current toolset, the agent declines politely and we add a new bounded tool rather than open a SQL surface.
- **Streaming protocol**: **NDJSON frames** over a regular `POST /api/v1/chat` body, consumed by `fetch` + `ReadableStream` on the client (explicitly **not** SSE — keeps `POST` semantics, avoids `EventSource` constraints, and lets us use a standard JSON line per frame). Frame `type` ∈ `{reasoning, text, chart, error, done}`. Cancellation is a client-side `AbortController` that terminates the stream and cancels the in-flight Pydantic AI run server-side.
- **Conversation state**: **client-owned**. Each `/chat` request carries the full prior `message_history`; the server is stateless per turn. Persistence in v1 is none — closing the tab loses the thread; cross-page navigation in the SPA preserves it via a React context at the app root.
- **Chart payload contract**: a Pydantic `ChartSpec` with `type: Literal["bar","line","pie","area"]`, `title: str`, `data: list[dict]`, `x_key: str`, `y_keys: list[str]`, optional `x_label`, `y_label`, `stacked`. The frontend renders via a generic `<InlineChart spec={...} />` Recharts wrapper that mirrors the existing `Card.Root` chrome and theme tokens (ADR-0021).
- **Reasoning transparency**: always-on. The agent's tool-call planning streams as `reasoning` frames; the frontend renders them as collapsible "Thinking…" sections in `ui.text.secondary`.
- **Observability**: every `/chat` turn emits a Logfire span (ADR-0011) tagged with prompt-token count, completion-token count, tool-call count, and final status. Errors flow to Sentry.
- **Cost / rate posture**: ~$0.01–$0.05 per turn at current Gemini Pro pricing. **No rate cap in v1** — this is a single-tenant authenticated app; revisit if usage patterns warrant it.

## Consequences

### Positive

- Bounded tool surface eliminates SQL-injection risk by construction — the LLM cannot compose queries, only call typed helpers that already have test coverage and Redis caching.
- Pydantic AI is native to the existing stack (Pydantic + FastAPI + Logfire) — schemas are shared, traces are correlated, and tool I/O validation is free.
- ADC-only auth keeps the local-dev story zero-config (assuming the developer has run `gcloud auth application-default login`) and avoids putting a Vertex API key into `.env` or Secret Manager prematurely.
- NDJSON over `POST` is a small contract: any HTTP client can consume it; no `EventSource` quirks (no auto-reconnect surprises, no 6-connection-per-origin browser cap).
- `europe-west4` colocation keeps the LLM call in the same region as Cloud SQL and Cloud Run, minimizing latency and avoiding cross-region egress (ADR-0010).
- Client-owned history makes the server trivially horizontally scalable for chat — no session affinity, no Redis chat-state, no migration path needed when persistence eventually lands.

### Negative / tradeoffs

- Vertex AI / Gemini Pro lock-in at the LLM layer — switching providers means re-validating prompts, tool-calling semantics, and cost envelope. Pydantic AI's model-agnostic adapter mitigates the *code* cost but not the *behavior* cost.
- ADC-only auth means **the chat endpoint will not work on Cloud Run as deployed today** — production deployment is gated on a follow-up ADR that picks an identity (runtime SA + `roles/aiplatform.user` binding, or Workload Identity) and integrates with ADR-0016 if any credential material needs Secret Manager.
- No rate cap is a calculated MVP risk: a stuck client loop or runaway tool-recursion could rack up Gemini Pro charges. Mitigated by Logfire visibility on per-turn token counts, but there is no hard ceiling.
- Client-owned history grows unbounded with conversation length — token costs escalate per turn, and a single very long thread can exceed Gemini's context window. v1 acceptably leaves this to UX (a new-thread button); a future ADR will pick a summarization or windowing strategy.
- Bounded-tools-only means the LLM cannot answer questions outside the current ~30 helpers. Each new question shape triggers a backend code change rather than a prompt-only change. This is intentional but worth surfacing to product.

### Neutral

- Reversible at the framework layer: Pydantic AI can swap LLMs by changing one model adapter. Switching frameworks (e.g., to LangChain or a hand-rolled tool loop) is more invasive but bounded to the chat module.
- Refines but does not supersede ADR-0011 — observability scope expands to include chat turns; instrumentation conventions are unchanged.
- Refines but does not supersede ADR-0016 — Vertex AI uses ADC, so no API key lands in env or Secret Manager in this iteration; the deploy-spec ADR will revisit if any credential material is needed at runtime.
- The chat module is a new bounded context candidate. Whether it lives under `app/modules/analytics` or graduates to `app/modules/chat` is an implementation-time decision per ADR-0003 / ADR-0017, not an architectural commitment here.

## Alternatives considered

- **Option B — SQL escape hatch (give the LLM a `run_sql(query: str)` tool)**: rejected. Opens a SQL-injection surface against the production DB the moment prompt-injection lands; bypasses the existing service-helper test coverage and Redis caching; requires a hand-rolled allowlist that re-implements what the bounded helpers already enforce. The compute saving (one tool vs. ~30) does not justify the security and observability regression.
- **Option C — hybrid (bounded tools + `run_sql` for "advanced" questions)**: rejected for the same reason as Option B in attenuated form. A partial SQL surface is a full SQL surface from a security perspective — once the LLM can generate any DB query, attempting to constrain it via prompt is unreliable. If a question genuinely requires a shape the existing tools cannot express, adding a new bounded tool is the right answer.
- **OpenAI / Anthropic via direct SDK instead of Vertex AI**: rejected for this iteration. Both are excellent LLMs but introduce a second cloud relationship for billing, secrets, and data-residency review, on a project that has otherwise consolidated on GCP (ADR-0010, ADR-0015, ADR-0016). Revisit if Gemini's tool-calling behavior on this workload proves insufficient.
- **SSE (`text/event-stream`) instead of NDJSON over POST**: rejected. SSE forces `GET` semantics (or non-standard POST hacks), inherits `EventSource`'s auto-reconnect and 6-connection-per-origin browser cap, and offers no benefit over a hand-rolled NDJSON reader for our single-route, single-client-pattern use case. NDJSON keeps the request a normal `POST`, makes cancellation a clean `AbortController` story, and is one `for await (const chunk of reader) ...` loop on the client.
- **Server-side conversation persistence in v1 (Postgres-backed `chat_messages` table)**: rejected. Adds a schema, migrations, retention policy, PII review, and per-user partitioning concerns before we know whether users actually want history across sessions. Stateless per-turn is the cheaper bet for v1 and does not foreclose persistence later.
- **LangChain / LlamaIndex**: rejected. Both are capable but neither is Pydantic-native; we would lose the schema-sharing and Logfire-correlation wins, and inherit a much larger dependency surface than Pydantic AI for the same tool-loop semantics.

## References

- `docs/specs/ai-fleet-chat/spec.md` — feature spec that triggered this ADR
- ADR-0010 — Cloud Run + Cloud SQL + GCE in `europe-west4` (the region pinned here)
- ADR-0011 — Sentry + Logfire (**refined**: observability scope extends to chat turns; per-turn span fields specified above)
- ADR-0016 — GCP Secret Manager for runtime secrets (**refined**: Vertex AI uses ADC in this iteration; no API key in env or Secret Manager)
- ADR-0021 — Chakra UI v3 + theme tokens (chart chrome and "Thinking…" styling conform to `ui.text.secondary` and `Card.Root`)
- Follow-up ADR planned: deploy-time Vertex AI identity (runtime SA + `roles/aiplatform.user` binding, or Workload Identity) — required before chat can ship to Cloud Run.

## Open questions

- **Token-cost ceiling**: should v1 ship with a per-day or per-turn token budget surfaced via Logfire alerting, even without a hard rate cap? Defer to ops-readiness review before launch.
- **Long-thread handling**: at what message-history length do we summarize, window, or force a new thread? UX-driven; revisit when usage data exists.
