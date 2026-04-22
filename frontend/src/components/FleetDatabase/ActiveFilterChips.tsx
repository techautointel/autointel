// `<ActiveFilterChips />` — the active-filter chip strip rendered between
// the modal-open button and the aggregate panel on `/fleet/explore`
// (fleet-database REQ-8).
//
// Renders one chip per active dimension on the caller-supplied
// `FilterSpec`. Each chip's ✕ trigger fires `onRemove(dimension)`; a
// single "Clear all" button (rendered only when ≥ 1 chip is visible)
// fires `onClearAll()`. Pure presentational component — owns no state;
// the route component (T10) holds the URL ↔ FilterSpec source-of-truth
// and feeds this strip the current spec on every render.
//
// Iteration order (deterministic): the order dimensions appear in
// `OPERATOR_REGISTRY` in `backend/app/modules/vehicles/filters.py`.
// Mirrored verbatim here as `CHIP_ORDER` so a future dimension lands in
// the visually intuitive slot (Vehicle Identity → Engine + Fuel →
// Geography → Owner → Numeric / date ranges) without a separate sort
// step. Each dimension's human label tracks the modal's section
// labelling for cross-component consistency (`marke → "Make"`,
// `gamybos_metai → "Year"`, …).
//
// Range-chip suppression at full bounds: a range filter whose `gte`
// AND `lte` BOTH equal the dimension's full default (e.g. `gamybos_metai
// = {gte: 1900, lte: 2100}`) renders NOTHING. This avoids chip-noise
// for default-position sliders the modal opens with, per the T07
// reviewer's optional follow-up (notes.md § "T07 review notes" lines
// 1381-1386). One-sided ranges (`gte` only or `lte` only) and partially
// narrowed ranges (one bound at default, the other narrowed) ARE
// rendered — they materially narrow the universe.
//
// Token discipline (CLAUDE.md hard implementer rules):
//   - All UI uses Chakra v3 components — no raw HTML where a Chakra
//     equivalent exists. Tag.Root / Tag.Label / Tag.CloseTrigger here.
//   - Theme tokens only — no hardcoded hex literals.
//   - Chip body text uses `ui.text.primary` (NEVER `ui.text.muted`,
//     which is decorative-only and fails AA contrast).
//   - Numeric range bounds use `Intl.NumberFormat("en-US")`; year /
//     small-int ranges stay bare (the formatter inserts no separator
//     below 4 digits for the `en-US` locale).
//
// `formatChipLabel` is module-private — the only consumer is this
// component. If a future task needs the same label set elsewhere
// (e.g. a filter-summary breadcrumb), promote to a sibling module then.

import { Button, HStack, Tag, Wrap, WrapItem } from "@chakra-ui/react"

import type { FilterSpec } from "@/lib/fleet"

// ---------------------------------------------------------------------------
// Iteration order (deterministic) — mirrors the backend OPERATOR_REGISTRY
// key order in `app/modules/vehicles/filters.py`. Adding a 15th
// dimension is a one-entry edit on both sides.
// ---------------------------------------------------------------------------

const CHIP_ORDER: ReadonlyArray<keyof FilterSpec> = [
  "marke",
  "komercinis_pav",
  "kategorija_klase_code",
  "apskritis_code",
  "savivaldybe",
  "fuel_category",
  "vald_tipas_code",
  "dae_statusas_code",
  "kilmes_salis",
  "spalva",
  "gamybos_metai",
  "rida",
  "galia",
  "pirm_reg_data_lt",
]

// ---------------------------------------------------------------------------
// Range-bound defaults — must equal the modal's slider bounds in
// `FilterModal.tsx`. A range filter whose `gte` AND `lte` BOTH match
// these defaults is treated as "no filter applied" and NOT rendered as
// a chip. Single-bound matches still render (one bound narrowed → the
// universe IS narrowed). One-sided ranges (only `gte` OR only `lte`)
// always render.
// ---------------------------------------------------------------------------

interface RangeDefaults {
  gte: number
  lte: number
}

const RANGE_DEFAULTS: Partial<Record<keyof FilterSpec, RangeDefaults>> = {
  gamybos_metai: { gte: 1900, lte: 2100 },
  galia: { gte: 0, lte: 750 },
  rida: { gte: 0, lte: 1_000_000 },
  // pirm_reg_data_lt has no synthetic full bounds — date pickers in
  // the modal default to empty (no value), not a min/max date pair.
  // If a future modal change introduces date-bound defaults, mirror
  // them here so the chip stays suppressed in the default state.
}

