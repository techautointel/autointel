# Design: Frontend Test + Quality Foundation (ADR-0006 implementation)

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

This spec is a pure tooling-installation pass: no application code is touched, only the `frontend/` workspace manifest and five net-new tool config files. The implementer edits `frontend/package.json` to declare the ADR-0006 frontend toolchain (eslint 9 + flat config, prettier, vitest + jsdom + @testing-library/react, knip) in `devDependencies`, adds new npm scripts (`lint`, `test`, `test:run`, optional `format` / `format:check`), and pins `"engines": { "node": ">=20" }`. `npm install` is **human-gated** per `CLAUDE.md` — the implementer never runs it. One config file per tool is introduced (`eslint.config.js`, `.prettierrc` + `.prettierignore`, `vitest.config.ts` + `src/test/setup.ts` + `src/test/smoke.test.tsx`, `knip.config.ts`); the existing `frontend/tsconfig.json` remains authoritative for `tsc --noEmit` — no new tsconfig is introduced. All three ignore surfaces (eslint, prettier, knip) exclude `dist/`, `node_modules/`, and the openapi-ts output path `src/client/` confirmed via `frontend/openapi-ts.config.ts` → `output: "./src/client"`. The final task runs each tool against the existing tree for the first time, capturing violations verbatim to `notes.md` under per-tool headings without silencing them — existing code is NOT migrated to pass, per the out-of-scope clause in the spec.

## Architecture

```mermaid
flowchart LR
    A[Developer / CI] -->|npm run lint| B[eslint.config.js]
    A -->|npx prettier --check .| C[.prettierrc + .prettierignore]
    A -->|npm run test:run -- --coverage| D[vitest.config.ts + src/test/setup.ts]
    A -->|npx tsc --noEmit| E[frontend/tsconfig.json existing]
    A -->|npx knip| F[knip.config.ts]
    B --> G[frontend/src/**/*.ts,tsx]
    C --> G
    D --> H[src/test/smoke.test.tsx]
    E --> G
    F --> G
    B -.ignores.-> I[src/client/ dist/ node_modules/]
    C -.ignores.-> I
    F -.ignores.-> I
```

## File plan

### Create

- `frontend/eslint.config.js` — ESLint 9 flat config (ESM `export default [...]`); enables `typescript-eslint` recommended + `eslint-plugin-react-hooks` recommended; places `eslint-config-prettier` last; ignores `dist/`, `node_modules/`, `src/client/`.
- `frontend/.prettierrc` — JSON with `{ "semi": false, "singleQuote": false, "trailingComma": "all", "printWidth": 100, "tabWidth": 2 }`.
- `frontend/.prettierignore` — excludes `dist/`, `node_modules/`, `src/client/`, plus `package-lock.json`, `openapi.json` (generated, already in repo).
- `frontend/vitest.config.ts` — imports base Vite config resolver, sets `test.environment = "jsdom"`, `test.globals = true`, `test.setupFiles = ["./src/test/setup.ts"]`, `test.coverage.provider = "v8"`, `test.coverage.reporter = ["text", "html"]`; preserves `resolve.alias` for `@`.
- `frontend/src/test/setup.ts` — `import "@testing-library/jest-dom"` so custom matchers load in every test.
- `frontend/src/test/smoke.test.tsx` — renders `<div>smoke</div>` via `@testing-library/react`'s `render`, asserts `screen.getByText("smoke")`.
- `frontend/knip.config.ts` — `entry: ["index.html", "src/main.tsx"]`, `project: ["src/**/*.{ts,tsx}"]`, `ignore: ["src/client/**"]`.
- `docs/specs/frontend-test-foundation/notes.md` — per-tool first-run sections (lint, prettier, tsc, knip, vitest+coverage) populated by final task.

### Modify

- `frontend/package.json` — add devDeps (`eslint@^9`, `typescript-eslint@^8`, `eslint-plugin-react@^7` [declared but NOT wired in config per REQ-2 minimum-adoption clause], `eslint-plugin-react-hooks@^5`, `eslint-config-prettier@^9`, `prettier@^3`, `vitest@^2`, `@vitest/coverage-v8@^2`, `jsdom@^25`, `@testing-library/react@^16`, `@testing-library/jest-dom@^6`, `knip@^5`); add scripts (`lint`, `test`, `test:run`, `format`, `format:check`); add `"engines": { "node": ">=20" }` block. No `dependencies` entry changes. Existing `dev`/`build`/`preview`/`generate-client` scripts preserved verbatim.

### Not created / not modified (explicit non-goals)

- No new `tsconfig*.json` file (REQ-6).
- No Makefile changes (owned by sibling spec `code-quality-gate`).
- No CI workflows, pre-commit hooks, or Claude Code hooks.
- No changes to `frontend/vite.config.ts`, `frontend/openapi-ts.config.ts`, or any `frontend/src/` application code (test setup dir is new-only).

## Data model

N/A — this spec introduces no runtime types, schemas, or DB models.

## API contract

N/A — no HTTP surface changes. OpenAPI regeneration via `make generate-client` is unaffected.

## Test strategy

