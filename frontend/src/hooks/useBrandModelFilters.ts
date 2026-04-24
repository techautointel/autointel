// `useBrandModelFilters` — typed accessor over TanStack Router's URL search
// params for the `/brand-model` route (dashboard-brand-model T09).
//
// The URL is the canonical source of truth for both filter state (8 axes
// per `BrandModelFilters` from `lib/brand-model.ts`) AND pagination state
// (`cursor`, `page_size`, `sort` — kept under the spec's URL-field names
// even though `app/core/pagination.py` is offset-keyed at the wire level
// per T07/T08 notes; "cursor" is interpreted semantically as a page index).
//
// The hook exposes:
//   * `filters`     — the current `BrandModelSearch` from the URL.
//   * `setFilter`   — partial-patch writer; routes through `useNavigate`
//                     so the URL stays canonical. Setting a NON-pagination
//                     axis resets `cursor` to undefined (mitigates the
//                     cursor/URL-sync trap from design.md § Risks: a stale
//                     page index outliving a filter narrowing → empty
//                     results page even though matches exist).
//   * `resetFilters`— clears every axis AND every pagination field.
//
// `useSearch({strict: false})` is the canonical TanStack Router escape
// hatch for hooks that wrap routes whose registered tree may not be
// available at type-check time (the production route file lands in T11;
// the hook MUST type-check before that). Same pattern as
// `routes/_layout/fleet.explore.tsx` line 155 + `DataTable.flow.test.tsx`
// line 168.

import { useNavigate, useSearch } from "@tanstack/react-router"

import type { BrandModelFilters } from "@/lib/brand-model"

// ---------------------------------------------------------------------------
// Search-schema TS type — the shape `validateSearch` returns + the route
// file (T11) uses for `createFileRoute(...)({ validateSearch: ... })`.
// ---------------------------------------------------------------------------

/**
 * Full URL search schema for `/brand-model` — the 8 filter axes from
 * `BrandModelFilters` PLUS 3 pagination fields. Every field is OPTIONAL
 * so a bare `/brand-model` URL is a valid (no-filter, default-pagination)
 * state.
 *
 * Pagination fields:
 *  * `cursor`     — page index (1-based; spec wording "cursor" preserved
 *    as the URL key name despite the underlying `Page[T]` envelope being
 *    offset-keyed; see `lib/brand-model.ts` `VehicleSearchPage` notes).
 *  * `page_size`  — rows per page (server-validated cap is 50 per REQ-8).
 *  * `sort`       — sort spec, e.g. `gamybos_metai` or `-gamybos_metai`.
 */
export interface BrandModelSearch extends BrandModelFilters {
  cursor?: number
  page_size?: number
  sort?: string
}

// ---------------------------------------------------------------------------
// Constants — axis classification + pagination key set.
//
// Multi-value list axes are normalised to arrays in the validator (TanStack
// Router's qss decoder yields a bare string for a single-occurrence URL key
// and an array for repeated keys; the hook's contract is "always array").
// ---------------------------------------------------------------------------

const LIST_AXES = ["brand", "model", "region", "fuel", "fuel_category", "owner_type"] as const
const NUMERIC_AXES = ["year_from", "year_to"] as const
const STRING_AXES = ["snapshot_date"] as const
const STATUS_VALUES = ["T", "N"] as const
const PAGINATION_KEYS = ["cursor", "page_size", "sort"] as const

type PaginationKey = (typeof PAGINATION_KEYS)[number]

const PAGINATION_KEY_SET: ReadonlySet<string> = new Set<string>(PAGINATION_KEYS)

// ---------------------------------------------------------------------------
// validateSearch — narrow an arbitrary record (URL) to `BrandModelSearch`
//
// TanStack Router calls this on every navigation; the resulting object is
// what `useSearch()` returns. Numeric fields land as `number` here so the
// round-trip `setFilter({year_from: 2015})` -> `?year_from=2015` ->
// `useSearch()` -> `{year_from: 2015}` (NOT `"2015"`) holds — pinned by
// the test suite.
// ---------------------------------------------------------------------------

