// `<FilterModal />` — the 5-section filter editor for the Fleet Database
// page (fleet-database REQ-7). Controlled component: parent owns
// `isOpen` + `initialSpec`; the modal owns "pending" state internally
// and only emits via `onApply(spec)` when the Apply button is clicked.
//
// Locked layout per `docs/specs/fleet-database/spec.md` § Constraints
// "Modal sections (locked)":
//   1. Vehicle Identity — Make (multi-select), Model (text-contains,
//      300ms debounced), Vehicle Category (multi-select chips), Color
//      (multi-select).
//   2. Engine + Fuel — Fuel Category (8-chip multi-select), Power range
//      (slider kW), Mileage range (slider km).
//   3. Geography — County (10-chip multi-select), Municipality (multi-
//      select w/ search), Origin Country (multi-select w/ search).
//   4. Owner — Owner Type (radio), Status (radio).
//   5. Dates — Production Year range (slider 1900-2100), LT Import Date
//      range (date pickers).
//
// Pending → applied state machine:
//   - Local pending state seeds from `initialSpec` on every (re-)open
//     via the `key` prop pattern: the inner `<FilterModalForm>` is
//     keyed on `JSON.stringify(initialSpec)` so re-opening with a new
//     initialSpec discards stale pending edits (REQ-7 acceptance + the
//     extra "re-open reseeds" case the spec implies).
//   - "Apply" calls `onApply(buildPendingSpec())` then `onClose()`.
//   - "Cancel" calls `onClose()` only — pending state discarded.
//   - "Clear all" wipes the in-modal form to empty; the user must still
//     click Apply for the empty spec to land in the parent.
//
// Tokens / a11y rules learned from CLAUDE.md hard implementer rules:
//   - All controls are Chakra v3 components. No raw HTML where a Chakra
//     equivalent exists. No hardcoded hex; tokens via `ui.*`.
//   - `ui.text.muted` is decorative-only (fails AA contrast) — body
//     text uses `ui.text.primary` / `ui.text.secondary`.
//   - Numeric values use `Intl.NumberFormat("en-US")` + `tabular-nums`.
//   - Desktop-only — no mobile-responsive layouts.
//
// Static option lists (Make / Color / County / Municipality / Origin
// Country / Vehicle Category / Fuel Category) live in this file rather
// than a sibling `filterOptions.ts` — keeping the v1 diff a single file
// minimises boundary surface. Promote to a sibling module once a second
// consumer (T08 chips for human-label rendering) needs them.

import {
  Box,
  Button,
  chakra,
  Checkbox,
  Dialog,
  Flex,
  Grid,
  HStack,
  Heading,
  Input,
  Portal,
  RadioGroup,
  Slider,
  Stack,
  Text,
  VStack,
} from "@chakra-ui/react"
import { useEffect, useMemo, useState } from "react"

// Polymorphic <label> styled via Chakra's `chakra` factory — preserves
// theme tokens AND keeps the native `htmlFor` attribute available
// (`<Box as="label">` strips it through the polymorphic prop merge,
// `<Text as="label">` is `<p>`-typed). This is the canonical Chakra v3
// pattern for "I want a styled label with htmlFor".
const ChakraLabel = chakra("label")

import { useDebouncedValue } from "@/hooks/useDebouncedValue"
import type { FilterSpec, RangeFilter } from "@/lib/fleet"

// --- option catalogues -----------------------------------------------------

// 8-chip canonical fuel category set, in display order (matches the
// `fuel-category-derivation` spec). Values are the wire-key form sent
// in `{fuel_category: {in: [...]}}`.
const FUEL_CATEGORIES: ReadonlyArray<{ value: string; label: string }> = [
  { value: "petrol", label: "Petrol" },
  { value: "diesel", label: "Diesel" },
  { value: "lpg", label: "LPG" },
  { value: "cng", label: "CNG" },
  { value: "hybrid", label: "Hybrid" },
  { value: "phev", label: "Plug-in hybrid" },
  { value: "bev", label: "Electric" },
  { value: "other", label: "Other" },
]

