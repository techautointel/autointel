# Spec: Frontend Test + Quality Foundation (ADR-0006 implementation)

> **Slug:** `frontend-test-foundation`  **Priority:** P0  **Source:** `docs/decisions/0006-code-quality-toolchain-and-gate.md`

## Summary

Install and configure the baseline frontend code-quality and test tooling required by ADR-0006 so that the sibling spec `code-quality-gate`'s `make check-frontend` target has runnable tools behind its invocations. The current `frontend/package.json` ships NO eslint, NO prettier, NO vitest, NO knip, and defines NO `lint` or `test` npm scripts — this spec is a net-new install and configuration pass. Dependency additions are **human-gated** per `CLAUDE.md` → Autonomous loop safety: the implementer edits `package.json` and surfaces the `npm install` command; the user runs it. The spec lands a minimum-viable baseline (one smoke test, no coverage floor, first-run violations captured to `notes.md` for triage) so the gate can begin exercising real tools without hiding pre-existing issues behind blanket suppressions.

## Depends on

None. This is the upstream half of the ADR-0006 rollout. The sibling spec `code-quality-gate` declares `Depends on: frontend-test-foundation` — `make check-frontend` will not pass until this spec lands. Backend REQs in `code-quality-gate` are independent and may proceed in parallel.

## Requirements (EARS-lite)

Each requirement follows: `WHEN <trigger/state>, THE SYSTEM SHALL <behavior>`.

- **REQ-1** — Frontend dev-dependencies declared: WHEN a developer inspects `frontend/package.json`, THE SYSTEM SHALL declare the ADR-0006 frontend toolchain in `devDependencies`: `eslint` (9.x), `typescript-eslint` (parser + plugin, flat-compatible), `eslint-plugin-react`, `eslint-plugin-react-hooks`, `eslint-config-prettier`, `prettier`, `vitest`, `@vitest/coverage-v8`, `jsdom`, `@testing-library/react`, `@testing-library/jest-dom`, and `knip`.
  - **Acceptance**:
    - `frontend/package.json` diff adds each of the listed packages under `devDependencies` with lower-bound version ranges (`^x.y.z`); no `dependencies` entries are modified.
    - **HUMAN-GATED**: `tasks.md` (produced by `/plan`) flags the actual `npm install` step as human-gated per `CLAUDE.md` → Autonomous loop safety → "dependency additions/upgrades in `pyproject.toml` / `package.json`". The implementer edits the manifest but does NOT execute the install.
    - After the human runs `npm install`, `npx eslint --version`, `npx prettier --version`, `npx vitest --version`, and `npx knip --version` all exit 0.

- **REQ-2** — ESLint flat config present and runnable: WHEN `npm run lint` runs in `frontend/`, THE SYSTEM SHALL lint the project using a flat config at `frontend/eslint.config.js` that enables `typescript-eslint` recommended rules, `eslint-plugin-react-hooks` recommended rules, and places `eslint-config-prettier` last in the chain to disable formatting-adjacent rules.
  - **Acceptance**:
    - `frontend/eslint.config.js` exists and is a flat config (array of config objects, ESM `export default`). No `.eslintrc*` files are introduced.
    - Ignore globs cover at minimum `dist/`, `node_modules/`, and the openapi-ts generated client output path `src/client/` (confirmed per `frontend/openapi-ts.config.ts` `output: "./src/client"`).
    - `package.json` has a `scripts.lint` entry set to `eslint .`; running `npm run lint` against the current clean tree exits 0, and running against a file containing a deliberate lint violation (e.g., `const x = 1` unused) exits non-zero.
    - React 18 lint rule adoption is MINIMUM: only `plugin:react-hooks/recommended` is enabled; `plugin:react/recommended` and `plugin:react/jsx-runtime` are explicitly NOT adopted in this spec (follow-up strictness-pass spec may add them once the gate is green).
    - First-run violations on existing code are captured to `docs/specs/frontend-test-foundation/notes.md` for user triage, NOT silenced with blanket disables.

- **REQ-3** — Prettier configured with project ignores: WHEN `npx prettier --check .` runs in `frontend/`, THE SYSTEM SHALL check formatting using `frontend/.prettierrc` and skip paths listed in `frontend/.prettierignore`.
  - **Acceptance**:
    - `frontend/.prettierrc` exists with the locked defaults: `semi: false`, `singleQuote: false`, `trailingComma: "all"`, `printWidth: 100`, `tabWidth: 2`.
    - `frontend/.prettierignore` excludes `dist/`, `node_modules/`, and the openapi-ts generated client output path `src/client/`.
    - Optional convenience `scripts.format` (`prettier --write .`) and `scripts.format:check` (`prettier --check .`) exist; the gate invocation in `code-quality-gate` uses `npx prettier --check .` directly and does not depend on these scripts, but they must not conflict.
    - `npx prettier --check .` on formatted code exits 0; on a file with deliberate formatting drift exits non-zero.

