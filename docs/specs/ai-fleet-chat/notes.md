# ai-fleet-chat — implementation notes

Appended by implementer/debugger. One section per task.

## T01 notes

### What I did

- Added the two new deps via `cd backend && uv add pydantic-ai
  google-cloud-aiplatform`. Lockfile updated; the import smoke test
  `uv run python -c "import pydantic_ai, google.cloud.aiplatform;
  print('ok')"` prints `ok`. Versions resolved: `pydantic-ai==1.87.0`,
  `pydantic-ai-slim==1.87.0`, plus the rest of the dep tree
  `google-cloud-aiplatform` already pulled in (visible in the `uv add`
  log). Standing authorization in spec.md change log covers the
  `uv add` (skips the CLAUDE.md "human-gated" rule).
- Added `VERTEX_AI_PROJECT_ID: str | None = None` and
  `VERTEX_AI_LOCATION: str = "europe-west4"` to `app/core/config.py`
  under the existing observability block. Both non-secret, direct from
  env per ADR-0016. Default location pins `europe-west4` per ADR-0024.
- Created the chat module skeleton under
  `backend/app/modules/chat/`: `__init__.py` (package marker with
  ADR-0024 summary), `schemas.py` (T02 placeholder), `tools.py` (T03
  placeholder), `agent.py` (T04 placeholder). All three placeholders
  ship as docstring-only modules so T02/T03/T04 can populate them
  without touching the package marker.
- `routes.py` ships a minimum `POST /chat` handler behind
  `current_active_user` (ADR-0007) that returns a `StreamingResponse`
  with `media_type="application/x-ndjson"` and emits two byte-stable
  lines: a placeholder `text` frame + a `done` terminator. The router
  is **NOT** wired into `app/api/main.py` — that lands in T04 alongside
  the real handler.
- Wrote the failing TDD test
  `tests/chat/test_chat_endpoint.py::test_post_chat_streams_text_frame`.
  It mounts the chat router on a throwaway `FastAPI()` instance at
  `/api/v1`, overrides `current_active_user` with a no-op, and asserts:
  (a) HTTP 200, (b) `application/x-ndjson` content-type, (c) at least
  one `text` frame, (d) a `done` terminator that is the last frame, (e)
  the joined `text`-frame body contains at least one of seven natural-
  English markers (` the `, ` a `, ` is `, ` are `, ` fleet `,
  ` vehicle`, ` registered`). Wiring (a)–(d) pass at T01; (e) fails on
  content because the placeholder string is `<T01 placeholder —
  populated in T04>` which contains none of those markers. T04 will
  flip the test green without modifying the test.

### Verified GCP / ADC state (T01 pre-flight)

Pre-flight already done by the orchestrator. Recorded here for future
readers.

```
$ gcloud config get-value project
project-9a612317-f581-462d-8ec

$ gcloud auth list --filter=status:ACTIVE --format='value(account)'
tech@autointel.lt

$ gcloud services list --enabled --filter='aiplatform.googleapis.com' \
    --format='value(NAME)'
aiplatform.googleapis.com
```

So `gcloud auth application-default login` is **already done** (ADC
issued to `tech@autointel.lt`), the project is pinned to
`project-9a612317-f581-462d-8ec`, and the Vertex AI service is
**already enabled**. T01 did NOT re-run any `gcloud` command — there
was nothing to do.

### Vertex AI model discovery — `gemini-2.5-pro`, NOT `gemini-1.5-pro`

ADR-0024 says "Gemini Pro" generically. At T01 implementation time
(2026-04-28), the only Gemini Pro models available in `europe-west4`
are `gemini-2.5-pro` and `gemini-2.5-flash`. **`gemini-1.5-pro` is
NOT available** in `europe-west4` anymore — Google's per-region model
lifecycle deprecated 1.5 there.

Live curl smoke test that confirmed `gemini-2.5-pro` works under our
ADC + project + region:

