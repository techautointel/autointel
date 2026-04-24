# 0029 — Parts demand estimation: hybrid LLM-as-knowledge-base + deterministic projection

> Status: accepted
> Date: 2026-04-29
> Deciders: autonomous loop

## Context

`docs/features.md` AI-1 (P0 contract feature, line 153) calls for fleet-wide parts-replacement demand estimation keyed on `GAMYBOS_METAI` and `RIDA`, grouped by brand/model, with an explicit open question on the source of maintenance-schedule data (LLM-generated vs manual matrix vs external API). The Wave 1+2 polish program shipped today's prerequisites: derived `vehicle_age_years` (ADR-0028), fuel_category, ADR-0025 origin classification, and brand-level avg-mileage-by-reg-year curves usable as a projection base. The Pydantic AI + Vertex AI Gemini stack is already in production for `ai-fleet-chat` (ADR-0024) and `ai-chat-generic-tools`, so reusing it for AI-1 carries no new infra cost. We now need to pin (a) where service-schedule knowledge comes from, (b) how the demand signal is computed, (c) where the LLM lives in the render path, and (d) what the dashboard actually exposes — before any spec or implementation lands.

## Decision

Adopt a **hybrid pattern**: Gemini supplies *service-schedule knowledge* via structured function calling (cached), the demand signal is computed *deterministically in SQL* against a Celery-refreshed materialization, and Gemini reappears *only* for human-facing narrative. The LLM is never on the dashboard render path and never produces numbers.

Sub-decisions:

- **A. Pipeline shape**: (1) `lookup_service_schedule(marke, komercinis_pav, year_band) → list[ServiceScheduleEntry]` via Pydantic AI structured output, cached in `service_schedule` table; (2) deterministic SQL computes `due_now` (RIDA mod interval_km within tolerance OR overdue) and `due_within_window` (projected mileage crosses threshold) per vehicle × part; (3) `parts_demand_estimate` table holds `projected_3mo`, `projected_6mo`, `projected_12mo` columns per row; (4) one cached daily Gemini narrative call summarizes the materialized table per dashboard load.
- **B. Service-schedule cache**: granularity `(marke, komercinis_pav, 5-year-band)` — coarser than per-year because publisher schedules are stable within a generation. Hit-rate target ≥95% on top-40 brands after warm-up. No fixed Gemini-call ceiling in v1; measure-first, decide cap in a Phase 2 retrospective. Function-calling output schema is `list[ServiceScheduleEntry]` with `(part_id, interval_km, interval_years, source_confidence: Literal["high","medium","low"])` — no free-text returns.
- **C. Confidence + ensembling**: each schedule lookup runs Gemini twice at different temperatures (0.0 and 0.4); >20% divergence on `interval_km` flags the entry as low-confidence. Dashboard renders demand as **80% confidence-banded ranges**, not point estimates, with the CI derived from mileage-projection variance plus schedule-confidence. Top-40 low-confidence entries are surfaced in an admin opt-in human-review view (Phase 5 polish).
- **D. Parts catalog (v1, 15 parts)**: 10 consumables — oil filter, air filter, cabin filter, oil change, brake pads (front), brake pads (rear), brake fluid, coolant, spark plugs, wiper blades; 5 wear items — timing belt, clutch, alternator, water pump, brake discs (front).
- **E. Forecast windows**: 3 / 6 / 12 months, dashboard-toggleable; all three pre-materialized per row.
- **F. UX lean**: primary audience is Lithuanian parts wholesalers/traders. Lead view is a **regional × part-type aggregate matrix**, with brand × model drill-down for power users and CSV export as a v1 feature (Excel/SAP inventory workflow).
- **G. Refresh cadence**: `parts_demand_estimate` refreshed by a Celery task chained after each monthly snapshot ingest finalize. Dashboard reads the latest snapshot only — no on-request recompute, no LLM in render path.

Refines (not supersedes) ADR-0024 (same Pydantic AI + Vertex AI plumbing, second feature) and ADR-0011 (Logfire spans extended to cover schedule-cache hit-rate and Gemini cost-per-refresh).

## Consequences

### Positive

- LLM is bounded to its strength (domain knowledge mapping + narrative) and excluded from numerical forecasting where it's unreliable. Numbers come from SQL against materialized data.
- Dashboard render path is LLM-free → load latency is bounded by Postgres + Redis, identical to the Wave 1+2 dashboards. No tail-latency surprise from Gemini.
- Cache-then-call shape with `(marke, model, 5-yr-band)` granularity collapses the Gemini call surface from per-vehicle (~2.4M calls — infeasible) to per-distinct-(marke, model, band) — low thousands, refreshable monthly.
- Multi-temperature ensembling + 80% confidence bands give the audience (parts traders) explicit uncertainty signals rather than false-precision point estimates — matches how they already think about inventory risk.
- Reuses the production Pydantic AI + Vertex AI + Logfire + Celery stack with no new infra: all pieces are already proven by `ai-fleet-chat`, the ingest pipeline, and the Wave 1+2 dashboards.
- CSV export + region × part-type matrix-first UX directly maps to the parts-trader workflow (Excel/SAP), reducing onboarding cost vs. a chart-led layout.

### Negative / tradeoffs