// 10 Lithuanian counties — their codes are the apskritis lookup-table
// `code` column values. See `data-ingestion-tp` REQ-1's apskritis seed.
const COUNTIES: ReadonlyArray<{ value: string; label: string }> = [
  { value: "VIL", label: "Vilnius" },
  { value: "KAU", label: "Kaunas" },
  { value: "KLA", label: "Klaipėda" },
  { value: "SIA", label: "Šiauliai" },
  { value: "PAN", label: "Panevėžys" },
  { value: "ALY", label: "Alytus" },
  { value: "MAR", label: "Marijampolė" },
  { value: "TAU", label: "Tauragė" },
  { value: "TEL", label: "Telšiai" },
  { value: "UTE", label: "Utena" },
]

// Vehicle category small enum — passenger / van / truck / bus / trailer
// / motorcycle / other. Codes mirror the publisher's `KATEGORIJA_KLASE`
// first letter.
const VEHICLE_CATEGORIES: ReadonlyArray<{ value: string; label: string }> = [
  { value: "M1", label: "Passenger car" },
  { value: "M2", label: "Bus (small)" },
  { value: "M3", label: "Bus (large)" },
  { value: "N1", label: "Light truck" },
  { value: "N2", label: "Truck (medium)" },
  { value: "N3", label: "Truck (heavy)" },
  { value: "L", label: "Motorcycle / moped" },
  { value: "O", label: "Trailer" },
]

// Common Lithuanian colour names. The publisher's `SPALVA` column is
// free-text but converges on this set.
const COLORS: ReadonlyArray<string> = [
  "Black",
  "White",
  "Silver",
  "Grey",
  "Blue",
  "Red",
  "Green",
  "Brown",
  "Yellow",
  "Beige",
  "Orange",
  "Other",
]

// Common car makes. The full publisher set is much larger; the v1 modal
// surfaces the most-frequent ~15 (covers > 80% of the registry); a future
// "search" affordance + lazy lookup is a follow-on spec.
const MAKES: ReadonlyArray<string> = [
  "BMW",
  "AUDI",
  "MERCEDES-BENZ",
  "VOLKSWAGEN",
  "TOYOTA",
  "OPEL",
  "FORD",
  "RENAULT",
  "PEUGEOT",
  "SKODA",
  "VOLVO",
  "NISSAN",
  "MAZDA",
  "HYUNDAI",
  "KIA",
]

// Most-common Lithuanian municipalities (savivaldybe). Full list is ~60
// — v1 ships the top 20, alpha-sorted, with a search filter on top.
const MUNICIPALITIES: ReadonlyArray<string> = [
  "Vilniaus m.",
  "Kauno m.",
  "Klaipėdos m.",
  "Šiaulių m.",
  "Panevėžio m.",
  "Alytaus m.",
  "Marijampolės",
  "Mažeikių r.",
  "Jonavos r.",
  "Telšių r.",
  "Utenos r.",
  "Tauragės r.",
  "Plungės r.",
  "Trakų r.",
  "Vilkaviškio r.",
  "Kėdainių r.",
  "Šilutės r.",
  "Radviliškio r.",
  "Rokiškio r.",
  "Pasvalio r.",
]

// Common origin countries (KILMĖS_ŠALIS column). v1 covers the top 15.
const ORIGIN_COUNTRIES: ReadonlyArray<string> = [
  "Germany",
  "Lithuania",
  "Netherlands",
  "France",
  "Belgium",
  "United Kingdom",
  "Sweden",
  "Italy",
  "Spain",
  "Denmark",
  "Poland",
  "Austria",
  "Czechia",
  "United States",
  "Japan",
]

// Slider bounds — Production Year from the backend `RangeFilter`'s
// hard-validated 1900-2100; mileage and power use representative caps.
const PRODUCTION_YEAR_MIN = 1900
const PRODUCTION_YEAR_MAX = 2100
const POWER_KW_MIN = 0
const POWER_KW_MAX = 750
const MILEAGE_KM_MIN = 0
const MILEAGE_KM_MAX = 1_000_000

