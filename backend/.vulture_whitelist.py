"""Vulture whitelist for the Girena Duomenys backend.

Purpose (REQ-4, docs/specs/code-quality-gate/spec.md): suppress known-safe
false positives that vulture cannot introspect because the attributes or
functions are invoked by framework machinery rather than by explicit
Python call sites. Typical categories:

- FastAPI route handlers and dependency-injected callables (invoked via
  ASGI dispatch and `Depends(...)`, not direct `foo()` calls).
- SQLModel / SQLAlchemy column attributes on ORM models (referenced via
  declarative metadata / SQL compilation, not attribute access).
- Pydantic model fields and validators (introspected via model schema).

Usage: vulture treats ANY textual reference to a name as evidence that
the name is used. This module intentionally lists (or will list) names
reported by `uv run vulture app .vulture_whitelist.py --min-confidence 80`
as false positives. Each entry should carry a comment tying it to the
specific vulture output snippet captured in
`docs/specs/code-quality-gate/notes.md` (see T08).

Rules for appending entries (per REQ-4 Acceptance bullet 3):

- Do NOT add speculative entries — observe the false positive in a
  first-run sweep before suppressing it.
- Prefer a one-line reference with a comment over blanket silencing.
- Framework-level false positives only; genuine dead code belongs in a
  real fix, not here.

This file starts empty-with-docstring; entries are appended by the T08
first-run sweep and by future maintenance as the codebase evolves.
"""

# T08 first-run sweep observations (see notes.md → T08 → vulture):
#
# Vulture surfaced two findings — unused parameter `request` at
# app/modules/auth/manager.py:48 and :63 on the UserManager hooks. These are
# genuine framework signature requirements (fastapi-users `BaseUserManager`
# abstract interface). Parameter-level findings are NOT cleanly suppressible
# via a whitelist name-reference (vulture's "unused variable" check bypasses
# the dotted-reference mechanism used for unused functions/classes). The
# idiomatic fix is to rename the parameter in-code to `_request` so vulture
# (and linters) recognize it as intentional — but that code-edit is out of
# scope for T08 (spec Non-goals: "Auto-fixing every violation"). Flagged as
# a T08 follow-up for user triage; see notes.md.