- **Smoke**: `frontend/src/test/smoke.test.tsx` renders `<div>smoke</div>` via `@testing-library/react` and asserts `screen.getByText("smoke")`. This is the only test this spec lands — it exercises jsdom + testing-library + vitest + jest-dom matchers end-to-end and gives `--coverage` something to measure.
- **Unit / integration / e2e**: explicitly out of scope. Future specs (per ADR-0006 coverage-floor follow-up) will add meaningful component and route tests.
- **Tool self-checks** (per-task Accept blocks):
  - `npx eslint --version` / `npx prettier --version` / `npx vitest --version` / `npx knip --version` exit 0 after human runs `npm install`.
  - `npm run lint` exits 0 on clean tree, non-zero on a file with a deliberate violation.
  - `npx prettier --check .` exits 0 on formatted tree, non-zero on drift.
  - `npm run test:run -- --coverage` executes the smoke test, prints coverage to stdout, writes HTML to `coverage/`.
  - `npx tsc --noEmit` runs against existing `tsconfig.json` — exit 0 OR exit non-zero with pre-existing errors captured to `notes.md` (no new suppressions added).
  - `npx knip` runs; first-run flagged issues are captured verbatim to `notes.md` for user triage.

## Vitest globals decision (documented per REQ-4)

`test.globals = true` is locked for ergonomics: test files use `describe`, `it`, `expect`, `vi` without explicit imports. Trade-off accepted — slightly less explicit than `import { describe, it, expect } from "vitest"` but matches Jest muscle memory and is the default for most Vite + React template projects. `@testing-library/jest-dom` matcher extension is loaded globally via `src/test/setup.ts`.

## Generated-client ignore surface (REQ-7)

All three ignore surfaces reference `src/client/` (full path `frontend/src/client/` per `frontend/openapi-ts.config.ts` `output: "./src/client"` resolution):

| Tool | Ignore location | Glob |
|---|---|---|
| eslint | `eslint.config.js` top-level `{ ignores: [...] }` config object | `src/client/**`, `dist/**`, `node_modules/**` |
| prettier | `.prettierignore` | `src/client/`, `dist/`, `node_modules/`, `package-lock.json`, `openapi.json` |
| knip | `knip.config.ts` `ignore` array | `src/client/**` |
| tsc | NOT excluded — existing tsconfig `include: ["src/**/*.ts", "src/**/*.tsx"]` covers `src/client/`; any errors surface as follow-up spec per REQ-6 |

Maintenance hazard noted in `notes.md`: if `frontend/openapi-ts.config.ts` `output` path ever changes, all three ignore surfaces must be updated together.

## Risks & rollback

- **Risk**: `npm install` adds ~12 packages and may pull peer-dep conflicts (eslint 9 + typescript-eslint 8 + react-hooks 5 version matrix). **Mitigation**: lower-bound `^` ranges per REQ-1; if install fails, implementer surfaces the error to the user, who pins a narrower range before re-running install (human-gated).
- **Risk**: first-run `npx tsc --noEmit` against generated `src/client/` produces hundreds of errors under `strict: true` + `noUnusedLocals: true`. **Mitigation**: REQ-6 explicitly allows non-zero exit with captured output; a follow-up spec (NOT this one) decides whether to exclude `src/client/` in tsconfig or fix the generator. No suppressions added here.
- **Risk**: first-run `npx knip` flags every `@tanstack/*` devtools package as unused (common false positive for devtool-only imports). **Mitigation**: REQ-5 acceptance allows `ignore` / `ignoreDependencies` additions ONLY if first run confirms them as false positives; the default config ships with `src/client/**` ignored and nothing else, capturing the raw output for user triage.
- **Risk**: `eslint-plugin-react` is declared in `devDependencies` (REQ-1) but NOT wired into the flat config (REQ-2 minimum-adoption clause). Knip may flag it as unused. **Mitigation**: if knip's first run flags `eslint-plugin-react`, the final task adds it to `ignoreDependencies` in `knip.config.ts` with a one-line comment pointing at the follow-up strictness-pass spec — this is the sole exception to REQ-9's no-silencing rule, because the dep is reserved for an already-planned follow-up. Documented in `notes.md`.
- **Risk**: implementer accidentally runs `npm install`. **Mitigation**: REQ-8 acceptance + every task's Accept block repeats `HUMAN-GATED: operator must run 'npm install' in frontend/ before this check can pass`; `.claude/settings.local.json` should already block unsupervised `npm install` invocations per `CLAUDE.md` loop safety.
- **Rollback**: `git revert` of each task commit is safe — nothing is in the runtime path. If the `package.json` commit is reverted, `npm install` re-run restores the previous `node_modules/`. No migrations, no runtime behavior changes.

## Dependencies

Upstream specs that must be done first:
- None — this is the upstream half of ADR-0006 rollout.

Downstream consumers:
- `docs/specs/code-quality-gate/spec.md` — its REQ-8 (`make check-frontend`) invokes `npm run lint`, `npx prettier --check .`, `npx tsc --noEmit`, `npx vitest run --coverage`, `npx knip` and will fail until this spec lands.

## Decisions recorded

- `docs/decisions/0006-code-quality-toolchain-and-gate.md` — source ADR; this spec realizes the frontend half.