- LLM-sourced service-schedule knowledge is unverifiable at scale — the only ground-truth check is the multi-temperature ensemble plus admin opt-in human review on top-40 brands. Long-tail brands carry residual unknown error.
- No fixed Gemini-call cap in v1 means refresh cost is bounded only by the cache-hit rate and the distinct (marke, model, band) cardinality; a sudden ingest of unseen brands could spike Gemini spend before the next retrospective.
- Three forecast windows pre-materialized triples the row payload of `parts_demand_estimate`. At ~2.4M vehicles × 15 parts the table grows large; storage/index cost is real and needs validation in the planner phase.
- LLM as knowledge base (vs. manual matrix or external API) trades verifiability for coverage. A manual matrix would be auditable but lacks the long-tail brand coverage Gemini provides; an external API would be authoritative but introduces a vendor relationship and a per-call cost we cannot currently scope.
- Confidence bands shift the design burden onto the frontend: every demand number must render with a range, every chart axis must encode uncertainty, and the AI narrative must reference the bands honestly. This is a UX commitment, not a flag.

### Neutral

- New module `backend/app/modules/parts/` follows the modular-monolith convention (ADR-0003, ADR-0017); no architectural deviation.
- Adds one Pydantic AI tool to the chat agent's toolset (per ADR-0024 + ai-chat-generic-tools); the tool is callable from chat ("how many timing belts due in Vilnius next quarter?") in addition to driving the dashboard refresh job.
- Reversible at the LLM-source layer: if Gemini schedule quality proves insufficient post-launch, the `service_schedule` table is the contract and can be repopulated by a manual matrix or external-API loader without touching the demand-projection or dashboard code.

## Alternatives considered

- **Manual-matrix-only service schedule (no LLM)**: rejected. A hand-curated `(marke, model, year_band) → schedule` table is auditable but caps coverage at whatever the curator types in. Lithuanian fleet has a long brand tail (post-Soviet imports, Asian and US re-imports per ADR-0025); a manual matrix would either be perpetually incomplete or perpetually stale. Gemini-with-cache gives us coverage now and lets a manual matrix layer in later as an override (the cache table is the contract — anything can populate it).
- **External maintenance-schedule API (e.g., MOTOR / HaynesPro / vehicle-data vendors)**: rejected for v1. Likely authoritative and audit-friendly, but introduces a vendor relationship, contract negotiation, per-call cost on a 2.4M-row dataset, and a data-residency review. Defer to a Phase 3+ ADR if Gemini-sourced schedule quality proves inadequate at scale.
- **LLM in the render path (no materialization, Gemini per dashboard load)**: rejected. Tail latency, cost-per-view, and cache-coherence problems all worse than the materialized-then-narrate pattern. Materializing decouples freshness (monthly ingest cadence) from view performance.
- **LLM as numerical forecaster (let Gemini estimate counts directly)**: rejected. LLMs are unreliable on numerical reasoning and the audience (parts traders) needs reproducible, auditable counts. SQL on a materialized table gives both. Confirmed by the Pydantic AI + Vertex docs and field reports — structured-output for knowledge mapping is in-distribution; multi-step numerical projection is not.
- **Single forecast window (12mo only) instead of 3/6/12**: rejected. Parts-trader inventory cycles vary by part class — consumables turn over in months, wear items in quarters — and a single window would force the wrong granularity on half the catalog. The pre-materialized 3-column table costs storage but eliminates client-side recomputation.
- **Brand × model lead view, region as drill-down (inverse of decision F)**: rejected. Parts traders allocate inventory by warehouse region first, then by SKU; the regional-matrix-first layout matches their decision flow. Brand × model is the power-user drill-down, not the headline.

## References

- `docs/features.md` AI-1 (line 153) — feature spec source; this ADR resolves the listed open question on schedule-data source.
- ADR-0024 — Pydantic AI + Vertex AI Gemini Pro stack (**refined**: same plumbing now drives a second feature; new tool `lookup_service_schedule` registered alongside the existing chat tools).
- ADR-0011 — Sentry + Logfire (**refined**: spans added for `service_schedule` cache hit-rate and Gemini cost-per-refresh on the parts-demand Celery task).
- ADR-0025 — Origin classification using registration-date signals (consumed by the regional-aggregation lens).
- ADR-0028 — Production-year bucketing on derived field (`vehicle_age_years` is the projection base).
- `docs/specs/vehicle-age-fallback/` — derivation of `vehicle_age_years`.
- `docs/specs/polish-brand-model/` — avg-mileage-by-reg-year curves used for mileage projection.
- ADR-0008, ADR-0009 — Celery + Redis (host the `refresh_parts_demand_estimate` task).

## Open questions

- **Gemini-call ceiling**: should v1 ship with a hard per-refresh budget cap (e.g., max N distinct lookups per ingest) or stay measure-first? Defer to Phase 2 retrospective once the first month's cache-hit rate is observed.
- **Storage envelope on `parts_demand_estimate`**: 2.4M × 15 parts × 3-window columns is a large materialization. Planner phase must validate index strategy and partitioning posture before the first migration lands.
- **Admin human-review surface scope**: Phase 5 polish flags low-confidence top-40 entries — ADR doesn't pin whether reviews write back to `service_schedule` directly or to a `service_schedule_override` companion table. Defer to the spec/planner.
