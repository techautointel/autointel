# 0011 — Adopt Sentry and Logfire for observability

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

The platform is heading toward production deployment on GCP (ADR-0010) with a FastAPI API, a Celery worker, and a Cloud SQL Postgres. Once feature work starts landing on `main`, we need two distinct observability capabilities: (a) an "is something broken" alerting + error-aggregation story for user-facing failures, and (b) a "what is the system actually doing right now" structured-logging + distributed-tracing story for debugging performance and correctness in production. One tool that does both mediocrely is worse than two tools each doing one thing well. The `.env.example` already scaffolds `SENTRY_DSN`, signaling prior intent toward Sentry; Logfire (Pydantic's observability product) has native instrumentation for FastAPI, Pydantic, and SQLAlchemy — exactly our stack.

## Decision

Adopt **two complementary tools**:

- **Sentry** for error tracking, crash reports, and user-facing alerts. Wired via `sentry-sdk[fastapi]` integration, DSN from `SENTRY_DSN` env var (already scaffolded in `.env.example`). Also covers the Celery worker via `sentry-sdk[celery]`.
- **Logfire** for structured logging, distributed tracing, and runtime observability. Uses Pydantic Logfire's native FastAPI / Pydantic / SQLAlchemy instrumentations, plus manual spans around Celery task boundaries.

Mental model: **Sentry answers "what's broken"; Logfire answers "what's happening."** They are not redundant — Sentry's value is aggregation, deduplication, alerting, release tracking; Logfire's value is high-cardinality structured events with correlated traces. Both are SaaS, both have generous free tiers for MVP traffic.

Implementation details (sampling rates, PII scrubbing rules, release tagging, alert routing) deferred to feature-level specs.

## Consequences

### Positive

- Errors auto-aggregate in Sentry with stack traces, release info, and breadcrumbs — no hand-rolled alerting needed.
- Logfire gives us OpenTelemetry-compatible traces without us operating OTLP collectors, Tempo, or Grafana.
- Both tools have first-class FastAPI integrations; ingestion is a few lines of setup, not a multi-week project.
- SaaS ops surface is near zero — no self-hosted log aggregator to keep alive.

### Negative / tradeoffs

- Two vendors means two sets of credentials, two billing lines, and two dashboards the team must check. Acceptable at MVP; revisit if the team expresses context-switching pain.
- Both are external SaaS — PII scrubbing becomes load-bearing since the vehicle registry contains anonymized owner data (per `docs/findings.md`). Configuration-level concern, not a blocker, but must be explicit in feature specs.
- SaaS pricing scales with event volume; a noisy bug in a hot Celery loop can blow through the free-tier quota fast. Sampling and rate-limiting need to be set from day one.

### Neutral

- Sentry and Logfire are independently swappable later — each replaces one role (errors / traces) without forcing the other to change. Vendor lock-in is low.
- Both tools ingest data via environment variables (`SENTRY_DSN`, `LOGFIRE_TOKEN`) — secrets management story from ADR-0010's open questions covers both uniformly.

## Alternatives considered

- **Sentry alone**: rejected. Sentry is excellent at errors and adequate at performance monitoring, but its tracing model is less rich than Logfire's Pydantic-native structured events. We would end up augmenting it with ad-hoc structured logging to stdout and losing the correlation story Logfire gives for free.
- **Logfire alone**: rejected. Logfire's alerting and error-grouping story is weaker than Sentry's; it focuses on observability, not incident response. Relying on Logfire for "notify us when users see 500s" means building alerting rules that Sentry ships out of the box.
- **OpenTelemetry + Grafana / Tempo / Loki (self-hosted)**: rejected. More plumbing than value at MVP scale — we would operate the collector, storage backend, and dashboard, all to land where Sentry + Logfire start. Revisit if data-sovereignty concerns force us off SaaS, or if spend crosses a self-hosting break-even.
- **Datadog / New Relic**: rejected as cost-prohibitive. Both are excellent, unified observability platforms, but their MVP-tier pricing dwarfs Sentry+Logfire combined, and we do not need their APM features (deep host metrics, synthetic monitoring, log archival) at current scale.

## References

- `.env.example` — `SENTRY_DSN` scaffold (existing intent)
- ADR-0003 — Modular-monolith layout (where instrumentation hooks land — `core/logging.py`)
- ADR-0010 — GCP deployment (the environment these tools observe)
- See ADR-0024 — refines this ADR by extending observability scope to chat turns (per-turn Logfire span with prompt/completion-token counts, tool-call count, status).