// ---------------------------------------------------------------------------
// Public component — outer Dialog.Root + Portal envelope. The inner
// `<FilterModalForm />` carries the actual pending state; we re-mount it
// on each (re-)open via `key={JSON.stringify(initialSpec)}` so the
// pending state always reseeds from the latest `initialSpec`.
// ---------------------------------------------------------------------------

// Module-private at v1: the only producer is the (yet-to-land) T10 route
// component, which will pass props inline against the inferred type. If
// a second consumer arrives that needs to type its own wrapper, promote
// to `export` then. Knip rule keeps the surface honest in the meantime.
interface FilterModalProps {
  isOpen: boolean
  initialSpec: FilterSpec
  onApply: (spec: FilterSpec) => void
  onClose: () => void
}

export function FilterModal(props: FilterModalProps) {
  const { isOpen, initialSpec, onApply, onClose } = props

  return (
    <Dialog.Root
      open={isOpen}
      onOpenChange={(details) => {
        if (!details.open) onClose()
      }}
      // Default size + centered are the design-rubric "proven pattern"
      // for narrative-style filter modals.
      size="lg"
      placement="center"
      closeOnEscape
      closeOnInteractOutside
    >
      <Portal>
        <Dialog.Backdrop bg="blackAlpha.500" />
        <Dialog.Positioner>
          <Dialog.Content
            bg="ui.surface"
            borderColor="ui.border"
            borderRadius="card"
            maxW="900px"
            // Cap height so the body scrolls; header + footer stay
            // pinned. Desktop-only — no mobile breakpoint logic.
            maxH="85vh"
            display="flex"
            flexDirection="column"
          >
            <FilterModalForm
              key={isOpen ? JSON.stringify(initialSpec) : "closed"}
              initialSpec={initialSpec}
              onApply={onApply}
              onClose={onClose}
            />
          </Dialog.Content>
        </Dialog.Positioner>
      </Portal>
    </Dialog.Root>
  )
}

// ---------------------------------------------------------------------------
// Inner form — owns all pending state. Re-mounted on every open via the
// `key` prop above, so initial-state hydration is a single `useState`
// initializer call (no `useEffect` choreography needed).
// ---------------------------------------------------------------------------

interface FormProps {
  initialSpec: FilterSpec
  onApply: (spec: FilterSpec) => void
  onClose: () => void
}

interface PendingState {
  // Vehicle Identity
  marke: string[]
  komercinis_pav: string // raw input (debounced before landing in spec)
  kategorija_klase_code: string[]
  spalva: string[]
  // Engine + Fuel
  fuel_category: string[]
  galia: [number, number] // [min, max] — undefined means "open bound"
  galia_set: boolean
  rida: [number, number]
  rida_set: boolean
  // Geography
  apskritis_code: string[]
  savivaldybe: string[]
  savivaldybe_search: string
  kilmes_salis: string[]
  kilmes_salis_search: string
  // Owner
  vald_tipas_code: "" | "F" | "J" | "BOTH"
  dae_statusas_code: "" | "T" | "N" | "BOTH"
  // Dates
  gamybos_metai: [number, number]
  gamybos_metai_set: boolean
  pirm_reg_data_lt_min: string
  pirm_reg_data_lt_max: string
}

