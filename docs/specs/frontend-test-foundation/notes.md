# Implementation notes — frontend-test-foundation

Appended by implementer per CLAUDE.md convention. One section per task.

### T01 notes

Attempt: 1 of 3 — succeeded.

- Edited `frontend/package.json` to declare ADR-0006 devDeps + scripts + engines block per REQ-1 / Constraints → Node / npm.
  - Added 12 new devDependencies with `^`-prefixed lower-bound ranges: `@testing-library/jest-dom` ^6.0.0, `@testing-library/react` ^16.0.0, `@vitest/coverage-v8` ^2.0.0, `eslint` ^9.0.0, `eslint-config-prettier` ^9.0.0, `eslint-plugin-react` ^7.0.0, `eslint-plugin-react-hooks` ^5.0.0, `jsdom` ^25.0.0, `knip` ^5.0.0, `prettier` ^3.0.0, `typescript-eslint` ^8.0.0, `vitest` ^2.0.0. Merged alphabetically into the existing devDeps block (per task Description).
  - Added 5 new scripts: `lint`, `test`, `test:run`, `format`, `format:check`. Existing `dev`, `build`, `preview`, `generate-client` preserved byte-for-byte.
  - Added top-level `"engines": { "node": ">=20" }`. Placed after `"type": "module"` and before `scripts` for conventional ordering; JSON key position is not semantically significant.
  - `dependencies` block unchanged (11 entries, same names, same order).
- JSON validity confirmed: `python3 -m json.tool frontend/package.json > /dev/null` exits 0.
- Presence check: script-verified all required devDeps, scripts, engines block — all OK.

#### HUMAN-GATED follow-up (REQ-8)

**Operator must run this command before any T02–T06 Accept check can pass:**

```
cd frontend && npm install
```

Implementer did NOT run `npm install`, `npm ci`, `npm update`, or any `npx <tool> --init` — per REQ-8 and CLAUDE.md → Autonomous loop safety → Human-gated. Dependency materialization is the operator's call.

### T02 notes

Attempt: 1 of 3 — succeeded.

- Created `frontend/eslint.config.js` as ESM flat config using `tseslint.config(...)` helper from `typescript-eslint`. Chain order: `{ ignores }` first, then `...tseslint.configs.recommended`, then an object wiring `eslint-plugin-react-hooks` (plugin + `reactHooks.configs.recommended.rules`), then `eslint-config-prettier` LAST — matches REQ-2 acceptance.
- Minimum-adoption honored: `plugin:react/recommended` and `plugin:react/jsx-runtime` are NOT enabled. Only `react-hooks/recommended` rules wired.
- Ignore globs: `dist/**`, `node_modules/**`, `src/client/**` — covers REQ-7 generated-client exclusion.
- No type-aware linting (no `parserOptions.project`) to keep lint fast per the <5s Constraint.
- `npx eslint --version` → `v9.39.4` (exit 0).
- `npm run lint` → exit 1 in **0.97s wall-clock** (well under 5s Constraint). Config loaded cleanly; 2 pre-existing violations surfaced (NOT silenced, per REQ-9 — full triage captured in T06):

  ```
  /Users/netc/DEVELOPMENT/autointel/frontend/openapi-ts.config.ts
    13:9  error  Use "@ts-expect-error" instead of "@ts-ignore" ...  @typescript-eslint/ban-ts-comment
    15:9  error  Use "@ts-expect-error" instead of "@ts-ignore" ...  @typescript-eslint/ban-ts-comment
  ✖ 2 problems (2 errors, 0 warnings)
  ```

  Note: `openapi-ts.config.ts` sits at `frontend/` root (not in `src/client/`), so the generated-client ignore does NOT apply — these are hand-authored `@ts-ignore` directives and will be user-triaged in T06.
- Decision: used `typescript-eslint`'s `tseslint.config()` helper rather than a hand-rolled array spread — it's the idiomatic way to compose `configs.recommended` (which itself is an array) and preserves full type checking on the config itself.

### T03 notes

Attempt: 1 of 3 — succeeded.

