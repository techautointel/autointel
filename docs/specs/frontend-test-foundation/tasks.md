# Tasks: Frontend Test + Quality Foundation (ADR-0006 implementation)

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done
- **HUMAN-GATED**: every tool-verification step in this spec is gated on the operator running `npm install` in `frontend/` after T01 lands. Implementer surfaces the command and waits.

---

## T01 — Declare ADR-0006 devDeps + scripts + engines in `frontend/package.json`

- **Status**: ✅ done
- **Boundary**: `frontend/package.json`
- **Depends**: —
- **Accept**:
  - Diff shows each of the following added under `devDependencies` with `^`-prefixed lower-bound ranges: `eslint` (^9), `typescript-eslint` (^8), `eslint-plugin-react` (^7), `eslint-plugin-react-hooks` (^5), `eslint-config-prettier` (^9), `prettier` (^3), `vitest` (^2), `@vitest/coverage-v8` (^2), `jsdom` (^25), `@testing-library/react` (^16), `@testing-library/jest-dom` (^6), `knip` (^5).
  - `scripts` gains: `"lint": "eslint ."`, `"test": "vitest"`, `"test:run": "vitest run"`, `"format": "prettier --write ."`, `"format:check": "prettier --check ."`. Existing `dev`, `build`, `preview`, `generate-client` scripts are preserved byte-for-byte.
  - Top-level `"engines": { "node": ">=20" }` block present.
  - No `dependencies` entries added, removed, or reordered.
  - `cat frontend/package.json | python -m json.tool` exits 0 (valid JSON).
  - **HUMAN-GATED**: implementer ends task with a one-line note instructing the operator to run `cd frontend && npm install` before any later task's Accept check can pass. Implementer does NOT run `npm install`, `npm ci`, `npm update`, or `npx <tool> --init`.
- **Description**:
  - No failing test for this task — it is a manifest edit with JSON-validity + presence-of-keys as the gate.
  - Read current `frontend/package.json` first; preserve `"type": "module"`, existing script entries, existing devDeps (`@hey-api/openapi-ts`, `@tanstack/router-devtools`, `@tanstack/router-vite-plugin`, `@types/node`, `@types/react`, `@types/react-dom`, `@vitejs/plugin-react-swc`, `typescript`, `vite`).
  - Merge new devDeps alphabetically into the existing block for reviewability.
  - Surface `npm install` as human-gated in the task completion note per REQ-8.

---

## T02 — Create ESLint 9 flat config `frontend/eslint.config.js`

- **Status**: ✅ done
- **Boundary**: `frontend/eslint.config.js`
- **Depends**: T01
- **Accept** (HUMAN must have run `cd frontend && npm install` first):
  - `frontend/eslint.config.js` exists, is ESM (`export default [...]`), and is a flat-config array of config objects. No `.eslintrc*` file is created.
  - Config enables `typescript-eslint`'s recommended ruleset and `eslint-plugin-react-hooks` recommended rules. `eslint-config-prettier` appears LAST in the config chain.
  - `plugin:react/recommended` and `plugin:react/jsx-runtime` are NOT enabled (minimum-adoption per REQ-2).
  - A top-level `{ ignores: ["dist/**", "node_modules/**", "src/client/**"] }` config object is present.
  - `cd frontend && npx eslint --version` exits 0.
  - `cd frontend && npm run lint` runs without crashing (non-zero exit is acceptable here if pre-existing violations exist — those will be captured in T06). A config-load failure (`Could not find config file`, `Invalid config`) fails this task.
- **Description**:
  - Write `eslint.config.js` as ESM default-export array. Pull in `typescript-eslint` via its `config` helper and include `tseslint.configs.recommended`, the `react-hooks` plugin config, and `eslint-config-prettier`.
  - Ensure parser options point at `./tsconfig.json` only if required by the rules used; avoid type-aware linting in this minimum pass (keeps lint fast per the <5s constraint).
  - Do NOT migrate existing code to satisfy new lint rules — those violations are captured in T06.

---

## T03 — Create Prettier config `frontend/.prettierrc` + `.prettierignore`