// ---------------------------------------------------------------------------
// Human labels — mirror the modal's section copy for cross-component
// consistency.
// ---------------------------------------------------------------------------

// Note: ``q`` (polish-fleet-database REQ-8) is intentionally excluded
// from CHIP_ORDER and HUMAN_LABEL — the search-axis surface is the
// dedicated `<SearchBar>` component, not a chip. The map intentionally
// omits ``q`` and uses ``Partial<…>`` so a ``q``-only ``FilterSpec`` is
// still type-safe.
const HUMAN_LABEL: Partial<Record<keyof FilterSpec, string>> = {
  marke: "Make",
  komercinis_pav: "Model",
  kategorija_klase_code: "Category",
  apskritis_code: "County",
  savivaldybe: "Municipality",
  fuel_category: "Fuel",
  vald_tipas_code: "Owner Type",
  dae_statusas_code: "Status",
  kilmes_salis: "Origin",
  spalva: "Color",
  gamybos_metai: "Year",
  rida: "Mileage",
  galia: "Power",
  pirm_reg_data_lt: "LT Import Date",
}

// `dae_statusas_code` carries publisher one-letter codes (`T` = Active,
// `N` = Deregistered) that the modal renders as human radio labels.
// Mirror that mapping here so the chip reads `Status: Active` instead
// of `Status: T`.
const DAE_STATUSAS_LABEL: Record<string, string> = {
  T: "Active",
  N: "Deregistered",
}

// `vald_tipas_code` codes (Fizinis / Juridinis) — small enough we can
// inline the mapping. The modal's radio labels are the source.
const VALD_TIPAS_LABEL: Record<string, string> = {
  F: "Fizinis",
  J: "Juridinis",
}

// ---------------------------------------------------------------------------
// Internal: range chip suppression check
// ---------------------------------------------------------------------------

function isRangeAtFullBounds(
  dim: keyof FilterSpec,
  filter: { gte?: number | string; lte?: number | string },
): boolean {
  const defaults = RANGE_DEFAULTS[dim]
  if (defaults === undefined) return false
  // Both bounds must be PRESENT and EQUAL to the defaults to suppress.
  // A one-sided range (gte only or lte only) is materially a filter
  // and renders.
  if (typeof filter.gte !== "number" || typeof filter.lte !== "number") return false
  return filter.gte === defaults.gte && filter.lte === defaults.lte
}

// ---------------------------------------------------------------------------
// Internal: numeric formatter for kW / km bounds. Year (`gamybos_metai`)
// is a 4-digit int that benefits from no thousands separator — the
// `en-US` locale leaves 4-digit integers bare anyway, so a single shared
// formatter works for every numeric dim.
// ---------------------------------------------------------------------------

const intFmt = new Intl.NumberFormat("en-US")

function formatNumericBound(dim: keyof FilterSpec, value: number): string {
  // `gamybos_metai` is a year — render as a bare 4-digit string to
  // sidestep the formatter's edge case with future 5-digit years
  // (unreachable in practice, but the `String(value)` shape is also
  // shorter / clearer for years).
  if (dim === "gamybos_metai") return String(value)
  return intFmt.format(value)
}

// ---------------------------------------------------------------------------
// Internal: chip-text formatter — maps each dimension to its
// `<HumanLabel>: <values>` rendering. Returns `null` when the filter
// should be suppressed (e.g. range at full bounds, empty `in` array).
// ---------------------------------------------------------------------------

// Filter shape excluding the free-text ``q`` axis (which is rendered by
// ``<SearchBar>``, not as a chip). Every chip-eligible dimension carries
// a structured operator object — the ``string`` arm of
// ``FilterSpec[keyof FilterSpec]`` belongs to ``q`` and is unreachable
// here because ``CHIP_ORDER`` skips it.
type ChipFilterValue = NonNullable<Exclude<FilterSpec[keyof FilterSpec], string | undefined>>

