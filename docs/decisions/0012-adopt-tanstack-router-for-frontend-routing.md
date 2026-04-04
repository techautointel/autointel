# 0012 — Adopt TanStack Router for the frontend

> Status: accepted
> Date: 2026-04-24
> Deciders: autonomous loop

## Context

The frontend is React 18 + Vite + TypeScript with an `openapi-ts`-generated API client (see `CLAUDE.md` → Stack). The existing scaffold already references `routeTree.gen.ts` in `.gitignore`, signaling that file-based routing with code-generated route trees — TanStack Router's convention — is already the de facto choice. This ADR codifies that choice so future specs can depend on it explicitly, and so the ADR backlog reflects reality. The feature surface we are heading toward (dashboards DB-1…DB-6, dynamic query builder QB-1) is filter-heavy: users select brand/region/year ranges and the URL is the natural place to persist that state. Type-safe routes and typed search params become load-bearing as the filter surface grows.

## Decision

Use **TanStack Router** for all React routing. Routes are defined via the file-based convention that generates `routeTree.gen.ts` at build time; search parameters are declared as typed schemas per route. React Router is explicitly not adopted.

Implementation details (pending/error-boundary conventions, data-loader patterns, search-param parsers like Zod / Valibot, route splitting thresholds) deferred to feature-level specs.

## Consequences

### Positive

- End-to-end type safety: route names, path params, and search params are all typed — a filter link in a dashboard that forgets a required param fails at compile time, not at runtime.
- File-based routing keeps route discovery obvious: the file tree *is* the sitemap, and `routeTree.gen.ts` removes manual route-registration boilerplate.
- Router-level data loaders integrate cleanly with the `openapi-ts` client: a dashboard route can pre-fetch its aggregation on navigation, which pairs well with the Redis-cached aggregation endpoints from ADR-0009.
- Typed search-param schemas directly serve QB-1's "multi-filter URL state" need without hand-rolled parsers.

### Negative / tradeoffs

- `routeTree.gen.ts` is a generated file — it must regenerate correctly on every `vite dev` / `vite build`, or stale types surface confusing errors. Requires the Vite plugin to be configured carefully.
- Smaller ecosystem than React Router: fewer third-party "plug this auth flow into this router" recipes; implementers may need to read TanStack source more than they would for React Router.
- Learning curve for contributors coming from React Router's Link / useNavigate / useParams idioms.

### Neutral

- Vite + React 18 are preserved; only the routing library is fixed here.
- TanStack Router shares authorship/philosophy with TanStack Query, which we will likely also adopt for data fetching — future complementary ADR, not this one.

## Alternatives considered

- **React Router v7 / v6**: rejected. Remains the default choice in the React ecosystem, but its type story is weaker — search params are not typed at all without extra plumbing, path params are typed loosely via template-literal tricks, and router-level data loaders were only added late. For a filter-heavy analytics UI where the URL *is* the app state, TanStack Router pays back the learning curve.
- **Next.js App Router**: rejected. Would force us off Vite and onto the Next.js build toolchain, changing the deployment shape (Cloud Run target changes, SSR becomes a concern we did not sign up for). The existing scaffold + `openapi-ts` client + Vite HMR is fast and fit-for-purpose; Next.js solves problems we do not have.
- **Wouter / react-location / other minimalist routers**: rejected. Niche, lower maintenance cadence, and typically weaker typing than even React Router. Wrong tradeoff for a long-lived codebase.

## References

- `.gitignore` — `routeTree.gen.ts` (existing TanStack Router scaffolding)
- `docs/features.md` — DB-1…DB-6, QB-1 (filter-heavy dashboards driving the type-safety need)
- `CLAUDE.md` — Stack → Frontend
