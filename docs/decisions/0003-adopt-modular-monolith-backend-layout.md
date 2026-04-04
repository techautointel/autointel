# 0003 — Adopt modular-monolith layout for the backend

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

`docs/features.md` already partitions the work into three coherent feature families — Data Layer (DL-1…DL-3, ingestion), Dashboards + Query Builder (DB-1…DB-6, QB-1, analytics reads), and AI/Recommendations (AI-1…AI-3) — and these families have genuinely different shapes (write-heavy batch jobs vs. read-heavy aggregation vs. ML/LLM-driven inference). A flat `backend/app/{routes,models,services}/` layout would force every spec to add files into the same shared folders, causing merge collisions and making it hard for the autonomous loop to express the per-task `Boundary:` glob (see `CLAUDE.md` → Conventions → Task shape) — a key safety mechanism that prevents the implementer from drifting outside its scope. We need a layout where bounded contexts map 1:1 to feature families, so a task's Boundary becomes a single `backend/app/modules/<context>/**` glob.

## Decision

Adopt a modular-monolith layout under `backend/app/`:

```
backend/app/
  core/                          # cross-cutting only
    config.py                    # settings/env
    db.py                        # engine + session factory
    deps.py                      # FastAPI dependencies
    exceptions.py                # shared error types + handlers
    logging.py                   # logger setup
  modules/
    ingestion/                   # bounded context for DL-*
      routes.py                  # one APIRouter
      models.py                  # SQLModel tables owned by this context
      schemas.py                 # Pydantic request/response DTOs
      services.py                # use-cases / orchestration
    analytics/                   # bounded context for DB-*, QB-*
      routes.py
      models.py
      schemas.py
      services.py
    recommendations/             # bounded context for AI-*
      routes.py
      models.py
      schemas.py
      services.py
  main.py                        # mounts each module's APIRouter
```

Rules:

- Each module exports a single `APIRouter`; `main.py` is the only place that imports them.
- `core/` is reserved for genuinely cross-cutting concerns. Helpers used by exactly one module live in that module, not in `core/`.
- Cross-module data access: a module may **import another module's `models.py` read-only** for joined queries, but **never imports another module's `services.py`**. Read paths that need to stitch contexts together (e.g., recommendations reading from analytics) live in the *reader* module's services.
- New bounded contexts are created when a new feature family appears in `features.md`, not opportunistically.

## Consequences

### Positive

- Per-task `Boundary:` globs become trivially expressible: `backend/app/modules/ingestion/**` for a DL-* task, `backend/app/modules/analytics/**` for a DB-*/QB-* task. The implementer cannot accidentally edit unrelated modules.
- Module ownership matches the way features.md is already organized, so planners do not need to invent a second taxonomy.
- Each module is small and testable in isolation; `backend/tests/<feature>/` mirrors `backend/app/modules/<feature>/`.
- A future extraction (e.g., recommendations becomes a separate service) is a directory move plus an HTTP boundary — not a refactor through hundreds of files.

### Negative / tradeoffs

- Cross-module read queries (recommendations reading vehicle data from analytics) are awkward: the rule "import models, never services" puts query construction in the reader, which can duplicate small joins. Acceptable at our scale; revisit if duplication exceeds ~3 sites.
- `core/` will attract drive-by additions ("this is sort of cross-cutting"); without discipline it rots into a junk drawer. Mitigation: PR/review checklist asks "is this used by ≥2 modules today?" — if no, it goes in the module.
- Slight ceremony cost on day one: even a tiny endpoint requires `routes.py` + `schemas.py` in its module rather than a single file.

### Neutral

- Bounded-context names are not load-bearing; renames are local. Initial set: `ingestion`, `analytics`, `recommendations`.
- Test layout mirrors module layout (`backend/tests/ingestion/`, etc.); no change to the existing pytest convention in `CLAUDE.md`.

## Alternatives considered

- **Flat layout** (`routes/`, `models/`, `services/` at the top level): rejected because every spec adds files to the same three folders, multiplying merge-conflict risk in the autonomous loop and making per-task Boundary globs either too narrow (single file) or too wide (whole folder). Works fine at <5 endpoints, breaks at our planned ~20.
- **Hexagonal / clean / onion architecture** (ports + adapters, application/domain/infrastructure split per context): rejected as over-engineered for a 17-month, ~3-feature-family project. The ceremony tax (interface per repository, DI container, application services layer) outweighs the benefits at this size, and SQLModel's unified read/write model already conflicts with the strict domain/infra separation hex demands.
- **Full DDD with explicit bounded contexts, aggregates, domain events, ubiquitous language docs**: rejected because we have no domain expert producing a true ubiquitous language, the data model is dictated by external CSV schemas (not domain modeling), and the contract scope does not justify the methodology overhead. We borrow DDD's *bounded context* idea (folder-as-context) without the rest of the apparatus.

## References

- `docs/scope.md` — F1 Data Aggregation, F2 Analytics, F4 Recommendation Engine (the three feature families this layout mirrors)
- `docs/features.md` — DL-*, DB-*/QB-*, AI-* (the three bounded contexts)
- `CLAUDE.md` — Conventions → Task shape (the `Boundary:` glob mechanism this layout enables)
