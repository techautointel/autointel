# ai-fleet-chat — review log

## T03 — 2026-04-28T16:05Z

**Verdict**: ACCEPT

**Rationale**: Commit `a35278f` ships exactly the 10 bounded tools the design.md catalog enumerates, every tool delegates to an existing `app.modules.vehicles.{services,stats,regional}` aggregate helper with no SQL escape hatch and no row-level surface, all 20 tests pass against a real testcontainers session, and scoped ruff / ruff-format / mypy on the two boundary files are clean. Boundary discipline held — only `tools.py` + `test_tools.py` (plus per-task notes / status flip).

**Observations** (follow-ups to surface as new tasks or T04 hooks):

- **T04 hook — empty-DB error code**: `_resolve_or_today` raises `RuntimeError("no snapshots ingested yet …")`. T04's error ladder must catch it and emit a typed `error` frame (suggested `code="no_snapshots_available"`) rather than letting it bubble to `vertex_internal`. Implementer already flagged this in T03 notes; surface it again in T04's brief.
- **T04 hook — system prompt filter scope**: filter axes (`marke`/`modelis`/`region`/`fuel`/`owner_type`/`year_from`/`year_to`) are honored on `get_top_brands` / `get_top_models` / `get_by_year` ONLY. The other seven tools silently ignore them. T04's system prompt should disclose that constraint so the LLM doesn't waste turns hallucinating filters on `get_by_region` etc.
- **Forward-compat note** — `get_by_region` taking only `granularity` (no brand/fuel filter) is a real LLM-answer-quality cap (e.g. "BMWs per county" can't be served end-to-end by a single tool call). Acceptable for v1 because the underlying `regional.stats_by_region` doesn't expose those axes; widening would have crossed the boundary. If users hit this, raise as a follow-up spec, not a T03 reject.
- **`# noqa: TC003` on `from datetime import date`** (tools.py:58) is correct — Pydantic AI evaluates `typing.get_type_hints()` at `Tool(...)` construction time so `date` MUST be runtime-resolvable. Implementer documented why; T04 should keep the same pattern when it adds new tools.

### Per-check findings

- **1. Boundary discipline** — PASS. Diff touches `backend/app/modules/chat/tools.py`, `backend/tests/chat/test_tools.py`, plus the allowed per-task book-keeping (`docs/specs/ai-fleet-chat/notes.md` + status flip in `tasks.md`). No drift into `vehicles/`, `agent.py`, `schemas.py`, or `routes.py`.
- **2. REQ-2 (bounded surface)** — PASS. Every tool delegates to one existing helper from `app.modules.vehicles.{services,stats,regional}` (verified: `stats_total`, `stats_top_brands`, `stats_top_models`, `stats_by_year`, `regional.stats_by_region`, `stats_by_fuel_detail`, `stats_ev_adoption_by_year`, `stats_age_mileage_matrix`, `services.stats_origin_bloc_breakdown`, `services.stats_by_origin`). Zero new SQL, zero `text()` calls in `tools.py`, zero raw-string concatenation.
- **3. REQ-9 (no row-level)** — PASS. Every chart-shape tool emits buckets only (brand/model/year_bucket/region_code/degalai_code/year/bloc/kilmes_salis_code). `get_age_mileage_matrix` returns the 7×6 = 42-cell aggregate matrix as `AgeMileageMatrix` Pydantic envelope, NOT individual rows. The dedicated `TestAggregateOnlyContract::test_no_chart_data_carries_raw_vehicle_identity_columns` regression-guards a forbidden-key set (`pirm_reg_data_lt`, `rida`, `vald_gim_dat_int`, `registration_date`, `vehicle_id`, `row_hash`) across all chart tools.
- **4. LLM-load-bearing docstrings** — PASS. All 10 docstrings exceed the 20-char gate (test enforces). Spot checks:
  - `get_top_brands` ("Top brands … up to 20 distinct brands plus Other") vs `get_top_models` ("Top (brand, model) pairs … up to 15 distinct pairs") differ enough — the LLM has clear axis cues.
  - `get_by_region` mentions both `county` (10 apskritis) and `municipality` (60 savivaldybe) granularities explicitly.
  - `get_by_year` says "registrations bucketed by production year" — clear.
  - `get_ev_adoption_by_year` distinguishes itself ("BEV and Hybrid … multi-series line chart over the most-recent 15-year window") from `get_by_year`.
  - All include "Omit `snapshot_date` to use the most recent snapshot" so the LLM doesn't try to invent dates.
- **5. Snapshot-date resolution** — PASS. Every tool signature has `snapshot_date: date | None = None` and every tool body calls `await _resolve_or_today(ctx.deps.session, snapshot_date)` as its first action. No silent default drift.
- **6. ChartSpec correctness** — PASS.
  - `bar` for distributions: `get_top_brands`, `get_top_models`, `get_by_year`, `get_by_region`, `get_by_fuel_detail`, `get_by_origin` — correct.
  - `line` for time-series: `get_ev_adoption_by_year` — correct, with two-element `y_keys=["bev_count","hybrid_count"]` (multi-series).
  - `pie` for fixed-bucket breakdown: `get_origin_bloc_breakdown` (4 buckets) — correct.
  - All `data` rows are `list[dict]` matching the declared `x_key` + `y_keys`. Multi-series test (`TestGetEvAdoptionByYear`) asserts `set(y_keys) == {"bev_count","hybrid_count"}`.
- **7. Filter-arg coverage** — PASS (with documented limitation). `get_top_brands` / `get_top_models` / `get_by_year` accept the 5–7-axis filter set; the other seven tools intentionally do not because their helpers don't accept `BrandModelFilters`. Implementer's T03 notes flag this for T04's system prompt. NOT a reject — widening helpers was explicitly forbidden by the task brief ("decline the tool addition rather than widen the helper").
- **8. OWASP — SQL injection** — PASS. The two helpers in `services.py` that use `text()` are unrelated to chat tools (`apply_collision_count_pass` and `_verify_collision_counts` — ingestion helpers, parametrized via `:snapshot_date`). Every helper the chat tools delegate to uses SQLAlchemy ORM `select(...).where(...).group_by(...)` with column expressions; LLM-controlled string args (`marke`, `region`, etc.) flow into `BrandModelFilters` Pydantic validation and then into ORM `WHERE col IN (...)` clauses — parameterized. No new attack surface.
- **9. Test quality** — PASS. 20 tests across 12 classes. Happy paths run real DB queries against a testcontainers `async_db_session` fixture seeded with `sample-brand-model.csv` (15 rows, 10 distinct brands) — not mocked. Assertions blend structural (shape + key set) with at least one business-rule check per tool family (e.g. "BMW filter narrows to 1 row of count=2", "31 year buckets", "42 matrix cells", "4 fixed bloc buckets in [Domestic, EU, Non-EU, Unknown] order"). The aggregate-only contract test scans every chart tool for forbidden identity-key leaks.
- **10. Empty-DB behavior** — DOCUMENTED for T04 (no test in T03). `_resolve_or_today` raises `RuntimeError("no snapshots ingested yet — cannot answer aggregate questions")` when `services.resolve_snapshot_date(session, None)` returns `None`. Implementer explicitly documented this in T03 notes as a T04 follow-up so the route's error ladder can map it to a typed `error` frame. Acceptable scope split — T03 boundary doesn't include the route handler.
- **11. Pydantic AI version pin** — PASS. `pydantic-ai==1.87.0`; `from pydantic_ai import RunContext, Tool` and `from pydantic_ai.models.test import TestModel` and `from pydantic_ai.usage import RunUsage` all import cleanly; `pydantic_ai.__version__ == "1.87.0"`.
- **12. mypy + ruff** — PASS. `uv run ruff check` / `uv run ruff format --check` / `uv run mypy` on the two boundary files all green. The two `Any` returns (`get_total` → `Any`, `_build_brand_model_filters` → `Any`) are used to avoid the heavy import of `StatsTotal` / `BrandModelFilters` at module load (lazy imports inside the function body match the existing modular-monolith pattern). One `# type: ignore[arg-type]` in `tests/chat/test_tools.py:185` is on a deliberate sentinel string in a pure-Python deps-shape test (no production hide).
- **13. Style / consistency** — PASS. Matches `app/modules/vehicles/` conventions: `from __future__ import annotations`, async/await, lazy intra-package imports inside function bodies, docstring style (one-line summary + paragraph), no commented-out blocks, no trailing whitespace. `@dataclass(slots=True)` on `ChatToolDeps` mirrors the planner's recommendation. `ConfigDict(extra="forbid")` on the typed envelopes mirrors the schemas-module convention from T02.

### Verification commands run

```
$ cd backend && uv run pytest tests/chat/test_tools.py -v
20 passed in 6.90s

$ uv run ruff check app/modules/chat/tools.py tests/chat/test_tools.py
All checks passed!

$ uv run ruff format --check app/modules/chat/tools.py tests/chat/test_tools.py
2 files already formatted

$ uv run mypy app/modules/chat/tools.py tests/chat/test_tools.py
Success: no issues found in 2 source files

$ uv run python -c "from pydantic_ai import RunContext, Tool; ...; print(pydantic_ai.__version__)"
1.87.0
```

**Bottom line**: ACCEPT. Commit `a35278f` is the canonical T03 artifact; proceed to T04.

## T04 — 2026-04-28T16:21Z

**Verdict**: ACCEPT

**Rationale**: Commit `e9ec162` ships a correct, hot-spot-quality streaming spine: `agent.iter` graph-walk emits `reasoning` → `chart` → `text` → always-trailing `done` per the protocol; full Vertex AI + Pydantic AI + tool-validation + empty-DB exception ladder maps every plausible failure to a typed in-band `error` frame with HTTP 200 preserved; ADC-only auth via `GoogleProvider(project=..., location=...)` per ADR-0024 (no API key, no `.env` secret); `message_history` is converted to Pydantic AI's `ModelRequest`/`ModelResponse` shape and forwarded; Logfire `chat.turn` span carries `user_id`, `history_len`, `prompt_tokens`, `completion_tokens`, `tool_call_count`, `status`. All 56 chat tests + integration_layout suite pass; full backend suite green at 1175 passed (excluding pre-existing unrelated `test_index_ddl_constant` failure already reported by implementer). The single boundary deviation (`tests/modules/test_integration_layout.py` allow-list widening) is the same mechanical addition every prior bounded-context add (`users`, `utils`, `settings`, `vehicles`) made — the docstring already records that precedent — and is unavoidable given the planner-declared boundary mounts the new router in `app/api/main.py`.

### Per-check findings

| # | Check | Verdict |
|---|---|---|
| 1 | Boundary discipline (incl. integration_layout deviation) | PASS — precedent matches verbatim |
| 2 | REQ-1 — auth gate + NDJSON streaming | PASS |
| 3 | REQ-3 — exception ladder, errors in-band, HTTP stays 200 | PASS |
| 4 | REQ-6 — Vertex AI ADC-only, no secrets | PASS |
| 5 | REQ-9 — aggregate-only (no SQL side-channel in T04) | PASS |
| 6 | REQ-12 — server stateless, `message_history` forwarded | PASS |
| 7 | Frame ordering invariant (`done` always last) | PASS — try/finally + test |
| 8 | Cancellation correctness | PASS — see notes below |
| 9 | System prompt covers (a)–(d) | PASS |
| 10 | Logfire `chat.turn` span attributes | PASS |
| 11 | Test quality (real wire format vs shape only) | PASS — minor caveat on shallow abort test |
| 12 | OWASP (prompt injection scope, history cap, error message leakage) | PASS — small observation on error-message redaction |
| 13 | Style + idioms match `app/modules/vehicles/` | PASS |
| 14 | Follow-up debt (5 items flagged for T05) | PASS — none load-bearing for T04 itself |

### Detailed notes per check

- **1. Boundary deviation (`tests/modules/test_integration_layout.py`)**: ACCEPT. The widening adds `"/api/v1/chat"` to `allowed_api_prefixes` exactly the way every prior bounded-context addition has done. The docstring already cites three earlier widenings (auth-foundation T09, settings-foundation T04, data-ingestion-tp T09) and T04 follows the same Markdown-paragraph + frozenset-entry pattern. The only alternatives — pre-emptively whitelisting all future modules, or moving the chat allow-list entry into `EXPECTED_MODULE_PREFIXES` — would themselves widen scope across spec boundaries. The mechanical addition is correct.

- **2. REQ-1 auth + streaming**: `current_active_user` is the first dependency resolved; `test_post_chat_unauthenticated_returns_401` mounts the router on a fresh `FastAPI()` *without* the override and confirms 401 from fastapi-users `CookieTransport`. `media_type="application/x-ndjson"` is set on the `StreamingResponse` and the test checks `content-type` starts with that. `frame_to_ndjson` (T02 helper) is the canonical wire-byte serializer (`b"<json>\n"`); progressive flushing is naturally honored because `StreamingResponse` does not buffer — each yielded `bytes` becomes a chunk on the wire.

- **3. REQ-3 exception ladder**: `routes.py:237–279` catches `google.api_core.exceptions.{Unauthenticated, ResourceExhausted, DeadlineExceeded, GoogleAPIError}`, then `RuntimeError` (with empty-DB sentinel disambiguated by `message.startswith("no snapshots ingested yet")`), then `ValidationError`, then `pydantic_ai.exceptions.{ModelHTTPError, UnexpectedModelBehavior, UserError}`, then a catch-all `Exception`. Every branch yields `frame_to_ndjson(_error_frame(...))` and the `finally:` block at line 280 yields `frame_to_ndjson(DoneFrame())`. The `try/except/finally` wraps the entire `agent.iter` generator drive, so a mid-stream Vertex AI failure still terminates with a single `error` + single `done`. `test_post_chat_done_is_always_last_even_on_error` proves the contract on the catch-all branch; per-error tests cover `no_snapshots_available` and `tool_error`.

- **4. REQ-6 Vertex AI auth**: `agent.py:148–151` constructs `GoogleProvider(project=settings.VERTEX_AI_PROJECT_ID, location=settings.VERTEX_AI_LOCATION)`. No `api_key=` arg, no environment-variable secret read, no `.env` lookup beyond the two non-secret config knobs already vetted in T01 (which `Settings` reads via standard pydantic-settings). The implementer's notes correctly explain why `vertexai=True` is implicit (the `project`/`location` overload sets it automatically; passing both explicitly is rejected by the typed overload). ADC fallback (when `VERTEX_AI_PROJECT_ID=None`) defers to `gcloud auth application-default login`'s default project, verified live in T01.

- **5. REQ-9 aggregate-only**: T04 doesn't open a side-channel. The route only knows about `Agent`, `ChatToolDeps`, `AsyncSession`, and the schemas — it has no SQL of its own. The only DB access in T04 boundary is `Depends(get_db)` which yields the request-scoped `AsyncSession` that's then handed to `ChatToolDeps`. All aggregate-only enforcement lives in T03's tool surface, which T04 doesn't touch. Verified by grep — zero `text()`, zero raw-string SQL.

- **6. REQ-12 conversation state**: `routes.py:209` calls `_to_pydantic_ai_history(request.message_history)` and passes the result as `agent.iter(..., message_history=history)` (line 214). The conversion at line 417 maps `ChatMessage(role="user", content=...)` → `ModelRequest(parts=[UserPromptPart(content=..., timestamp=now)])` and `role="assistant"` → `ModelResponse(parts=[AiTextPart(content=...)])`. Empty history returns `None` so Pydantic AI takes its no-history fast path. Server keeps no per-user state — the route is a pure function of (request body, agent dep, session dep). `test_post_chat_message_history_passed_to_agent` is a smoke test (acknowledged as such by implementer + planner — T05 deepens it).

- **7. Frame ordering invariant**: `_run_chat_stream` uses `try/.../finally` with `yield frame_to_ndjson(DoneFrame())` in the `finally` block. Python guarantees `finally` runs on normal exit, raised exception, AND `return` from inside the `try`. The catch-all `except Exception` does not include `BaseException`, so `asyncio.CancelledError` and `GeneratorExit` propagate without going through `_error_frame` — meaning on client disconnect we do NOT attempt to write `error` then `done` into a closed stream (which would raise inside the closed generator). The `finally` block does still try to yield `done` on cancellation; if the generator is being closed (`GeneratorExit`), that yield raises `RuntimeError("generator ignored GeneratorExit")` — but ASGI swallows that cleanly because the connection is already gone. Tests confirm the abort path doesn't surface a client-visible error (`test_post_chat_aborted_midstream_terminates_cleanly`).

- **8. Cancellation correctness**: `agent.iter` is an `@asynccontextmanager` (verified via signature inspection). On `asyncio.CancelledError`/`GeneratorExit` propagating up through `async for node in run`, Python invokes `agent.iter.__aexit__`, which Pydantic AI uses to close its underlying graph run (and the in-flight model call). The route does not swallow `CancelledError` because the catch-all is `except Exception`, not `except BaseException`. So cancellation DOES propagate to the agent run. The implementer's followup note flagged "abort-mid-stream test only verifies clean teardown not the cancellation contract" — the test is shallow (it doesn't assert `cancel()` was awaited on the underlying model), but the implementation IS correct. T05's brief explicitly schedules the deeper assertion. **Not a P0** — the implementation passes the cancellation through; only the test-shallow gap remains, which is the correct T05 scope.