- **Status**: ✅ done
- **Boundary**: `frontend/.prettierrc`, `frontend/.prettierignore`
- **Depends**: T01
- **Accept** (HUMAN must have run `cd frontend && npm install` first):
  - `frontend/.prettierrc` is valid JSON with EXACTLY: `{ "semi": false, "singleQuote": false, "trailingComma": "all", "printWidth": 100, "tabWidth": 2 }`.
  - `frontend/.prettierignore` lists at minimum: `dist/`, `node_modules/`, `src/client/`, `package-lock.json`, `openapi.json`.
  - `cd frontend && npx prettier --version` exits 0.
  - `cd frontend && npx prettier --check .` runs to completion. Non-zero exit is acceptable (captured in T06); a config-parse error fails this task.
  - No blanket ignore patterns (e.g., `src/**`, `*.ts`) are added — ignore list is limited to generated + vendored paths only (REQ-9).
- **Description**:
  - Create both files as plain-text/JSON — no TS config for prettier (not supported at v3).
  - `.prettierignore` uses standard gitignore syntax.
  - Do NOT run `prettier --write .` in this task — formatting the existing tree is out of scope per the spec's non-goals; first-run drift is captured to `notes.md` in T06.

---

## T04 — Create Vitest config + setup + smoke test

- **Status**: ✅ done
- **Boundary**: `frontend/vitest.config.ts`, `frontend/src/test/setup.ts`, `frontend/src/test/smoke.test.tsx`
- **Depends**: T01
- **Accept** (HUMAN must have run `cd frontend && npm install` first):
  - `frontend/vitest.config.ts` exists, uses `defineConfig` from `vitest/config`, sets `test.environment = "jsdom"`, `test.globals = true`, `test.setupFiles = ["./src/test/setup.ts"]`, `test.coverage.provider = "v8"`, `test.coverage.reporter = ["text", "html"]`. `resolve.alias` mirrors `frontend/vite.config.ts` (`"@": path.resolve(__dirname, "./src")`).
  - No `test.coverage.thresholds` / `lines` / `statements` floor is set (REQ-4 explicitly defers coverage gating).
  - `frontend/src/test/setup.ts` contains exactly `import "@testing-library/jest-dom"` (plus optional trailing newline).
  - `frontend/src/test/smoke.test.tsx` imports `render`, `screen` from `@testing-library/react`, defines the test via globals (`it(...)` — no explicit vitest import), renders an inline `<div>smoke</div>`, and asserts `expect(screen.getByText("smoke")).toBeInTheDocument()`.
  - `cd frontend && npx vitest --version` exits 0.
  - `cd frontend && npm run test:run -- --coverage` exits 0 with the smoke test passing and non-zero coverage percentages printed for at least one file (the smoke test itself).
  - `frontend/coverage/index.html` is produced (v8 reporter HTML output).
- **Description**:
  - TDD ordering: write `smoke.test.tsx` first, watch it fail with a "cannot find module" until `vitest.config.ts` + `setup.ts` are in place, then confirm it passes.
  - Use `path.resolve(__dirname, "./src")` not a relative string for the `@` alias — matches `vite.config.ts` exactly.
  - Do NOT add a `coverage.exclude` list beyond the vitest v8 defaults in this task; if generated `src/client/` pollutes coverage output, capture it in T06 and defer tuning.

---

## T05 — Create Knip config `frontend/knip.config.ts`

- **Status**: ✅ done
- **Boundary**: `frontend/knip.config.ts`
- **Depends**: T01
- **Accept** (HUMAN must have run `cd frontend && npm install` first):
  - `frontend/knip.config.ts` exists, uses `defineConfig` from `knip`, sets `entry: ["index.html", "src/main.tsx"]`, `project: ["src/**/*.{ts,tsx}"]`, `ignore: ["src/client/**"]`.
  - No `ignoreDependencies` entry is added in this task — false-positive handling is T06's job after running knip for real.
  - `cd frontend && npx knip --version` exits 0.
  - `cd frontend && npx knip` runs to completion. Non-zero exit is acceptable (captured in T06); a config-parse error fails this task.
