# 0019 — Use Argon2id via pwdlib for password hashing

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

ADR-0014 adopted `fastapi-users` with bcrypt (via `passlib[bcrypt]`) and flagged the bcrypt-vs-argon2id hasher choice as an open question to revisit. Since that ADR, `fastapi-users` 15.x shipped with `pwdlib` and **Argon2id** as its default hasher — bcrypt is no longer the zero-friction path, and keeping it would require a custom `PasswordHelper` override. User has explicitly confirmed Argon2 is acceptable, so the open question can be closed now, before the AUTH-1 login flow ships and any production hashes are written.

## Decision

Use **Argon2id** via `pwdlib` (the `fastapi-users` 15.x default) as the password-hashing algorithm. This is a partial supersede of ADR-0014: the `fastapi-users` library adoption remains valid; only the hasher pin changes. `bcrypt` / `passlib[bcrypt]` is removed from runtime dependencies as unused.

- Algorithm: Argon2id with `pwdlib` library defaults (time, memory, parallelism parameters shipped by `pwdlib`).
- No custom `PasswordHelper` override — use the stock `fastapi-users` 15.x `PasswordHelper`.
- Since this decision lands before AUTH-1 writes any production hashes, no hash-migration path (`deprecated="auto"`) is needed for existing users.

## Consequences

### Positive

- Argon2id is the 2015 Password Hashing Competition winner, explicitly designed for GPU/ASIC resistance — strictly stronger than bcrypt against modern hardware-parallel attacks.
- Zero library-configuration code: tracking the upstream default means less maintenance surface (no `PasswordHelper` subclass to keep in sync with `fastapi-users` releases).
- Removes `bcrypt` / `passlib[bcrypt]` from the dependency tree — one fewer transitive surface to monitor for CVEs.
- Closes the open question left by ADR-0014 before any hashes are written to the users table.

### Negative / tradeoffs

- Argon2id is younger than bcrypt (2015 vs. 1999) and therefore less field-hardened by sheer deployment-years; accepted tradeoff given its PHC-winner pedigree and the `pwdlib` abstraction.
- Argon2 has tunable memory/time cost parameters that interact with host sizing — if we ever tighten parameters beyond `pwdlib` defaults, we must validate against Cloud Run (ADR-0010) memory limits.

### Neutral

- Dependency addition (`pwdlib` if not already pulled transitively by `fastapi-users` 15.x) and `bcrypt` removal are human-gated per `CLAUDE.md` — this ADR captures intent; the `pyproject.toml` edits will be surfaced during AUTH-1 implementation.
- Cookie transport (ADR-0007) and session storage (ADR-0018) are unaffected; only the password-at-rest hash algorithm changes.

## Alternatives considered

- **Keep bcrypt (status quo from ADR-0014)**: rejected. Now that `fastapi-users` 15.x defaults to Argon2id, keeping bcrypt requires a custom `PasswordHelper` override — inverting the original "use library defaults" rationale. The marginal threat-model upgrade to Argon2id plus the maintenance-burden reduction together swing the tradeoff that originally favored bcrypt.
- **scrypt**: rejected. Less widely vetted than either bcrypt or Argon2id; not the `pwdlib` / `fastapi-users` default; no operational reason to diverge from the upstream default toward a third, less-reviewed algorithm.
- **SHA-based KDFs (e.g., PBKDF2-HMAC-SHA256, raw SHA-512)**: rejected. Fast hash families are unsuitable for password storage — they lack the memory-hardness that defeats GPU/ASIC attacks; PBKDF2 is acceptable only where FIPS compliance forces it, which is not our constraint.

## References

- `docs/features.md` — AUTH-1..AUTH-4 (auth flows that will first write password hashes)
- Supersedes the password-hashing portion of [ADR-0014](./0014-use-fastapi-users-with-bcrypt-for-auth.md) — the `fastapi-users` library adoption decision remains valid
- ADR-0007 — server-side session cookies (auth transport, unaffected)
- ADR-0018 — Postgres-backed sessions (session store, unaffected)
- Password Hashing Competition (2015) — Argon2 winner selection rationale
