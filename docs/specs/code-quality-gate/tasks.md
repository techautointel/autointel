# Tasks: Code Quality Gate (ADR-0006 implementation)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **HUMAN-GATED**: dependency-install steps for backend (`uv sync`) are human-executed per `CLAUDE.md` → Autonomous loop safety → Human-gated. Implementer surfaces the command and stops.

---

## T01 — Declare new backend dev-deps in `backend/pyproject.toml` (HUMAN-GATED)

- **Status**: ✅ done
- **Boundary**: `backend/pyproject.toml`, `docs/specs/code-quality-gate/notes.md`
- **Depends**: —
- **Accept**:
  - Diff shows each of the following added under `[dependency-groups].dev` with lower-bound version pins (either `>=X.Y` or `^X.Y` matching the existing `pytest>=8.4.1` / `ruff>=0.2.2` style): `mypy>=1.11`, `vulture>=2.11`, `deptry>=0.20`, `pytest-cov>=5.0`. Existing `pytest`, `ruff`, `coverage` entries preserved byte-for-byte.
  - No changes to the top-level `dependencies` (runtime) list.
  - `notes.md` created with a `## T01 dep-diff preview` section containing the exact diff block and a trailing `HUMAN-GATED: run \`cd backend && uv sync\` before T02+ Accept checks can pass` line.
  - Implementer ends the task with a one-line human-handoff note. Implementer does NOT run `uv sync`, `uv add`, `uv lock`, `uv pip install`, or `pip install`.
  - `cd backend && python -c "import tomllib; tomllib.loads(open('pyproject.toml').read())"` exits 0 (valid TOML).
- **Description**:
  - No failing test — manifest edit with TOML-validity + presence-of-keys as the gate.
  - Preserve exact ordering: new entries appended after existing `coverage>=7.4.3`, alphabetical within the appended block.
  - Write the dep-diff preview into `notes.md` first so the user can review it before executing `uv sync`.
  - Matches REQ-1 + REQ-11. Downstream tasks (T02–T08) will note "HUMAN must have run `uv sync`" in their Accept blocks.

---

## T02 — Extend ruff rule set + narrow alembic exclude in `backend/pyproject.toml`

- **Status**: ✅ done
- **Boundary**: `backend/pyproject.toml`
- **Depends**: T01
- **Accept** (HUMAN must have run `cd backend && uv sync` first):
  - `[tool.ruff].exclude` changes from `["alembic"]` to `["alembic/versions"]` (narrowing; `alembic/env.py` and `alembic/script.py.mako` now in scope).
  - `[tool.ruff.lint].select` extended to include `S`, `SIM`, `TCH`, `RUF` in addition to the existing `E`, `W`, `F`, `I`, `B`, `C4`, `UP`, `ARG001`. Final list is a superset of `E, W, F, I, S, B, C4, SIM, UP, TCH, ARG001, RUF` per REQ-2.
  - `[tool.ruff.lint].target-version` remains `"py312"`; `line-length` unchanged.
  - `[tool.ruff.lint.per-file-ignores]` section added with at minimum `"alembic/versions/*" = ["S", "TCH", "RUF"]` and `"backend/tests/**" = ["S101"]` (allow `assert` in tests). Any other per-file ignores surfaced by the first run are captured in `notes.md` BEFORE being written here, with a one-line comment on the reason.
  - `cd backend && uv run ruff check .` runs to completion (exit code not gated here; residuals captured in T08).
  - `cd backend && uv run ruff format --check .` runs to completion (exit code not gated here; residuals captured in T08).
- **Description**:
  - Edit-only task. No test, no new file.
  - Follow the ordering in `pyproject.toml` — keep `[tool.ruff]` block structure identical; only mutate the keys listed above.
  - Preserve existing `ignore = ["B008", "W191", "B904"]` verbatim per Constraints → Backward compat.
  - If ruff reports a config-parse error, that fails the task. Code violations do not fail it — those are T08's concern.

---