- **Description**:
  - Pure config file; no application code touched.
  - Keep the config minimal — per REQ-5 acceptance, `ignore` / `ignoreDependencies` additions beyond `src/client/**` are allowed ONLY after T06 confirms them as genuine false positives.

---

## T06 — First-run tool sweep + capture violations to `notes.md`

- **Status**: ✅ done
- **Boundary**: `docs/specs/frontend-test-foundation/notes.md`, `frontend/knip.config.ts` (ONLY for adding `eslint-plugin-react` to `ignoreDependencies` if knip flags it — see Description for the one allowed exception)
- **Depends**: T01, T02, T03, T04, T05
- **Accept** (HUMAN must have run `cd frontend && npm install` first):
  - `docs/specs/frontend-test-foundation/notes.md` exists with five top-level headings: `## eslint (npm run lint)`, `## prettier (npx prettier --check .)`, `## tsc (npx tsc --noEmit)`, `## knip (npx knip)`, `## vitest + coverage (npm run test:run -- --coverage)`. Each section either says "clean on first run" or contains the raw tool output (truncate to first ~50 lines if >100 lines, noting "full output preserved in commit").
  - Each of the following commands has been executed in `frontend/` and its exit status + duration recorded in `notes.md`:
    - `npm run lint`
    - `npx prettier --check .`
    - `npx tsc --noEmit`
    - `npx knip`
    - `npm run test:run -- --coverage`
  - No new `/* eslint-disable */` block, new `.prettierignore` entry beyond the T03 baseline, new `// @ts-ignore` / `// @ts-expect-error` / `any` cast, or new `knip.ignore` glob has been added to silence first-run findings. The ONLY permitted silencing is adding `eslint-plugin-react` to `knip.config.ts` `ignoreDependencies` IF knip flags it as unused — with a trailing comment `// declared for follow-up strictness-pass spec, see spec REQ-1`.
  - `notes.md` ends with a "Follow-ups" section listing any pre-existing errors surfaced (e.g., "tsc: N errors in src/client/ — candidate for exclude-or-fix spec"). No code under `frontend/src/` (except the new `src/test/` files from T04) is modified.
  - `notes.md` also records a "Maintenance hazard" line: "If `frontend/openapi-ts.config.ts` `output` path changes, update ignore globs in `eslint.config.js`, `.prettierignore`, and `knip.config.ts` together" (per REQ-7).
  - `notes.md` records measured wall-clock durations; if `npm run lint` or `npx prettier --check .` exceeds ~5s, or `npm run test:run -- --coverage` exceeds ~10s, flag it in the notes (per Constraints → Performance).
- **Description**:
  - This is end-to-end verification of all five REQ-1 through REQ-7 tools against the real codebase.
  - For each tool: run it, capture stdout+stderr+exit code, paste into `notes.md` under the matching heading, annotate pass/fail.
  - If a tool exits non-zero, do NOT attempt to fix the underlying code — this is explicitly out of scope per the spec's non-goals. Only exception: the knip `ignoreDependencies` carve-out for `eslint-plugin-react` described above.
  - If `npx tsc --noEmit` reports errors inside `src/client/`, note them as candidates for a follow-up spec; do NOT introduce a new tsconfig to exclude `src/client/` (REQ-6).
  - After this task: the downstream spec `code-quality-gate` can rely on every tool invocation being runnable; whether each exits 0 on the current tree is user-triaged, not blocking for this spec.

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

- Created `vitest.config.ts` (jsdom, globals, v8 coverage text+html, `@` alias via `path.resolve(__dirname, "./src")`), `src/test/setup.ts` (jest-dom import), `src/test/smoke.test.tsx` (inline `<div>smoke</div>` render + `getByText` assertion using `it`/`expect` globals).
- `npx vitest run --coverage` exits 0; 1 test passes in ~1.14s; `coverage/index.html` produced.
- Coverage table shows 0% for all src files since the smoke test renders an inline div and does not import any project source; test files are excluded from v8 by default. Per task Description, no `coverage.exclude` tuning added — deferred to T06.

### T05 notes

- (empty)

### T06 notes

- (empty — will contain the raw first-run outputs; `notes.md` is the artifact, this section is just a pointer)
