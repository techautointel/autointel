# 0014 — Use `fastapi-users` with bcrypt for auth

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

ADR-0007 fixed the transport (server-side session cookies, Redis-backed per ADR-0009) but explicitly deferred the library and password-hashing choice to the first auth feature spec. `docs/features.md` now lists AUTH-1..AUTH-4 as P0/P1/P2 work (login/logout, admin-bootstrapped provisioning, password reset, eventual self-registration) — all four flows need registration hooks, login hooks, and password-reset token plumbing that is the exact surface `fastapi-users` covers. SQLAlchemy 2.x is the ORM (ADR-0005), so the auth library must integrate cleanly with `AsyncSession` without re-introducing SQLModel.

## Decision

Adopt `fastapi-users` as the auth library and **bcrypt** (via `passlib[bcrypt]`) as the password hasher.

- `fastapi-users` provides the registration / login / logout / password-reset / user-CRUD router factories and wires into an existing SQLAlchemy `AsyncSession` via its `SQLAlchemyUserDatabase` adapter — matching ADR-0005 directly.
- Session transport remains the server-side cookie from ADR-0007 (`fastapi-users` supports cookie + Redis-backed strategies; JWT-in-cookie is explicitly not used).
- Password hashing: **bcrypt** with library defaults (work factor 12). Chosen over argon2id for battle-testing (since 1999), ubiquity, and adequacy for this threat model (internal SME tooling, no consumer-scale breach surface). `fastapi-users` supports argon2id natively, so the hasher is a configuration flip if the threat model escalates.

## Consequences

### Positive

- Battery-included flows for AUTH-1..AUTH-4 — no hand-rolled registration, login, or reset-token handling.
- Clean `AsyncSession` integration matches ADR-0005; no ORM impedance.
- Cookie transport stays aligned with ADR-0007; no JWT blocklist to maintain.
- bcrypt is universally available, well-understood, and has predictable tuning.

### Negative / tradeoffs

- bcrypt is mildly weaker than argon2id against GPU-parallel attacks; acceptable at current threat model but a known upgrade path.
- `fastapi-users` is a framework-within-a-framework — its router factories prescribe URL shapes and DTOs that we either accept or fight. We plan to accept them.
- Library adds a dependency surface (passlib, the `fastapi-users` packages, httpx-oauth optional extras); each must be kept current with FastAPI/SQLAlchemy compatibility matrices.

### Neutral

- `fastapi-users` is actively maintained with a documented breaking-change policy; major-version bumps are infrequent and well-telegraphed.
- Dependency addition is human-gated per `CLAUDE.md` loop-safety — this ADR captures the intent; the actual `pyproject.toml` edit will be surfaced for approval during the AUTH-1 spec.

## Alternatives considered

- **argon2id (password hash)**: modern PHC-winner with better GPU/ASIC resistance. Rejected for now — bcrypt is adequate at the current threat model, more widely deployed, and `fastapi-users` makes this a reversible config swap. Flagged as an open question (see below).
- **Hand-rolled auth on raw Starlette sessions**: rejected. Re-implements registration, password reset, token expiry, and user-CRUD surfaces that `fastapi-users` already solves; every reinvention is a potential security bug.
- **`Authlib` / `python-social-auth`**: rejected. OAuth/SSO-oriented; overkill for first-party email+password auth at MVP. Revisit if SSO becomes a customer requirement.
- **Keycloak / Ory Kratos (external IdP)**: rejected. Operationally heavyweight — adds a stateful service to deploy, secure, and upgrade for a small SME-facing app. Reconsider when we have multi-tenant SSO needs.

## References

- `docs/features.md` — AUTH-1..AUTH-4 (P0/P1/P2 auth flows)
- ADR-0005 — SQLAlchemy 2.x ORM (integration target for `fastapi-users`)
- ADR-0007 — Server-side session cookies (transport — this ADR resolves its deferred "flow library" and "password hashing" open questions)
- ADR-0009 — Redis 7 session store (backing store for cookie sessions)
- Partial supersede by ADR-0019 for password-hashing choice (library decision remains valid)

## Open questions

- **Password-hash algorithm**: bcrypt vs. argon2id is a reversible choice — `fastapi-users` supports both. Recommend revisiting at the 6-month mark, or immediately if any user data leak / security review flags the choice. Migration path: set a new default hasher; existing bcrypt hashes are re-hashed on next successful login (passlib supports `deprecated="auto"`).
