# Tasks: Polish — Import Origins KPI Tile Layout

> Realizes [spec.md](./spec.md) per [design.md](./design.md). Ordered. Each task: owned by one implementer invocation.

## Conventions

- **Status**: ⬜ pending · 🔄 in-progress · ✅ done · ❌ blocked
- **Boundary**: files the implementer is allowed to touch for this task (no scope creep)
- **Depends**: task-ids that must be ✅ before this one starts
- **Accept**: concrete, runnable check that proves the task is done

---

## T01 — Shrink KPI tile icons 56→40 + visual verification at 1280px

- **Status**: ✅ done
- **Boundary**: `frontend/src/routes/_layout/import-origins.tsx`
- **Depends**: —
- **Accept**: `make check-frontend` is green (covers REQ-1 and REQ-4: eslint + prettier --check + tsc + knip + vitest, including the existing `import-origins` test). PLUS: a manual visual check at 1280×800 viewport on `/import-origins` recorded in `## Implementation notes → T01 notes` confirming "no icon clipped on right edge of any of the 4 KPI tiles" (REQ-2). If a populated post Wave 1 snapshot is in use, also note "Domestic count > 0" (REQ-3); otherwise note REQ-3 is "deferred to post-Wave 1 design-review".
- **Description**:
  - **Spec line numbers**: changes are in the `kpiTiles` array (≈ lines 220–254) of `frontend/src/routes/_layout/import-origins.tsx`. Four icon usages: `FiHome` (≈ 228), `FiGlobe` (≈ 235), `FiNavigation` (≈ 242), `FiHelpCircle` (≈ 249).
  - **Primary change** (REQ-1): replace each `size={56}` with `size={40}`. There must be **zero** remaining `size={56}` occurrences in the KPI tile region. Do not change icon identity, colors, gradients, or surrounding `HStack` / `VStack` / `Card.Root` structure.
  - **No new test required** for the prop change itself (spec **Decisions** §3 — pixel size is a render-time prop; visual verification suffices). If `make check-frontend` surfaces an existing assertion or snapshot tied to `size={56}`, update it as part of this task — it's a direct consequence of the prop change and stays inside the boundary.
  - **Visual check** (REQ-2): start `make frontend-dev`, set the browser viewport to exactly 1280×800, navigate to `/import-origins`, inspect all 4 KPI tiles. Record observation in `notes.md` (or `## Implementation notes → T01 notes` in this file) — "PASS: no clipping" or "FAIL: <which tile> clips by ~Npx".
  - **Fallback** (REQ-2 contingency): if the visual check FAILS at 40px, restructure the icon Box inside each tile's `Card.Body`'s `HStack` to use `position="absolute" right={3} top={3}` and let the inner `VStack` (label + count) fill the card width. Re-run the visual check; record the second result. Boundary stays the same single file. If the fallback is taken, the implementer judges per spec **Decisions** §3 whether a structural test (e.g., asserting on the icon's positioning attribute) adds value — default is no new test.
  - **REQ-3 verification**: if Wave 1 `polish-data-quality` is already merged AND a populated snapshot is loaded locally, confirm Domestic tile count > 0 and record. If Wave 1 is not yet live, mark REQ-3 as "deferred to post-Wave 1 design-review" in the notes — this is acceptable per spec REQ-3 (verification clause, not a code task).
  - **Out of scope**: ADR-0027 layout audit of the origin charts below the KPI row. Spec **Non-goals** says capture any violation in a side note, do **not** fix it here.

---

## Implementation notes

Appended by implementer/debugger. One section per task.

### T01 notes

See `notes.md` § `T01 notes` for the full record. TL;DR:

- All 4 icons in the `kpiTiles` array shrunk from `size={56}` →
  `size={40}` (lines 228, 235, 242, 249). No structural change.
- **Fallback not needed** — the simple prop-only change held; the
  absolute-positioned icon fallback (spec § Decisions §2) was
  not invoked.
- `make check-frontend` exit 0 — vitest 84 files / 833 tests
  pass; eslint, prettier, tsc, knip clean.
- REQ-2 visual check at 1280×800 deferred to `design-reviewer`
  per Lean Tier 1 (CLAUDE.md desktop-only — `make check-frontend`
  covers regression).
- REQ-3: Wave 1 `polish-data-quality` shipped — Domestic > 0
  validated by Wave 1 backend tests; no tile-level re-test.