function coerceStringList(raw: unknown): string[] | undefined {
  if (raw === undefined || raw === null) return undefined
  if (Array.isArray(raw)) {
    const arr = raw.filter((v): v is string => typeof v === "string" && v.length > 0)
    return arr.length > 0 ? arr : undefined
  }
  if (typeof raw === "string") {
    return raw.length > 0 ? [raw] : undefined
  }
  // Numeric values land here when the URL carries `?brand=2024` etc. —
  // round-trip them as strings for safety so the filter axis stays a
  // string-typed multiselect.
  if (typeof raw === "number" || typeof raw === "boolean") {
    return [String(raw)]
  }
  return undefined
}

function coerceNumber(raw: unknown): number | undefined {
  if (raw === undefined || raw === null) return undefined
  if (typeof raw === "number" && Number.isFinite(raw)) return raw
  if (typeof raw === "string") {
    const n = Number(raw)
    return Number.isFinite(n) ? n : undefined
  }
  return undefined
}

function coerceString(raw: unknown): string | undefined {
  if (typeof raw === "string" && raw.length > 0) return raw
  if (typeof raw === "number" || typeof raw === "boolean") return String(raw)
  return undefined
}

function coerceStatus(raw: unknown): "T" | "N" | undefined {
  if (typeof raw !== "string") return undefined
  return (STATUS_VALUES as readonly string[]).includes(raw) ? (raw as "T" | "N") : undefined
}

function coerceBoolean(raw: unknown): boolean | undefined {
  if (raw === undefined || raw === null) return undefined
  if (typeof raw === "boolean") return raw
  if (typeof raw === "string") {
    if (raw === "true" || raw === "1") return true
    if (raw === "false" || raw === "0") return false
  }
  return undefined
}

/**
 * TanStack Router-compatible `validateSearch` callable. Hand-rolled (no
 * runtime dep) to mirror the project's existing `fleetSearchSchema` pattern.
 *
 * Behaviour:
 *   * Unknown URL keys are SILENTLY dropped (matches the spec REQ-9
 *     acceptance: "Unknown query keys are IGNORED").
 *   * `brand` / `model` / `region` / `fuel` / `owner_type` are normalised
 *     to `string[]` even when the URL carries a single occurrence (the
 *     qss decoder yields a bare string in that case).
 *   * `year_from` / `year_to` / `cursor` / `page_size` are coerced to
 *     `number`; non-numeric strings are dropped.
 *   * `status` is restricted to the literal `"T" | "N"` set.
 *   * Empty / undefined values are OMITTED from the output (preserves
 *     the "absent axis" vs "explicitly empty axis" distinction the lib
 *     codec expects).
 */
export function brandModelSearchSchema(raw: Record<string, unknown>): BrandModelSearch {
  const out: BrandModelSearch = {}

  for (const axis of LIST_AXES) {
    const v = coerceStringList(raw[axis])
    if (v !== undefined) (out as Record<string, unknown>)[axis] = v
  }

  for (const axis of NUMERIC_AXES) {
    const v = coerceNumber(raw[axis])
    if (v !== undefined) (out as Record<string, unknown>)[axis] = v
  }

  for (const axis of STRING_AXES) {
    const v = coerceString(raw[axis])
    if (v !== undefined) (out as Record<string, unknown>)[axis] = v
  }

  const status = coerceStatus(raw.status)
  if (status !== undefined) out.status = status

  // polish-brand-model REQ-5: include_unknown toggle (boolean, default
  // false means "exclude Nuasmeninta rows"). Absent URL key → undefined.
  const includeUnknown = coerceBoolean(raw.include_unknown)
  if (includeUnknown !== undefined) out.include_unknown = includeUnknown

  // polish-brand-model REQ-2: extra range axes — accept and pass through.
  const gamybosMetaiGte = coerceNumber(raw.gamybos_metai_gte)
  if (gamybosMetaiGte !== undefined) out.gamybos_metai_gte = gamybosMetaiGte
  const gamybosMetaiLte = coerceNumber(raw.gamybos_metai_lte)
  if (gamybosMetaiLte !== undefined) out.gamybos_metai_lte = gamybosMetaiLte
  const ridaGte = coerceNumber(raw.rida_gte)
  if (ridaGte !== undefined) out.rida_gte = ridaGte
  const ridaLte = coerceNumber(raw.rida_lte)
  if (ridaLte !== undefined) out.rida_lte = ridaLte

  const kategorija = coerceStringList(raw.kategorija_klase_code)
  if (kategorija !== undefined) out.kategorija_klase_code = kategorija
  const kilmes = coerceStringList(raw.kilmes_salis)
  if (kilmes !== undefined) out.kilmes_salis = kilmes

  // Pagination fields.
  const cursor = coerceNumber(raw.cursor)
  if (cursor !== undefined) out.cursor = cursor

  const pageSize = coerceNumber(raw.page_size)
  if (pageSize !== undefined) out.page_size = pageSize

  const sort = coerceString(raw.sort)
  if (sort !== undefined) out.sort = sort

  return out
}

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

