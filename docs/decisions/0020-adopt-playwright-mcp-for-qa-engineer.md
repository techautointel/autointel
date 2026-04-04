# 0020 — Adopt Playwright MCP for qa-engineer browser probing

> Status: accepted
> Date: 2026-04-25
> Deciders: autonomous loop

## Context

ADR-0002 deferred Playwright until "≥3 features shipped" and explicitly scoped any future adoption to "qa-engineer ad-hoc visual review via Playwright MCP, not as an autonomous test gate". With AUTH-1 (frontend login) shipping today, we hit the exact failure mode that motivated that future scope: a missing Vite dev-proxy caused `/api/v1/users/me` to return HTML (Vite's SPA fallback) instead of JSON, the `/_layout` `beforeLoad` guard rethrew silently, and the user saw a blank page with no errors. There was no agent-driven path to diagnose: no console-capture, no network-trace, no DOM-snapshot, no log-tail. The user opened devtools and pasted findings manually.

This is the bug class browser-probing was always meant to catch. Waiting for ≥3 features ignores that the trigger condition for adoption is **pain-on-existence**, not feature-count.

## Decision

Adopt Microsoft's `@playwright/mcp` MCP server, registered in `.mcp.json`, scoped exclusively to the `qa-engineer` agent's toolbelt. The agent gains seven `mcp__playwright__browser_*` tools (`navigate`, `snapshot`, `click`, `type`, `console_messages`, `network_requests`, `take_screenshot`, `close`). Two new Make targets (`backend-logs-tail`, `frontend-logs-tail`) tee `make backend-dev` / `make frontend-dev` stdout to gitignored `.logs/dev.log` files so the agent can correlate browser observations with server logs.

This is a **partial supersede of ADR-0002's deferral** — the "not a /loop gate" rule remains binding. Playwright is an inspection tool surfaced during `/review`, never a green-gate.

## Consequences

### Positive

- Empty-page / proxy-mismatch / CORS / hydration / 401-handling bugs become diagnosable in-loop without user intervention.
- The `qa-engineer` agent's QA report gains a "Browser probe" section with concrete evidence (console errors, network responses, DOM snapshots).
- Replays today's auth bug end-to-end: `browser_navigate` → `browser_console_messages` would have surfaced `SyntaxError: Unexpected token '<'` immediately; `browser_network_requests` would have shown `/api/v1/users/me` returning `text/html`. Diagnosis time drops from "human triage" to "agent self-report".
- Zero impact on `/loop`: the green-gate stays `make check-backend` / `make check-frontend`. ADR-0002's flake-budget reasoning is unchanged.

### Negative / tradeoffs

- One-time ~200MB Chromium install on first agent-driven probe (`make probe-init` makes this explicit; no surprise download mid-loop).
- Adds a `npx`-spawned MCP process to the session; minor startup latency on first invocation.
- Headless-by-default hides any bug that only repros in headed mode. Mitigation: user can run `npx playwright open <url>` manually if disagreement arises.

### Neutral

- `--isolated` flag flushes the browser profile per session, so logged-in flows must re-authenticate each probe. Acceptable for QA's diagnostic purpose; if cross-call persistence becomes valuable we'd drop the flag and document.
- No project dependency added (`@playwright/mcp` runs via `npx -y`); no `package.json` mutation.

## Alternatives considered

- **Continue deferring per ADR-0002 wording** — rejected: today's incident demonstrated the deferral was costing real diagnosis time. ≥3-features was a heuristic, not a hard gate.
- **Custom Make target wrapping headless Playwright + JSON dump** — rejected: more glue code, less standard, no benefit over the official MCP.
- **`chrome-devtools-mcp` (Google)** — rejected: more limited interaction surface (read-only DevTools Protocol). Playwright MCP supports clicking, typing, multi-step flows.
- **Make browser-probe a /loop gate** — rejected by ADR-0002, reaffirmed here: flaky-test cost compounds across the implementer retry budget. Worth revisiting only if browser tests achieve <1% flake rate over a meaningful sample.

## References

- ADR-0002 — partial supersede (deferral lifted; "not a /loop gate" rule preserved)
- `.mcp.json` — `playwright` server entry
- `.claude/settings.local.json` — `enabledMcpjsonServers` allowlist (`playwright` added)
- `.claude/agents/qa-engineer.md` — `tools:` allowlist + Browser-probe recipe
- `Makefile` — `backend-dev` / `frontend-dev` tee'd; new `backend-logs-tail`, `frontend-logs-tail`, `probe-init` targets
- AUTH-1 incident: empty-page bug at `/`, root cause Vite proxy missing — the trigger event for this ADR
