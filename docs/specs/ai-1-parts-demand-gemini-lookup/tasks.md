# Tasks: AI-1 Parts Demand — Phase 2 Gemini Service Schedule Lookup

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **Reviewer**: `skip` (lean-mode default) or `required` (called out per task — load-bearing logic only).
- **Lean-mode protocol** (per CLAUDE.md memory): per-task gate = scoped pytest only; full `make check-backend && make check-frontend` runs once at the end-of-spec gate (T08). Reviewer required only on T03 (multi-temp ensembling) and T04 (UPSERT priority) — both are load-bearing.

---

## T01 — Scaffold module + Pydantic schemas + REQ-1 happy-path failing test

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/gemini_lookup.py`, `backend/tests/parts/test_gemini_lookup.py`, `docs/specs/ai-1-parts-demand-gemini-lookup/notes.md`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_service_schedule_entry_happy_path -v` — green; `cd backend && uv run python -c "from app.modules.parts.gemini_lookup import ServiceScheduleEntry; print(ServiceScheduleEntry.model_fields.keys())"` prints the four field names.
- **Reviewer**: skip (pure Pydantic schema scaffold).
- **Description**:
  - **Write failing test FIRST (TDD-red)**: `test_service_schedule_entry_happy_path` instantiates `ServiceScheduleEntry(part_code="oil_filter", interval_km=15000, interval_years=1, source_confidence="high")` and asserts `model_dump()` returns the exact 4-key dict. Add a paired `test_service_schedule_entry_rejects_extra_field` that confirms `extra="forbid"` rejects an unknown key with `pydantic.ValidationError`.
  - Create `gemini_lookup.py` with `ServiceScheduleEntry` (Pydantic model: `part_code: str`, `interval_km: int | None`, `interval_years: int | None`, `source_confidence: Literal["high","medium","low"]`, `model_config = ConfigDict(extra="forbid")`).
  - Add an `__all__` block exporting `ServiceScheduleEntry`. Module docstring references REQ-1.
  - DO NOT add the Pydantic AI tool, ensembling helper, UPSERT helper, or CLI in this task.
  - Append a `## T01 notes` section to `notes.md` with the file paths created.

## T02 — `lookup_service_schedule` Pydantic AI tool + FunctionModel test (REQ-1, REQ-3, REQ-8)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/gemini_lookup.py`, `backend/tests/parts/test_gemini_lookup.py`
- **Depends**: T01
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_lookup_tool_returns_typed_list_via_function_model -v` — green.
- **Reviewer**: skip (mechanical Pydantic AI wrapping; covered by FunctionModel test).
- **Description**:
  - **Write failing test FIRST**: `test_lookup_tool_returns_typed_list_via_function_model` constructs a Pydantic AI `Agent` with `pydantic_ai.models.function.FunctionModel` whose `function` returns a hard-coded `list[ServiceScheduleEntry]` payload (3 entries — oil_filter / brake_pads_front / timing_belt). Assert: agent invocation through the tool returns a `list[ServiceScheduleEntry]` of length 3 with valid `source_confidence` values. Pattern: mirror `backend/tests/chat/` FunctionModel usage; ADR-0024 § Testing.
  - Implement `async def lookup_service_schedule(ctx: RunContext[Any], marke: str, komercinis_pav: str, year_band: str) -> list[ServiceScheduleEntry]` in `gemini_lookup.py`. Docstring tells the LLM "Return the publisher service schedule for `(marke, komercinis_pav, year_band)` as `list[ServiceScheduleEntry]`. `year_band` is the 5-year band as `'YYYY-YYYY'` (inclusive both sides)." (≥80 chars, imperative).
  - The tool body is a thin wrapper — Pydantic AI handles structured output; tool body is allowed to delegate to a private `_run_gemini_lookup(temperature: float, ...)` helper that the warm loop will reuse with two different temperatures (T03). For now the helper accepts `temperature=0.0` only.
  - Do NOT register the tool in `chat.tools.build_tools()` yet — that lands in T07.
  - Do NOT add the ensembling logic — that lands in T03.

## T03 — Multi-temperature ensembling helper + classifier tests [REVIEWER REQUIRED] (REQ-2)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/gemini_lookup.py`, `backend/tests/parts/test_gemini_lookup.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_ensemble_classifies_convergence -v && cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_ensemble_handles_per_part_disagreement -v` — both green.
- **Reviewer**: **required** — convergence thresholds (≤5 / ≤20 / >20) are spec-pinned in REQ-2 and downstream Phase 3 forecasting consumes `source_confidence`. Reviewer pins the threshold semantics + per-part vs aggregate behavior.
- **Description**:
  - **Write failing tests FIRST**:
    - `test_ensemble_classifies_convergence` covers the three convergence buckets:
      1. Exact match (interval_km 15000 vs 15000) → `source_confidence='high'`.
      2. 12% delta (interval_km 50000 vs 56000) → `source_confidence='medium'`.
      3. 30% delta (interval_km 80000 vs 104000) → `source_confidence='low'`.
    - `test_ensemble_handles_per_part_disagreement` exercises a 3-entry input where one part converges (`high`), one diverges 12% (`medium`), one diverges 30% (`low`) — output preserves per-entry classification independently.
  - Implement `def ensemble_two_temperatures(entries_a: list[ServiceScheduleEntry], entries_b: list[ServiceScheduleEntry]) -> list[ServiceScheduleEntry]`:
    - Match entries by `part_code` between the two lists.
    - For each matched pair compute `delta = abs(km_a - km_b) / max(km_a, km_b)` (ignoring `None` km — fall back to `interval_years` delta with the same thresholds).
    - Classify: `delta ≤ 0.05` → `high`; `0.05 < delta ≤ 0.20` → `medium`; `delta > 0.20` → `low`.
    - Returned list uses temperature-0.0 (`entries_a`) interval values as the canonical numeric source — only `source_confidence` is mutated.
    - Entries present in only one list (no pair) → `source_confidence='low'` (single-temp answer is unverifiable).
  - Helper is pure (no DB, no LLM). Same module as `lookup_service_schedule`.
  - Do NOT add the warm loop or UPSERT helper here — those land in T04 / T05.