- **REQ-4** — Vitest configured with jsdom and coverage: WHEN `npm run test:run -- --coverage` runs in `frontend/`, THE SYSTEM SHALL execute Vitest in non-watch mode against a jsdom environment with the v8 coverage provider and emit coverage reports to stdout and HTML.
  - **Acceptance**:
    - `frontend/vitest.config.ts` exists, Vite-aligned (reuses `resolve.alias` for `@`), sets `test.environment = "jsdom"`, `test.globals = true` (locked — ergonomic; documented in `design.md`), and `test.coverage.provider = "v8"` with `reporter: ["text", "html"]`.
    - NO coverage threshold is gated (no `thresholds` / `lines: N` floor) — deferred per ADR-0006 open question #1.
    - A setup file `frontend/src/test/setup.ts` is registered via `test.setupFiles` and imports `@testing-library/jest-dom` so custom matchers are available in component tests.
    - `package.json` has `scripts.test` = `vitest` (watch mode for dev) and `scripts.test:run` = `vitest run` (non-watch, what the gate calls).
    - A smoke test exists at `frontend/src/test/smoke.test.tsx` that renders a trivial inline component (e.g., `<div>smoke</div>`) via `@testing-library/react` and asserts `screen.getByText("smoke")` — exercising the full jsdom + testing-library + vitest stack — so `npm run test:run -- --coverage` produces non-zero coverage output and the gate has something meaningful to execute.

- **REQ-5** — Knip configured with project-appropriate entries and ignores: WHEN `npx knip` runs in `frontend/`, THE SYSTEM SHALL analyze unused files, exports, and dependencies using `frontend/knip.config.ts` with Vite/React-appropriate entries and the openapi-ts generated client excluded.
  - **Acceptance**:
    - `frontend/knip.config.ts` exists; `entry` covers the Vite entry (`index.html` and/or `src/main.tsx`); `project` covers `src/**/*.{ts,tsx}`.
    - `ignore` excludes the openapi-ts output path `src/client/**`; knip/vitest/eslint config files themselves are added to `ignore` or `ignoreDependencies` only if knip's first run flags them as false positives.
    - First `npx knip` run is expected to flag real issues; output is captured verbatim to `docs/specs/frontend-test-foundation/notes.md` for user triage — the implementer does NOT auto-delete flagged files or add blanket ignores to silence signal.

- **REQ-6** — TypeScript `--noEmit` gate runs against existing tsconfig: WHEN `npx tsc --noEmit` runs in `frontend/`, THE SYSTEM SHALL type-check the project using the existing `frontend/tsconfig.json` without a new tsconfig being introduced by this spec.
  - **Acceptance**:
    - No new `tsconfig*.json` file is created by this spec; existing `frontend/tsconfig.json` (`strict: true`, `noUnusedLocals: true`, `noUnusedParameters: true`, includes `src/**/*.ts` and `src/**/*.tsx`) remains authoritative.
    - Running `npx tsc --noEmit` in `frontend/` after the install completes either exits 0, or exits non-zero with pre-existing errors captured to `docs/specs/frontend-test-foundation/notes.md` for user triage. Pre-existing errors must NOT be silenced with new `// @ts-ignore` / `// @ts-expect-error` / `any` additions as part of this spec.
    - If the generated `src/client/` has type errors under the existing strict config, this is flagged as a follow-up spec rather than silenced here (no new tsconfig excluding `src/client/` is introduced by this spec).
    - If `tsconfig.json` is materially absent or the config is incompatible with `--noEmit` (e.g., a future removal of `noEmit: true`), the implementer pauses and raises it rather than patching silently.

- **REQ-7** — Generated openapi-ts client is excluded from every tool: WHEN eslint, prettier, or knip runs, THE SYSTEM SHALL skip the openapi-ts generated client output directory so regenerated code never trips the gate.
  - **Acceptance**:
    - The openapi-ts output path `frontend/src/client/` (per `frontend/openapi-ts.config.ts` `output: "./src/client"`) appears in the ignore globs of `eslint.config.js`, `.prettierignore`, and `knip.config.ts`.
    - Running `npm run generate-client` followed by `npm run lint`, `npx prettier --check .`, and `npx knip` does not produce new failures attributable to the regenerated client.
    - If the openapi-ts output path is later changed in `frontend/openapi-ts.config.ts`, all three ignore entries must be updated together (documented in `notes.md` as a maintenance hazard).