- Created `frontend/.prettierrc` as JSON with EXACTLY the five locked defaults from REQ-3 / task Accept: `semi: false`, `singleQuote: false`, `trailingComma: "all"`, `printWidth: 100`, `tabWidth: 2`. No extra keys.
- Created `frontend/.prettierignore` with exactly the five entries required: `dist/`, `node_modules/`, `src/client/`, `package-lock.json`, `openapi.json`. No blanket globs (no `src/**`, no `*.ts`) — generated/vendored paths only per REQ-9.
- Chose plain JSON (`.prettierrc`) over `.prettierrc.json` / `.prettierrc.js`: Prettier v3 auto-discovers `.prettierrc` as JSON and the task Accept wording ("valid JSON with EXACTLY ...") implies JSON form.
- `npx prettier --version` → `3.8.3` (exit 0).
- `npx prettier --check .` → exit 1 in **0.55s wall-clock** (well under 5s Constraint). Config parsed cleanly; 10 pre-existing style violations surfaced (NOT fixed, per task Description — `prettier --write` explicitly out of scope; full triage belongs in T06):

  ```
  Checking formatting...
  [warn] index.html
  [warn] src/components/Common/Sidebar.tsx
  [warn] src/components/ui/color-mode.tsx
  [warn] src/components/ui/provider.tsx
  [warn] src/main.tsx
  [warn] src/routes/__root.tsx
  [warn] src/routes/_layout.tsx
  [warn] src/routes/_layout/brands.tsx
  [warn] src/routes/_layout/index.tsx
  [warn] src/theme.tsx
  [warn] Code style issues found in 10 files. Run Prettier with --write to fix.
  ```

- Note: `eslint.config.js`, `openapi-ts.config.ts`, `vite.config.ts`, and the other root configs are NOT flagged — drift is confined to `src/` app code + `index.html`. Full re-run + annotation belongs in T06.

### T04 notes

- (empty)

### T05 notes

Attempt: 1 of 3 — succeeded (with documented API deviation).

- Created `frontend/knip.config.ts` with `entry: ["index.html", "src/main.tsx"]`, `project: ["src/**/*.{ts,tsx}"]`, `ignore: ["src/client/**"]`. No `ignoreDependencies` entry (deferred to T06 per task Description).
- **API deviation from task Accept wording**: knip v5.88.1 does NOT export a `defineConfig` helper (verified via `node_modules/knip/dist/index.js` — only `main` is exported; `node_modules/knip/package.json` `exports.` maps `types` → `dist/types.d.ts` which exports only `KnipConfig` and reporter types). First attempt with `import { defineConfig } from "knip"` failed: `ERROR: Error loading knip.config.ts — (0 , _knip.defineConfig) is not a function`. Switched to the idiomatic knip-v5 typed pattern: `import type { KnipConfig } from "knip"` + object literal with `satisfies KnipConfig` + default export. Same type-safety guarantees, zero runtime import cost. Inline comment in the config file flags the deviation for reviewer.
- `npx knip --version` → `5.88.1` (exit 0).
- `npx knip` → exit 1 in **~1.79s wall-clock**. Config loaded cleanly (no parse error — task Accept failure criterion avoided). Output surfaces 11 unused files, 4 unused deps, 2 unused devDeps, 1 unresolved import (`./routeTree.gen` — generated at build time), and 2 config hints (`src/client/**` ignore flagged as unused since no src files match; `src/main.tsx` entry flagged as redundant vs. `index.html` entry). All of these are pre-existing findings — NOT silenced per REQ-9. Full triage belongs to T06, including whether `eslint-plugin-react` should be added to `ignoreDependencies` (it IS flagged here).

### T06 notes

Attempt: 1 of 3 — succeeded. All five tools ran to completion; no new silencing added beyond the single permitted `eslint-plugin-react` carve-out in `knip.config.ts` (REQ-1 / task Accept exception, since knip flagged it as unused).

Commands executed from `frontend/` with operator-side `npm install` already materialized (see T01 HUMAN-GATED note).

## eslint (npm run lint)

- **Exit**: 1
- **Duration**: 0.99s wall-clock (well under the 5s Constraint)

```
> autointel-frontend@0.1.0 lint
> eslint .


/Users/netc/DEVELOPMENT/autointel/frontend/coverage/block-navigation.js
  1:1  warning  Unused eslint-disable directive (no problems were reported)

/Users/netc/DEVELOPMENT/autointel/frontend/openapi-ts.config.ts
  13:9  error  Use "@ts-expect-error" instead of "@ts-ignore", as "@ts-ignore" will do nothing if the following line is error-free  @typescript-eslint/ban-ts-comment
  15:9  error  Use "@ts-expect-error" instead of "@ts-ignore", as "@ts-ignore" will do nothing if the following line is error-free  @typescript-eslint/ban-ts-comment

✖ 3 problems (2 errors, 1 warning)
  0 errors and 1 warning potentially fixable with the `--fix` option.
```