## T04 — UPSERT helper with manual-row preservation [REVIEWER REQUIRED] (REQ-4)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/gemini_lookup.py`, `backend/tests/parts/test_gemini_lookup.py`
- **Depends**: T03
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_upsert_preserves_manual_rows -v && cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_upsert_inserts_gemini_for_gap -v` — both green.
- **Reviewer**: **required** — REQ-4 is the Phase 1 / Phase 2 isolation guarantee. Reviewer verifies the priority guard cannot be bypassed (e.g. by a race or an UPDATE-on-conflict accident) and that `source='gemini'` is the only value Phase-2 ever writes.
- **Description**:
  - **Write failing tests FIRST**:
    - `test_upsert_preserves_manual_rows`: seed a `service_schedule` row with `source='manual'` for `(BMW, 320d, 2015-2019, oil_filter)`. Call `upsert_service_schedule_rows` with a Gemini-sourced entry for the same key. Assert: row count unchanged, `source='manual'` preserved verbatim (interval_km, interval_years, source_confidence all match the seeded values).
    - `test_upsert_inserts_gemini_for_gap`: empty `service_schedule` for `(VW, Golf, 2010-2014, oil_filter)`. Call `upsert_service_schedule_rows` with one Gemini entry. Assert: 1 new row inserted with `source='gemini'`, exact interval values, exact `source_confidence`.
  - Implement `async def upsert_service_schedule_rows(session, marke: str, komercinis_pav: str, year_band_start: int, year_band_end: int, entries: list[ServiceScheduleEntry]) -> int`:
    - For each entry: resolve `part_code → part_id` via `parts_catalog`. Skip + log warning if `part_code` is unknown.
    - Issue a single `SELECT 1` to check whether `(marke, komercinis_pav, year_band_start, year_band_end, part_id)` already exists in `service_schedule` (any source).
    - If absent → INSERT with `source='gemini'`. If present → skip (no UPDATE — manual rows are immutable per REQ-4 + Phase-1 docstring).
    - Return the number of rows actually inserted.
  - Use SQLAlchemy 2.x async; commit responsibility stays with the caller (the warm loop / CLI).

## T05 — `run_warm_loop` orchestrator + budget-cap circuit-breaker (REQ-6, REQ-7)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/gemini_lookup.py`, `backend/tests/parts/test_gemini_lookup.py`, `backend/app/core/config.py`
- **Depends**: T04
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_warm_loop_halts_at_ceiling -v && cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_warm_loop_continues_on_per_call_failure -v` — both green; `cd backend && uv run python -c "from app.core.config import settings; print(settings.PARTS_GEMINI_LOOKUP_CEILING)"` prints `500`.
- **Reviewer**: skip (mechanical orchestration; failure-isolation is straightforward).
- **Description**:
  - **Write failing tests FIRST**:
    - `test_warm_loop_halts_at_ceiling`: `ceiling=2`, candidates list has 4 entries, `lookup_service_schedule` patched via FunctionModel to count calls. Assert: total call count is exactly `2 × 2 = 4` (ceiling counts ensemble pairs as 2 calls each — a pair of temp 0.0 + 0.4 is two calls toward the budget). Adjust the test if planner/implementer prefers per-pair accounting; document the choice in `notes.md`. Default: per-call accounting (each Gemini invocation counts 1 against the ceiling).
    - `test_warm_loop_continues_on_per_call_failure`: 3 candidates; the 2nd raises `RuntimeError("rate limit")` from the inner `_run_gemini_lookup`. Assert: candidate 1 + 3 produce inserted rows; candidate 2 logs a warning and is skipped; total inserted rows = 2 (or however many entries × 2 candidates).
  - Add `PARTS_GEMINI_LOOKUP_CEILING: int = 500` to `Settings` in `app/core/config.py` (env-readable, non-secret per ADR-0016). NO change to `.env` (forbidden by CLAUDE.md guardrails).
  - Implement `async def run_warm_loop(session, candidates: list[tuple[str, str, int, int]], ceiling: int) -> WarmStats` where `WarmStats` is a small dataclass (`calls_made`, `cache_hits`, `rows_inserted`, `failures`, `runtime_s`):
    - For each candidate: pre-check `(marke, model, band, *)` rows already in `service_schedule` (any source) — if all 15 parts already present, increment `cache_hits` and skip both Gemini calls.
    - Otherwise: call Gemini twice (temp 0.0 + 0.4) → ensemble → UPSERT. Increment `calls_made` by 2 per Gemini-invoked candidate.
    - Halt when `calls_made + 2 > ceiling` (don't start a pair you can't finish). Log "budget ceiling reached" at WARNING.
    - Wrap each Gemini call pair in a try/except — on exception, log warning, increment `failures`, continue.
  - Add a `Logfire` span `parts.schedule_warm` recording `calls_made`, `cache_hits`, `rows_inserted`, `failures`, `runtime_s`. Lazy-import `logfire` (no-op if SDK absent — mirrors the pattern in `parts/tasks.py`).

## T06 — CLI command `parts schedule-warm` (REQ-5)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/parts/cli.py`, `backend/tests/parts/test_cli_schedule_warm.py`
- **Depends**: T05
- **Accept**: `cd backend && uv run pytest backend/tests/parts/test_cli_schedule_warm.py -v` — green; `cd backend && uv run python -m app.modules.parts.cli schedule-warm --help` prints the help banner.
- **Reviewer**: skip (Typer wiring + integration test against testcontainer DB).
- **Description**:
  - **Write failing test FIRST**: `test_schedule_warm_inserts_gemini_rows` — testcontainer DB seeded with one snapshot of vehicle data (3 BMW 320d rows in `vehicle_snapshots`). Patch `_run_gemini_lookup` via `FunctionModel` to return 15 entries (one per `parts_catalog` row). Invoke the CLI via `typer.testing.CliRunner` with `["schedule-warm", "--top-brands", "1", "--year-band", "2015-2019"]`. Assert: `service_schedule` ends with 15 new `source='gemini'` rows for `(BMW, 320d, 2015, 2019)`; CLI exit code 0.
  - Create `backend/app/modules/parts/cli.py` with a Typer app exposing `schedule-warm`. Mirror the `auth/cli.py` pattern: `@app.callback()` root, `@app.command("schedule-warm")` body, `_SESSION_FACTORY` test seam pointing at `app.core.db.async_session` by default, `_run_async()` helper for the nested-loop case (asyncio.run vs thread fallback).
  - The command body:
    1. Parse `--year-band` as `Y1-Y2` → `(year_band_start, year_band_end)`. Reject non-`Y1-Y2` shapes with `typer.Exit(code=2)`.
    2. Open an `AsyncSession` via `_SESSION_FACTORY`. Resolve the latest snapshot via `app.modules.vehicles.services.resolve_snapshot_date(None)`.
    3. SQL `SELECT marke, komercinis_pav, COUNT(*) FROM vehicle_snapshots WHERE snapshot_date = :latest GROUP BY 1, 2 ORDER BY 3 DESC LIMIT :n` to build the candidate list.
    4. Call `run_warm_loop(session, candidates, settings.PARTS_GEMINI_LOOKUP_CEILING)`. `await session.commit()`.
    5. `typer.echo(f"warm complete: {stats.rows_inserted} new rows, {stats.calls_made} gemini calls, {stats.cache_hits} cache hits, {stats.failures} failures")`.
  - Add `python -m app.modules.parts.cli` entry point (mirror `auth/cli.py` `main()` shim).