- **REQ-8** — Dependency-install guardrail honored: WHEN an implementer agent executes tasks in this spec, THE SYSTEM SHALL NOT silently run `npm install`, `npm ci`, `npm update`, or `npx <tool> --init` commands that materialize dependencies; the agent SHALL edit manifests and configs, then surface the install command for the human operator.
  - **Acceptance**:
    - `tasks.md` tasks touching `frontend/package.json` have an explicit "HUMAN-GATED: run `npm install` in `frontend/` after review" note in their Accept block.
    - No orchestrator last-action line in `docs/progress.md` records an `npm install` / `npm ci` command originating from the implementer.
    - The guardrail matches `CLAUDE.md` → Autonomous loop safety → "Human-gated" bullet verbatim in intent.

- **REQ-9** — First-run violations are captured, not silenced: WHEN any of `npm run lint`, `npx prettier --check .`, `npx tsc --noEmit`, `npx knip`, or `npm run test:run -- --coverage` produces non-zero output on its first execution against the existing codebase, THE SYSTEM SHALL record the output to `docs/specs/frontend-test-foundation/notes.md` under a per-tool heading for user triage.
  - **Acceptance**:
    - `docs/specs/frontend-test-foundation/notes.md` exists after implementation with sections for each of the five tools; sections that ran clean say "clean on first run"; sections that produced violations include the raw output (or a truncated excerpt with full output preserved in the commit).
    - No new blanket suppressions (`/* eslint-disable */` at file top, wide `.prettierignore` entries beyond `dist/`/`node_modules/`/generated-client, `knip` `ignore` entries added solely to silence first-run hits) are introduced to force tools green.
    - Existing code is NOT migrated to pass the tools as part of this spec — that is explicitly out of scope.

## Non-goals

- Makefile `check-frontend` / `check` targets (owned by sibling spec `code-quality-gate`, REQ-8/REQ-9 there).
- CLAUDE.md wording alignment for the gate (owned by `code-quality-gate` REQ-10).
- Resolving ADR-0006's three deferred open questions (coverage floor, mypy strictness, full knip tuning).
- Backend tooling (ruff/mypy/vulture/deptry/pytest-cov) — owned by `code-quality-gate` REQ-1 through REQ-7.
- Comprehensive component tests or test coverage work — ONE smoke test only, just enough to give the gate something to execute and a non-zero coverage baseline.
- Migrating existing `frontend/src/` code to pass eslint / prettier / knip / tsc. First-run violations are captured to `notes.md` for user triage, not auto-fixed.
- Pre-commit hooks, Claude Code `Stop` / `PostToolUse` hooks, CI workflow files.
- Adopting additional plugins beyond those listed in REQ-1 (e.g., `eslint-plugin-jsx-a11y`, `eslint-plugin-import`, `eslint-plugin-vitest`) — deferrable to follow-up specs if needed.

## Constraints

- **Stack**: must match the existing frontend stack — Vite 7, React 18, TypeScript 5.2, SWC React plugin, TanStack Router + Query, Chakra UI. No runtime-dependency changes; only `devDependencies` additions.
- **Backward compat**: `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/openapi-ts.config.ts`, and the existing `scripts.dev` / `scripts.build` / `scripts.preview` / `scripts.generate-client` entries remain unchanged. New scripts (`lint`, `test`, `test:run`, optional `format`, `format:check`) are additive only.
- **Node / npm**: `frontend/package.json` MUST declare `"engines": { "node": ">=20" }`. No `.nvmrc` is created by this spec.
- **Performance**: `npm run test:run -- --coverage` should complete in under ~10s on a one-smoke-test baseline; `npm run lint` and `npx prettier --check .` should complete in under ~5s on the existing `frontend/src/` tree. Record actuals in `notes.md` if measurably higher.
- **Safety**: must not edit `.env`, must not modify Docker Compose services, must not run `npm install`, must not auto-regenerate the openapi-ts client. Manifest edits are the only gated operation and are human-executed.
- **Style**: flat eslint config (not legacy `.eslintrc`), ESM everywhere (`"type": "module"` is set), TypeScript config files where supported (`vitest.config.ts`, `knip.config.ts`), JS only where the tool does not support TS configs on the chosen version (`eslint.config.js` is the canonical name for ESLint flat).

## Open questions

