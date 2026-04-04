# Spec: Code Quality Gate (ADR-0006 implementation)

> **Slug:** `code-quality-gate`  **Priority:** P0  **Source:** `docs/decisions/0006-code-quality-toolchain-and-gate.md`

## Summary

Install and configure the backend code-quality toolchain mandated by ADR-0006, and expose the aggregate gate through three `make` targets (`check-backend`, `check-frontend`, `check`). The gate runs locally and inside the `/loop` so reviewer and qa-engineer agents can prove a task green with a single command per side. This spec does not wire pre-commit hooks, Claude Code `Stop`/`PostToolUse` enforcement, or CI; it only lands the backend tool configuration plus the Makefile entrypoints and the `CLAUDE.md` wording alignment. Backend dependency installs are surfaced as human-gated per `CLAUDE.md`.

## Depends on

Requires `frontend-test-foundation` to be implemented and merged before `make check-frontend` will pass. Backend REQs are independent and can be implemented first. The frontend-foundation spec covers the actual install + configuration of eslint, prettier, vitest (with coverage), and knip; this spec only invokes those tools from the Makefile.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

- **REQ-1** — Backend dev-dependencies declared: WHEN a developer inspects `backend/pyproject.toml`, THE SYSTEM SHALL declare `ruff`, `mypy`, `vulture`, `deptry`, and `pytest-cov` inside the `[dependency-groups].dev` list alongside the existing `pytest` and `coverage` entries.
  - **Acceptance**:
    - `backend/pyproject.toml` diff adds the five packages with lower-bound version pins; no runtime-dependency section is modified.
    - A note in `tasks.md` (produced by `/plan`) flags the actual `uv sync` / `uv lock` step as **human-gated** per `CLAUDE.md` → Autonomous loop safety → "dependency additions/upgrades". The implementer writes the edits but does not execute the install.
    - After the human runs the install, `uv run ruff --version`, `uv run mypy --version`, `uv run vulture --version`, `uv run deptry --version`, and `uv run pytest --cov --version` all exit 0.

- **REQ-2** — Ruff configured with ADR-0006 rule sets: WHEN `uv run ruff check .` runs in `backend/`, THE SYSTEM SHALL lint with the explicit rule set `E, W, F, I, S, B, C4, SIM, UP, TCH, ARG001, RUF`.
  - **Acceptance**:
    - `[tool.ruff.lint].select` contains exactly (or a superset of) `E`, `W`, `F`, `I`, `S`, `B`, `C4`, `SIM`, `UP`, `TCH`, `ARG001`, `RUF`.
    - `line-length` and `target-version = "py312"` match the current `requires-python = ">=3.12,<4.0"`.
    - `backend/alembic/versions/` is excluded from rule sets that would false-positive on auto-generated migration code (per-file-ignores for `S`, `TCH`, `RUF` on that glob). `backend/alembic/env.py` and `backend/alembic/script.py.mako` remain in scope.
    - The previous broad top-level `exclude = ["alembic"]` is narrowed to `alembic/versions/` only.
    - `uv run ruff format --check .` runs without error on the existing committed tree (baseline format pass is captured in `notes.md` if reformatting is needed).

- **REQ-3** — mypy configured non-strict with migrations excluded: WHEN `uv run mypy .` runs in `backend/`, THE SYSTEM SHALL type-check `app/` (plus `alembic/env.py` and `alembic/script.py.mako`) with non-strict defaults and skip `alembic/versions/`.
  - **Acceptance**:
    - `[tool.mypy]` section exists in `backend/pyproject.toml` with `python_version = "3.12"`, non-strict defaults, and `exclude` covering `alembic/versions/` only (not the whole `alembic/`).
    - Configure `plugins = ["sqlalchemy.ext.mypy.plugin"]` in mypy config unconditionally.
    - First mypy run errors, if any, are captured to `docs/specs/code-quality-gate/notes.md` for user triage rather than silenced with blanket ignores.

- **REQ-4** — Vulture allowlist in place: WHEN `uv run vulture app .vulture_whitelist.py --min-confidence 80` runs in `backend/`, THE SYSTEM SHALL suppress known-safe false positives (FastAPI route handlers, SQLAlchemy model columns, Pydantic model fields) via `backend/.vulture_whitelist.py`.
  - **Acceptance**:
    - File `backend/.vulture_whitelist.py` exists and is referenced by the `make check-backend` target.
    - The `make check-backend` vulture invocation passes `--min-confidence 80`. Local invocations at lower confidence are allowed but not gated.
    - Initial gated run is green against existing `backend/app/`; any unavoidable residual hits are listed in `notes.md` for user triage, not blanket-suppressed.