```
$ curl -sS -X POST \
  "https://europe-west4-aiplatform.googleapis.com/v1/projects/project-9a612317-f581-462d-8ec/locations/europe-west4/publishers/google/models/gemini-2.5-pro:generateContent" \
  -H "Authorization: Bearer $(gcloud auth application-default print-access-token)" \
  -H "Content-Type: application/json" \
  -d '{"contents":[{"role":"user","parts":[{"text":"Reply with exactly the four characters: ok!!"}]}],"generationConfig":{"maxOutputTokens":20}}'

{
  "candidates": [
    {
      "content": {"role": "model"},
      "finishReason": "MAX_TOKENS"
    }
  ],
  "usageMetadata": {
    "promptTokenCount": 9,
    "totalTokenCount": 26,
    "trafficType": "ON_DEMAND",
    "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 9}],
    "thoughtsTokenCount": 17
  },
  "modelVersion": "gemini-2.5-pro",
  "createTime": "2026-04-28T15:30:49.567410Z",
  "responseId": "qdLwafLQIuuM6dgPnarzqQc"
}
```

200 OK with usage metadata and `"modelVersion": "gemini-2.5-pro"`
proves the auth + region + model triple works. The empty `parts`
under `content` is a side-effect of `maxOutputTokens=20` being too
small to fit a thinking trace + answer; not relevant to the smoke
goal (the goal was "Vertex AI accepts our credentials"). T04 should
configure a higher `maxOutputTokens` and disable extended thinking
for short answers.

**T04 must pin `gemini-2.5-pro` as the model name** (not
`gemini-1.5-pro`). Recording it here so T04's implementer doesn't
have to re-discover it.

### Settings decision — separate `VERTEX_AI_*` fields, NOT alias to `GCP_PROJECT_ID`

The orchestrator suggested "alias `VERTEX_AI_PROJECT_ID` to read from
`GCP_PROJECT_ID`" if `.env` already had it. Inspection of `.env`:

```
$ grep -E '^GCP_' .env
#GCP_PROJECT_ID=
GCP_REGION=europe-west4
```

`GCP_PROJECT_ID` is **commented out** in `.env` — the orchestrator's
note that ".env already has `GCP_PROJECT_ID=...` per the project_gcp
memory" is **stale**. Only `GCP_REGION=europe-west4` is set.

Decision: keep `VERTEX_AI_PROJECT_ID` and `VERTEX_AI_LOCATION` as
**separate, dedicated settings** with `VERTEX_AI_PROJECT_ID: str |
None = None` (default `None`). No alias plumbing. Rationale:

- `None` falls back to ADC's default project resolution
  (`gcloud config get-value project`), which is already correct
  (`project-9a612317-f581-462d-8ec`). No env var write is needed for
  local dev.
- A dedicated field leaves room for a future deploy spec to point
  Vertex AI at a different GCP project than the rest of the app
  (e.g., shared-LLM project pattern) without re-plumbing.
- Aliasing to `GCP_PROJECT_ID` would have meant adding `GCP_PROJECT_ID`
  to `Settings`, which is currently absent — a larger change than the
  T01 boundary allows.

Future deploy work (Cloud Run identity story, deferred per ADR-0024)
will set `VERTEX_AI_PROJECT_ID` explicitly via Secret Manager / env;
local dev needs no `.env` change.

### Accept verification

Both Accept clauses from `docs/specs/ai-fleet-chat/tasks.md` § T01
satisfied:

```
$ cd backend && uv run pytest backend/tests/chat/test_chat_endpoint.py::test_post_chat_streams_text_frame -v
...
FAILED tests/chat/test_chat_endpoint.py::test_post_chat_streams_text_frame
AssertionError: text frame body must look like a real LLM answer (contain
at least one of (' the ', ' a ', ' is ', ' are ', ' fleet ', ' vehicle',
' registered')); got '<t01 placeholder — populated in t04>'

$ cd backend && uv run python -c "import pydantic_ai, google.cloud.aiplatform; print('ok')"
ok
```

The test failure is **on the content assertion**, not on import / 404 /
wrong content type — wiring assertions (200, NDJSON, text+done frames,
done is last) all passed. T01 RED-state contract met.

### Surprises / decisions worth remembering

- `pydantic-ai` 1.87.0 pulls a large dep tree (`opentelemetry-*`
  downgrades, `temporalio`, `boto3` via `s3transfer`, full provider
  SDKs for OpenAI/Mistral/xAI/etc.). That's expected for the full
  `pydantic-ai` package; if size becomes an issue T04 can switch to
  `pydantic-ai-slim` + only the Vertex extras. Not changing it now —
  out of T01 boundary.
- `mypy app/core/config.py app/modules/chat/` is clean (`Success: no
  issues found in 6 source files`). The per-file mypy gate is the
  signal — `make check-backend` runs all of ruff + mypy + vulture +
  deptry + pytest end-to-end and is the spec-end gate (T11), not the
  per-task gate (lean Tier 1).
