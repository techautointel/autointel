// URL ↔ FilterSpec codec for the Fleet Database route
// (fleet-database REQ-6).
//
// Hand-rolled record narrower (NOT zod) — chosen for parity with
// `lib/table.ts:tableSearchSchema` and to keep the runtime cost of the
// route's `validateSearch` callable a single object iteration. Adding a
// schema-validation library here would also drag in a runtime dep that
// the frontend doesn't currently depend on.
//
// CSV-with-commas encoding choice: per-value `encodeURIComponent`. A
// value containing a literal `,` (e.g. `"Vilniaus, miestas"`) is
// encoded to `Vilniaus%2C%20miestas`; the splitter then continues to
// use bare `,` as the separator without ambiguity. The decoder calls
// `decodeURIComponent` on each split fragment to recover the original
// value. Trade-off: the URL is slightly longer than alternative
// separators (`|` / `;`), but URL-spec-compliant per RFC 3986 and
// requires no special handling on the backend (the wire body the
// frontend sends to `/api/v1/vehicles/query` carries the structured
// `FilterSpec` JSON, not the URL search-params).
//
// Mapping (cross-checked against `OPERATOR_REGISTRY` in
// `backend/app/modules/vehicles/filters.py`):
//
//   in dimensions (CSV):
//     marke, kategorija_klase_code, apskritis_code, savivaldybe,
//     fuel_category, kilmes_salis, spalva, vald_tipas_code
//   eq dimensions (bare string):
//     dae_statusas_code (vald_tipas_code accepts eq too — see note below)
//   contains dimensions (bare string):
//     komercinis_pav
//   range dimensions (`<dim>_min` / `<dim>_max`):
//     gamybos_metai (int), rida (int), galia (int),
//     pirm_reg_data_lt (ISO date string)
//
// `vald_tipas_code` allows BOTH `in` and `eq` per the registry. The
// codec emits the `in` form (CSV) for symmetry with the other
// in-dimensions; the route layer accepts either shape, so a future
// caller that prefers `eq` semantics can hand-craft a `FilterSpec`
// without going through this codec.
//
// `addFilter` / `removeFilter` / `clearFilters` are PURE reducers —
// they return a NEW `FilterSpec` object with no mutation of the input.
// The route's URL push handlers should treat the spec as immutable so
// react-query's queryKey hash stays stable across cache lookups (a
// mutated spec would alias an already-cached entry).

import type { ContainsFilter, EqFilter, FilterSpec, InFilter, RangeFilter } from "./fleet"

// ---------------------------------------------------------------------------
// Type-level: URL-key shape
// ---------------------------------------------------------------------------

/**
 * URL-key-shaped search params for the `/fleet/explore` route. Every
 * value is a string (URL search params are strings on the wire); the
 * `FilterSpec` reconstruction happens via {@link searchParamsToFilterSpec}.
 *
 * Range dimensions use `<dim>_min` / `<dim>_max` keys; CSV-encoded `in`
 * dimensions use the bare dimension name; `eq` / `contains` dimensions
 * use the bare dimension name carrying a single value.
 */
export interface FleetSearchParams {
  // in-operator dimensions (CSV-encoded)
  marke?: string
  kategorija_klase_code?: string
  apskritis_code?: string
  savivaldybe?: string
  fuel_category?: string
  kilmes_salis?: string
  spalva?: string
  vald_tipas_code?: string

  // eq-operator dimensions (bare string)
  dae_statusas_code?: string

  // contains-operator dimensions (bare string)
  komercinis_pav?: string

  // range dimensions — int year
  gamybos_metai_min?: string
  gamybos_metai_max?: string

  // range dimensions — int mileage
  rida_min?: string
  rida_max?: string

  // range dimensions — int power (kW)
  galia_min?: string
  galia_max?: string

  // range dimensions — ISO date
  pirm_reg_data_lt_min?: string
  pirm_reg_data_lt_max?: string

  // polish-fleet-database REQ-8: free-text search axis. Pass-through
  // string (no CSV / range parsing); whitespace-only decodes to
  // `undefined` (no `q` predicate emitted by the backend).
  q?: string
}

