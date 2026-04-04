# Design: Code Quality Gate (ADR-0006 implementation)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Extend `backend/pyproject.toml` with the four new dev tools (`mypy`, `vulture`, `deptry`, `pytest-cov`) and the expanded ruff rule set, add their per-tool config sections in the same file, create the vulture whitelist, and surface three new `make` targets (`check-backend`, `check-frontend`, `check`) that wire the tools together. All work is local to the repo — no runtime code, no schemas, no migrations. The backend side is implementable end-to-end without waiting on the sibling spec `frontend-test-foundation`; `check-frontend` is a thin wrapper that simply invokes the scripts declared by that sibling spec, so the Makefile target can land even while `npm install` is human-gated. CLAUDE.md already reflects the ADR-0006 wording (confirmed in `## Autonomous loop safety` Gates bullet and `### Code` subsection) — REQ-10 becomes an audit/no-op task rather than an edit task, since prior ADR drift was fixed pre-emptively; the task still verifies the two sections match the Makefile commands this spec introduces.

## Architecture

```mermaid
flowchart LR
    Dev[Developer / loop agent] -->|make check| Agg[make check]
    Agg --> BE[make check-backend]
    Agg --> FE[make check-frontend]
    BE --> RC[uv run ruff check]
    BE --> RF[uv run ruff format --check]
    BE --> MY[uv run mypy]
    BE --> VU[uv run vulture + whitelist]
    BE --> DP[uv run deptry]
    BE --> PT[uv run pytest --cov=app]
    FE --> EL[npm run lint]
    FE --> PR[npx prettier --check]
    FE --> TS[npx tsc --noEmit]
    FE --> KN[npx knip]
    FE --> VT[npm test -- --coverage]
```

## File plan

Files this feature will create or modify.

### Create

- `docs/specs/code-quality-gate/notes.md` — residuals log: pyproject.toml dep-diff preview, first-run mypy/vulture/deptry output, CLAUDE.md audit evidence, Makefile seeded-violation probe results.
- `backend/.vulture_whitelist.py` — allowlist of known-safe false positives (FastAPI route handlers, SQLModel columns, Pydantic fields). Seeded empty-with-guidance; grown from the first-run output captured in `notes.md`.

### Modify

- `backend/pyproject.toml` — (a) add five dev-deps to `[dependency-groups].dev`, (b) extend `[tool.ruff.lint].select` with `S`, `SIM`, `TCH`, `RUF`, (c) narrow top-level `exclude = ["alembic"]` to `exclude = ["alembic/versions"]`, (d) add `[tool.ruff.lint.per-file-ignores]` for `alembic/versions/*`, (e) add `[tool.mypy]` section with `python_version = "3.12"`, non-strict defaults, `plugins = ["sqlalchemy.ext.mypy.plugin"]`, and `exclude = ["alembic/versions/"]`, (f) add `[tool.deptry]` / `[tool.deptry.per_rule_ignores]` with known-false-positive carve-outs for `fastapi[standard]`, `psycopg[binary]`, `sentry-sdk[fastapi]`.
- `Makefile` — add `check-backend`, `check-frontend`, `check` targets; extend `.PHONY` list.
- `CLAUDE.md` — audit-only verification (no writes unless drift is found) that the Gates bullet and `### Code` subsection match what the new Makefile targets do.

## Data model

None. This spec is tooling-only (per spec Non-goals → "Introducing new feature code, endpoints, or data models").

## API contract

None. No HTTP routes, no OpenAPI delta, no frontend client regeneration.

## Test strategy

- **Unit / integration**: not applicable — no runtime code is added. Verification is shell-level: each tool must run and each Make target must exit 0 on a clean tree and non-zero on a seeded violation.
- **Seeded-violation probe** (REQ-7): introduce a temporary unused import inside `backend/app/core/` (or any existing app module), run `make check-backend`, assert non-zero exit with the failing step identifiable in output, then revert the seed. Captured in `notes.md`.
- **Pytest coverage smoke** (REQ-6): `uv run pytest --cov=app` must print a coverage table to stdout and exit 0 on the current (already-passing) test suite.
- **CLAUDE.md audit** (REQ-10): grep-based verification that the Gates bullet and `### Code` subsection reference the exact six backend commands and five frontend commands the Makefile invokes. Any drift is captured in `notes.md` and fixed in the same task.
- **Frontend target**: cannot be green-tested in this spec; acceptance is that `make check-frontend` resolves (shells out cleanly when invoked) and that each inner command is a string match with the scripts/commands `frontend-test-foundation` declares. The first real green run is post-human-`npm install`.

## Risks & rollback

- **Risk**: First-run mypy may surface dozens of errors across `backend/app/` (untyped SQLAlchemy columns, missing return types).
  - **Mitigation**: capture the output in `notes.md` for user triage per REQ-3 Acceptance bullet 3. Do not blanket-ignore. If the volume is prohibitive, surface as a follow-up spec; do not block this spec's Accept.
- **Risk**: Ruff rule set expansion (adding `S`, `SIM`, `TCH`, `RUF`) may fail on existing code — `S` in particular flags things like `assert` in tests, subprocess calls, etc.
  - **Mitigation**: same as above — capture residuals in `notes.md`. Expect to add `per-file-ignores` for `backend/tests/**` → `S101` (assert) at minimum. Document the exact ignores in `notes.md` before writing them into `pyproject.toml`.
- **Risk**: Deptry's first run may flag FastAPI-style extras-packages that are imported under different module names (e.g., `sentry-sdk[fastapi]` → `import sentry_sdk`).
  - **Mitigation**: ADR-0006 explicitly calls these out; pre-populate `per_rule_ignores` for the three known extras in REQ-5 rather than letting the first run flag them.
- **Risk**: Vulture noise on FastAPI decorators and SQLModel columns exceeds what the whitelist idiom can suppress cleanly.
  - **Mitigation**: `--min-confidence 80` already suppresses most framework-callable noise. Anything residual gets a one-line whitelist entry with a comment.
- **Risk**: `make check-frontend` landing before `frontend-test-foundation` T02–T06 completes means the target is defined but cannot be run green.
  - **Mitigation**: acceptable per spec's `## Depends on` clause. Document the expected-red state in `notes.md`; seeded-violation check for REQ-8 is deferred until the sibling spec lands.
- **Risk**: Dependency installs are human-gated, so any task after T01 that needs the tool installed is effectively paused from the loop's perspective.
  - **Mitigation**: T01's Accept clearly calls out `cd backend && uv sync` as the human handoff, mirroring the `frontend-test-foundation` T01 pattern. Implementer does NOT run `uv sync`.
- **Rollback**: `git revert <commit-range>` is safe — no schema, no runtime behavior, no data. The `.vulture_whitelist.py` and the `notes.md` artifact are both standalone.

## Dependencies

Upstream:

- `docs/decisions/0006-code-quality-toolchain-and-gate.md` — source of rule lists and gate structure
- `docs/specs/code-quality-gate/spec.md` — 11 REQs, zero open questions

Sibling (co-landing, not blocking):

- `docs/specs/frontend-test-foundation/` — owns the frontend tool configs + `npm install`. Backend work here does not block on it; `make check-frontend` can be authored in parallel and its green-run is simply deferred until the sibling completes.

## Decisions recorded

- ADR-0006 — code-quality toolchain and gate split (already accepted; this spec is its implementation)
