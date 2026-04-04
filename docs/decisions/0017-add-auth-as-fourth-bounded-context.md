# 0017 — Add `auth` as a fourth bounded context

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

ADR-0003 enumerated three bounded contexts — `ingestion`, `analytics`, `recommendations` — one per feature family in `docs/features.md`. Since then, ADR-0007 (server-side sessions day-one) and ADR-0014 (`fastapi-users` + bcrypt) have made auth a real feature family with its own P0/P1/P2 backlog (AUTH-1..AUTH-4: login, admin-bootstrapped user provisioning, password reset, eventual self-registration). Auth now owns its own routes, persistent `User` model, session-strategy adapter, and an admin seed CLI — exactly the shape ADR-0003 defined a module for. Without a dedicated module, AUTH work would either sprawl across `core/` (violating the "cross-cutting only" discipline) or scatter across ad hoc files under `api/`, making per-task `Boundary:` globs impossible to express cleanly.

## Decision

Extend ADR-0003's module enumeration to include a fourth bounded context: **`auth`**, at `backend/app/modules/auth/`, following the same `routes.py` / `models.py` / `schemas.py` / `services.py` scaffold as the other three modules.

- `auth` owns AUTH-1..AUTH-4 from `docs/features.md` and all supporting artifacts: the `User` SQLAlchemy model, the `fastapi-users` router wiring, the session-strategy adapter, password-hash configuration, and the admin-seed CLI.
- ADR-0003's rules apply unchanged: one `APIRouter` exported from `auth/routes.py`, mounted in `main.py`; `core/` stays reserved for cross-cutting concerns (config, db, deps, exceptions, logging); other modules may import `auth.models` read-only (e.g., for `user_id` joins) but never import `auth.services`.
- ADR-0003 remains `accepted`. This ADR **extends** its enumeration; it does not supersede it.

## Consequences

### Positive

- Backend module layout now aligns 1:1 with the feature-family taxonomy in `features.md` (AUTH-*, DL-*, DB-*/QB-*, AI-*).
- AUTH tasks get a trivially-expressible `Boundary:` glob: `backend/app/modules/auth/**`. The implementer cannot accidentally leak auth concerns into `core/` or other modules.
- Future features that need a caller identity (QB-1 saved queries, AI-3 per-region recommendations) import `auth.models.User` from a stable, obvious location.

### Negative / tradeoffs

- One more module to maintain: another folder, another test directory (`backend/tests/auth/`), another APIRouter mount line in `main.py`.
- Crossing the module boundary for `user_id` joins (analytics wants to attribute a saved query to a user) still follows ADR-0003's "import models, never services" rule — small amount of query duplication if multiple modules need the same join.

### Neutral

- Module boundary is reversible: if AUTH later collapses to a thin wrapper, merging it into `core/` is a directory move. The decision is cheap at current scale.
- No change to naming convention, scaffold shape, or cross-module rules defined in ADR-0003.

## Alternatives considered

- **Put auth under `core/` as a cross-cutting concern**: rejected. Auth has its own HTTP routes, its own persistent model (`User`), and its own feature backlog (AUTH-1..AUTH-4) — it behaves like a module, not a shared utility. Placing it in `core/` would violate ADR-0003's explicit "cross-cutting only" rule and dilute `core/` into a junk drawer.
- **Leave auth spread across `core/` and an ad hoc `api/` folder**: rejected. This breaks ADR-0003's boundary rule, leaves per-task Boundary globs undefined, and invites the implementer to drift into unrelated files during AUTH-* tasks.
- **Create a separate top-level package outside `modules/` (e.g., `backend/app/auth/`)**: rejected. Inconsistent with ADR-0003's enumeration — all bounded contexts live under `modules/`. A top-level outlier makes the taxonomy harder to teach and breaks the `backend/app/modules/<context>/**` Boundary pattern.

## References

- ADR-0003 — Modular-monolith backend layout (**extends**: adds `auth` as a fourth module under the same rules)
- ADR-0007 — Server-side session cookies (the day-one auth decision driving this module)
- ADR-0014 — `fastapi-users` + bcrypt (the library housed in this module)
- `docs/features.md` — AUTH-1..AUTH-4 (the feature family this module owns)
- `CLAUDE.md` — `## Stack` → Backend layout bullet