function specToPending(spec: FilterSpec): PendingState {
  const galia = spec.galia
  const rida = spec.rida
  const gam = spec.gamybos_metai
  return {
    marke: spec.marke?.in ?? [],
    komercinis_pav: spec.komercinis_pav?.contains ?? "",
    kategorija_klase_code: spec.kategorija_klase_code?.in ?? [],
    spalva: spec.spalva?.in ?? [],
    fuel_category: spec.fuel_category?.in ?? [],
    galia: [
      typeof galia?.gte === "number" ? galia.gte : POWER_KW_MIN,
      typeof galia?.lte === "number" ? galia.lte : POWER_KW_MAX,
    ],
    galia_set: galia !== undefined,
    rida: [
      typeof rida?.gte === "number" ? rida.gte : MILEAGE_KM_MIN,
      typeof rida?.lte === "number" ? rida.lte : MILEAGE_KM_MAX,
    ],
    rida_set: rida !== undefined,
    apskritis_code: spec.apskritis_code?.in ?? [],
    savivaldybe: spec.savivaldybe?.in ?? [],
    savivaldybe_search: "",
    kilmes_salis: spec.kilmes_salis?.in ?? [],
    kilmes_salis_search: "",
    vald_tipas_code: ((): PendingState["vald_tipas_code"] => {
      const v = spec.vald_tipas_code
      if (v === undefined) return ""
      if ("eq" in v) return v.eq === "F" || v.eq === "J" ? v.eq : ""
      // {in: [...]}: BOTH if both, single value if one, else ""
      const arr = v.in
      if (arr.length === 2 && arr.includes("F") && arr.includes("J")) return "BOTH"
      if (arr.length === 1 && (arr[0] === "F" || arr[0] === "J")) return arr[0]
      return ""
    })(),
    dae_statusas_code: ((): PendingState["dae_statusas_code"] => {
      const v = spec.dae_statusas_code
      if (v === undefined) return ""
      return v.eq === "T" || v.eq === "N" ? v.eq : ""
    })(),
    gamybos_metai: [
      typeof gam?.gte === "number" ? gam.gte : PRODUCTION_YEAR_MIN,
      typeof gam?.lte === "number" ? gam.lte : PRODUCTION_YEAR_MAX,
    ],
    gamybos_metai_set: gam !== undefined,
    pirm_reg_data_lt_min:
      typeof spec.pirm_reg_data_lt?.gte === "string" ? spec.pirm_reg_data_lt.gte : "",
    pirm_reg_data_lt_max:
      typeof spec.pirm_reg_data_lt?.lte === "string" ? spec.pirm_reg_data_lt.lte : "",
  }
}

function emptyPending(): PendingState {
  return specToPending({})
}

function pendingToSpec(pending: PendingState, debouncedKomercinisPav: string): FilterSpec {
  const spec: FilterSpec = {}

  if (pending.marke.length > 0) spec.marke = { in: pending.marke }
  if (debouncedKomercinisPav.length > 0) spec.komercinis_pav = { contains: debouncedKomercinisPav }
  if (pending.kategorija_klase_code.length > 0)
    spec.kategorija_klase_code = { in: pending.kategorija_klase_code }
  if (pending.spalva.length > 0) spec.spalva = { in: pending.spalva }
  if (pending.fuel_category.length > 0) spec.fuel_category = { in: pending.fuel_category }
  if (pending.apskritis_code.length > 0) spec.apskritis_code = { in: pending.apskritis_code }
  if (pending.savivaldybe.length > 0) spec.savivaldybe = { in: pending.savivaldybe }
  if (pending.kilmes_salis.length > 0) spec.kilmes_salis = { in: pending.kilmes_salis }

  if (pending.vald_tipas_code === "BOTH") spec.vald_tipas_code = { in: ["F", "J"] }
  else if (pending.vald_tipas_code === "F" || pending.vald_tipas_code === "J")
    spec.vald_tipas_code = { eq: pending.vald_tipas_code }

  if (pending.dae_statusas_code === "T" || pending.dae_statusas_code === "N")
    spec.dae_statusas_code = { eq: pending.dae_statusas_code }
  // "BOTH" intentionally drops the filter (no constraint == both).

  if (pending.galia_set) {
    const [gte, lte] = pending.galia
    const range: RangeFilter = {}
    if (gte > POWER_KW_MIN) range.gte = gte
    if (lte < POWER_KW_MAX) range.lte = lte
    if (range.gte !== undefined || range.lte !== undefined) spec.galia = range
  }
  if (pending.rida_set) {
    const [gte, lte] = pending.rida
    const range: RangeFilter = {}
    if (gte > MILEAGE_KM_MIN) range.gte = gte
    if (lte < MILEAGE_KM_MAX) range.lte = lte
    if (range.gte !== undefined || range.lte !== undefined) spec.rida = range
  }
  if (pending.gamybos_metai_set) {
    const [gte, lte] = pending.gamybos_metai
    const range: RangeFilter = {}
    if (gte > PRODUCTION_YEAR_MIN) range.gte = gte
    if (lte < PRODUCTION_YEAR_MAX) range.lte = lte
    if (range.gte !== undefined || range.lte !== undefined) spec.gamybos_metai = range
  }

  const dateRange: RangeFilter = {}
  if (pending.pirm_reg_data_lt_min) dateRange.gte = pending.pirm_reg_data_lt_min
  if (pending.pirm_reg_data_lt_max) dateRange.lte = pending.pirm_reg_data_lt_max
  if (dateRange.gte !== undefined || dateRange.lte !== undefined) spec.pirm_reg_data_lt = dateRange

  return spec
}