## T07 — Register `lookup_service_schedule` in `build_tools()` (REQ-1, REQ-8)

- **Status**: ✅ done
- **Boundary**: `backend/app/modules/chat/tools.py`, `backend/tests/parts/test_gemini_lookup.py`
- **Depends**: T02
- **Accept**: `cd backend && uv run python -c "from app.modules.chat.tools import build_tools; print(len(build_tools()))"` prints `15`; `cd backend && uv run pytest backend/tests/parts/test_gemini_lookup.py::test_lookup_tool_registered_in_build_tools -v` — green.
- **Reviewer**: skip (single-line registry append; covered by smoke).
- **Description**:
  - **Write failing test FIRST**: `test_lookup_tool_registered_in_build_tools` imports `build_tools()` and asserts:
    - `len(build_tools()) == 15`.
    - One of the tools has `.function.__name__ == "lookup_service_schedule"` (or whatever attribute Pydantic AI exposes — see existing `build_tools()` test in `backend/tests/chat/`).
  - Modify `app/modules/chat/tools.py`:
    - Import `lookup_service_schedule` from `app.modules.parts.gemini_lookup`.
    - Append `Tool(lookup_service_schedule)` to the list returned by `build_tools()`.
    - Update the `build_tools()` docstring count (`14` → `15`).
  - Per REQ-8 / Pinned Decision #7 from spec: this tool is callable from chat but does NOT write to DB from the chat path. The tool body itself never touches `session.execute(insert(...))`; only the CLI warm loop persists rows. Pin a second test `test_chat_lookup_path_does_not_persist` that calls the tool with a `FunctionModel` mock + a session spy and asserts no `INSERT INTO service_schedule` SQL was emitted. (If implementing the spy is excessive, asserting that `gemini_lookup.upsert_service_schedule_rows` is NOT imported in the tool body satisfies the contract.)