## T03 — Add `[tool.mypy]` section to `backend/pyproject.toml`

- **Status**: ✅ done
- **Boundary**: `backend/pyproject.toml`
- **Depends**: T01
- **Accept** (HUMAN must have run `cd backend && uv sync` first):
  - `[tool.mypy]` section present with EXACTLY: `python_version = "3.12"`, `plugins = ["sqlalchemy.ext.mypy.plugin"]`, `exclude = ["alembic/versions/"]`. No `strict = true`. No `ignore_missing_imports = true` blanket flag.
  - `cd backend && uv run mypy --version` exits 0.
  - `cd backend && uv run mypy .` runs to completion (exit code not gated; residuals captured in T08).
  - No `# type: ignore` comments added to any `backend/app/**` file in this task.
- **Description**:
  - Edit-only task on a single file section.
  - Non-strict defaults are explicit per REQ-3 (spec rules out strict pending ADR-0006 open question).
  - The SQLAlchemy plugin is unconditional per REQ-3 Acceptance bullet 2.
  - If `uv run mypy .` surfaces errors, that is expected and NOT this task's concern — T08 captures them to `notes.md` for user triage.

---

## T04 — Create `backend/.vulture_whitelist.py` seed file

- **Status**: ✅ done
- **Boundary**: `backend/.vulture_whitelist.py`
- **Depends**: T01
- **Accept** (HUMAN must have run `cd backend && uv sync` first):
  - `backend/.vulture_whitelist.py` exists, is syntactically valid Python (importable via `python -c "import ast; ast.parse(open('backend/.vulture_whitelist.py').read())"`).
  - File begins with a module docstring explaining its purpose: suppresses framework false positives (FastAPI decorators, SQLModel columns, Pydantic fields) that vulture cannot introspect. Docstring references REQ-4.
  - File has a placeholder structure ready to accept additions (empty module is acceptable; what matters is that subsequent tasks can append entries).
  - `cd backend && uv run vulture app .vulture_whitelist.py --min-confidence 80` runs to completion (exit code not gated; residuals captured in T08).
- **Description**:
  - Vulture whitelist files are just Python files referencing names that vulture scanned as unused; vulture treats any reference as proof of use.
  - Seed as an empty-with-docstring file. Any genuine whitelist entries discovered in T08's first-run sweep are appended there, not here.
  - Do NOT add speculative entries — false positives must be observed before being suppressed (REQ-4 Acceptance bullet 3).

---

## T05 — Add `[tool.deptry]` section with per-rule ignores to `backend/pyproject.toml`

- **Status**: ✅ done
- **Boundary**: `backend/pyproject.toml`
- **Depends**: T01
- **Accept** (HUMAN must have run `cd backend && uv sync` first):
  - `[tool.deptry.per_rule_ignores]` section present. At minimum: `DEP002` (unused dependency) ignore list covers `psycopg` (binary extras are used at runtime but not directly imported as `psycopg` in all cases) if deptry flags it; `DEP003` (transitive) is left at defaults. The exact rule codes and ignored packages are determined by a one-time dry-run captured in `notes.md` before edits, per REQ-5 Acceptance bullet 2.
  - Known extras carve-outs explicitly documented in inline comments: `fastapi[standard]`, `psycopg[binary]`, `sentry-sdk[fastapi]` — one comment line above each entry explaining why the ignore is safe.
  - No global `skip` flag disabling deptry wholesale.
  - `cd backend && uv run deptry --version` exits 0.
  - `cd backend && uv run deptry .` runs to completion (exit code not gated; T08 captures residuals).
- **Description**:
  - Run `uv run deptry .` once before writing the config to observe which rules fire on which packages (capture output in `notes.md`).
  - Only then write per-rule ignores targeting the three ADR-0006-called-out extras plus anything the dry run surfaced as a genuine framework false positive.
  - If deptry is clean on the first run, leave `[tool.deptry]` section minimal (just an empty table) — noted in REQ-5 as acceptable.

---

## T06 — Add `check-backend`, `check-frontend`, `check` targets to `Makefile`

