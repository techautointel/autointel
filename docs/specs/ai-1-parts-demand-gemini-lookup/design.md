# Design: AI-1 Parts Demand — Phase 2 Gemini Service Schedule Lookup

> Realizes [spec.md](./spec.md). Phase 2 of 5 for AI-1. Written by `planner`.

## Approach

Add a single Pydantic AI tool `lookup_service_schedule` to the existing
`backend/app/modules/chat/tools.py` registry, alongside the 14 tools the
fleet-chat agent already exposes (ADR-0024). The tool returns a typed
`list[ServiceScheduleEntry]` via Gemini structured output — no DB writes
from the chat path. A new CLI command `parts schedule-warm` (introduced in
this phase under `backend/app/modules/parts/cli.py`) calls a thin warmer
helper twice per `(marke, komercinis_pav, year_band)` candidate at
temperatures `0.0` and `0.4`, classifies convergence into
`source_confidence ∈ {high, medium, low}`, then UPSERTs the merged rows
into the existing Phase-1 `service_schedule` table — preserving manual
priority via a pre-INSERT key-presence guard
(`manual_override > manual > gemini`). All of this is wrapped in a Logfire
span `parts.schedule_warm` carrying call count, cache hits, failures, and
runtime; a hard env-configurable budget cap (`PARTS_GEMINI_LOOKUP_CEILING`)
short-circuits the warm loop before the cap is exceeded. Tests use
`pydantic_ai.models.function.FunctionModel` to mock Gemini per ADR-0024 —
no live Vertex AI calls in CI.

The dashboard wiring (Phase 1) already reads from the materialized
`service_schedule` + `parts_demand_estimate` tables; Phase 2 only writes
new rows into the same shape, so **zero frontend changes are needed**. The
Celery `refresh_parts_demand_estimate` chain that materializes
`parts_demand_estimate` from `vehicle_snapshots × service_schedule` will
naturally pick up the new Gemini-sourced rows on its next run — without
any code change in `parts.tasks` or `parts.services`.

## Architecture

```mermaid
flowchart LR
    CLI[parts schedule-warm CLI] -->|builds candidate list| W[warm loop]
    W -->|temp=0.0| G1[Gemini call 1]
    W -->|temp=0.4| G2[Gemini call 2]
    G1 --> E[ensemble + classify confidence]
    G2 --> E
    E -->|UPSERT priority| DB[(service_schedule)]
    W -.->|budget cap| BC{ceiling reached?}
    BC -.->|yes| HALT[halt + log]
    Chat[ai-fleet-chat agent] -->|lookup_service_schedule| TOOL[Pydantic AI tool]
    TOOL --> G1
    TOOL --> G2
    TOOL --> E
    TOOL -->|return list, no DB write| Chat
    W & TOOL -.->|spans| LF[Logfire]
```

## File plan

Files this phase creates or modifies. Grouped by directory.

### Create

- `backend/app/modules/parts/cli.py` — Typer app with one command
  `schedule-warm --top-brands N --year-band Y1-Y2`.
- `backend/app/modules/parts/gemini_lookup.py` — pure-async helpers:
  - `ServiceScheduleEntry` (Pydantic model: `part_code`, `interval_km`,
    `interval_years`, `source_confidence`).
  - `ServiceScheduleLookupResult` (envelope: `entries`, plus internal
    `temperature` for ensembling bookkeeping).
  - `ensemble_two_temperatures(entries_a, entries_b) -> list[ServiceScheduleEntry]`
    — convergence classifier (≤5% → high, ≤20% → medium, >20% → low).
  - `upsert_service_schedule_rows(session, marke, komercinis_pav, year_band, entries)`
    — writes only `(marke, model, band, part_id)` keys NOT already present
    in `service_schedule` (ANY source); writes with `source='gemini'`.
  - `run_warm_loop(session, candidates, ceiling) -> WarmStats` — top-level
    orchestrator wrapping the Logfire span + budget circuit-breaker.
- `backend/tests/parts/test_gemini_lookup.py` — unit tests for ensembling,
  UPSERT priority, budget-cap circuit, and `FunctionModel`-mocked tool.
- `backend/tests/parts/test_cli_schedule_warm.py` — CliRunner-driven test
  for the Typer command end-to-end against the testcontainer DB (Gemini
  patched via `FunctionModel`).

### Modify

- `backend/app/modules/chat/tools.py` — register `lookup_service_schedule`
  in `build_tools()` (returns 15 tools after this lands; module docstring
  count updated).
- `backend/app/core/config.py` — add `PARTS_GEMINI_LOOKUP_CEILING: int = 500`
  setting (non-secret, env-readable per ADR-0016).
- `docs/specs/ai-1-parts-demand-gemini-lookup/notes.md` — implementer notes
  appended per task (created on first task by implementer).

### Untouched (intentional)

- `backend/app/modules/parts/models.py` — schema is already correct
  (Phase 1 ADR-0029 seam).
- `backend/app/modules/parts/services.py` — read helpers don't need to
  change; they already select all rows regardless of `source`.
- `backend/app/modules/parts/tasks.py` — Celery refresh picks up new
  rows via the same SQL on next snapshot.
- Frontend — dashboard already reads materialized rows, no changes
  needed.

## Data model

### Pydantic schemas (new in `parts/gemini_lookup.py`)

```python
class ServiceScheduleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part_code: str        # FK → parts_catalog.code (e.g. "oil_filter")
    interval_km: int | None       # NULL for time-only parts
    interval_years: int | None    # NULL for mileage-only parts
    source_confidence: Literal["high", "medium", "low"]
```