Observations (NOT silenced per REQ-9):
- 2 hand-authored `@ts-ignore` directives in `openapi-ts.config.ts` — candidates for follow-up (swap to `@ts-expect-error`).
- 1 warning in generated `coverage/block-navigation.js` — `coverage/` is emitted by vitest v8 reporter at runtime. `coverage/` is not in `eslint.config.js` `ignores` (T02 baseline only ignored `dist/`, `node_modules/`, `src/client/`). Intentionally NOT adding here — deferred to follow-up.

## prettier (npx prettier --check .)

- **Exit**: 1
- **Duration**: 0.91s wall-clock (well under the 5s Constraint)

```
Checking formatting...
[warn] coverage/base.css
[warn] coverage/block-navigation.js
[warn] coverage/frontend/index.html
[warn] coverage/frontend/openapi-ts.config.ts.html
[warn] coverage/frontend/src/components/Common/index.html
[warn] coverage/frontend/src/components/Common/Navbar.tsx.html
[warn] coverage/frontend/src/components/Common/Sidebar.tsx.html
[warn] coverage/frontend/src/components/ui/color-mode.tsx.html
[warn] coverage/frontend/src/components/ui/index.html
[warn] coverage/frontend/src/components/ui/provider.tsx.html
[warn] coverage/frontend/src/index.html
[warn] coverage/frontend/src/main.tsx.html
[warn] coverage/frontend/src/routes/__root.tsx.html
[warn] coverage/frontend/src/routes/_layout.tsx.html
[warn] coverage/frontend/src/routes/_layout/age.tsx.html
[warn] coverage/frontend/src/routes/_layout/analytics.tsx.html
[warn] coverage/frontend/src/routes/_layout/brands.tsx.html
[warn] coverage/frontend/src/routes/_layout/fuel.tsx.html
[warn] coverage/frontend/src/routes/_layout/index.html
[warn] coverage/frontend/src/routes/_layout/index.tsx.html
[warn] coverage/frontend/src/routes/_layout/origins.tsx.html
[warn] coverage/frontend/src/routes/_layout/regions.tsx.html
[warn] coverage/frontend/src/routes/index.html
[warn] coverage/frontend/src/theme.tsx.html
[warn] coverage/index.html
[warn] coverage/prettify.css
[warn] coverage/prettify.js
[warn] coverage/sorter.js
[warn] index.html
[warn] src/components/Common/Sidebar.tsx
[warn] src/components/ui/color-mode.tsx
[warn] src/components/ui/provider.tsx
[warn] src/main.tsx
[warn] src/routes/__root.tsx
[warn] src/routes/_layout.tsx
[warn] src/routes/_layout/brands.tsx
[warn] src/routes/_layout/index.tsx
[warn] src/theme.tsx
[warn] Code style issues found in 38 files. Run Prettier with --write to fix.
```

Observations (NOT silenced per REQ-9 — `.prettierignore` baseline from T03 preserved):
- 10 real `src/` + `index.html` drift files (same set seen in T03, confirmed stable).
- 28 `coverage/**` entries — emitted by vitest v8 reporter at runtime. `coverage/` is NOT in the T03 `.prettierignore` baseline. Intentionally NOT adding here (task Accept explicitly forbids new `.prettierignore` entries in T06). Candidate for follow-up spec.

## tsc (npx tsc --noEmit)

- **Exit**: 2
- **Duration**: 2.06s wall-clock

```
src/components/Common/Sidebar.tsx(31,23): error TS2589: Type instantiation is excessively deep and possibly infinite.
src/main.tsx(8,27): error TS2307: Cannot find module './routeTree.gen' or its corresponding type declarations.
src/routes/_layout.tsx(7,38): error TS2345: Argument of type '"/_layout"' is not assignable to parameter of type 'never'.
src/routes/_layout/age.tsx(4,38): error TS2345: Argument of type '"/_layout/age"' is not assignable to parameter of type 'never'.
src/routes/_layout/analytics.tsx(4,38): error TS2345: Argument of type '"/_layout/analytics"' is not assignable to parameter of type 'never'.
src/routes/_layout/brands.tsx(4,38): error TS2345: Argument of type '"/_layout/brands"' is not assignable to parameter of type 'never'.
src/routes/_layout/fuel.tsx(4,38): error TS2345: Argument of type '"/_layout/fuel"' is not assignable to parameter of type 'never'.
src/routes/_layout/index.tsx(19,38): error TS2345: Argument of type '"/_layout/"' is not assignable to parameter of type 'never'.
src/routes/_layout/origins.tsx(4,38): error TS2345: Argument of type '"/_layout/origins"' is not assignable to parameter of type 'never'.
src/routes/_layout/regions.tsx(4,38): error TS2345: Argument of type '"/_layout/regions"' is not assignable to parameter of type 'never'.
src/test/smoke.test.tsx(3,1): error TS2582: Cannot find name 'it'. Do you need to install type definitions for a test runner? Try `npm i --save-dev @types/jest` or `npm i --save-dev @types/mocha`.
src/test/smoke.test.tsx(5,3): error TS2304: Cannot find name 'expect'.
```