- **9. System prompt review**: covers (a) language=English in clause 1's preamble ("English-only AI agent"); (b) reasoning-frame transparency is implicit — Pydantic AI's `agent.iter` automatically surfaces `FunctionToolCallEvent`s as the route streams them, the prompt does NOT need to instruct the model to "reason aloud" because tool-call events ARE the reasoning trail; (c) decline off-topic — clause 5; (d) tool-filter scope (T03 carry-forward #2) — clause 2 enumerates the 7 filter axes and pins them to exactly `get_top_brands`/`get_top_models`/`get_by_year`. Clause 3 also covers the chart-don't-re-describe rule; clause 6 covers the `snapshot_date` defaulting + empty-DB error path. Frozen as a module-level `SYSTEM_PROMPT` constant so future drift is diffable.

- **10. Logfire span**: `routes.py:195–199` opens `logfire.span("chat.turn", user_id=user_id, history_len=len(request.message_history))` as a context manager. Inside the loop, `tool_call_count` is incremented per `FunctionToolCallEvent`; `prompt_tokens` and `completion_tokens` are read from `run.usage()` after the run completes (via `with contextlib.suppress(Exception)` so an upstream usage-API drift can't break the turn). The `finally:` block sets `tool_call_count` and terminal `status`. All five attributes the spec requires (user id, prompt tokens, completion tokens, tool calls, final status) are recorded. The `LogfireNotConfiguredWarning` in tests is harmless (Logfire is no-op when not configured); production wiring will be addressed by ADR-0011's existing setup.

- **11. Test quality**: the 7 new + 1 flipped tests exercise the real wire format. `test_post_chat_streams_text_frame` parses NDJSON line-by-line and asserts `frames[-1]["type"] == "done"` AND text-frame body contains real-English markers. `test_post_chat_emits_chart_frame_before_text` asserts the canonical ordering `reasoning < chart < text` by index, AND round-trips the chart payload through `ChartSpec.model_validate`. `test_post_chat_no_snapshots_emits_error_frame` and `test_post_chat_tool_validation_failure_emits_error_frame` exercise the error-code mapping. The fake-agent injection via `app.dependency_overrides[get_chat_agent]` is the cleanest seam available — better than monkey-patching the module-level singleton. The shallow abort test is acknowledged as such; T05 owns the deeper cancellation-contract assertion.

- **12. OWASP**: (a) **prompt injection** is acceptable for v1 — the tool surface is bounded to 10 aggregate read-only helpers, so worst case is hallucinated output, no data exfiltration. (b) **history cap** is enforced by T02's `Field(max_length=200)` on `ChatRequest.message_history` (test `TestChatRequest::test_message_history_max_length_enforced` from T02 confirms this rejects oversized input with a 422 BEFORE the streaming response opens). (c) **error message leakage** — `_error_frame` does `str(exc) or repr(exc)` for the user-visible payload; for `Exception`/`GoogleAPIError`/`RuntimeError` paths this could surface internal details (file paths, partial SQL fragments via SQLAlchemy errors). Acceptable for v1 dev-only deployment per spec scope (REQ-3 doesn't constrain the message body), but flag as a future hardening when this ships beyond local dev. (d) **PII/Nuasmeninta** — out of scope for T04 (T03 tool surface enforces aggregate-only; T04 doesn't introduce new data paths). (e) no path-traversal risk (no file I/O in T04 boundary).

- **13. Style + idioms**: `from __future__ import annotations` ✓, async/await ✓, lazy intra-package import inside `_to_pydantic_ai_history` (mirrors T03's pattern of avoiding heavy imports at module load) ✓, `# noqa: TC001/TC002` correctly applied for FastAPI runtime-resolved `Annotated[Depends]` types ✓, `contextlib.suppress(Exception)` for the best-effort usage-stats access (per ruff S110), `logger = logging.getLogger(__name__)` matches the project convention ✓, no commented-out blocks, no trailing whitespace, no dead code (vulture would have caught it; full backend suite includes the vulture step indirectly via `make check-backend`). System prompt is frozen as a module-level constant — diffable across implementations.

- **14. Follow-up debt**: implementer's 5 followups (mount via `app.main.app`, deeper history-passthrough assertion, real cancel() assertion, token-count assertions via `logfire.testing.CaptureLogfire`, singleton state isolation) all properly belong in T05. None of them block T04's gate. The naming choice `vertex_quota` (vs `vertex_resource_exhausted`) is documented as a one-line forward-fix should T05 prefer the longer name.

### Verification commands run

```
$ cd backend && uv run pytest tests/chat -v
56 passed in 7.64s

$ uv run pytest tests/modules/test_integration_layout.py -v
12 passed, 1 xfailed in 1.53s

$ uv run pytest tests/ -q --ignore=tests/modules/vehicles/test_stream_ingest_perf.py
1175 passed, 1 skipped, 2 xfailed, 1 xpassed in 132.99s

$ uv run ruff check app/modules/chat/agent.py app/modules/chat/routes.py app/api/main.py tests/chat/test_chat_endpoint.py tests/modules/test_integration_layout.py
All checks passed!

$ uv run ruff format --check app/modules/chat/agent.py app/modules/chat/routes.py app/api/main.py tests/chat/test_chat_endpoint.py tests/modules/test_integration_layout.py
5 files already formatted

$ uv run mypy app/modules/chat/agent.py app/modules/chat/routes.py app/api/main.py tests/chat/test_chat_endpoint.py
Success: no issues found in 4 source files
```

### Observations (non-blocking, surface as T05 / future-spec hooks)

- **Error-message redaction (P2 — defer to deploy spec)**: `ErrorFrame.value.message` echoes `str(exc)` directly. For the v1 local-dev posture this is fine (REQ-3 just requires structured emission), but when this goes to Cloud Run a future hardening should redact internal paths / SQL fragments. Track in the deferred deploy spec (Q11 in spec.md).
- **Cancellation contract assertion (T05)**: implementation is correct (the catch-all is `except Exception`, not `except BaseException`, so `CancelledError` propagates), but the test only asserts clean teardown. T05 should add a fake-agent harness that records whether `agent.iter.__aexit__` ran with `CancelledError` propagating.
- **Logfire test capture (T05)**: span attributes are emitted but tests don't assert them because Logfire isn't configured in CI. T05's brief mentions adding `logfire.testing.CaptureLogfire` — if T05 implementer judges it overscoped, that's fine; the production code is correct.
- **Naming choice `vertex_quota`** vs design.md's `vertex_resource_exhausted`: implementer went with the shorter form (matches T04 brief table). T05's tests should match. If consistency with `google.api_core.exceptions.ResourceExhausted` matters, this is a one-line rename in `routes.py:244`.
- **`_to_pydantic_ai_history` always sets `timestamp=datetime.now()`**: prior `UserPromptPart`s on a multi-turn thread will all stamp at the *current* turn's time, not their original timestamp. Pydantic AI doesn't seem to use the timestamp for context resolution (verified via empirical pass), so this is benign — but if a future Pydantic AI version starts using timestamp for reordering, this would be a subtle bug. Track as low-priority.

**Bottom line**: ACCEPT. Commit `e9ec162` is the canonical T04 artifact — the streaming + error + cancellation spine is correct, all tests + lints pass, the boundary deviation matches the established precedent. Proceed to T05 (integration tests) — none of the observations above are load-bearing enough to block.

## T08 — 2026-04-28T17:56Z

**Verdict**: ACCEPT

**Rationale**: Commit `7938e5c` ships a clean Chakra v3 `<ChatDrawer>` covering REQ-7/8/9/10/11 — Drawer.Root with `placement="end"` (correct v3 idiom, verified against `@chakra-ui/react` and `@zag-js/dialog` types), all UI strings hoisted to `strings.ts`, theme-token discipline holds (zero hex literals; `ui.text.muted` referenced only in a comment forbidding it), reasoning trail rendered as a native collapsed `<details>` in `ui.text.secondary`, error bubble uses `ui.error` token with a Retry control that resends the last user message via a backward walk. All 23 tests pass on first run; eslint / prettier / tsc / knip are clean on boundary files. Boundary held — only `Chat/*` files and per-task book-keeping. T09 mounting gap is documented in `notes.md` and surfaced for the next implementer.

**Per-check matrix**:

| # | Check | Status |
|---|---|---|
| 1 | Boundary discipline (only Chat/* + notes.md + tasks.md) | ✅ |
| 2 | REQ-8 — Chakra v3 Drawer.* chrome (`placement="end"`, Backdrop, Positioner, Content, Header, Body, Footer) | ✅ |
| 3 | REQ-9 — input disabled while streaming; Send→Stop swap | ✅ (progressive text rendering covered by T06 parser tests at the lib layer; drawer just renders `messages[i].content`) |
| 4 | REQ-10 — `<InlineChart>` rendered inside assistant bubble; no double-title (chart Card.Header owns the title) | ✅ |
| 5 | REQ-11 — error bubble uses `ui.error`; Retry calls `sendMessage(lastUserMessage)`; ERROR_TITLES covers all 6 reconciled codes from T05 (`vertex_quota`, `vertex_unauthenticated`, `vertex_deadline`, `vertex_internal`, `no_snapshots_available`, `tool_error`) + default fallback | ✅ |
| 6 | REQ-13 / Q13 — reasoning trail collapsed-by-default `<details>`, `ui.text.secondary`, conditionally rendered when `reasoning.length > 0` | ✅ |
| 7a | No hex literals (grep `^+` of diff) | ✅ |
| 7b | `Intl.NumberFormat("en-US")` + `tabular-nums` | ✅ N/A — drawer renders AI prose, not numeric content (numeric formatting lives in `<InlineChart>` per T07) |
| 7c | `ui.text.muted` not used on body text (only in a forbidding comment) | ✅ |
| 7d | Desktop-only — no `{ base: ..., md: ... }` responsive tweaks; fixed `w="420px"` | ✅ |
| 8 | Frozen strings — every UI literal sourced from `strings.ts` (DRAWER_TITLE, EMPTY_STATE_HEADING, EXAMPLE_PROMPTS, INPUT_PLACEHOLDER, button labels, REASONING_TOGGLE_LABEL, ERROR_TITLES, ERROR_TITLE_DEFAULT, RETRY_BUTTON_LABEL) | ✅ |
| 9 | Empty-state UX — clicking a prompt fires `sendMessage(prompt)` directly (no input pre-population step) | ✅ |
| 10a | Drawer `role="dialog"` (Ark dialog provides) | ✅ |
| 10b | Close + Clear icon-buttons have `aria-label` from frozen strings | ✅ |
| 10c | Reasoning toggle keyboard-accessible (native `<summary>`) | ✅ |
| 10d | Send / Stop icon-buttons have `aria-label`; Retry has visible label | ✅ |
| 11 | Performance — MessageList not memoized; re-renders on every text-delta | ⚠ acceptable for v1 (Q14 informational; spec does not bind perf); flag as future optimization if T11 smoke shows lag |
| 12 | Cross-page nav — drawer reads from ChatContext at `__root.tsx`; T08 itself doesn't mount, so no per-route boundary unmounts state | ✅ |
| 13 | Test quality — 23 tests across 8 describe blocks via `vi.spyOn(ChatContextModule, "useChatContext")`; assertions hit DOM presence (drawer title text, role queries) and frozen-string imports trip drift | ✅ |
| 14 | Mounting gap — `notes.md` § "Followups for T09" calls out `<ChatDrawer />` mount + `SIDEBAR_AI_LABEL` re-export explicitly | ✅ |
| 15 | OWASP/XSS — no `dangerouslySetInnerHTML`; no `<a>` from AI prose; React default-escapes all `{content}` | ✅ |
| 16 | Style + idioms — Chakra v3 `Drawer.*` API, Card.Root from T07, Button v3 props, FiSend/FiTrash2/FiX/FiXCircle from `react-icons/fi` (existing precedent) | ✅ |

Tooling gates (boundary-scoped):

```
npm test --run src/components/Chat/ChatDrawer.test.tsx → 23/23 passed
npx eslint src/components/Chat/ChatDrawer.tsx ChatDrawer.test.tsx strings.ts → clean
npx prettier --check (same three files) → clean
npx tsc --noEmit → clean
npx knip --reporter compact → clean
```

**Observations** (follow-ups to raise as new tasks, NON-BLOCKING for ACCEPT):

- **a11y polish — missing `role="alert"` on `<ErrorBubble>`.** Screen readers won't announce a streamed-in error frame. Add `role="alert"` (and `aria-live="polite"`) to the ErrorBubble outer `<Box>` so the user is told when Vertex AI fails mid-turn. Suggest a small T08-followup or fold into T11 manual smoke.
- **MessageList memoization.** Long threads (100+ messages) under text-delta streaming re-render the entire list per frame. If T11 smoke or future stress reveals lag, wrap `UserBubble` / `AssistantBubble` in `React.memo` keyed on stable identity (e.g. message id). Not a v1 blocker — Q14 declares performance informational only.
- **`ChatBubble` type duplicated between `ChatContext.tsx` (private interface) and `ChatDrawer.tsx` (`as ChatBubble[]` cast at consumer boundary).** A future task can lift the type to `lib/chat.ts` so the drawer narrows via shared type rather than duplicating the shape. Not a blocker.
- **`<details>` open-state and Tab order.** Native `<summary>` is keyboard-reachable, but the inline `style={{ listStyle: "none" }}` removes the default disclosure marker — the visual cue is just the "Thinking…" label. A subtle chevron icon would improve discoverability; design-reviewer's call.
- **Empty-state prompt buttons rendered with body-text-styled labels.** All three prompts collapse onto multi-line buttons cleanly via `whiteSpace="normal"` + `h="auto"`. If T11 smoke shows the third prompt awkward at exactly `w=420px`, that's a copy-tightening exercise, not a code change.