// ---------------------------------------------------------------------------
// Internal: dimension classification (single source of truth)
// ---------------------------------------------------------------------------

// `in`-CSV dimensions — the URL key is the bare dimension name; the
// value is a CSV of per-value encodeURIComponent results.
const IN_DIMENSIONS = [
  "marke",
  "kategorija_klase_code",
  "apskritis_code",
  "savivaldybe",
  "fuel_category",
  "kilmes_salis",
  "spalva",
  "vald_tipas_code",
] as const satisfies readonly (keyof FilterSpec)[]

// `eq` dimensions — bare string value.
const EQ_DIMENSIONS = ["dae_statusas_code"] as const satisfies readonly (keyof FilterSpec)[]

// `contains` dimensions — bare string value.
const CONTAINS_DIMENSIONS = ["komercinis_pav"] as const satisfies readonly (keyof FilterSpec)[]

// Range dimensions — `<dim>_min` / `<dim>_max` URL keys. Numeric vs
// date carrying is handled in `searchParamsToFilterSpec`: numeric dims
// coerce via `Number(...)` (and drop on NaN); date dims pass through as
// the ISO string.
const NUMERIC_RANGE_DIMENSIONS = [
  "gamybos_metai",
  "rida",
  "galia",
] as const satisfies readonly (keyof FilterSpec)[]

const DATE_RANGE_DIMENSIONS = ["pirm_reg_data_lt"] as const satisfies readonly (keyof FilterSpec)[]

// All allowed URL keys, derived from the four classifications above.
// Used by `fleetSearchSchema` to strip unknown keys.
const ALL_URL_KEYS: ReadonlySet<string> = new Set<string>([
  ...IN_DIMENSIONS,
  ...EQ_DIMENSIONS,
  ...CONTAINS_DIMENSIONS,
  ...NUMERIC_RANGE_DIMENSIONS.flatMap((d) => [`${d}_min`, `${d}_max`]),
  ...DATE_RANGE_DIMENSIONS.flatMap((d) => [`${d}_min`, `${d}_max`]),
  // polish-fleet-database REQ-8: free-text search axis carries through
  // verbatim (no CSV / range parsing).
  "q",
])

// ---------------------------------------------------------------------------
// CSV codec
// ---------------------------------------------------------------------------

/**
 * Decode a CSV-of-encoded-values back into a string array. Empty /
 * whitespace-only input yields `null` (no filter set — caller should
 * skip the dimension entirely rather than emit an `{in: []}` that the
 * backend's `min_length=1` constraint would reject).
 */
function decodeCsv(value: string): string[] | null {
  if (value === undefined || value === null) return null
  if (value.trim() === "") return null
  const parts = value
    .split(",")
    .map((part) => decodeURIComponent(part).trim())
    .filter((part) => part !== "")
  return parts.length > 0 ? parts : null
}

/**
 * Encode a string array back to CSV. Each value is `encodeURIComponent`'d
 * so a literal `,` inside a value (e.g. `"Vilniaus, miestas"`) survives
 * the round-trip via `%2C` rather than colliding with the separator.
 */
function encodeCsv(values: readonly string[]): string {
  return values.map((v) => encodeURIComponent(v)).join(",")
}

// ---------------------------------------------------------------------------
// validateSearch — TanStack Router compatible
// ---------------------------------------------------------------------------

/**
 * Narrow an arbitrary record (e.g. URL search params handed to
 * TanStack Router) to the typed {@link FleetSearchParams} shape.
 * Strips:
 *   - any key NOT in the allow-list (e.g. `random_key`),
 *   - any value that is not a string (defensive against router type drift).
 *
 * Mirrors the hand-rolled-record-narrower pattern from
 * `lib/table.ts:tableSearchSchema` (over a zod schema) — keeps the
 * runtime cost a single object iteration and avoids adding a new
 * dependency to the frontend.
 */
export function fleetSearchSchema(raw: Record<string, unknown>): FleetSearchParams {
  const out: Record<string, string> = {}
  for (const [key, value] of Object.entries(raw)) {
    if (!ALL_URL_KEYS.has(key)) continue
    if (typeof value !== "string") continue
    out[key] = value
  }
  return out as FleetSearchParams
}