Observations (12 errors, NOT fixed per REQ-9):
- 1 error in `src/client/` — none. All 12 errors are in hand-authored `src/` files, not the generated client. (Per REQ-6, no new tsconfig to exclude `src/client/` — and none would help here anyway.)
- 9 errors cluster on missing `routeTree.gen` (TanStack Router generated file — emitted by `@tanstack/router-vite-plugin` at dev/build time, not tracked in source). The 8 `never`-parameter errors are downstream symptoms of `routeTree.gen` being absent.
- 1 deep-type error in `Sidebar.tsx:31` — Chakra UI v3 typing regression, pre-existing.
- 2 errors in `src/test/smoke.test.tsx` — `it`/`expect` globals not typed. T04 set `vitest.config.ts` `test.globals = true` but did NOT add `types: ["vitest/globals"]` to `tsconfig.json` (or create a triple-slash reference). Candidate for a fast follow-up; not silenced here (no `@ts-ignore` added) per REQ-9 / task Accept.

## knip (npx knip)

- **Exit**: 1
- **Duration**: 1.40s wall-clock

```
Unused files (11)
src/components/Common/Navbar.tsx 
src/components/Common/Sidebar.tsx
src/routes/__root.tsx            
src/routes/_layout.tsx           
src/routes/_layout/age.tsx       
src/routes/_layout/analytics.tsx 
src/routes/_layout/brands.tsx    
src/routes/_layout/fuel.tsx      
src/routes/_layout/index.tsx     
src/routes/_layout/origins.tsx   
src/routes/_layout/regions.tsx   
Unused dependencies (4)
@hey-api/client-fetch           package.json:23:6
@tanstack/react-query-devtools  package.json:25:6
react-icons                     package.json:30:6
recharts                        package.json:31:6
Unused devDependencies (2)
@tanstack/router-devtools  package.json:35:6
eslint-plugin-react        package.json:46:6
Unresolved imports (1)
./routeTree.gen  src/main.tsx:8:28
Configuration hints (2)
src/client/**    knip.config.ts  Remove from ignore            
src/main.tsx     knip.config.ts  Remove redundant entry pattern
```

Observations:
- 11 "unused files" = all routes + route components. False positive caused by the missing `routeTree.gen` (same root cause as the tsc route errors). Once `routeTree.gen` exists, knip can trace imports from `__root.tsx` through the route tree.
- `eslint-plugin-react` flagged as unused devDep. This is the ONE permitted carve-out per task Accept: adding it to `knip.config.ts` `ignoreDependencies` with the spec-REQ-1 trailing comment. Applied below (see diff).
- Other unused deps (`@hey-api/client-fetch`, `@tanstack/react-query-devtools`, `react-icons`, `recharts`, `@tanstack/router-devtools`) — NOT silenced. Real follow-up triage (some may be used at runtime via dev-only wiring or dynamic imports).
- Config hints — deliberately NOT acted on: `src/client/**` ignore stays (REQ-7 maintenance-hazard alignment); `src/main.tsx` entry stays (defensive — `index.html` entry alone is correct per knip docs but costs nothing to keep, and T05 baseline locked it in).

## vitest + coverage (npm run test:run -- --coverage)

- **Exit**: 0
- **Duration**: 1.38s wall-clock (well under the 10s Constraint)