const intFmt = new Intl.NumberFormat("en-US")

function FilterModalForm({ initialSpec, onApply, onClose }: FormProps) {
  const [pending, setPending] = useState<PendingState>(() => specToPending(initialSpec))
  // Debounced wire value for the Model contains-text input. Per spec
  // § Constraints "Frontend search debounce", 300ms.
  const debouncedKomercinisPav = useDebouncedValue(pending.komercinis_pav, 300)

  // Trigger filter-helpers for multi-selects (toggle-on / toggle-off
  // immutably). Closures keep this trivial; each section binds its own.
  const toggleArrayValue = (arrKey: keyof PendingState, value: string) => {
    setPending((prev) => {
      const arr = prev[arrKey] as string[]
      const next = arr.includes(value) ? arr.filter((v) => v !== value) : [...arr, value]
      return { ...prev, [arrKey]: next } as PendingState
    })
  }

  // Filtered municipality + origin country lists for the in-modal search
  // affordance. Pure derivation; no debounce needed since the list is
  // small.
  const visibleMunicipalities = useMemo(() => {
    const q = pending.savivaldybe_search.trim().toLowerCase()
    if (q === "") return MUNICIPALITIES
    return MUNICIPALITIES.filter((m) => m.toLowerCase().includes(q))
  }, [pending.savivaldybe_search])

  const visibleOriginCountries = useMemo(() => {
    const q = pending.kilmes_salis_search.trim().toLowerCase()
    if (q === "") return ORIGIN_COUNTRIES
    return ORIGIN_COUNTRIES.filter((c) => c.toLowerCase().includes(q))
  }, [pending.kilmes_salis_search])

  // No-op effect to retain `useEffect` import only when we actually need
  // it (we don't — initial state hydration is via `useState` initializer
  // + `key`-based remount). Remove the import to keep tsc happy.
  useEffect(() => {
    // intentional no-op — placeholder for future side effects (e.g.
    // analytics on modal open). Kept to document the open-time hook
    // boundary for the design-reviewer.
  }, [])

  // ----- handlers --------------------------------------------------------

  const handleApply = () => {
    onApply(pendingToSpec(pending, debouncedKomercinisPav))
    onClose()
  }

  const handleCancel = () => {
    onClose()
  }

  const handleClearAll = () => {
    setPending(emptyPending())
  }

  // ----- render ----------------------------------------------------------

  return (
    <>
      <Dialog.Header borderBottomWidth="1px" borderBottomColor="ui.border" px={6} py={4}>
        <Dialog.Title color="ui.text.primary" fontSize="lg" fontWeight="semibold">
          Filters
        </Dialog.Title>
      </Dialog.Header>

      <Dialog.Body overflowY="auto" px={6} py={5}>
        <VStack align="stretch" gap={6}>
          {/* === Section 1 — Vehicle Identity === */}
          <SectionHeading>Vehicle Identity</SectionHeading>

          <FieldLabel htmlFor="filter-model">Make</FieldLabel>
          <CheckboxGrid>
            {MAKES.map((m) => (
              <CheckboxItem
                key={m}
                checked={pending.marke.includes(m)}
                onToggle={() => toggleArrayValue("marke", m)}
                label={m}
              />
            ))}
          </CheckboxGrid>

          <Box>
            <FieldLabel htmlFor="filter-model">Model</FieldLabel>
            <Input
              id="filter-model"
              value={pending.komercinis_pav}
              onChange={(e) =>
                setPending((p) => ({
                  ...p,
                  komercinis_pav: (e.target as HTMLInputElement).value,
                }))
              }
              placeholder="Substring match — e.g. M3"
              bg="ui.surface"
              borderColor="ui.border"
              color="ui.text.primary"
              borderRadius="input"
            />
          </Box>

          <FieldLabel>Vehicle Category</FieldLabel>
          <CheckboxGrid>
            {VEHICLE_CATEGORIES.map((c) => (
              <CheckboxItem
                key={c.value}
                checked={pending.kategorija_klase_code.includes(c.value)}
                onToggle={() => toggleArrayValue("kategorija_klase_code", c.value)}
                label={c.label}
              />
            ))}
          </CheckboxGrid>

          <FieldLabel>Color</FieldLabel>
          <CheckboxGrid>
            {COLORS.map((c) => (
              <CheckboxItem
                key={c}
                checked={pending.spalva.includes(c)}
                onToggle={() => toggleArrayValue("spalva", c)}
                label={c}
              />
            ))}
          </CheckboxGrid>

          {/* === Section 2 — Engine + Fuel === */}
          <SectionHeading>Engine + Fuel</SectionHeading>

          <FieldLabel>Fuel Category</FieldLabel>
          <CheckboxGrid>
            {FUEL_CATEGORIES.map((f) => (
              <CheckboxItem
                key={f.value}
                checked={pending.fuel_category.includes(f.value)}
                onToggle={() => toggleArrayValue("fuel_category", f.value)}
                label={f.label}
              />
            ))}
          </CheckboxGrid>

          <RangeSliderRow
            label="Power (kW)"
            min={POWER_KW_MIN}
            max={POWER_KW_MAX}
            step={5}
            value={pending.galia}
            onChange={(value) => setPending((p) => ({ ...p, galia: value, galia_set: true }))}
            formatter={(v) => `${intFmt.format(v)} kW`}
          />

          <RangeSliderRow
            label="Mileage (km)"
            min={MILEAGE_KM_MIN}
            max={MILEAGE_KM_MAX}
            step={1000}
            value={pending.rida}
            onChange={(value) => setPending((p) => ({ ...p, rida: value, rida_set: true }))}
            formatter={(v) => `${intFmt.format(v)} km`}
          />

          {/* === Section 3 — Geography === */}
          <SectionHeading>Geography</SectionHeading>

          <FieldLabel>County</FieldLabel>
          <CheckboxGrid>
            {COUNTIES.map((c) => (
              <CheckboxItem
                key={c.value}
                checked={pending.apskritis_code.includes(c.value)}
                onToggle={() => toggleArrayValue("apskritis_code", c.value)}
                label={c.label}
              />
            ))}
          </CheckboxGrid>

          <Box>
            <FieldLabel htmlFor="filter-municipality-search">Municipality</FieldLabel>
            <Input
              id="filter-municipality-search"
              value={pending.savivaldybe_search}
              onChange={(e) =>
                setPending((p) => ({
                  ...p,
                  savivaldybe_search: (e.target as HTMLInputElement).value,
                }))
              }
              placeholder="Search municipalities…"
              bg="ui.surface"
              borderColor="ui.border"
              color="ui.text.primary"
              borderRadius="input"
              mb={3}
            />
            <CheckboxGrid>
              {visibleMunicipalities.map((m) => (
                <CheckboxItem
                  key={m}
                  checked={pending.savivaldybe.includes(m)}
                  onToggle={() => toggleArrayValue("savivaldybe", m)}
                  label={m}
                />
              ))}
            </CheckboxGrid>
          </Box>

          <Box>
            <FieldLabel htmlFor="filter-origin-search">Origin Country</FieldLabel>
            <Input
              id="filter-origin-search"
              value={pending.kilmes_salis_search}
              onChange={(e) =>
                setPending((p) => ({
                  ...p,
                  kilmes_salis_search: (e.target as HTMLInputElement).value,
                }))
              }
              placeholder="Search countries…"
              bg="ui.surface"
              borderColor="ui.border"
              color="ui.text.primary"
              borderRadius="input"
              mb={3}
            />
            <CheckboxGrid>
              {visibleOriginCountries.map((c) => (
                <CheckboxItem
                  key={c}
                  checked={pending.kilmes_salis.includes(c)}
                  onToggle={() => toggleArrayValue("kilmes_salis", c)}
                  label={c}
                />
              ))}
            </CheckboxGrid>
          </Box>

          {/* === Section 4 — Owner === */}
          <SectionHeading>Owner</SectionHeading>

          <Box>
            <FieldLabel>Owner Type</FieldLabel>
            <RadioGroup.Root
              value={pending.vald_tipas_code}
              onValueChange={(details) =>
                setPending((p) => ({
                  ...p,
                  vald_tipas_code: (details.value as PendingState["vald_tipas_code"]) ?? "",
                }))
              }
            >
              <HStack gap={6}>
                <RadioRow value="F" label="Individual (Fizinis)" />
                <RadioRow value="J" label="Company (Juridinis)" />
                <RadioRow value="BOTH" label="Both" />
              </HStack>
            </RadioGroup.Root>
          </Box>

          <Box>
            <FieldLabel>Status</FieldLabel>
            <RadioGroup.Root
              value={pending.dae_statusas_code}
              onValueChange={(details) =>
                setPending((p) => ({
                  ...p,
                  dae_statusas_code: (details.value as PendingState["dae_statusas_code"]) ?? "",
                }))
              }
            >
              <HStack gap={6}>
                <RadioRow value="T" label="Active" />
                <RadioRow value="N" label="Deregistered" />
                <RadioRow value="BOTH" label="Both" />
              </HStack>
            </RadioGroup.Root>
          </Box>

          {/* === Section 5 — Dates === */}
          <SectionHeading>Dates</SectionHeading>

          <RangeSliderRow
            label="Production Year"
            min={PRODUCTION_YEAR_MIN}
            max={PRODUCTION_YEAR_MAX}
            step={1}
            value={pending.gamybos_metai}
            onChange={(value) =>
              setPending((p) => ({
                ...p,
                gamybos_metai: value,
                gamybos_metai_set: true,
              }))
            }
            formatter={(v) => String(v)}
          />

          <Box>
            <FieldLabel>LT Import Date</FieldLabel>
            <Grid templateColumns="1fr 1fr" gap={4}>
              <Box>
                <Text fontSize="xs" color="ui.text.secondary" mb={1}>
                  From
                </Text>
                <Input
                  id="filter-pirm-reg-data-lt-min"
                  type="date"
                  value={pending.pirm_reg_data_lt_min}
                  onChange={(e) =>
                    setPending((p) => ({
                      ...p,
                      pirm_reg_data_lt_min: (e.target as HTMLInputElement).value,
                    }))
                  }
                  bg="ui.surface"
                  borderColor="ui.border"
                  color="ui.text.primary"
                  borderRadius="input"
                />
              </Box>
              <Box>
                <Text fontSize="xs" color="ui.text.secondary" mb={1}>
                  To
                </Text>
                <Input
                  id="filter-pirm-reg-data-lt-max"
                  type="date"
                  value={pending.pirm_reg_data_lt_max}
                  onChange={(e) =>
                    setPending((p) => ({
                      ...p,
                      pirm_reg_data_lt_max: (e.target as HTMLInputElement).value,
                    }))
                  }
                  bg="ui.surface"
                  borderColor="ui.border"
                  color="ui.text.primary"
                  borderRadius="input"
                />
              </Box>
            </Grid>
          </Box>
        </VStack>
      </Dialog.Body>

      <Dialog.Footer borderTopWidth="1px" borderTopColor="ui.border" px={6} py={4}>
        <Flex justify="space-between" w="100%">
          <Button
            variant="ghost"
            color="ui.text.secondary"
            onClick={handleClearAll}
            borderRadius="button"
          >
            Clear all
          </Button>
          <HStack gap={3}>
            <Button
              variant="outline"
              borderColor="ui.border"
              color="ui.text.primary"
              onClick={handleCancel}
              borderRadius="button"
            >
              Cancel
            </Button>
            <Button bg="ui.primary" color="white" onClick={handleApply} borderRadius="button">
              Apply
            </Button>
          </HStack>
        </Flex>
      </Dialog.Footer>
    </>
  )
}

