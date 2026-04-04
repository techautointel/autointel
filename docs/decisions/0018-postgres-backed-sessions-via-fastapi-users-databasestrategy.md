# 0018 — Use Postgres-backed sessions via `fastapi-users` `DatabaseStrategy`

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

ADR-0007 fixed the auth transport (signed, `HttpOnly`, `Secure`, `SameSite=Lax` server-side session cookies) and named Redis as the session store. ADR-0009 enumerated three Redis roles: cache, session store, Celery broker/result. ADR-0014 then picked `fastapi-users` as the library. The implementation wrinkle is that `fastapi-users` 13.x ships two session strategies out of the box — `DatabaseStrategy` (Postgres) and `JWTStrategy` — but **not** a Redis strategy. Rolling a custom Redis `Strategy` is a small amount of code but an ongoing maintenance surface (compat with every `fastapi-users` minor release), and the MVP workload (internal SME tooling, single tenant, analytical read traffic) does not need sub-millisecond session lookup. Postgres already holds the `User` table (AUTH-2, ADR-0005), so colocating sessions in the same DB simplifies transactional invariants — most notably cascading session deletion when a user is deleted, expressible as a FK with `ON DELETE CASCADE`.

## Decision

Persist authenticated-session state in **Postgres** via `fastapi-users` `DatabaseStrategy` against a dedicated `session_tokens` table, not in Redis.

- The `session_tokens` table carries a FK to `users.id` with `ON DELETE CASCADE` so user deletion transactionally removes all sessions.
- ADR-0007's cookie transport rules (`HttpOnly`, `Secure`, `SameSite=Lax`, signed) remain in force unchanged. Only the "Redis-backed" note in ADR-0007 is deviated from by this ADR — ADR-0007 itself stays `accepted`.
- Redis keeps its remaining two roles from ADR-0009: **query-result cache** and **Celery broker + result backend**. Redis no longer serves as a session store. ADR-0009 is not superseded; its "session store" purpose is removed and a cross-reference to this ADR is appended.
- A periodic cleanup task (expired session rows) is added to the Celery Beat backlog — implementation deferred to the AUTH-1 / AUTH-2 feature specs.

## Consequences

### Positive

- No custom `fastapi-users` Redis strategy to author or maintain across library upgrades.
- Cascading session deletion on user deletion is a one-line FK constraint — no application-layer cleanup on the auth hot path.
- Redis's failure surface shrinks: an outage takes down cache + Celery only, not authenticated sessions. Logged-in users remain logged in during a Redis incident.
- Session state is inside the same transactional boundary as user state — race-free for AUTH-2 admin provisioning and (future) deactivation flows.

### Negative / tradeoffs

- Session validation reads hit Postgres, which is slower than Redis for single-row lookups (~sub-millisecond Redis vs. low-millisecond Postgres on a warm index). Acceptable — session validation is not the hot path for an analytical read workload, and the Postgres row lookup is by primary key with full index coverage.
- `session_tokens` grows over time and needs a periodic purge of expired rows. Added to the Celery Beat backlog; not a hot-path concern but must not be forgotten.
- Two session-lookup shapes are now possible in the codebase (Redis for any ad hoc short-lived token needs, Postgres for auth sessions) — docs and ADR cross-refs must keep the distinction clear.

### Neutral

- Reversible: if the hit rate on session validation ever becomes material, switching to a custom Redis strategy is a config swap plus a data copy. No code outside the strategy adapter changes.
- No change to ADR-0007's cookie attributes or ADR-0014's password-hash choice.

## Alternatives considered

- **Implement a custom Redis-backed `fastapi-users` strategy**: rejected. Adds maintenance cost (compat with every `fastapi-users` minor release) for a benefit — sub-millisecond session lookup — that the MVP analytical workload does not need. DB-backed is adequate and strictly simpler.
- **Hand-rolled cookie-to-Redis lookup, bypassing `fastapi-users`' Strategy abstraction**: rejected. Reinvents the exact abstraction `fastapi-users` already provides, forfeits the library's registration / reset / user-CRUD integration, and is a latent security-bug surface.
- **Switch to JWT (`JWTStrategy`) instead of server-side sessions**: rejected. Directly contradicts ADR-0007's core decision (revocable server-side sessions, no JWT blocklist). Not an option without superseding ADR-0007.
- **Separate session store (SQLite file, dedicated KV store)**: rejected. Adds infrastructure (another file to back up, another process to run, or another managed service to pay for) without solving a problem Postgres does not already solve.

## References

- ADR-0005 — SQLAlchemy 2.x (ORM hosting the `session_tokens` table)
- ADR-0007 — Server-side session cookies (**partial override**: the "Redis-backed" wording is deviated from by this ADR; cookie transport rules remain in force)
- ADR-0009 — Redis 7 roles (**partial override**: the "session store" role is removed; cache + Celery broker roles are unchanged)
- ADR-0014 — `fastapi-users` + bcrypt (the library whose `DatabaseStrategy` is used here)
- `docs/features.md` — AUTH-1 (login/logout), AUTH-2 (admin user provisioning)
