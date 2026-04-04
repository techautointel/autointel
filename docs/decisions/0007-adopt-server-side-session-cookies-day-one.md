# 0007 — Adopt server-side session cookies for auth from day one

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

`docs/features.md` states "Open access for now, multi-user with login planned later" — deferring auth entirely. That file is frozen and cannot be edited, but per the ADR policy in `CLAUDE.md` ("Write an ADR when a decision … changes the runtime stack"), this ADR explicitly overrides that deferral: authentication is required from day one, because downstream features (QB-1 saved queries, AI-3 tailored recommendations, any per-tenant dashboard state) depend on an identifiable caller, and retrofitting auth after multiple endpoints have shipped is materially harder than wiring it in at the first endpoint. The app is a single-/small-tenant internal analytics tool, not a public B2C product, so the auth surface is narrow and server-stateful sessions fit the shape better than stateless tokens.

## Decision

Use server-side session cookies for authentication: signed, `HttpOnly`, `Secure`, `SameSite=Lax`. Session state is stored in Redis (the shared cache instance per ADR-0009). Sessions are revocable by deleting the session record; CSRF risk is mitigated by `SameSite=Lax` plus same-origin API calls.

Implementation details deliberately deferred to feature-level specs:

- Password hashing scheme (argon2id vs. bcrypt) — decided when the first login flow is spec'd.
- Flow library (fastapi-users, authlib, hand-rolled) — decided in the auth feature spec.
- Session expiry, sliding vs. absolute, idle timeout — decided in the auth feature spec.
- Cookie name, domain scoping, rotation policy — decided in the auth feature spec.

## Consequences

### Positive

- Sessions are revocable on demand (delete the Redis key) — JWT cannot match this without a separate blocklist.
- `HttpOnly` cookies are not reachable from JavaScript, defusing the XSS-exfiltration class of token-theft bugs.
- `SameSite=Lax` + same-origin API calls gives CSRF safety without the double-submit-token dance.
- Session payload lives server-side, so it can grow (roles, tenant, feature flags) without bloating every request header.
- Redis is already chosen as cache + Celery broker (ADR-0009), so no new infra component.

### Negative / tradeoffs

- Overrides `docs/features.md`'s "auth deferred" stance; any spec written before this ADR lands (especially DL-1 endpoints) needs a recheck on whether it assumed open access.
- Sessions require a live Redis connection on every authenticated request — Redis availability becomes part of the auth hot path (acceptable given ADR-0009 already makes Redis load-bearing).
- Cookie-based auth does not trivially extend to non-browser clients (CLI tools, cross-origin SPAs); if a public API surface appears later, a supplementary token scheme will be needed.

### Neutral

- Day-one auth does not mean day-one UI; endpoints can be gated and seeded with a single dev user until a login feature spec lands.
- Implementation detail deferrals are bounded (hashing / library / expiry only) — the architectural shape is fixed here.

## Alternatives considered

- **JWT bearer tokens**: rejected because stateless tokens only pay off at scale (multi-service, independent verification) and this is a single-tenant monolith — we gain nothing and lose revocability, forcing a separate JWT-blocklist in Redis anyway, which re-invents sessions with extra steps. JWTs also push secret-rotation complexity onto every client.
- **OAuth via external provider (Google / Microsoft SSO) day-one**: rejected as premature. It couples the MVP to an external identity provider, a client-registration workflow, and redirect-URI configuration per environment, all before we know who the real end users are (SME transport companies may or may not have Google Workspace / M365). Revisit when the first customer's identity story is known.
- **Continue deferring auth per features.md**: rejected because several backlog features (QB-1 saved filters, AI-3 per-region recommendations, any usage logging) implicitly assume a caller identity, and retrofitting auth after endpoints ship means rewriting their shape (adding `user_id` to DTOs, gating routes, migrating seed data). Cheaper to pay the cost once, now.

## References

- `docs/features.md` — "Open access for now, multi-user with login planned later" (explicitly overridden here)
- `CLAUDE.md` — ADR policy requiring ADR for stack / hard-to-reverse decisions
- ADR-0009 — Redis 7 (session store used by this ADR)
- See ADR-0018 for session storage mechanism (supersedes the Redis-backed session wording in this ADR).

## Open questions

- Should early specs already in flight (notably DL-1 ingestion endpoints) be written as auth-gated, or is an admin-only bootstrap acceptable? Flag for the first feature spec after this ADR lands.
- What's the dev-mode bypass (a single seeded admin user? a `DEV_SKIP_AUTH=true` env flag?) — defer to the auth feature spec, but keep visible so it does not get invented ad hoc.
