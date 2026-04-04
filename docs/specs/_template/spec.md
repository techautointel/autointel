# Spec: <FEATURE NAME>

> **Slug:** `<kebab-slug>`  **Priority:** P0|P1|P2  **Source:** `docs/features.md#<anchor>`

## Summary

One paragraph: what this feature is, who uses it, why it exists.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

- **REQ-1**: WHEN <trigger>, THE SYSTEM SHALL <behavior>.
  - **Acceptance**:
    - <verifiable bullet 1>
    - <verifiable bullet 2>
- **REQ-2**: ...

## Non-goals

What this feature explicitly does NOT do.

## Constraints

- Performance: <e.g., query <500ms on 2.4M records>
- Data: <e.g., handle "Nuasmeninta" records gracefully>
- Stack: <e.g., must use existing FastAPI + SQLModel>
- Security: <e.g., no PII leakage>

## Open questions

- [ ] Question (defer until answered, don't assume)
- [ ] ...

## References

- `docs/scope.md` — contract scope
- `docs/findings.md` — data schema
- `docs/specs/<related-slug>/spec.md` — dependency

## Change log

- YYYY-MM-DD — initial