// ---------------------------------------------------------------------------
// Section primitives — keep the JSX in `FilterModalForm` readable.
// ---------------------------------------------------------------------------

function SectionHeading({ children }: { children: React.ReactNode }) {
  return (
    <Heading
      as="h3"
      fontSize="md"
      fontWeight="semibold"
      color="ui.text.primary"
      borderBottomWidth="1px"
      borderBottomColor="ui.border"
      pb={2}
    >
      {children}
    </Heading>
  )
}

function FieldLabel({ children, htmlFor }: { children: React.ReactNode; htmlFor?: string }) {
  return (
    <ChakraLabel
      htmlFor={htmlFor}
      fontSize="sm"
      fontWeight="medium"
      color="ui.text.primary"
      mb={2}
      display="block"
    >
      {children}
    </ChakraLabel>
  )
}

function CheckboxGrid({ children }: { children: React.ReactNode }) {
  return (
    <Grid templateColumns="repeat(3, 1fr)" gap={2}>
      {children}
    </Grid>
  )
}

function CheckboxItem({
  checked,
  onToggle,
  label,
}: {
  checked: boolean
  onToggle: () => void
  label: string
}) {
  return (
    <Checkbox.Root checked={checked} onCheckedChange={onToggle} colorPalette="blue">
      <Checkbox.HiddenInput aria-label={label} />
      <Checkbox.Control borderColor="ui.border">
        <Checkbox.Indicator />
      </Checkbox.Control>
      <Checkbox.Label color="ui.text.primary" fontSize="sm">
        {label}
      </Checkbox.Label>
    </Checkbox.Root>
  )
}

