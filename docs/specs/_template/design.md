# Design: <FEATURE NAME>

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

One paragraph describing the chosen approach and why.

## Architecture

```mermaid
flowchart LR
    A[Client] -->|HTTP| B[FastAPI route]
    B --> C[Service layer]
    C --> D[(Postgres)]
```

## File plan

Files this feature will create or modify. Grouped by module.

### Create
- `backend/app/api/<feature>.py` — route handlers
- `backend/app/services/<feature>.py` — business logic
- `backend/tests/<feature>/test_<feature>.py` — tests
- `frontend/src/routes/<feature>.tsx` — UI

### Modify
- `backend/app/main.py` — register router
- `frontend/src/components/nav.tsx` — add link

## Data model

SQLModel / Pydantic / TypeScript shapes the feature introduces or changes.

## API contract

| Method | Path | Request | Response | Auth |
|---|---|---|---|---|
| GET | `/api/v1/<resource>` | `?q=<query>` | `List[<Schema>]` | open |

OpenAPI delta is auto-generated; frontend client regenerated via `make generate-client`.

## Test strategy

- **Unit**: pure functions (e.g., CSV parser, aggregation logic) — pytest
- **Integration**: DB + route (Postgres via testcontainer or test DB) — pytest
- **Frontend**: component render + user interaction — vitest
- **E2E** (optional): playwright against docker-compose stack

## Risks & rollback

- **Risk**: <e.g., 2.4M row query slow without index>
  - **Mitigation**: <e.g., pre-indexed columns per findings.md>
- **Rollback**: `git revert <commit>` safe; no alembic down-migration needed unless schema changed.

## Dependencies

Upstream specs that must be done first:
- `docs/specs/<slug>/spec.md`

## Decisions recorded

- `docs/decisions/NNNN-<title>.md` (if any)