// ---------------------------------------------------------------------------
// searchParamsToFilterSpec
// ---------------------------------------------------------------------------

/**
 * Convert URL search params to a structured {@link FilterSpec} suitable
 * for `POST /api/v1/vehicles/query`'s body. Empty / malformed values
 * are dropped silently (the caller never sees an `{in: []}` or `{gte:
 * NaN}` that the backend would reject) — the inverse case the spec
 * acceptance pins is `?marke=` → `{}`, NOT `{marke: {in: []}}`.
 */
export function searchParamsToFilterSpec(search: FleetSearchParams): FilterSpec {
  const spec: Record<string, unknown> = {}

  // in-dimensions → CSV → string[]
  for (const dim of IN_DIMENSIONS) {
    const raw = search[dim]
    if (raw === undefined) continue
    const values = decodeCsv(raw)
    if (values === null) continue
    spec[dim] = { in: values } satisfies InFilter
  }

  // eq-dimensions → bare string
  for (const dim of EQ_DIMENSIONS) {
    const raw = search[dim]
    if (raw === undefined) continue
    const trimmed = raw.trim()
    if (trimmed === "") continue
    spec[dim] = { eq: trimmed } satisfies EqFilter
  }

  // contains-dimensions → bare string (NOT trimmed mid-value; the
  // backend treats whitespace inside `contains` as significant —
  // searching for `" m3 "` is materially different from `"m3"`).
  for (const dim of CONTAINS_DIMENSIONS) {
    const raw = search[dim]
    if (raw === undefined) continue
    if (raw === "") continue
    spec[dim] = { contains: raw } satisfies ContainsFilter
  }

  // numeric range dims — coerce min/max to Number, drop the BOUND
  // (not the entire dim) when the value fails Number() (NaN).
  for (const dim of NUMERIC_RANGE_DIMENSIONS) {
    const minRaw = search[`${dim}_min` as keyof FleetSearchParams]
    const maxRaw = search[`${dim}_max` as keyof FleetSearchParams]
    const range: RangeFilter = {}
    if (minRaw !== undefined && minRaw !== "") {
      const n = Number(minRaw)
      if (Number.isFinite(n)) range.gte = n
    }
    if (maxRaw !== undefined && maxRaw !== "") {
      const n = Number(maxRaw)
      if (Number.isFinite(n)) range.lte = n
    }
    if (range.gte !== undefined || range.lte !== undefined) {
      spec[dim] = range
    }
  }

  // date range dims — keep as ISO string (matches backend's
  // `RangeFilter` carrying `int | date | None`; the wire JSON encodes
  // dates as ISO strings).
  for (const dim of DATE_RANGE_DIMENSIONS) {
    const minRaw = search[`${dim}_min` as keyof FleetSearchParams]
    const maxRaw = search[`${dim}_max` as keyof FleetSearchParams]
    const range: RangeFilter = {}
    if (minRaw !== undefined && minRaw !== "") range.gte = minRaw
    if (maxRaw !== undefined && maxRaw !== "") range.lte = maxRaw
    if (range.gte !== undefined || range.lte !== undefined) {
      spec[dim] = range
    }
  }

  // polish-fleet-database REQ-8: free-text search. Pass-through string;
  // whitespace-only decodes to "no filter" so the backend's empty-q
  // normalisation (REQ-2) and the URL state stay aligned (typing then
  // erasing leaves an empty string, which should not emit ``q`` in the
  // request body).
  if (search.q !== undefined && search.q.trim() !== "") {
    spec.q = search.q
  }

  return spec as FilterSpec
}

// ---------------------------------------------------------------------------
// filterSpecToSearchParams
// ---------------------------------------------------------------------------

/**
 * Reverse of {@link searchParamsToFilterSpec}. Translate a structured
 * {@link FilterSpec} back to URL search params. Round-trip lossless
 * (modulo key order) for every case the v1 codec supports.
 *
 * The output is `FleetSearchParams` — pass it directly to
 * TanStack Router's `navigate({ search })` to update the URL.
 */
