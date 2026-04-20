# Design: Polish — Import Origins KPI Tile Layout

> Realizes [spec.md](./spec.md). Written by `planner` agent.

## Approach

Single-file, pure-frontend numeric prop change in the existing Import Origins route. The four `kpiTiles` entries in `frontend/src/routes/_layout/import-origins.tsx` (≈ lines 228–249) currently pass `size={56}` to their react-icons (`FiHome`, `FiGlobe`, `FiNavigation`, `FiHelpCircle`); we drop that to `size={40}` to match the proven Fleet Overview KPI pattern from `docs/design-rubric.md` §11. Visual verification at the narrowest desktop breakpoint (1280px) confirms no horizontal clipping. If 40px still clips at 1280px (unlikely — Fleet Overview tiles use 40px in the same 4-column lg grid without issue), the implementer falls back to the absolute-positioned-icon layout pinned in spec **Decisions** §2 (`position="absolute" right={3} top={3}` on the icon Box, with the count/label flowing across the full card width). REQ-3 (Domestic non-zero) is verified visually against a populated snapshot post Wave 1 `polish-data-quality`; no code changes here. No backend, no tests added — REQ-1 is a render-time prop change and existing component tests cover render integrity.

## Architecture

```mermaid
flowchart LR
    A[Browser @ 1280px viewport] --> B[/import-origins route/]
    B --> C[kpiTiles array<br/>size=40 react-icons]
    C --> D[Card.Root × 4<br/>HStack space-between]
    D --> E[Visual: no clipping]
```

## File plan

### Create
- _(none)_

### Modify
- `frontend/src/routes/_layout/import-origins.tsx` — change four `size={56}` → `size={40}` on the KPI tile icons (`FiHome`, `FiGlobe`, `FiNavigation`, `FiHelpCircle`). If the 1280px visual check still shows clipping, additionally restructure the tile's `HStack` to mount the icon `Box` with `position="absolute" right={3} top={3}` and let the inner `VStack` (label + count) fill the card width.

## Data model

_(none — pure rendering change.)_

## API contract

_(none — frontend-only, no schema or route changes.)_

## Test strategy

- **Unit**: none added. Pixel size is a render-time prop; no behavioral change.
- **Integration / Frontend**: existing `import-origins` vitest suite must remain green (REQ-4). No new tests unless the absolute-positioning fallback is taken **and** the implementer judges a snapshot/structural assertion adds value (spec **Decisions** §3 leaves this to implementer discretion).
- **Visual verification (REQ-2, REQ-3)**: implementer opens `make frontend-dev` (Vite on :5173) with the browser viewport set to 1280×800, navigates to `/import-origins`, and confirms (a) no icon clipped on the right edge of any of the 4 KPI tiles, (b) Domestic count > 0 against a populated snapshot delivered by Wave 1. Findings recorded in `notes.md` per implementer convention.
- **E2E**: not applicable. Browser-probe / Playwright is explicitly not a `/loop` gate (ADR-0002); design-review post-`/loop` covers visual regression.

## Risks & rollback

- **Risk**: `size={40}` still clips at 1280px in some browser zoom / font-scaling combination.
  - **Mitigation**: spec **Decisions** §2 fallback — absolute-positioned icons. Implementer applies fallback within the same task if the primary approach fails the visual check.
- **Risk**: existing snapshot or structural test asserts on the 56px size string.
  - **Mitigation**: `make check-frontend` (vitest) runs in T01's gate; failure surfaces immediately and the implementer updates the snapshot or assertion as part of T01 since the failing assertion is a direct consequence of the prop change.
- **Rollback**: `git revert <commit>` is safe — single-file numeric prop change, no data migration, no API delta.

## Dependencies

Upstream specs:
- `docs/specs/polish-data-quality/spec.md` — Wave 1 must land first to make REQ-3 (Domestic count > 0) verifiable. This spec does **not** depend on Wave 1 for REQ-1, REQ-2, REQ-4 — only the Domestic-non-zero verification clause needs Wave 1's data.

## Decisions recorded

- ADR-0021 — Chakra UI v3 + react-icons (icon `size` prop is the supported sizing API).
- ADR-0025 — 4-bucket Domestic / EU / Non-EU / Unknown rule (Wave 1 dependency).
- ADR-0027 — single-graph-per-row dashboard layout (already complies; no new ADR).