- **Status**: ✅ done
- **Boundary**: `Makefile`
- **Depends**: T02, T03, T04, T05
- **Accept** (HUMAN must have run `cd backend && uv sync` first; frontend green depends on `frontend-test-foundation` landing):
  - `.PHONY` list extended to include `check`, `check-backend`, `check-frontend`.
  - `check-backend` recipe runs, in order, in `backend/`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`, `uv run vulture app .vulture_whitelist.py --min-confidence 80`, `uv run deptry .`, `uv run pytest --cov=app`. Each command preceded by an echoed step banner (e.g., `@echo "==> ruff check"`) per REQ-7 Acceptance bullet 3. Recipe fails fast on first non-zero (default `make` behavior; use `&&` chaining or tab-separated commands — no `- ` prefix that swallows errors).
  - `check-frontend` recipe runs, in order, in `frontend/`: `npm run lint`, `npx prettier --check .`, `npx tsc --noEmit`, `npx knip`, `npm test -- --coverage`. Each preceded by an echoed step banner. Exact strings per REQ-8 Acceptance bullet 1.
  - `check` recipe runs `$(MAKE) check-backend` then `$(MAKE) check-frontend`, failing overall if either fails per REQ-9.
  - Recipes use tab indentation (matching the existing Makefile style). `cd <dir> && …` pattern matches existing `generate-client` / `backend-dev` style.
  - `make -n check-backend` dry-prints all six commands in order without executing them.
  - `make -n check-frontend` dry-prints all five commands in order without executing them.
  - `make -n check` dry-prints the delegation to both sub-targets.
- **Description**:
  - Append the three targets after the existing `migration:` target. Do not reorder existing targets.
  - Matches REQ-7, REQ-8, REQ-9 exactly.
  - Do NOT run `make check` or `make check-frontend` in this task — frontend will fail (sibling spec not landed) and that noise is T08's concern, not this task's.
  - `make check-backend` CAN be run to sanity-check the target wires up. Exit code not gated here (residuals captured in T08).

---

## T07 — Audit `CLAUDE.md` wording against Makefile commands (no-write if already aligned)

- **Status**: ✅ done
- **Boundary**: `CLAUDE.md`, `docs/specs/code-quality-gate/notes.md`
- **Depends**: T06
- **Accept**:
  - `notes.md` has an appended `## T07 CLAUDE.md audit` section recording:
    - The exact current text of the `## Autonomous loop safety` → Gates bullet.
    - The exact current text of the `### Code` subsection under `## Conventions`.
    - A line-by-line check that each Makefile command the new targets run (six backend, five frontend) is either mentioned in or referenced by those two sections.
    - Audit verdict: `ALIGNED` or `DRIFT` (with specific drift called out).
  - If `ALIGNED`: no edit to `CLAUDE.md` is performed and the audit section states so explicitly.
  - If `DRIFT`: `CLAUDE.md` is edited in this same task to bring the two sections into sync with the Makefile. The edit is minimal — only the Gates bullet and/or `### Code` subsection. No Stack, Workflow, or Agents section edits.
  - After the audit (and any edit), `grep -q "make check-backend" CLAUDE.md && grep -q "make check-frontend" CLAUDE.md` exits 0.
  - After the audit (and any edit), `grep -q "ruff check" CLAUDE.md && grep -q "mypy" CLAUDE.md && grep -q "vulture" CLAUDE.md && grep -q "deptry" CLAUDE.md && grep -q "eslint" CLAUDE.md && grep -q "prettier" CLAUDE.md && grep -q "knip" CLAUDE.md && grep -q "vitest" CLAUDE.md` exits 0.
- **Description**:
  - Matches REQ-10. ADR-0006 already synced CLAUDE.md pre-emptively; this task's job is to verify, not to re-edit blindly.
  - Read the two target sections, paste them verbatim into `notes.md`, then tick off each Makefile command against them.
  - The tool-lists in `### Code` and `## Autonomous loop safety` must both reference every tool the Makefile invokes — no drift is acceptable per REQ-10 Acceptance bullet 3.