- `vulture` will likely flag the placeholder-only `agent.py` /
  `tools.py` / `schemas.py` modules as "unused"; T02/T03/T04 populate
  them within days, so T11's `make check-backend` run will see them
  as imported. If `vulture` blocks intermediate tasks, the right move
  is to add `# noqa: vulture` markers, not to delete the placeholders.

### Attempts log

- **Attempt 1 — succeeded.** Single pass. Wiring + dep + test all
  green-on-RED on the first run.

## T02 notes

### What I did

- Implemented `app/modules/chat/schemas.py` per design.md "Data model"
  verbatim: `ChatRole` literal, `ChatMessage`, `ChatRequest` (with
  `message` `min_length=1, max_length=4_000` + `message_history`
  `Field(default_factory=list, max_length=200)`), `ChartType` literal,
  `ChartSpec` (with `y_keys: list[str] = Field(min_length=1)`),
  `ReasoningFrame` / `TextFrame` / `ChartFrame` / `ErrorFrame` /
  `DoneFrame`, `ErrorPayload`, the `ChatFrame` discriminated-union
  alias, and the `frame_to_ndjson(frame) -> bytes` helper.
- Wrote `backend/tests/chat/test_schemas.py` with 28 tests across 5
  test classes: `TestChatMessage` (3), `TestChatRequest` (5),
  `TestChartSpec` (8 — incl. parametrize over the 4 chart types),
  `TestFrameRoundTrip` (7 — round-trip per frame variant + unknown
  discriminator + default-type assertions), `TestFrameToNdjson` (4 —
  byte exactness, single terminator, multi-byte unicode, ChartFrame
  one-line serialisation).
- Scoped gates green on both boundary files: `uv run ruff check` /
  `uv run ruff format --check` / `uv run mypy`. Accept clause
  `cd backend && uv run pytest backend/tests/chat/test_schemas.py -v`
  passes 28/28 in 0.07s.

### Surprises / decisions worth remembering

- **Pydantic's `Annotated[Union[...], Field(discriminator="type")]`
  alias does NOT expose `model_validate_json`** — it's a typing alias,
  not a model class. The fix is a `TypeAdapter`: I exported
  `ChatFrameAdapter: TypeAdapter[...] = TypeAdapter(ChatFrame)` and
  callers use `ChatFrameAdapter.validate_json(line)` to parse a frame
  off the wire. Production *emission* still uses the concrete
  subclasses directly (`TextFrame(value=...)`), so the adapter is
  parser-only. The task brief asked for "Pydantic's discriminated-union
  pattern" — the adapter is the canonical Pydantic 2.x way to expose
  parsing on a union alias.
- **Ruff UP007 forbids `Union[...]`** under `from __future__ import
  annotations` — switched to `A | B | C | D | E` syntax inside
  `Annotated[...]`. Pydantic 2.13.3 accepts the PEP-604 form for
  discriminated unions; verified by the round-trip tests.
- **`Field(min_length=1)` on `y_keys`** is the validator that rejects
  empty `y_keys` lists. The design.md model spec didn't explicitly
  call out a length constraint, but a chart with zero series is
  unrenderable — codified the implicit invariant as a Pydantic check.
- **`extra="forbid"`** on every model in this module. Wire formats
  should not silently accept unknown keys; if the frontend ships a
  request with a typo'd field, we want a 422 not a silent drop.
- **Note for T04**: the streaming route should call
  `frame_to_ndjson(frame)` (not `frame.model_dump_json().encode() +
  b"\n"` inline) — the helper is the byte-stable contract anchor and
  T05 asserts byte-equality against it.

### Accept verification

```
$ cd backend && uv run pytest tests/chat/test_schemas.py -v
...
28 passed in 0.07s

$ uv run ruff check app/modules/chat/schemas.py tests/chat/test_schemas.py
All checks passed!

$ uv run ruff format --check app/modules/chat/schemas.py tests/chat/test_schemas.py
2 files already formatted

$ uv run mypy app/modules/chat/schemas.py tests/chat/test_schemas.py
Success: no issues found in 2 source files
```

### Attempts log

- **Attempt 1 — succeeded.** Single pass. RED on import (empty
  placeholder), GREEN on first implementation. One ruff UP007 +
  format pass needed; no test changes.

## T03 notes

### What I did

