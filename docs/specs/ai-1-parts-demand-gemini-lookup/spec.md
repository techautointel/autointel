# Spec: AI-1 Parts Demand — Phase 2 Gemini Service Schedule Lookup

> Slug: `ai-1-parts-demand-gemini-lookup` · Phase 2 of 5 for AI-1 Parts Demand Estimation.

## Background

Phase 1 (`ai-1-parts-demand-foundation`) shipped the parts-forecast dashboard against a 450-row manually-seeded `service_schedule` catalog. Phase 2 extends coverage by delegating service-schedule lookups to Vertex AI Gemini 2.5 Pro, using the Pydantic AI + ADC plumbing proven by `ai-fleet-chat` (ADR-0024) and `ai-chat-generic-tools`.

Per ADR-0029: **The LLM is never on the dashboard render path and never produces numbers.** Gemini supplies cached service-schedule knowledge; the demand-estimate aggregation stays deterministic SQL.

## Goals

1. Add a Pydantic AI tool `lookup_service_schedule(marke, komercinis_pav, year_band)` returning structured `list[ServiceScheduleEntry]` via function-calling output (NOT free text).
2. Multi-temperature ensembling: invoke Gemini twice with different temperatures, flag divergent answers (>20% interval_km variance) as `source_confidence='low'`.
3. Cost guardrails: per-batch ceiling (env-configurable; default 500 lookups), Logfire-instrumented call count + cache hit rate.
4. CLI command `parts schedule warm --top-brands N --year-band X-Y` to populate the cache.
5. UPSERT semantics: priority `manual_override > manual > gemini`. Phase 1 manual rows are preserved; Phase 2 Gemini rows ONLY fill (brand, model, year_band, part_id) gaps.

## Requirements (EARS-lite)

- **REQ-1**: WHEN `lookup_service_schedule(marke, komercinis_pav, year_band)` is invoked, THE SYSTEM SHALL return `list[ServiceScheduleEntry]` where each entry has `(part_code, interval_km, interval_years, source_confidence)` validated by Pydantic.
- **REQ-2**: WHEN the lookup is invoked twice with temperature 0.0 and 0.4, THE SYSTEM SHALL compare interval_km values per-part and flag divergence >20% as `source_confidence='low'`. Convergent entries get `'high'` (≤5% variance) or `'medium'` (5–20%).
- **REQ-3**: The lookup SHALL be invoked through the Vertex AI `gemini-2.5-pro` model in `europe-west4` per ADR-0024, using ADC auth.
- **REQ-4**: WHEN a `(marke, komercinis_pav, year_band, part_id)` row already exists with `source IN ('manual', 'manual_override')`, THE SYSTEM SHALL NOT overwrite it. Gemini-derived rows go in only as gaps.
- **REQ-5**: A new CLI command `python -m app.modules.parts.cli schedule-warm --top-brands N --year-band Y1-Y2` SHALL invoke the lookup for the top-N brands in the latest snapshot × the given year-band × all 15 catalog parts, INSERTing rows with `source='gemini'`.
- **REQ-6**: A budget-cap env var `PARTS_GEMINI_LOOKUP_CEILING` (default 500) SHALL halt the warm command before exceeding the configured number of LLM calls. Logfire span `parts.schedule_warm` SHALL log call count, cache hit count, and total runtime.
- **REQ-7**: WHEN the warm command attempts a Gemini call AND the call fails (timeout, rate limit, ADC auth error), THE SYSTEM SHALL log the failure as a Logfire warning and CONTINUE with the next entry — partial population is acceptable.
- **REQ-8**: The Pydantic AI tool SHALL be testable via `FunctionModel` per ADR-0024 — unit tests use a mocked Gemini response, no live network calls.

## Pinned decisions

1. **Function-calling output**, not free text. Pydantic AI tool returns a typed list.
2. **Multi-temp ensembling**: 2 calls (0.0 + 0.4). 3+ calls is overkill for v1.
3. **Cache granularity**: `(marke, komercinis_pav, year_band_start, year_band_end, part_id)` — same composite PK as Phase 1.
4. **Year-band granularity stays 5 years** — same as Phase 1's manual seed.
5. **Cost ceiling**: env-configurable, default 500 calls per `schedule-warm` invocation.
6. **No live network in tests** — `FunctionModel` mocks per ADR-0024.
7. **The Gemini tool is callable from `ai-fleet-chat` too** — register it in `build_tools()` alongside the existing 14, BUT it returns immediately for chat callers (no DB upsert from chat path). DB upsert only happens from the CLI warm command. Keeps the LLM-as-knowledge-base pattern clean.

## Non-goals

- No retroactive overwrite of manually-seeded rows (REQ-4).
- No automated cost estimation / billing dashboard (Logfire spans are enough for v1).
- No live re-querying when `service_schedule` is stale — staleness handling deferred to Phase 5 admin review.
- No cross-brand inference (e.g. "BMW 3-series 2010 ≈ BMW 5-series 2010"). One `(brand, model, year-band)` at a time.

## References

- ADR-0024 (Pydantic AI + Vertex AI)
- ADR-0029 (parts demand architecture)
- `docs/specs/ai-fleet-chat/` (chat tool registration pattern)
- `docs/specs/ai-chat-generic-tools/` (FunctionModel test pattern)
- `docs/specs/ai-1-parts-demand-foundation/` (Phase 1; Decision 6 of ADR-0029)
