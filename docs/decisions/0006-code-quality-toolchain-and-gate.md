# 0006 — Adopt code-quality toolchain and split loop gate by side

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

The `/loop` green-gate today is the narrow pair `pytest` + `npm test` (see ADR-0002), which catches logic bugs but not dead code, type drift, unused dependencies, security smells, or formatting inconsistency — all of which compound quickly in an agent-implemented codebase where no human reads every diff. With five ADRs landed and feature work about to begin (F1…F4 in `docs/scope.md`), we need an explicit, single-command code-quality gate before implementer/reviewer cycles start producing merged code. We also need the gate to stay fast: most tasks touch one side of the repo, and forcing every task to exercise both toolchains would roughly double `/loop` iteration time for no coverage gain.

## Decision

Adopt a standardized backend and frontend code-quality toolchain, wired into `make check-backend` / `make check-frontend` / `make check` targets, and update CLAUDE.md so the autonomous loop gates on the side(s) the task's Boundary touched — superseding the narrower "pytest + npm test" wording in `## Autonomous loop safety`.

### Backend toolchain (Python)

- **ruff check** — lint with rule sets `E`/`F` (pycodestyle/pyflakes defaults), `S` (bandit-equivalent security), `B` (bugbear), `SIM` (simplify), `UP` (pyupgrade), `TCH` (type-checking guard), `RUF` (ruff-native)
- **ruff format** — formatter (replaces black + isort)
- **mypy** — static type checker
- **vulture** — dead-code detection (unused classes, methods, private vars) beyond what ruff F401/F841 catches
- **deptry** — unused / missing / transitive dependency detection against `pyproject.toml`
- **pytest + pytest-cov** — tests and coverage (pytest already in place; add `--cov`)

### Frontend toolchain (TypeScript/React) — additions on top of existing eslint + tsc

- **prettier** — formatter (`--check` in gate, `--write` locally)
- **knip** — TS-native dead-code and unused-export detection
- **vitest --coverage** — if not already enabled

### Gate structure

- `make check-backend` → `ruff check` · `ruff format --check` · `mypy` · `vulture` · `deptry` · `pytest`
- `make check-frontend` → `eslint` · `prettier --check` · `tsc --noEmit` (or `npm run build`) · `knip` · `vitest`
- `make check` → runs both sequentially, for pre-PR full sweeps

### Enforcement model

Agent-enforced via CLAUDE.md, **not** harness-enforced. Reviewer and qa-engineer agents read CLAUDE.md every run, so updating the `Gates` bullet flows through the loop without runtime plumbing. Claude Code `Stop` / `PostToolUse` hooks for hard enforcement are explicitly **deferred** — they add 30–60s per iteration that compounds badly in `/loop`; revisit only if agents start cutting corners.

### Explicit rejections

- **bandit** — redundant with ruff `S` rules
- **pylint** — redundant with ruff
- **black** — replaced by `ruff format`
- **pyright** — mypy chosen for pre-commit/CI ergonomics and Python tooling ecosystem; not a value judgment, just picking one

## Consequences

### Positive

- Single one-command local check per side; agents always know how to prove green.
- Catches dead code, type drift, unused deps, and security smells that `pytest`-only gating misses — critical for agent-generated code where nobody reads every diff.
- Split gate keeps `/loop` iteration time roughly unchanged for single-side tasks; reviewers run only what the Boundary touched.
- `ruff format` + `prettier` remove every formatting debate from reviewer passes.

### Negative / tradeoffs

- More tools to install, configure, and keep in version-sync (mypy/vulture/deptry/knip each have their own config surface).
- `vulture` and `knip` produce false positives (framework-registered callables, dynamic imports, public API shapes) — expect an initial tuning pass with ignore-lists.
- Agent-enforced gate is softer than a hook-enforced one: a misbehaving agent can in principle flip a task to ✅ without running `make check-*`. Mitigated by reviewer's independent check and by the last-action log; accept until we observe actual corner-cutting.
- `mypy` + `deptry` + `vulture` add ~5–20s to backend iteration depending on codebase size; acceptable at current scale.

### Neutral

- No change to runtime stack or deployment — this is a tooling/convention decision.
- Coverage is reported but not gated (see open questions).
- `make check` composition means the targets can be tuned independently (e.g., temporarily skipping `knip` during its tuning pass) without rewriting this ADR.

## Alternatives considered

- **Keep `pytest` + `npm test` as the only gate**: rejected. Agent-generated code accumulates dead branches, unused imports, and stale type hints faster than human-written code, and no reviewer catches 100% of it by eye. Gating only on tests means those smells compound silently between reviews.
- **Single `make check` target, no split**: rejected. Most tasks touch one side; running the other side's full toolchain on every iteration roughly doubles `/loop` wall-clock time with zero added signal. The split is a direct latency win for the most common case.
- **Harness-enforced hooks (Stop / PostToolUse)**: deferred, not rejected. The 30–60s per-iteration cost compounds across a multi-task loop run, and the current trust model (reviewer + last-action log) is adequate. Revisit when we observe an agent flipping a task ✅ with broken checks.
- **pyright instead of mypy**: rejected for this stack. Both are competent; mypy's pre-commit/CI story and ecosystem of plugins (`sqlalchemy`, `pydantic`, `pytest`) is a marginally better fit for a FastAPI + SQLAlchemy codebase. Reversible via a future ADR if pain surfaces.

## References

- `CLAUDE.md` — `## Autonomous loop safety` (Gates bullet updated to reference this ADR)
- `CLAUDE.md` — `### Code` subsection under Conventions (aggregated entrypoints)
- ADR-0002 — cross-reference: ADR-0002 defers Playwright and describes the gate as "pytest + npm test"; this ADR narrows/extends that wording to `make check-backend` / `make check-frontend`. ADR-0002's core decision (Playwright deferral) is unaffected and remains `accepted`.
- `docs/scope.md` — F1…F4 (feature work about to begin, forcing the gate decision now)

## Open questions

- **Coverage thresholds**: `pytest-cov` and `vitest --coverage` are enabled but not gated. What floor, if any, should the gate enforce? Until decided, coverage is reported but not gated.
- **mypy strictness**: `strict = true` vs. per-module escalation? Default to non-strict with a plan to ratchet; confirm in a follow-up.
- **knip tuning**: `knip.config.ts` auto-detect will likely over-flag on first run (React component registries, Vite plugin surfaces, `openapi-ts`-generated clients). Expect an initial tuning pass before `knip` runs clean in the gate.