---

## T08 — First-run sweep + seeded-violation probe + residuals capture to `notes.md`

- **Status**: ✅ done
- **Boundary**: `docs/specs/code-quality-gate/notes.md`, `backend/.vulture_whitelist.py` (append-only, for genuine framework false positives observed in this sweep), `backend/pyproject.toml` (append-only on `[tool.ruff.lint.per-file-ignores]` and `[tool.deptry.per_rule_ignores]` IF a genuine false positive is observed)
- **Depends**: T06, T07
- **Accept** (HUMAN must have run `cd backend && uv sync` first):
  - `notes.md` contains a `## T08 first-run sweep` section with seven sub-headings, each containing exit code, duration, and (for non-zero exits) the raw tool output (truncated to first ~50 lines if >100):
    - `### ruff check` — `cd backend && uv run ruff check .`
    - `### ruff format --check` — `cd backend && uv run ruff format --check .`
    - `### mypy` — `cd backend && uv run mypy .`
    - `### vulture` — `cd backend && uv run vulture app .vulture_whitelist.py --min-confidence 80`
    - `### deptry` — `cd backend && uv run deptry .`
    - `### pytest --cov` — `cd backend && uv run pytest --cov=app`
    - `### make check-backend` — `make check-backend` from repo root
  - `notes.md` contains a `## T08 seeded-violation probe` section: add a single unused `import os` line to `backend/app/core/config.py` (or another existing app module), run `make check-backend`, assert exit code is non-zero AND the output identifies `ruff check` as the failing step (echoed step banner visible), then REVERT the seeded line. The revert is verified by `cd backend && git diff app/` showing no staged or unstaged changes from this task beyond the whitelist/pyproject appends described in the Boundary.
  - `notes.md` contains a `## T08 follow-ups` section listing any tool that exited non-zero with a one-line "user triage" annotation. Examples: "mypy: N errors across app/ — candidate for a follow-up mypy-baseline spec", "ruff S: M findings in tests/ — verify S101 per-file-ignore covers them".
  - Any whitelist/pyproject appends made in this task are strictly for framework-level false positives surfaced by the sweep (FastAPI decorator methods, SQLModel column definitions, psycopg binary extras). Each append carries a one-line comment tying it to a specific tool-output snippet in `notes.md`. No blanket silencing (no `# noqa: *`, no `* = ["*"]` per-file-ignores, no global deptry `skip`).
  - `notes.md` records wall-clock duration for `make check-backend`; if >30s, flag it per Constraints → Performance.
  - `make -n check-frontend` dry-prints all five commands (sibling-spec dependency acknowledged; green-run deferred until `frontend-test-foundation` completes).
- **Description**:
  - This is the end-to-end verification task covering REQ-1 through REQ-11.
  - REQ-8 (frontend) green-run cannot be verified here — explicitly deferred per spec `## Depends on`. The `make -n check-frontend` dry-run is the best we can do in this spec.
  - For each non-zero tool exit, do NOT attempt to fix underlying code (out of scope per spec Non-goals → "Auto-fixing every violation"). Capture to `notes.md` for user triage.
  - The seeded-violation probe is the acceptance gate for REQ-7 Acceptance bullet 3.
  - If `make check-backend` exceeds 30s, record it; do not optimize in this task.
  - After this task: the gate is wired, baseline is known, and any subsequent `/loop` iteration can call `make check-backend` with confidence.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

- (empty — to be filled by implementer after first attempt)

### T02 notes

- (empty)

### T03 notes

- (empty)

### T04 notes

- (empty)

### T05 notes

- (empty)

### T06 notes

- (empty)

### T07 notes

- (empty)

### T08 notes

- See `notes.md` → `## T08 first-run sweep`, `## T08 seeded-violation probe`, `## T08 follow-ups`, `## T08 make -n check-frontend dry-run`, `### T08 notes` for the full artifact.