interface UseBrandModelFiltersResult {
  filters: BrandModelSearch
  setFilter: (patch: Partial<BrandModelSearch>) => void
  resetFilters: () => void
}

function isPaginationOnlyPatch(patch: Partial<BrandModelSearch>): boolean {
  for (const key of Object.keys(patch)) {
    if (!PAGINATION_KEY_SET.has(key as PaginationKey)) return false
  }
  return true
}

/**
 * Read + write the `/brand-model` URL search state.
 *
 * The hook does NOT pin a `from` route id because the production route
 * (T11) is not registered in the typed routeTree at the moment this hook
 * compiles. `strict: false` is the canonical TanStack Router escape
 * hatch — same pattern fleet.explore.tsx uses for the test-harness flow.
 * Once T11 lands, callers can still rely on the typed `BrandModelSearch`
 * surface this hook exposes.
 */
export function useBrandModelFilters(): UseBrandModelFiltersResult {
  // `select` is the documented way to project a typed view from the
  // raw search shape; we just cast the result through `BrandModelSearch`
  // because the route-side `validateSearch` (the one this hook exposes)
  // is the source of truth for the runtime shape.
  const filters = useSearch({ strict: false }) as unknown as BrandModelSearch
  const navigate = useNavigate()

  const setFilter = (patch: Partial<BrandModelSearch>) => {
    void navigate({
      // The route-id literal would lock to the registered tree which
      // doesn't yet contain `/brand-model` (T11). Casting through
      // `as never` is the canonical bypass — fleet.explore.tsx line 175
      // ships the identical pattern.
      to: "/brand-model" as never,
      search: (prev: unknown) => {
        const prevSearch = (prev ?? {}) as BrandModelSearch
        const next: BrandModelSearch = { ...prevSearch, ...patch }

        // Cursor/URL-sync trap mitigation (design.md § Risks): if the
        // patch touches anything OTHER than pagination, drop `cursor`
        // so the page index doesn't outlive a filter narrowing. The
        // user is implicitly asking for "page 1 of the new universe".
        if (!isPaginationOnlyPatch(patch)) {
          delete next.cursor
        }

        // Drop any axis whose patch value is `undefined` so the URL
        // omits the key entirely (avoids stale `?brand=` empty axes).
        for (const [key, value] of Object.entries(patch)) {
          if (value === undefined) {
            delete (next as Record<string, unknown>)[key]
          }
        }

        return next as unknown as Record<string, unknown>
      },
      replace: false,
    })
  }

  const resetFilters = () => {
    void navigate({
      to: "/brand-model" as never,
      // Empty object → URL becomes `/brand-model` with no query string.
      // Every axis (filter + pagination) reverts to undefined; the
      // route's `validateSearch` returns `{}`.
      search: () => ({}),
      replace: false,
    })
  }

  return { filters, setFilter, resetFilters }
}
