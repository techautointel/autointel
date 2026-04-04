# 0013 — Postgres-only data store policy: no MongoDB or secondary NoSQL

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

ADR-0001 chose Postgres 16 as the primary database, but did not explicitly close the door on secondary data stores creeping in later — e.g., "let's put the raw vehicle registry in MongoDB for flexibility" or "let's add Elasticsearch for the query builder." Those temptations usually surface when someone reads "NoSQL is better for unstructured data" and forgets that our data is not unstructured: `docs/findings.md` shows a **fixed 69-column schema** for the 2.4M vehicle records, the workload shape from `docs/features.md` (DB-1…DB-6, QB-1, AI-1…AI-3) is **read-dominant analytical with joins and multi-column aggregations** (per the defer-CQRS rationale in ADR-0004), and the required index list in `features.md` (MARKE, KOMERCINIS_PAV, GAMYBOS_METAI, SAVIVALDYBE, APSKRITIS, DAE_STATUSAS, VALD_TIPAS) maps directly onto SQL's native strengths — window functions, CTEs, GROUPING SETS, `EXPLAIN ANALYZE` tuning. 2.4M rows is well within Postgres comfort zone; it routinely handles tens of billions. This ADR complements ADR-0001 by codifying the anti-drift rule.

## Decision

**Postgres is the single data store.** No MongoDB, no secondary NoSQL document store, no Elasticsearch-as-primary, no SQLite-for-prod, for any dataset owned by this platform — vehicle registry, future traffic-intensity time series (DL-3), EV charging data (DL-3), recommendations state (AI-1…AI-3), session data notwithstanding (ADR-0007/0009 uses Redis for ephemeral session state, which is not a "data store" in the persistent-of-record sense).

**Scale escalation path** if Postgres ever hits real pain on this workload — none of which involves MongoDB:

1. **Partition** by `APSKRITIS` (county) or by import-snapshot timestamp — native Postgres declarative partitioning, zero new infrastructure.
2. **Columnar extension** — Citus or Hydra bring columnar storage inside Postgres for the analytical tables that need it; still the same engine, same SQL, same Alembic migrations.
3. **Read replica for pure OLAP** — add DuckDB or ClickHouse as a read-side replica fed from Postgres logical replication / dumps, for workloads that genuinely benefit from columnar + vectorized execution. Writes stay in Postgres.

**MongoDB is never on this path.** The workload is not document-shaped; adopting it would lose joins, aggregations, ACID transactions over related rows, and the type-safe SQLAlchemy/Alembic story we committed to in ADR-0005.

## Consequences

### Positive

- One schema story, one migration tool (Alembic), one query language, one monitoring surface. Contributors and agents have a single mental model.
- Foreign keys, CHECK constraints, and `NOT NULL` give us data integrity at write time, matching the fixed-shape CSV source.
- Postgres-native analytical features (window functions, CTEs, `GROUPING SETS`, materialized views, partial indexes, `BRIN` for snapshot-ordered tables) directly fit DB-1…DB-6 / QB-1 / AI-1…AI-3 without a second engine.
- The escalation path is inside-Postgres first (partition → columnar extension → read replica), so every step preserves existing code and specs.

### Negative / tradeoffs

- If a genuinely document-shaped dataset ever lands (e.g., free-form user annotations, unstructured LLM outputs with variable schemas), we will model it as `JSONB` inside Postgres rather than reach for Mongo. That is a real tradeoff: `JSONB` is good, but dedicated document stores have some ergonomic wins (per-field indexing APIs, aggregation pipelines) we are forgoing.
- Full-text search on vehicle descriptions, if it ever becomes a feature, will use Postgres `tsvector` rather than Elasticsearch — adequate for our scale, but less feature-rich than a dedicated search engine.
- This ADR is a *policy*; it only works if reviewers cite it when someone proposes a secondary NoSQL store. No tooling enforces it.

### Neutral

- Redis (ADR-0009) is not a data store in the sense this ADR governs — it holds ephemeral state (cache, sessions, broker) that can be rebuilt or replayed. Explicitly out of scope for this policy.
- The escalation path is not a roadmap — it is an option list. None of partitioning / columnar / read-replica is planned today.

## Alternatives considered

- **MongoDB for raw vehicle data**: rejected. The data is strictly tabular (69 fixed columns, per `docs/findings.md`), the workload is join-heavy aggregation, and MongoDB's join story (`$lookup`) is strictly weaker than SQL joins on indexed foreign keys. We would spend engineering effort re-implementing joins Mongo does not want to do — the exact opposite of a good tool/workload fit.
- **Elasticsearch as primary**: rejected. Excellent for search-first workloads; ours is not search-first — QB-1 is structured filtering on indexed columns, which Postgres does fluently. Running Elasticsearch as primary would mean reinventing transactional writes, consistency, and schema evolution in a system optimized for near-real-time search.
- **DuckDB as sole database**: rejected. Strong analytical engine, but the workload has a real transactional write path (DL-1 ingestion, DL-2 monthly re-imports with snapshot history, AI outputs, future auth/user state from ADR-0007). DuckDB remains on the escalation path as a *read-side* complement, not a replacement.
- **SQLite for MVP (per `features.md` DL-1's suggestion)**: rejected — already addressed in ADR-0001 for the dual-engine drift reason, reaffirmed here to underline that Postgres 16 is the MVP engine too, not a prod-only choice.

## References

- ADR-0001 — Use Postgres 16 as primary database (complemented by this policy)
- ADR-0004 — Defer CQRS (read-dominant workload characterization this ADR leans on)
- ADR-0005 — SQLAlchemy over SQLModel (ORM targeting Postgres)
- `docs/findings.md` — 69-column schema, 2,404,158 records (the data shape that makes NoSQL a poor fit)
- `docs/features.md` — DL-*, DB-*, QB-*, AI-* (workload shape)