- **REQ-5** — Deptry configured with per-rule ignores: WHEN `uv run deptry .` runs in `backend/`, THE SYSTEM SHALL scan for unused/missing/transitive dependencies with documented false-positive exemptions.
  - **Acceptance**:
    - `[tool.deptry]` (or `[tool.deptry.per_rule_ignores]`) section exists in `backend/pyproject.toml`.
    - Known stack false positives (e.g., `fastapi[standard]` extras, `psycopg[binary]`, `sentry-sdk[fastapi]`) are ignored by rule/package rather than globally disabled.

- **REQ-6** — pytest-cov enabled but not gated: WHEN `uv run pytest --cov=app` runs in `backend/`, THE SYSTEM SHALL report coverage for the `app/` package without failing the run on a coverage floor.
  - **Acceptance**:
    - `--cov=app` appears in the `make check-backend` pytest invocation.
    - No `--cov-fail-under=...` flag is set (per ADR-0006 open question #1 — deferred).
    - Coverage output appears on stdout.

- **REQ-7** — `make check-backend` target exists: WHEN a developer runs `make check-backend` from the repository root, THE SYSTEM SHALL execute ruff lint, ruff format-check, mypy, vulture, deptry, and pytest-with-coverage in `backend/`, failing fast per subcommand and exiting non-zero overall if any step fails.
  - **Acceptance**:
    - Target runs these exact commands in `backend/`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`, `uv run vulture app .vulture_whitelist.py --min-confidence 80`, `uv run deptry .`, `uv run pytest --cov=app`.
    - On success (clean code): exit code 0; all six steps produce output.
    - On a seeded violation (e.g., an unused import added to an `app/` module): exit code non-zero; target output makes the failing step identifiable (echoed step banner or equivalent).

- **REQ-8** — `make check-frontend` target exists: WHEN a developer runs `make check-frontend` from the repository root, THE SYSTEM SHALL execute eslint, prettier-check, `tsc --noEmit`, knip, and vitest-with-coverage in `frontend/`, failing fast and exiting non-zero overall if any step fails.
  - **Acceptance**:
    - Target runs these exact commands in `frontend/`: `npm run lint`, `npx prettier --check .`, `npx tsc --noEmit`, `npx knip`, `npm test -- --coverage`.
    - On success (given `frontend-test-foundation` is merged): exit 0; all five steps produce output.
    - On a seeded violation (e.g., an unused export): exit non-zero with identifiable failing step.
    - Cross-reference assumption: `frontend-test-foundation` configures eslint via flat config (`eslint.config.js`), so `npm run lint` resolves against that format. If the sibling spec lands on legacy `.eslintrc` instead, this REQ's invocation is unchanged but the assumption note should be updated.

- **REQ-9** — `make check` aggregate target exists: WHEN a developer runs `make check` from the repository root, THE SYSTEM SHALL run `check-backend` then `check-frontend` sequentially and exit non-zero if either fails.
  - **Acceptance**:
    - `make check` depends on or sequentially invokes the two per-side targets.
    - A failure in `check-backend` still surfaces clearly (does not get swallowed by `check-frontend` success/failure).
    - `.PHONY` list in `Makefile` includes `check`, `check-backend`, `check-frontend`.

- **REQ-10** — CLAUDE.md gate wording aligned with Makefile: WHEN a reviewer or qa-engineer agent reads `CLAUDE.md` during a `/loop` run, THE SYSTEM SHALL describe the gate as `make check-backend` / `make check-frontend` matching what the Makefile actually does.
  - **Acceptance**:
    - `CLAUDE.md` → `## Autonomous loop safety` → Gates bullet references `make check-backend` / `make check-frontend` (per ADR-0006) instead of the narrower "pytest + npm test" wording.
    - `CLAUDE.md` → `### Code` subsection points to the Makefile targets as the aggregate entrypoints.
    - No drift between Makefile command list and CLAUDE.md prose (if one changes, the other must be updated in the same task).

- **REQ-11** — Dependency-install guardrail honored: WHEN an implementer agent executes tasks in this spec, THE SYSTEM SHALL NOT silently run `uv add`, `uv sync --upgrade`, `npm install`, or `npm ci` to materialize the new dev-dependencies; the agent SHALL edit the manifest files and surface install commands for the human operator to execute.
  - **Acceptance**:
    - `tasks.md` tasks touching `pyproject.toml` have an explicit "HUMAN-GATED: run `uv sync` after review" note in their Accept block.
    - No orchestrator last-action line records a dependency-install command originating from the implementer.
    - The guardrail matches `CLAUDE.md` → Autonomous loop safety → "Human-gated" bullet verbatim in intent.

## Non-goals

- Pre-commit hook wiring (left to a future spec if needed).
- Claude Code `Stop` / `PostToolUse` hook enforcement (explicitly deferred in ADR-0006).
- CI/CD workflow files (GitHub Actions etc.) — out of scope.
- Installing or configuring frontend tooling (eslint, prettier, vitest, knip) — scoped to the sibling spec `frontend-test-foundation`.
- Resolving ADR-0006's three open questions: coverage floor, mypy strictness escalation, full knip tuning. All three stay deferred.
- Auto-fixing every violation the first tool run produces. Residuals are captured in `docs/specs/code-quality-gate/notes.md` for user triage, not silenced.
- Introducing new feature code, endpoints, or data models. This spec is tooling-only.

## Constraints

- **Stack**: must match the existing stack — Python 3.12 (per `requires-python = ">=3.12,<4.0"`), `uv`-managed backend, Vite + React 18 frontend. No runtime-dependency changes.
- **Backward compat**: existing ruff rules and ignores (`B008`, `W191`, `B904`) remain unless an explicit conflict with the ADR-0006 rule set forces removal — in which case surface, don't silently drop.
- **Performance**: total `make check-backend` wall-clock should stay under ~30s on current codebase size (ADR-0006 accepts ~5–20s overhead above bare `pytest`); if measurably higher, record a note for future tuning.
- **Safety**: must not edit `.env`, must not modify Docker Compose services, must not touch auth or CORS. Dependency manifest edits are the only gated operation and are human-executed.
- **Style**: `Makefile` target conventions follow the existing file (tab-indented recipes, `.PHONY` maintained, `cd <dir> && …` pattern).

## Open questions

ADR-0006's three open questions (coverage thresholds, mypy strictness, knip tuning) are NOT re-litigated here — they remain deferred on that ADR. Remaining questions surfaced by implementation:

- [x] **`openapi-ts`-generated client path** — RESOLVED: openapi-ts output path confirmed as `frontend/src/client/` per `frontend/openapi-ts.config.ts`; locked into sibling spec `frontend-test-foundation` ignore globs.

## References

- `docs/decisions/0006-code-quality-toolchain-and-gate.md` — source decision
- `docs/decisions/0002-defer-playwright.md` — prior gate wording (`pytest` + `npm test`) that ADR-0006 supersedes
- `docs/specs/frontend-test-foundation/` — sibling spec (to be created) covering frontend tool installs + configs
- `CLAUDE.md` — `## Autonomous loop safety` (Gates, Human-gated list), `### Code` subsection, `### Commits`
- `backend/pyproject.toml` — current ruff config to extend
- `frontend/package.json` — current frontend manifest (gate invocation depends on `frontend-test-foundation`)
- `Makefile` — current targets (additive: no `check*` targets exist yet)

## Change log

- 2026-04-24 — initial spec, 17 REQs, 7 open questions surfaced beyond ADR-0006's three.
- 2026-04-24 — refined: split frontend-foundation installs/configs out to sibling spec `frontend-test-foundation`; removed REQ-7 through REQ-12 (frontend installs + scripts + configs for prettier/eslint/knip/vitest); renumbered remaining REQs to 11 contiguous; resolved open questions on ruff rule list (explicit `E, W, F, I, S, B, C4, SIM, UP, TCH, ARG001, RUF`), SQLAlchemy mypy plugin (unconditional), vulture confidence (`--min-confidence 80` gated), alembic exclusion (narrowed to `alembic/versions/` only), and ESLint config format (flat `eslint.config.js`, noted as cross-reference assumption); added `## Depends on` section; kept open question on `openapi-ts` client output path.
- 2026-04-24 — resolved openapi-ts output path (frontend/src/client/); spec now has zero open questions and is ready for /plan.