### CLI surface

`python -m app.modules.parts.cli schedule-warm --top-brands 10 --year-band 2015-2019`

- `--top-brands N` (int, required) — pick the top-N `marke × komercinis_pav`
  pairs by row count from the latest snapshot in `vehicle_snapshots`.
- `--year-band Y1-Y2` (string `Y1-Y2`, required) — inclusive 5-year band.
- Behavior: for each candidate `(marke, model, band) × all 15 parts in
  parts_catalog`, call `lookup_service_schedule` twice (temp=0.0 + 0.4),
  ensemble, UPSERT into `service_schedule` with `source='gemini'`. Stop if
  `PARTS_GEMINI_LOOKUP_CEILING` reached.

### `service_schedule` UPSERT priority

Pre-INSERT `SELECT 1 FROM service_schedule WHERE (marke, komercinis_pav,
year_band_start, year_band_end, part_id) = (...)` — if any row exists
(regardless of source), Gemini-sourced rows are skipped. Phase 1 manual
rows are preserved verbatim. Phase 5's manual_override flow (separate
spec) is unaffected because it writes via UPDATE, not INSERT.

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| (no new HTTP routes) | — | — | — | — |
| Pydantic AI tool | `lookup_service_schedule(marke, komercinis_pav, year_band)` | three strings | `list[ServiceScheduleEntry]` | session-cookie via chat agent |
| CLI | `python -m app.modules.parts.cli schedule-warm --top-brands N --year-band Y1-Y2` | shell args | exit 0 + Logfire span | local CLI (operator) |

OpenAPI delta: **none** — zero new HTTP routes. Frontend client does NOT
need regeneration.

## Test strategy

Lean-mode minimal tests: 1 happy + 1 essential edge per behavior.

- **Unit (per task)**:
  - `ServiceScheduleEntry` Pydantic validation: happy path + missing
    `part_code` rejected (Pydantic `ValidationError`).
  - `ensemble_two_temperatures` convergence classifier: 3 cases — exact
    match → `high`; 12% delta → `medium`; 30% delta → `low`.
  - `upsert_service_schedule_rows` priority: existing manual row NOT
    overwritten; gap row INSERTED with `source='gemini'`.
  - Budget-cap circuit-breaker: after `ceiling=2` calls, the warmer halts
    before the 3rd call; partial population persisted.
  - Per-entry failure isolation (REQ-7): a Gemini exception on candidate
    N does not abort candidate N+1; failure logged.
- **Integration**:
  - `FunctionModel`-mocked `lookup_service_schedule` tool: agent invocation
    returns the typed list per ADR-0024 pattern. Asserts
    `source_confidence` is one of `{high, medium, low}`.
  - CLI `schedule-warm` end-to-end: `CliRunner` with a 1-brand fixture +
    `FunctionModel` patch + testcontainer DB → expected rows in
    `service_schedule` with `source='gemini'`.
- **End-of-spec gate**: `make check-backend && make check-frontend`
  (no UI changes, but frontend gate is a no-op safety check). Per the
  lean-mode protocol the per-task gate is scoped tests only;
  `make check-*` runs once at the end.
- **No live network**: every test uses `FunctionModel`. `gcloud auth` is
  not exercised in CI (per ADR-0024).

## Risks & rollback

- **Risk**: Gemini returns malformed structured output (e.g. wrong
  `part_code`, off-catalog).
  - **Mitigation**: Pydantic `extra="forbid"` rejects unexpected fields;
    the upsert helper validates `part_code` against `parts_catalog.code`
    and skips unknown codes (logged as warning).
- **Risk**: Budget cap mis-set in production (env-var typo) → uncapped
  spend.
  - **Mitigation**: cap defaults to 500; the warm loop fails-closed (on
    `ValueError` parsing the env var, raise + halt before any Gemini
    call).
- **Risk**: Two-temperature ensemble disagrees pathologically on every
  candidate → entire warm population is `source_confidence='low'`.
  - **Mitigation**: this is **expected output**, not a bug — the dashboard
    already renders confidence bands (Phase 1 placeholder; Phase 3 real).
    Logfire span surfaces the `low_confidence_pct` metric so an operator
    can decide to throw out the run.
- **Risk**: A future Phase-2 re-run after a Phase-5 manual_override would
  silently skip the override row (correct — `manual_override > gemini`).
  We pin this in a unit test.
- **Rollback**: `git revert <commit-range>` is safe — no schema changes
  this phase. To purge Gemini-written rows:
  `DELETE FROM service_schedule WHERE source='gemini';` (manual SQL —
  surface to operator, do not auto-run from `/loop`).

## Dependencies

Upstream specs that must be done first:

- `docs/specs/ai-1-parts-demand-foundation/spec.md` (Phase 1 — ✅ shipped)
- `docs/specs/ai-fleet-chat/spec.md` (chat agent + tool registry — ✅
  shipped)
- `docs/specs/ai-chat-generic-tools/spec.md` (`FunctionModel` test
  pattern — ✅ shipped)

## Decisions recorded

- `docs/decisions/0029-parts-demand-estimation-architecture.md` — pinned
  hybrid LLM-as-knowledge-base pattern this phase realizes.
- `docs/decisions/0024-ai-agent-stack.md` — Pydantic AI + Vertex AI
  plumbing. This phase's tool registers alongside the existing 14.
- `docs/decisions/0011-observability.md` — Logfire span
  `parts.schedule_warm` per REQ-6.
- `docs/decisions/0016-secrets.md` — `PARTS_GEMINI_LOOKUP_CEILING` is
  non-secret env-readable.