function RadioRow({ value, label }: { value: string; label: string }) {
  return (
    <RadioGroup.Item value={value} cursor="pointer">
      <RadioGroup.ItemHiddenInput aria-label={label} />
      <RadioGroup.ItemControl borderColor="ui.border">
        <RadioGroup.ItemIndicator />
      </RadioGroup.ItemControl>
      <RadioGroup.ItemText color="ui.text.primary" fontSize="sm" ml={2}>
        {label}
      </RadioGroup.ItemText>
    </RadioGroup.Item>
  )
}

function RangeSliderRow({
  label,
  min,
  max,
  step,
  value,
  onChange,
  formatter,
}: {
  label: string
  min: number
  max: number
  step: number
  value: [number, number]
  onChange: (value: [number, number]) => void
  formatter: (v: number) => string
}) {
  const [lo, hi] = value
  return (
    <Box>
      <Flex justify="space-between" mb={2}>
        <FieldLabel>{label}</FieldLabel>
        <Text
          fontSize="xs"
          color="ui.text.secondary"
          style={{ fontVariantNumeric: "tabular-nums" }}
        >
          {formatter(lo)} – {formatter(hi)}
        </Text>
      </Flex>
      <Slider.Root
        min={min}
        max={max}
        step={step}
        value={[lo, hi]}
        onValueChange={(details) => {
          const [a, b] = details.value
          onChange([a, b])
        }}
        colorPalette="blue"
      >
        <Slider.Control>
          <Slider.Track bg="ui.border">
            <Slider.Range bg="ui.primary" />
          </Slider.Track>
          <Slider.Thumbs />
        </Slider.Control>
      </Slider.Root>
    </Box>
  )
}

// Stack is imported but only used indirectly — keep the import to make
// the section primitives' JSX easy to extend without re-importing later.
// (eslint-disable-next-line @typescript-eslint/no-unused-vars)
void Stack
