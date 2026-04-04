# 0008 — Adopt Celery with Redis broker for background jobs

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

Several backlog features require work that cannot run inside a request/response cycle. DL-2 (incremental data updates, `docs/features.md`) specifies monthly CSV re-imports of a ~1GB / 2.4M-row file; AI-1 (parts-demand estimation) requires aggregation over the full fleet partitioned by brand/model/region, which is too slow for a synchronous HTTP handler; and follow-up AI/analytics features will likely need scheduled aggregation refreshes. We need a job runner that (a) survives API process restarts, (b) supports scheduling, and (c) has an ergonomic story for routing, retries, and rate-limits when the feature set grows.

## Decision

Use **Celery** as the background-job framework, with **Redis 7** (the single instance from ADR-0009) as both broker and result backend. The Celery worker process runs on the Compute Engine VM described in ADR-0010, co-located with Redis to minimize broker latency. Celery Beat handles scheduled jobs (monthly re-imports, periodic refreshes).

Concrete use cases this unlocks:

- DL-2 monthly CSV re-import (long-running, must survive restarts).
- AI-1 parts-demand calculations (CPU-bound, minutes-scale).
- Scheduled aggregation refreshes (periodic, chained tasks).

Implementation details (task serialization format, retry policy, queue names, beat schedule) deferred to feature-level specs.

## Consequences

### Positive

- Jobs survive API / worker restarts — broker persistence in Redis handles restart recovery.
- Rich ecosystem: chains, groups, chords, rate-limits, routing to dedicated queues when features grow.
- Celery Beat covers the scheduling need without adding a second tool (APScheduler, cron).
- Re-uses the Redis instance from ADR-0009 — no net-new infrastructure.

### Negative / tradeoffs

- Celery's operational surface is non-trivial: task serialization pitfalls (cannot pass ORM sessions), worker lifecycle, prefetch tuning, and "stuck task" debugging all need operator familiarity.
- Redis as a Celery broker is fine at MVP scale but not the strongest choice for strict delivery guarantees; if job criticality rises we may migrate to RabbitMQ in a superseding ADR.
- Adds a separate process class (worker + beat) to the deployment matrix (ADR-0010 accounts for this by placing them on the Compute Engine VM).

### Neutral

- Reading an ORM object in a Celery task requires opening a fresh session inside the task — a convention to document in feature specs, not an architectural blocker.
- Result backend (Redis) is used for chain/chord coordination; if we later only need fire-and-forget tasks, we can disable the result backend without changing this ADR.

## Alternatives considered

- **RQ (Redis Queue)**: rejected. Lighter and simpler than Celery, which is appealing today, but it lacks native scheduling (needs rq-scheduler as a second component), has a thinner routing/rate-limit/chain ecosystem, and tends to hit its ceiling exactly when the feature set grows — which is precisely what DL-2 + AI-1 + scheduled refreshes signal is coming.
- **Dramatiq**: rejected. A reasonable middle ground (better ergonomics than Celery, richer than RQ), but the ecosystem — monitoring (Flower), operational runbooks, Stack Overflow coverage, integration recipes — is materially smaller. In an agent-implemented codebase where implementers lean on recipes and community artifacts, the smaller surface area raises retry-budget risk in `/loop`.
- **FastAPI `BackgroundTasks`**: rejected. In-process only, does not survive restart, no scheduling, no retries — unsuitable for a 2.4M-row re-import or minutes-scale recommendation calculations. Fine for "send this email after the response" and nothing heavier.
- **APScheduler (standalone, no broker)**: rejected. Solves scheduling but not distributed execution: a single-process scheduler is either a SPOF or needs coordination, and it does not give us retries / routing / result aggregation. Would need to be paired with something else, reinventing half of Celery.

## References

- `docs/features.md` — DL-2 (monthly re-imports), AI-1 (parts-demand calculations)
- ADR-0009 — Redis 7 (broker + result backend used by this ADR)
- ADR-0010 — Cloud Run + Compute Engine VM split (worker placement)
