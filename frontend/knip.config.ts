import type { KnipConfig } from "knip"

// Note: knip v5 does not export a `defineConfig` helper (unlike vite/vitest).
// The idiomatic typed equivalent is `satisfies KnipConfig` on a default-exported
// object literal — this gives the same type-check + IDE completion guarantees
// the task Accept clause intended. See docs/specs/frontend-test-foundation/notes.md T05.
const config = {
  entry: [
    "index.html",
    // TanStack Router route files: consumed by the generated routeTree.gen.ts
    // which knip does not scan. Treating each file-based route as an entry
    // prevents knip flagging the required `Route` exports.
    "src/routes/**/*.{ts,tsx}",
    // Vitest test files (both `*.test.tsx` and the `-` prefix variant the
    // TanStack Router plugin ignores) are entries for the test runner.
    "src/test/**/*.{ts,tsx}",
    "src/**/*.test.{ts,tsx}",
    "src/**/-*.test.{ts,tsx}",
    // Auth surface used across multiple route files / hooks; treat as
    // public API entries so knip doesn't flag exports that downstream
    // tasks (T07–T12) consume.
    "src/lib/auth.ts",
    "src/hooks/useAuth.ts",
    // EV Charging frozen-strings module (ev-charging-infrastructure spec
    // REQ-17). Downstream tasks (T12–T16) consume the named exports; T11
    // ships the full module so the contract is pinned in one diff. Treat
    // as an entry so knip does not flag the unused-export hits.
    "src/components/Analytics/EVCharging/strings.ts",
  ],
  project: ["src/**/*.{ts,tsx}"],
  ignoreDependencies: [
    "eslint-plugin-react", // declared for follow-up strictness-pass spec, see spec REQ-1
    // axios + @hey-api/client-fetch: consumed by openapi-ts generated code
    // in src/client/** which is gitignored and excluded from knip scanning.
    // The codegen imports both at runtime depending on config.client selection.
    "axios",
    "@hey-api/client-fetch",
    // recharts: charting library pre-installed for the dashboard features;
    // keep declared so it survives `uv`-style clean installs.
    "recharts",
    // react-leaflet-cluster: clustered marker primitive consumed by the
    // EV Charging StationsMap (T13). Declared up-front in T11 alongside
    // the leaflet / react-leaflet / @types/leaflet deps so the lockfile
    // is stable for the rest of the loop.
    "react-leaflet-cluster",
  ],
} satisfies KnipConfig

export default config
