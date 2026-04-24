"""Parts bounded-context (AI-1 Phase 1) — service-schedule + demand estimation.

This module implements the AI-1 Parts Demand Foundation phase per the
``ai-1-parts-demand-foundation`` spec. It ships three new tables
(``parts_catalog``, ``service_schedule``, ``parts_demand_estimate``), a
deterministic SQL aggregation function, a Celery refresh task, and the
``/api/v1/parts/*`` REST surface.
"""