export function filterSpecToSearchParams(spec: FilterSpec): FleetSearchParams {
  const out: Record<string, string> = {}

  // in-dimensions: handle both `InFilter` and `vald_tipas_code`'s
  // `InFilter | EqFilter` union explicitly.
  for (const dim of IN_DIMENSIONS) {
    const filter = spec[dim]
    if (filter === undefined) continue
    if ("in" in filter) {
      out[dim] = encodeCsv(filter.in)
    } else if ("eq" in filter) {
      // vald_tipas_code can carry an EqFilter — emit as a bare string
      // so the URL stays compact.
      out[dim] = filter.eq
    }
  }

  // eq-dimensions: bare string. `dae_statusas_code` is the only v1
  // member; `vald_tipas_code` is handled in the IN_DIMENSIONS loop
  // above so it doesn't appear twice.
  for (const dim of EQ_DIMENSIONS) {
    const filter = spec[dim]
    if (filter === undefined) continue
    out[dim] = filter.eq
  }

  // contains-dimensions: bare string.
  for (const dim of CONTAINS_DIMENSIONS) {
    const filter = spec[dim]
    if (filter === undefined) continue
    out[dim] = filter.contains
  }

  // numeric range dims: stringify each present bound.
  for (const dim of NUMERIC_RANGE_DIMENSIONS) {
    const filter = spec[dim]
    if (filter === undefined) continue
    if (filter.gte !== undefined) out[`${dim}_min`] = String(filter.gte)
    if (filter.lte !== undefined) out[`${dim}_max`] = String(filter.lte)
  }

  // date range dims: pass through as the original ISO string.
  for (const dim of DATE_RANGE_DIMENSIONS) {
    const filter = spec[dim]
    if (filter === undefined) continue
    if (filter.gte !== undefined) out[`${dim}_min`] = String(filter.gte)
    if (filter.lte !== undefined) out[`${dim}_max`] = String(filter.lte)
  }

  // polish-fleet-database REQ-8: free-text search axis. Pass-through
  // string so the URL key matches the backend's `FilterSpec.q`.
  // Whitespace-only is treated as "no filter" by
  // ``searchParamsToFilterSpec``, so we don't bother emitting it here
  // — only non-empty values land in the URL.
  if (spec.q !== undefined && spec.q.trim() !== "") {
    out.q = spec.q
  }

  return out as FleetSearchParams
}

// ---------------------------------------------------------------------------
// Reducer helpers — addFilter / removeFilter / clearFilters
// ---------------------------------------------------------------------------

/**
 * Return a NEW {@link FilterSpec} with `dimension` set to `value`. Pure;
 * never mutates the input. Used by the modal's Apply path + per-chip
 * removal.
 */
export function addFilter<K extends keyof FilterSpec>(
  spec: FilterSpec,
  dimension: K,
  value: NonNullable<FilterSpec[K]>,
): FilterSpec {
  return { ...spec, [dimension]: value }
}

/**
 * Return a NEW {@link FilterSpec} with `dimension` removed. Pure. Used
 * by the chip ✕ click handler.
 */
export function removeFilter<K extends keyof FilterSpec>(
  spec: FilterSpec,
  dimension: K,
): FilterSpec {
  // Spread + delete on a fresh copy keeps the input immutable.
  const next = { ...spec }
  delete next[dimension]
  return next
}

/**
 * Return an empty {@link FilterSpec}. Pure. Used by the "Clear all"
 * button on the active-filter chip strip + the modal's "Clear all"
 * footer button (the latter via the Apply path).
 *
 * Accepts the current spec for symmetry with {@link addFilter} /
 * {@link removeFilter} so callers can swap reducers without re-shaping
 * calls; the input is intentionally unused (the empty spec doesn't
 * depend on prior state).
 */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function clearFilters(_spec: FilterSpec): FilterSpec {
  return {}
}

// Per-classification dimension type aliases (e.g. `InDimension`,
// `EqDimension`) are intentionally NOT exported. Future consumers
// (T07 modal / T08 chips / T10 route) work against the structured
// `FilterSpec` from `lib/fleet.ts` directly and never need to branch
// on URL-codec classification — a chip rendering helper that wants
// to know "is this a range dim?" can inspect the spec's value shape
// (`"in" in filter` / `"eq" in filter` / `"gte" in filter || "lte"
// in filter`) without coupling to this codec's internals.
