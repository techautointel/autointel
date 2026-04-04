# 0004 — Defer full CQRS, use comment-sectioned services

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

The modular-monolith layout adopted in ADR-0003 places a single `services.py` per bounded context. The natural follow-up question is whether to split reads from writes via formal Command Query Responsibility Segregation (separate command/query handlers, a mediator, possibly separate read models). The actual workload shape argues against it: `features.md` is overwhelmingly read-dominated — DB-1…DB-6 and QB-1 are pure aggregation reads, AI-1…AI-3 are read-then-infer, and the only meaningful write surface is the small set of CSV ingestion operations under DL-1/DL-2 (import-snapshot, mark-imported, reconcile-changes). SQLModel furthermore unifies read and write models in one class, so a strict CQRS split fights the ORM rather than complementing it. There is also an autonomous-loop concern: an implementer agent forced to choose "is this a query handler or a command handler?" on every new endpoint will burn retry budget on a distinction that does not yet pay rent.

## Decision

Defer full CQRS infrastructure (mediator, dispatcher, separate command/query handler classes, separate read/write models). Inside each module's `services.py`, use comment-sectioned headers as a lightweight mental separator only:

```python
# ──────────────────────────────────────────
# Queries (reads)
# ──────────────────────────────────────────
def list_vehicles_by_brand(...): ...
def fleet_overview(...): ...

# ──────────────────────────────────────────
# Commands (writes)
# ──────────────────────────────────────────
def import_snapshot(...): ...
def reconcile_changes(...): ...
```

Revisit (with a superseding ADR) if either trigger fires:

- Any single module accumulates more than ~10 write operations, or
- Event-sourcing requirements emerge (audit trail beyond import history, replayable state, temporal queries beyond simple snapshot diff).

## Consequences

### Positive

- Zero infrastructure to build today: no mediator, no handler registry, no dispatch wiring. New endpoints add one function.
- The mental separation is preserved (a reader scanning `services.py` sees reads vs. writes immediately) without committing to the architectural cost.
- Plays nicely with SQLModel's unified model: no duplicated read DTO / write DTO / domain entity triad.
- Implementer agents have a simple rule ("put the function under the right comment header") instead of a typological choice that costs retries.

### Negative / tradeoffs

- If the write surface grows suddenly (e.g., a future feature family introduces user-generated content, multi-step workflows, or saga-like coordination), retrofitting CQRS is meaningfully harder than starting with it. We accept that risk because the workload is currently 95%+ reads and there is no roadmap signal that will change.
- Comment headers are not enforced by tooling; a sloppy implementer can put a write function under "Queries" with no compiler complaint. Mitigation: reviewer agent's checklist.
- "Lightweight separator" is a discipline, not a contract — mixed-responsibility functions (e.g., a read that lazily writes a cache row) will need a judgement call on placement.

### Neutral

- The trigger conditions (~10 writes per module, or event-sourcing need) are concrete and observable, so the revisit moment is not vague.
- This decision lives entirely inside ADR-0003's container; it does not change the module layout, only the internal shape of `services.py`.

## Alternatives considered

- **Full CQRS with mediator + dispatcher** (separate `commands/` and `queries/` packages, handler classes, a `Mediator.send()` entry point): rejected because the infrastructure cost is constant per project regardless of workload size, the write surface is currently ~3–5 operations total, and SQLModel's unified read/write model means we would also have to invent a parallel "read model" class hierarchy to make CQRS pay off. Cost-benefit is negative at our scale.
- **Event sourcing**: rejected because there is no business requirement for a full event log (we have CSV snapshots, not user-generated state changes), the storage and replay infrastructure is non-trivial, and Postgres-based event stores would compete with the analytics workload for the same database. No driver in scope.md or features.md justifies the complexity.
- **Strict read-model / write-model split without a mediator** (separate `reads.py` and `writes.py` per module, no dispatcher): rejected as the worst of both worlds — it imposes the file-split cost of CQRS without giving us its main payoff (independent scaling, separate persistence). Comment-sectioning the same file gives the same readability benefit at zero structural cost.

## References

- ADR-0003 — Adopt modular-monolith layout for the backend (the container this decision lives inside)
- `docs/features.md` — DL-* (write surface), DB-*/QB-*/AI-* (read surface) — the read-dominant workload shape driving this decision
- `CLAUDE.md` — Autonomous loop safety → Retry budget (the implementer-confusion concern this decision avoids)