function formatChipLabel(dim: keyof FilterSpec, filter: ChipFilterValue): string | null {
  const label = HUMAN_LABEL[dim] ?? String(dim)

  // `in` operator: comma-separated value list.
  if ("in" in filter) {
    if (filter.in.length === 0) return null
    return `${label}: ${filter.in.join(", ")}`
  }

  // `eq` operator: single value, with per-dimension human-label mapping
  // for the small-enum dimensions.
  if ("eq" in filter) {
    if (dim === "dae_statusas_code") {
      return `${label}: ${DAE_STATUSAS_LABEL[filter.eq] ?? filter.eq}`
    }
    if (dim === "vald_tipas_code") {
      return `${label}: ${VALD_TIPAS_LABEL[filter.eq] ?? filter.eq}`
    }
    return `${label}: ${filter.eq}`
  }

  // `contains` operator: quoted substring.
  if ("contains" in filter) {
    if (filter.contains === "") return null
    return `${label}: contains "${filter.contains}"`
  }

  // Range: `gte` only / `lte` only / both bounds. Numeric vs date is
  // dispatched on the value type.
  if ("gte" in filter || "lte" in filter) {
    if (isRangeAtFullBounds(dim, filter)) return null

    const isDate = typeof filter.gte === "string" || typeof filter.lte === "string"

    if (isDate) {
      // Date-range chip: ISO strings on both bounds.
      if (filter.gte !== undefined && filter.lte !== undefined) {
        return `${label}: ${String(filter.gte)} to ${String(filter.lte)}`
      }
      if (filter.gte !== undefined) return `${label}: from ${String(filter.gte)}`
      if (filter.lte !== undefined) return `${label}: to ${String(filter.lte)}`
      return null
    }

    // Numeric range chip.
    if (typeof filter.gte === "number" && typeof filter.lte === "number") {
      return `${label}: ${formatNumericBound(dim, filter.gte)}-${formatNumericBound(dim, filter.lte)}`
    }
    if (typeof filter.gte === "number") {
      return `${label}: ${formatNumericBound(dim, filter.gte)}+`
    }
    if (typeof filter.lte === "number") {
      return `${label}: ≤${formatNumericBound(dim, filter.lte)}`
    }
  }

  return null
}

// ---------------------------------------------------------------------------
// Public component
// ---------------------------------------------------------------------------

// Module-private at v1: the only producer is the (yet-to-land) T10
// route component. If a second consumer arrives, promote to `export`.
// Knip rule keeps the surface honest in the meantime.
interface ActiveFilterChipsProps {
  spec: FilterSpec
  onRemove: (dimension: string) => void
  onClearAll: () => void
}

export function ActiveFilterChips(props: ActiveFilterChipsProps) {
  const { spec, onRemove, onClearAll } = props

  // Build the chip list deterministically (CHIP_ORDER), filter out the
  // suppressed dimensions (range-at-full-bounds, empty `in`), and keep
  // the dimension key alongside the rendered text so the ✕ trigger
  // knows which key to remove.
  const chips: Array<{ dim: keyof FilterSpec; text: string }> = []
  for (const dim of CHIP_ORDER) {
    const filter = spec[dim]
    if (filter === undefined) continue
    // Defensive narrowing: ``q`` (string-typed) is never in
    // ``CHIP_ORDER``, but the compiler can't prove that against
    // ``spec[dim]`` whose union includes ``string``. Skip the string
    // case explicitly so the chip formatter only sees structured
    // operator objects.
    if (typeof filter === "string") continue
    const text = formatChipLabel(dim, filter)
    if (text === null) continue
    chips.push({ dim, text })
  }

  if (chips.length === 0) {
    // Caller sees an empty container — render nothing to keep the page
    // layout flush when no filters are active.
    return null
  }

  return (
    <HStack gap={2} align="center" wrap="wrap" data-testid="active-filter-chips">
      <Wrap gap={2} flex="1">
        {chips.map(({ dim, text }) => (
          <WrapItem key={dim}>
            <Tag.Root
              size="md"
              variant="subtle"
              bg="ui.surface"
              borderWidth="1px"
              borderColor="ui.border"
              borderRadius="button"
              color="ui.text.primary"
              px={2}
              py={1}
            >
              <Tag.Label color="ui.text.primary" fontWeight="medium">
                {text}
              </Tag.Label>
              <Tag.CloseTrigger
                aria-label={`Remove filter ${HUMAN_LABEL[dim] ?? dim}`}
                color="ui.text.primary"
                onClick={() => onRemove(dim)}
              />
            </Tag.Root>
          </WrapItem>
        ))}
      </Wrap>
      <Button size="sm" variant="ghost" color="ui.text.primary" onClick={() => onClearAll()}>
        Clear all
      </Button>
    </HStack>
  )
}
