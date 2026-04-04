# Tasks: <FEATURE NAME>

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — <short task title>

- **Status**: ⬜ pending
- **Boundary**: `backend/app/services/<feature>.py`, `backend/tests/<feature>/test_parser.py`
- **Depends**: —
- **Accept**: `cd backend && uv run pytest backend/tests/<feature>/test_parser.py -v` — all green
- **Description**:
  - Write failing test first (TDD). Cover: happy path, edge case X, anonymized-record case.
  - Implement minimum code to pass.
  - Do NOT modify routes or schemas in this task.

## T02 — <next task>

- **Status**: ⬜ pending
- **Boundary**: ...
- **Depends**: T01
- **Accept**: ...
- **Description**: ...

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)