- Implemented 10 Pydantic AI tool wrappers in
  `app/modules/chat/tools.py` per the design.md catalog: `get_total`,
  `get_top_brands`, `get_top_models`, `get_by_year`, `get_by_region`,
  `get_by_fuel_detail`, `get_ev_adoption_by_year`,
  `get_age_mileage_matrix`, `get_origin_bloc_breakdown`,
  `get_by_origin`. Each is an async function taking
  `RunContext[ChatToolDeps]` + flat scalar / list-of-string args; tool
  bodies delegate to the existing
  `app.modules.vehicles.{services,stats,regional}` helpers verbatim
  and either construct a `ChartSpec` (bar / line / pie tools) or
  return a typed Pydantic envelope (`StatsTotal` for `get_total`,
  `AgeMileageMatrix` for the matrix tool).
- `ChatToolDeps` is a `@dataclass(slots=True)` carrying a single
  `session: AsyncSession`. T04's route handler builds one per request
  and Pydantic AI threads it through every tool call via `ctx.deps`.
- `build_tools() -> list[Tool[ChatToolDeps]]` is the registry factory
  T04's agent constructor consumes. Each entry is a plain
  `Tool(function)` — Pydantic AI infers name + description + arg
  schema from the function's signature + docstring, so we do NOT
  pass explicit overrides (docstring stays the SSoT).
- `_resolve_or_today` wraps the existing
  `services.resolve_snapshot_date(...)` and promotes the
  empty-DB-`None` outcome to a `RuntimeError` so the agent's error
  ladder (T04) maps it to a typed `error` frame rather than a
  TypeError downstream. Every tool calls it before delegating.
- `_build_brand_model_filters` builds a `BrandModelFilters` from the
  flat scalar args exposed on tool surfaces (`marke`, `modelis`,
  `region`, `fuel`, `owner_type`, `year_from`, `year_to`); returns
  `None` when no axis is populated so the helpers take their
  no-filter fast path. The arg name `modelis` (Lithuanian for
  "model") avoids the Python builtin clash that the brand-model
  HTTP route accepts as `model`; the underlying field is still
  `model` on the filter object.
- Wrote `backend/tests/chat/test_tools.py` with 20 tests across 12
  test classes: `TestBuildTools` (4), `TestChatToolDeps` (1), one
  `TestGet<Tool>` per tool (10 classes, 12 tests total — `get_total`
  + `get_top_brands` each ship two tests for the
  `snapshot_date=None` resolution path; `get_by_region` ships two
  for the granularity dispatch), and one
  `TestAggregateOnlyContract` test that scans every chart-shaped
  tool's `data` rows for forbidden identity column keys. RED on
  import (`build_tools` missing), GREEN on first implementation
  pass after one ruff format pass.
- Tests use the existing `async_db_session` testcontainers fixture
  and ingest the 15-row `sample-brand-model.csv` (covering brands,
  fuel codes, regions, production years, origin countries) — gives
  every tool a realistic populated session in a single fixture.

### Service-helper substitutions

None of the 10 helpers exposed the exact `limit` or filter axis
suggested by the planner's task brief; substitutions:

- **`get_top_brands`**: brief said "Default limit 15", but
  `stats.stats_top_brands` has a fixed `_TOP_BRANDS_LIMIT=20`
  (top-20 + Other). Used the helper's fixed limit; tool docstring
  documents "up to 20 distinct brands plus an Other roll-up". Did
  NOT widen the helper (per task brief's "decline the tool addition
  rather than widen the helper" rule).
- **`get_top_models`**: same — helper has fixed `_TOP_MODELS_LIMIT=15`
  (top-15 + Other). No widening.
- **`get_by_region`**: TWO helpers exist with the same name —
  `stats.stats_by_region` (filter-aware, county-only) and
  `regional.stats_by_region` (granularity-aware, county OR
  municipality). Used `regional.stats_by_region` per the design.md
  catalog (the "one that takes `granularity`"); the brand-model
  filter axes are NOT plumbed through. T04's system prompt should
  hint that brand-model filters are only honored on the brand-model
  / fuel / year tools, not the region tool.
- **`get_by_fuel_detail`**: helper does NOT accept `BrandModelFilters`
  (it's the dashboard-fuel-emissions endpoint, not a brand-model
  one). Tool exposes only `snapshot_date`; no filter args.
- **`get_total`**: helper returns a plain dict `{"total_active",
  "total_deregistered", "total"}` — the tool wraps it in
  `StatsTotal(snapshot_date=resolved, **counts)` so the LLM sees a
  typed envelope.
- **`get_origin_bloc_breakdown`** + **`get_by_origin`**: both
  helpers return Pydantic envelope objects (`StatsOriginBlocBreakdown`
  / `StatsByOrigin`) from `services.py`; the tools unwrap
  `envelope.items` into plain dict rows before constructing the
  `ChartSpec` so the chart `data` shape matches the other bar / pie
  tools.

### Decisions worth remembering

- **`build_tools()` takes no args** (deviated from the planner's
  recommended `build_tools(deps: ChatToolDeps)`). Pydantic AI's
  pattern is that deps are passed at run time via
  `agent.run(..., deps=deps)`, not baked into Tool instances. Tool
  bodies access `ctx.deps.session` at call time. This matches the
  Pydantic AI docs verbatim. T04's `build_agent()` will likely
  wrap a TopLevel `Agent[ChatToolDeps, str](tools=build_tools())`.
- **`from datetime import date` is module-scope, not under
  `TYPE_CHECKING`** (with a `# noqa: TC003`). Pydantic AI's tool
  schema generator calls `typing.get_type_hints(...)` at
  `Tool(...)` construction time which evaluates the string
  annotations; `date` MUST be runtime-resolvable. Hit a
  `NameError: name 'date' is not defined` when I first tried the
  TC003 fix. Same will likely apply to T04 if it adds new tools.
- **Aggregate-only contract test** (`test_no_chart_data_carries_
  raw_vehicle_identity_columns`) scans every chart tool's `data`
  rows for forbidden keys (`pirm_reg_data_lt`, `rida`,
  `vald_gim_dat_int`, `registration_date`, `vehicle_id`,
  `row_hash`). Cheap regression guard if a future iteration adds a
  tool that accidentally projects identity columns. The forbidden
  list is non-exhaustive — adjust if/when a future tool family
  introduces a new identity-leak axis.
- **`@dataclass(slots=True)` on `ChatToolDeps`** so a typo on
  `ctx.deps.session` (e.g. `ctx.deps.sessoin`) surfaces as
  `AttributeError` immediately instead of growing a stray attr.

### Accept verification

```
$ cd backend && uv run pytest tests/chat/test_tools.py -v
...
20 passed in 7.13s

$ uv run ruff check app/modules/chat/tools.py tests/chat/test_tools.py
All checks passed!

$ uv run ruff format --check app/modules/chat/tools.py tests/chat/test_tools.py
2 files already formatted

$ uv run mypy app/modules/chat/tools.py tests/chat/test_tools.py
Success: no issues found in 2 source files
```

### Followups for T04

- **System prompt** must hint that brand-model filter axes
  (`marke` / `modelis` / `year_from` / `year_to` / `region` /
  `fuel` / `owner_type`) are only honored on `get_top_brands`,
  `get_top_models`, `get_by_year` — NOT on `get_by_region`,
  `get_by_fuel_detail`, `get_ev_adoption_by_year`,
  `get_age_mileage_matrix`, `get_origin_*`, `get_by_origin`. If
  the LLM hallucinates a filter on those it'll just get ignored;
  the prompt should preempt that.
- **Empty-DB error handling**: `_resolve_or_today` raises
  `RuntimeError` when no snapshots exist. T04's error ladder
  should map this to an `error` frame with a friendly code (e.g.
  `code="no_snapshots_available"`). Mentioned here because the
  tool body raises before reaching `agent.run_stream`'s
  exception path; the route's wrapper needs to catch it.
- **Logfire span attribution**: T04 wraps the per-turn body in
  `logfire.span("chat.turn", ...)`. Tool calls inside that span
  will already inherit it via Pydantic AI's instrumentation
  (which the lib opts into automatically when Logfire is
  installed) — should not need extra plumbing.
- **`build_tools` is constant per process**; T04 can call it once
  during `build_agent()` rather than per-request.

### Attempts log

- **Attempt 1 — succeeded.** Single pass. Tests RED on import,
  GREEN after the first implementation. Two cleanup passes:
  (a) ruff TC003 / RUF002 / E501 fixes + ruff format, (b)
  reverting the `date`-into-TYPE_CHECKING change after a
  Pydantic AI runtime `NameError`. No test changes between RED
  and GREEN.
