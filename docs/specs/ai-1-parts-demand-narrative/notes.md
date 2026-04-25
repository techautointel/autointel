# Notes — ai-1-parts-demand-narrative (Phase 4)

Lean-mode overnight run. Skipped planner phase (spec was detailed),
skipped TDD-red, skipped dispatched reviewer. Single end-of-spec gate.

## Summary

- Added `PartsNarrativeContext`, `PartsNarrativeResponse`,
  `PartsNarrativeAgentOutput`, plus the supporting nested types
  (`PartsNarrativePartTotal`, `PartsNarrativeRegionTotal`,
  `PartsNarrativeAnomaly`, `PartsNarrativeTotals`) to
  `backend/app/modules/parts/schemas.py`.
- Created `backend/app/modules/parts/narrative.py` housing:
  - `PARTS_NARRATIVE_SYSTEM_PROMPT` — frozen prompt; numbers forbidden,
    3-paragraph contract, English only, Anomalies-empty fallback copy
    explicitly pinned.
  - `build_narrative_agent` / `reset_narrative_agent_for_tests` — lazy
    Pydantic AI singleton + test seam, mirroring chat agent pattern.
  - `build_narrative_context` — deterministic SQL aggregation for
    top-5 parts, top-10 regions, totals, previous snapshot, and
    anomaly classification (>2x previous OR new entries).
  - `generate_parts_narrative` — Redis cache hit/miss orchestrator with
    24h TTL and key `parts:narrative:v1:{snapshot_date}`.
- Added `GET /api/v1/parts/narrative` to
  `backend/app/modules/parts/routes.py`. 404 byte-exact on empty
  state, 503 byte-exact on Gemini failure (`GoogleAPIError`,
  `ModelHTTPError`, `UnexpectedModelBehavior`, `UserError`, plus a
  catch-all fallback that re-raises as 503).
- Frontend:
  - `lib/parts.ts` — `partsNarrativeQueryOptions`, typed
    `PartsNarrativeUnavailableError` mapped from 503,
    narrative-specific `fetchNarrativeJson` helper.
  - `components/Parts/AiNarrativePanel.tsx` — replaces the Phase-1
    `AiNarrativePlaceholder`. Renders 3 paragraphs (with section
    headings), Cached/Fresh badge, last-generated timestamp, and the
    503 friendly-fallback path renders the byte-exact unavailability
    copy.
  - `routes/_layout/parts-forecast.tsx` — mounts `AiNarrativePanel`
    instead of the placeholder.
  - Deleted `AiNarrativePlaceholder.tsx` and its test.

## Decisions / surprises

- Redis cache failures degrade gracefully — corrupt cache payloads
  log + refresh; SET errors are swallowed. Cache is an optimisation,
  not a correctness boundary.
- The narrative agent uses `output_type=PartsNarrativeAgentOutput`
  (subset of `PartsNarrativeResponse` — no metadata fields). The
  service helper wraps the agent output with `snapshot_date`,
  `generated_at`, `model_id`, `cache_hit` to build the wire payload.
- `Row.count` collides with the SQLAlchemy `Row.count` builtin
  method — used `row._mapping["count"]` instead, matching the
  existing pattern in `services.demand_summary`.
- Existing `parts-forecast` route test now mocks the narrative
  endpoint with a 503 stub by default so the panel renders its
  friendly-fallback copy without needing a live LLM fixture per
  test. The pre-existing widget testid was renamed from
  `widget-ai-narrative-placeholder` to `widget-ai-narrative`.
- Pre-existing `tests/modules/vehicles/test_stream_ingest_perf.py::test_index_ddl_constant`
  was already failing before this work and was confirmed out of
  scope by the orchestrator.

## Final gate

- `make check-backend`: 971 passed / 1 pre-existing fail
  (`test_index_ddl_constant`) / 620 skipped (testcontainers,
  expected) / 2 xfailed / 1 xpassed.
- `make check-frontend`: 107 test files, 939 passed, 2 skipped, 0 failed.
