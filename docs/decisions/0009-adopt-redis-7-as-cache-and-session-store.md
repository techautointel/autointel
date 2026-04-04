# 0009 — Adopt Redis 7 as cache, session store, and Celery broker

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

Three adjacent needs land at the same time in the architecture: (1) query-result caching for expensive analytical aggregations over the 2.4M-row vehicle registry (DB-1…DB-6 and QB-1 fan out into multi-second `GROUP BY` + window-function queries even with the indexes specified in `docs/features.md`); (2) a session store for the day-one auth decision in ADR-0007 (signed, server-side, revocable); (3) a broker + result backend for the Celery jobs chosen in ADR-0008. Running three different backends (e.g., Memcached + Postgres session table + RabbitMQ) multiplies operational surface for an MVP team. One component can satisfy all three.

## Decision

Use a single **Redis 7.x** instance to serve three roles:

1. **Query-result cache** — short-TTL entries keyed by endpoint + filter hash, for expensive aggregation reads.
2. **Session store** — backing store for ADR-0007's server-side session cookies.
3. **Celery broker + result backend** — per ADR-0008.

The instance is **self-hosted on the Compute Engine VM per ADR-0010**, co-located with the Celery worker. GCP Memorystore is explicitly deferred for MVP cost control; revisit when ops burden on the self-hosted instance exceeds the Memorystore price delta (for example, if we start needing HA failover, backup/restore automation, or managed version upgrades).

Concrete configuration choices deferred to deployment-time specs: eviction policy (probably `allkeys-lru` for the cache DB, `noeviction` for sessions/broker DBs — split via Redis logical DBs), persistence mode (likely AOF everysec), maxmemory sizing.

## Consequences

### Positive

- One binary, one connection pool, one monitoring dashboard, one backup story — operational consolidation for the MVP.
- Cheaper on a single GCE VM than three Memorystore instances for the same workloads.
- Redis logical DBs (0..15) cleanly separate the three use cases without spinning up separate processes.
- Cache hits on expensive aggregation endpoints turn multi-second queries into sub-10ms responses, directly helping DB-1…DB-6 latency perception.

### Negative / tradeoffs

- Single instance means all three use cases share one failure domain: if Redis goes down, auth sessions, cache, and Celery all degrade simultaneously. Mitigated by co-locating with the worker VM (ADR-0010) so network partition is unlikely, and by session/job designs that can tolerate brief outage (re-login, task retry).
- Self-hosted Redis means we own the ops surface: version upgrades, persistence tuning, memory sizing. Acceptable at MVP; explicitly revisit-able.
- Cache invalidation becomes a per-feature design concern — stale aggregates after a DL-2 re-import must be explicitly flushed. Implementation detail for feature specs.

### Neutral

- Redis 7.x specifically (not 6, not 8) for the feature set we expect to use (client-side caching, improved ACLs, function libraries if needed); no specific 7.x point-release pinned here — deployment ADR will pin.
- Moving to GCP Memorystore later is a connection-string + managed-instance swap; no code changes anticipated.

## Alternatives considered

- **GCP Memorystore (managed Redis)**: rejected as cost-premature. Memorystore's baseline cost for even the smallest standard tier is notably higher than running Redis alongside the worker on an already-provisioned VM, and for MVP traffic we do not need multi-zone HA, managed failover, or automated backups. Revisit when those features start paying for themselves.
- **In-memory LRU (e.g., `cachetools` per FastAPI process)**: rejected. Cloud Run auto-scales the API (ADR-0010), meaning each instance has a cold cache — the hit rate collapses as instance count grows, exactly when we need it most. Also does not solve session or broker needs.
- **Memcached**: rejected. Covers the cache use case adequately but has no session-store primitive (no structured values, no TTL-with-update semantics we need for sliding sessions) and no Celery broker support. Would leave us running Memcached + something-else, undoing the consolidation win.
- **No cache at all (direct Postgres every request)**: rejected. Aggregation queries over 2.4M rows with multi-column `GROUP BY` run in seconds even well-indexed; dashboard-style UIs that re-fire on filter change would feel unusable. Even a 30-second TTL on the most expensive 5–10 endpoints reclaims most of that latency.

## References

- `docs/features.md` — DB-1…DB-6, QB-1 (cache workload), technical requirements section (2.4M-row baseline)
- `docs/findings.md` — 2,404,158 records driving aggregation cost
- ADR-0007 — Session cookies (session-store user)
- ADR-0008 — Celery (broker / result-backend user)
- ADR-0010 — Cloud Run + Compute Engine VM split (placement)
- See ADR-0018 for session storage mechanism (supersedes the Redis-backed session wording in this ADR).
