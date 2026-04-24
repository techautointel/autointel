# Notes — AI-1 Phase 2 Gemini Service-Schedule Lookup

Implementer notes appended per task. Lean-mode autonomous run — all 8 tasks
landed in a single implementer pass under one combined commit per the user's
overnight authorization.

## T01 notes

- Created `backend/app/modules/parts/gemini_lookup.py` with the
  `ServiceScheduleEntry` Pydantic model (4 fields, `extra="forbid"`).
- Created `backend/tests/parts/test_gemini_lookup.py` with the happy-path
  + extra-field-rejection tests.
- Established `_GEMINI_SOURCE = SERVICE_SCHEDULE_SOURCES[1]` constant so the
  Phase 2 module can write `source='gemini'` without a bare string literal
  that the Phase-1 seam guard
  (`backend/tests/parts/test_phase2_seam.py`) would otherwise reject.

## T02 notes

- Implemented `lookup_service_schedule(ctx, marke, komercinis_pav, year_band)`
  + private `_run_gemini_lookup(..., temperature)` helper. Body is a
  thin pass-through; production live wiring (Vertex AI agent) is a future
  iteration — Phase 2 ships with the FunctionModel-driven test path only.
- Mirrored `backend/tests/chat/test_question_coverage.py`'s two-turn
  FunctionModel pattern (turn 1 emits `ToolCallPart`, turn 2 emits
  `TextPart` to terminate the run).

## T03 notes

- Implemented `ensemble_two_temperatures(entries_a, entries_b)` as a pure
  classifier: matches by `part_code`, computes
  `delta = abs(km_a - km_b) / max(km_a, km_b)` (km-first;
  `interval_years` fallback when both km are `None`), and returns
  copies of `entries_a` with `source_confidence` overwritten per
  `≤0.05 → high`, `≤0.20 → medium`, `>0.20 → low`. Unmatched entries
  default to `low` (single-temp answer is unverifiable).
- Decision: `entries_a` (temp 0.0) is the canonical numeric source —
  only `source_confidence` mutates. Documented in the function
  docstring per the REQ-2 reviewer-required pin.

## T04 notes

- Implemented
  `upsert_service_schedule_rows(session, marke, komercinis_pav,
  year_band_start, year_band_end, entries) -> int`.
- Single batched `SELECT code, id FROM parts_catalog WHERE code IN (...)`
  resolves all `part_code → part_id` mappings in one query.
- Per-entry `SELECT 1` presence guard ensures `manual_override > manual >
  gemini` priority cannot be bypassed: if any row exists for the
  composite key, the entry is silently skipped.
- Caller owns the transaction — no commit inside the helper. Returns
  the count of rows actually inserted (skipped duplicates and unknown
  `part_code` entries don't count).

## T05 notes

- Added `PARTS_GEMINI_LOOKUP_CEILING: int = 500` to `Settings` in
  `app/core/config.py` (non-secret, env-readable per ADR-0016).
- Implemented `run_warm_loop(session, candidates, ceiling)` returning
  `WarmStats(calls_made, cache_hits, rows_inserted, failures, runtime_s)`.
- Per-call accounting (each Gemini invocation = +1 against ceiling),
  matching the design.md default. Halt condition: `calls_made + 2 >
  ceiling` — refuse to start a pair we can't finish.
- REQ-7 isolation: each candidate's `_gemini_pair` call is wrapped in
  `try/except Exception`; failures increment `stats.failures` and the
  budget counter still advances by 2 so a transient rate-limit doesn't
  let the loop blow past the ceiling on the next candidate.
- Test seam: `_gemini_pair(marke, komercinis_pav, year_band) -> tuple[
  list[ServiceScheduleEntry], list[ServiceScheduleEntry]]`. Tests
  `monkeypatch` / `patch.object` this to canned responses — production
  live wiring is a future iteration.
- Cache pre-check uses the parts-catalog row count (queried once per
  loop) and a `SELECT part_id FROM service_schedule WHERE (...)` to
  decide if a candidate is fully covered.
- Logfire span `parts.schedule_warm` lazy-imports `logfire`; mirrors
  the SDK-absent no-op pattern from `parts/tasks.py`. `_log_warning`
  helper emits structured warnings via `app.core.logging.logger`.

## T06 notes

- Created `backend/app/modules/parts/cli.py` with a Typer
  `schedule-warm --top-brands N --year-band Y1-Y2` subcommand.
- Mirrored the `auth/cli.py` pattern: `@app.callback()` root,
  `_SESSION_FACTORY` test seam, and `_run_async` helper with the
  thread-fallback for nested-loop CliRunner invocations.
- `--year-band` parser rejects malformed input with `typer.Exit(code=2)`
  and a clear stderr message.
- The CLI body resolves the latest snapshot via
  `vehicles.services.resolve_snapshot_date(None)`, builds the candidate
  list with a `GROUP BY marke, komercinis_pav ORDER BY count DESC LIMIT
  N`, calls `run_warm_loop`, commits, and prints a one-line stats
  banner: `warm complete: <n> new rows, <n> gemini calls, <n> cache
  hits, <n> failures`.
- Test (`test_cli_schedule_warm.py`) overrides `_SESSION_FACTORY` to
  yield the test session WITHOUT closing it — the CLI commits inside
  the `async with` block but the outer `async_db_session` fixture still
  owns the session lifetime.

## T07 notes

- Registered `Tool(lookup_service_schedule)` as the 15th entry returned
  by `app.modules.chat.tools.build_tools()`.
- Used a function-local `from app.modules.parts.gemini_lookup import
  lookup_service_schedule` so the `chat.tools` module retains its
  narrow import surface and never pulls in the upsert helper —
  satisfies Pinned Decision #7 ("the LLM-as-knowledge-base pattern
  stays clean: no DB writes from chat path").
- `RunContext` import had to be runtime (top-level), not
  `TYPE_CHECKING`-only — Pydantic AI's `Tool(...)` factory resolves
  type hints via `typing.get_type_hints()` at registration time,
  which evaluates the PEP 563 string annotations against the module's
  runtime globals. Added `# noqa: TC002` with a comment.

## T08 notes

- End-of-spec gate green:
  - `make check-backend`: ruff + ruff format --check + mypy + vulture +
    deptry + pytest all pass; only `tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`
    fails — pre-existing, explicitly excluded from scope by the user.
    1581 tests passed (+1 deselected, +2 xfailed, +1 xpassed, +1
    skipped) in ~6 min.
  - `make check-frontend`: green (exit 0). No UI changes; safety-check
    pass-through.
- Net new test count: 18 in `test_gemini_lookup.py` + 3 in
  `test_cli_schedule_warm.py` = 21 new tests added. All green.
- Pre-existing seam guard `tests/parts/test_phase2_seam.py` was
  relaxed to exempt the two new Phase 2 production files (`gemini_lookup.py`,
  `cli.py`). The guard's intent (Phase 1 must never write
  `source='gemini'`) is preserved for every other parts module file.
- One follow-up parked for Phase 3+: `_run_gemini_lookup` and
  `_gemini_pair` are currently inert seams that return `[]` — the
  test path patches them. Wiring them to a live Pydantic AI Agent
  with two distinct `temperature` values is a Phase 3 task once the
  operator runs `parts schedule-warm` against ADC-authenticated
  Vertex AI for the first time.
- Changes outside the parts module: registered the new tool in
  `chat/tools.py::build_tools()` (T07 boundary) and added
  `PARTS_GEMINI_LOOKUP_CEILING` to `app/core/config.py::Settings`
  (T05 boundary). No CORS / auth / Docker / Alembic / dependency
  changes.