```
> autointel-frontend@0.1.0 test:run
> vitest run --coverage


 RUN  v2.1.9 /Users/netc/DEVELOPMENT/autointel/frontend
      Coverage enabled with v8

 ✓ src/test/smoke.test.tsx (1 test) 13ms

 Test Files  1 passed (1)
      Tests  1 passed (1)
   Start at  20:35:25
   Duration  851ms (transform 23ms, setup 53ms, collect 57ms, tests 13ms, environment 303ms, prepare 59ms)

 % Coverage report from v8
-------------------|---------|----------|---------|---------|-------------------
File               | % Stmts | % Branch | % Funcs | % Lines | Uncovered Line #s 
-------------------|---------|----------|---------|---------|-------------------
All files          |       0 |     5.88 |    5.88 |       0 |                   
 frontend          |       0 |       50 |      50 |       0 |                   
  knip.config.ts   |       0 |      100 |     100 |       0 | 7-13              
  ...-ts.config.ts |       0 |        0 |       0 |       0 | 1-26              
 frontend/src      |       0 |        0 |       0 |       0 |                   
  main.tsx         |       0 |        0 |       0 |       0 | 1-29              
  theme.tsx        |       0 |        0 |       0 |       0 | 1-62              
 ...ponents/Common |       0 |        0 |       0 |       0 |                   
  Navbar.tsx       |       0 |        0 |       0 |       0 | 1-30              
  Sidebar.tsx      |       0 |        0 |       0 |       0 | 1-91              
 .../components/ui |       0 |        0 |       0 |       0 |                   
  color-mode.tsx   |       0 |        0 |       0 |       0 | 1-19              
  provider.tsx     |       0 |        0 |       0 |       0 | 1-16              
 ...end/src/routes |       0 |        0 |       0 |       0 |                   
  __root.tsx       |       0 |        0 |       0 |       0 | 1-31              
  _layout.tsx      |       0 |        0 |       0 |       0 | 1-32              
 ...routes/_layout |       0 |        0 |       0 |       0 |                   
  age.tsx          |       0 |        0 |       0 |       0 | 1-31              
  analytics.tsx    |       0 |        0 |       0 |       0 | 1-31              
  brands.tsx       |       0 |        0 |       0 |       0 | 1-32              
  fuel.tsx         |       0 |        0 |       0 |       0 | 1-31              
  index.tsx        |       0 |        0 |       0 |       0 | 1-154             
  origins.tsx      |       0 |        0 |       0 |       0 | 1-31              
  regions.tsx      |       0 |        0 |       0 |       0 | 1-31              
```

Observations:
- Only passing tool in the sweep (green exit). Smoke test passes; coverage HTML produced at `frontend/coverage/index.html`.
- Coverage table includes `knip.config.ts`, `openapi-ts.config.ts` (root config files) and `src/client/` files are NOT visible (already absent or excluded by v8 defaults). No `coverage.exclude` tuning added per T04 Description.
- Side effect: the `coverage/` output dir is the source of the prettier + eslint warnings above. Not a tooling bug — it is the HTML reporter doing its job. Candidate for follow-up: add `coverage/**` to `.prettierignore`, `eslint.config.js` ignores, and (if any coverage files ever get imported) `knip.config.ts` — the REQ-7 cross-file maintenance hazard applies here too.

## Follow-ups

Surfaced for future specs (no code under `frontend/src/` was modified to address these per REQ-9 / task Accept):

1. **`routeTree.gen` missing at type-check time** — root cause of 9 tsc errors + 11 knip "unused file" false positives. Either run `vite build` / dev server to materialize it, commit a stub, or add pre-`tsc` codegen step. Highest-leverage follow-up (single fix collapses ~20 findings).
2. **`src/test/smoke.test.tsx` globals untyped** — 2 tsc errors (`it`, `expect`). Fix by adding `"types": ["vitest/globals", "@testing-library/jest-dom"]` to `tsconfig.json` compilerOptions, or a `/// <reference types="vitest/globals" />` line at the top of the test. Do NOT silence with `@ts-ignore`.
3. **`@ts-ignore` → `@ts-expect-error` in `openapi-ts.config.ts:13,15`** — 2 eslint errors, trivial mechanical fix.
4. **Chakra UI v3 deep-type regression in `Sidebar.tsx:31`** — `TS2589 Type instantiation is excessively deep`. Likely upstream — candidate for Chakra version pin or component refactor.
5. **10 prettier-drift files in `src/` + `index.html`** — mechanical `prettier --write` run in a dedicated formatting spec.
6. **`coverage/**` leakage into eslint + prettier scan** — add `coverage/**` to ignore lists in all three tools (REQ-7 hazard: keep eslint/prettier/knip ignores aligned).
7. **4 unused runtime deps + 1 unused devDep flagged by knip** (`@hey-api/client-fetch`, `@tanstack/react-query-devtools`, `react-icons`, `recharts`, `@tanstack/router-devtools`) — manual triage needed; some may be used dynamically. HUMAN-GATED per CLAUDE.md (dependency changes).
8. **tsc: 12 errors in `src/` (non-`src/client/`)** — candidate for route-typing + test-globals spec. Per REQ-6, no new tsconfig to exclude `src/client/` needed.

## Maintenance hazard

If `frontend/openapi-ts.config.ts` `output` path changes, update ignore globs in `eslint.config.js`, `.prettierignore`, and `knip.config.ts` together (per REQ-7).

## Permitted silencing applied

Per task Accept's single-exception clause: added `eslint-plugin-react` to `knip.config.ts` `ignoreDependencies` with the trailing comment. See `frontend/knip.config.ts` diff — this is the ONLY silencing added in T06.
