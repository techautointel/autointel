# Tasks — ai-1-parts-demand-narrative (Phase 4)

Lean overnight track per inline plan in the orchestrator prompt. Spec is detailed,
so we skip planner phase. Single combined commit at end. Single end-of-spec gate.

## T01 — Pydantic schemas for narrative I/O

- **Boundary**: `backend/app/modules/parts/schemas.py`
- **Depends**: —
- **Accept**: `from app.modules.parts.schemas import PartsNarrativeContext, PartsNarrativeResponse` succeeds.
- **Status**: ✅ done

## T02 — Pydantic AI narrative agent

- **Boundary**: `backend/app/modules/parts/narrative.py`
- **Depends**: T01
- **Accept**: `from app.modules.parts.narrative import build_narrative_agent, generate_parts_narrative, PARTS_NARRATIVE_SYSTEM_PROMPT` succeeds; FunctionModel-driven test produces a structured 3-paragraph response.
- **Status**: ✅ done

## T03 — Service helper to build context + drive agent + cache

- **Boundary**: `backend/app/modules/parts/narrative.py`
- **Depends**: T02
- **Accept**: cache hit returns cached payload byte-for-byte with `cache_hit=True`; cache miss invokes agent.
- **Status**: ✅ done

## T04 — Route `GET /parts/narrative`

- **Boundary**: `backend/app/modules/parts/routes.py`
- **Depends**: T03
- **Accept**: 200 happy, 404 byte-exact `{"detail": "no snapshots ingested yet"}` on empty DB, 503 byte-exact `{"detail": "AI narrative temporarily unavailable, dashboard data is still accurate"}` on Gemini failure.
- **Status**: ✅ done

## T05 — Frontend lib + AiNarrativePanel

- **Boundary**: `frontend/src/lib/parts.ts`, `frontend/src/components/Parts/AiNarrativePanel.tsx` (new), `frontend/src/components/Parts/AiNarrativePanel.test.tsx` (new), `frontend/src/routes/_layout/parts-forecast.tsx`
- **Depends**: T04
- **Accept**: panel renders 3 paragraphs from a mocked successful response; renders the friendly-fallback copy on 503.
- **Status**: ✅ done

## T06 — Backend tests + final gate

- **Boundary**: `backend/tests/parts/test_narrative.py` (new)
- **Depends**: T01..T05
- **Accept**: `make check-backend && make check-frontend` green except for the pre-existing `test_index_ddl_constant`.
- **Status**: ✅ done