## T08 — End-of-spec integration gate (REQ-1..REQ-8)

- **Status**: ✅ done
- **Boundary**: `backend/tests/parts/test_gemini_lookup.py`, `backend/tests/parts/test_cli_schedule_warm.py`, `docs/specs/ai-1-parts-demand-gemini-lookup/notes.md`
- **Depends**: T01, T02, T03, T04, T05, T06, T07
- **Accept**: `cd backend && make check-backend && cd frontend && make check-frontend` — both green.
- **Reviewer**: skip (the per-task reviewers on T03 + T04 already covered the load-bearing logic; the gate is a mechanical re-run).
- **Description**:
  - **Write final integration test FIRST**: `test_phase_2_end_to_end_warm_then_dashboard_reads_gemini_rows`:
    - Testcontainer DB with a 1-snapshot fixture (3 BMW 320d, 3 VW Golf in `vehicle_snapshots`).
    - Patch `_run_gemini_lookup` to return 15 entries (varying confidence levels) per candidate.
    - Invoke `run_warm_loop` directly (bypass CLI to keep the test fast).
    - Assert: `service_schedule` contains 30 new `source='gemini'` rows (15 parts × 2 brand-models).
    - Assert: at least one row has `source_confidence='high'`, `'medium'`, and `'low'` respectively (proves ensembling end-to-end).
    - Assert: re-running `run_warm_loop` with the same candidates produces 0 new rows (cache hits) and 0 Gemini calls (per REQ-4 + cache-hit-rate semantics).
  - Run `make check-backend` — passes (ruff + ruff format --check + mypy + vulture + deptry + pytest).
  - Run `make check-frontend` — passes (no UI changes; safety check).
  - Append a `## T08 notes` section to `notes.md` with the final test count, total runtime, and any leftover follow-ups (likely none — Phase 3 begins a separate spec).

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)