- [x] **openapi-ts output path confirmation** — RESOLVED 2026-04-24: confirmed `frontend/openapi-ts.config.ts` → `output: "./src/client"`, resolved to `frontend/src/client/`. Locked into `eslint.config.js` ignore globs, `.prettierignore`, and `knip.config.ts` `ignore` per REQ-2 / REQ-3 / REQ-5 / REQ-7. (Original question: Inspected `frontend/openapi-ts.config.ts`: `output: "./src/client"` → resolved path is `frontend/src/client/`. The spec assumes this; planner should re-verify at plan time and confirm no sub-paths outside `src/client/` are written by `@hey-api/openapi-ts` 0.57.x.)
- [x] **tsconfig.json current state and `tsc --noEmit` hazards** — RESOLVED 2026-04-24: investigation deferred to implementation time; this spec does NOT introduce an additional tsconfig. Existing `frontend/tsconfig.json` remains authoritative. If generated `src/client/` has type errors under the existing strict config, flag as a follow-up spec rather than silencing (codified in REQ-6). Errors surfaced during implementation are captured to `notes.md`. (Original question: Inspected: `frontend/tsconfig.json` exists with `strict: true`, `noUnusedLocals: true`, `noUnusedParameters: true`, `allowImportingTsExtensions: true`, `noEmit: true`, `moduleResolution: "bundler"`, `paths: { "@/*": ["./src/*"] }`, `references: [{ path: "./tsconfig.node.json" }]`. Unknowns: does `npx tsc --noEmit` exit 0 today, and does the generated `src/client/` type-check cleanly under `src/**/*.ts{,x}`?)
- [x] **Strict React 18 lint rules adoption** — RESOLVED 2026-04-24: adopt MINIMUM first — `plugin:react-hooks/recommended` only. `plugin:react/recommended` and `plugin:react/jsx-runtime` are NOT added in this spec. A follow-up strictness-pass spec can be created once the gate is green. Locked into REQ-2 acceptance. (Original question: Adopt `plugin:react/recommended` + `plugin:react/jsx-runtime` + `plugin:react-hooks/recommended` now, or land a minimum and do a follow-up strictness pass?)
- [x] **Vitest globals vs. explicit imports** — RESOLVED 2026-04-24: use `test.globals = true` in `vitest.config.ts` for ergonomics. Documented in `design.md` (planner-time). Locked into REQ-4 acceptance. (Original question: `test.globals = true` vs explicit `import { describe, it, expect } from "vitest"`?)
- [x] **Node / npm version floor** — RESOLVED 2026-04-24: ADD `"engines": { "node": ">=20" }` to `frontend/package.json`. No `.nvmrc` created by this spec. Codified in Constraints → Node / npm. (Original question: ESLint 9 requires Node ≥ 18.18, Vitest 1+ requires Node ≥ 18. Should this spec add an `engines` block?)
- [x] **Prettier defaults** — RESOLVED 2026-04-24: `semi: false`, `singleQuote: false`, `trailingComma: "all"`, `printWidth: 100`, `tabWidth: 2`. Locked into `frontend/.prettierrc` per REQ-3 acceptance. (Original question: ADR-0006 did not pin prettier settings. Propose defaults OR let prettier's built-ins stand?)
- [x] **Initial smoke test location and shape** — RESOLVED 2026-04-24: render a minimal inline component via `@testing-library/react` at `frontend/src/test/smoke.test.tsx` (e.g., `<div>smoke</div>`) and assert the text via `screen.getByText("smoke")`. This exercises the full jsdom + testing-library + vitest stack meaningfully, not a trivial `true === true`. Locked into REQ-4 acceptance. (Original question: Plain `smoke.test.ts` asserting truthy, or a minimal `@testing-library/react` render?)

## References

- `docs/decisions/0006-code-quality-toolchain-and-gate.md` — source decision (frontend toolchain section)
- `docs/specs/code-quality-gate/spec.md` — sibling spec; its REQ-8 (`make check-frontend`) invokes the tools configured here
- `CLAUDE.md` — `## Autonomous loop safety` (Human-gated list: `package.json` dep additions), `### Code` subsection
- `frontend/package.json` — current manifest (no lint/test scripts, no eslint/prettier/vitest/knip deps)
- `frontend/tsconfig.json` — existing strict config, authoritative for `tsc --noEmit`
- `frontend/vite.config.ts` — SWC React + TanStack Router plugin, `@/*` path alias
- `frontend/openapi-ts.config.ts` — generated client output path (`./src/client`), relevant to REQ-7 ignore globs

## Change log

- 2026-04-24 — initial spec, 9 REQs, 7 open questions. Upstream of `code-quality-gate`; all dependency installs marked human-gated per `CLAUDE.md`.
- 2026-04-24 — resolved all 7 open questions (openapi-ts path, tsc hazards policy, React 18 lint minimum, vitest globals, engines ≥20, prettier defaults, smoke-test shape); spec ready for /plan.
