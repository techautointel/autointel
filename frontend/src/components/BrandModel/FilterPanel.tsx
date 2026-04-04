// `<FilterPanel />` — sidebar-style 8-axis filter form for the
// `/brand-model` route (dashboard-brand-model REQ-13 / REQ-14).
//
// All filter state lives in the URL via `useBrandModelFilters` (T09 hook):
// the panel's inputs are controlled from the URL on every render, and every
// edit routes through `setFilter(...)` so the URL stays canonical.
//
// Inputs (8 axes per the spec):
//   - Brand: text input, multi-value via comma-separated entries, debounced
//     250 ms (REQ-14 acceptance + tasks.md T11). The debounce uses the
//     existing `useDebouncedValue` hook from Fleet Database.
//   - Model: text input, multi-value via comma-separated entries; DISABLED
//     until at least one brand is in the URL (REQ-14: "model autocomplete
//     disabled until at least one brand is selected"). When disabled the
//     `aria-disabled` attribute is set + a tooltip explains why.
//   - Year from / Year to: numeric inputs.
//   - Region / Fuel / Owner type: text inputs, multi-value via comma-
//     separated entries.
//   - Status: select with `T` (active) / `N` (deregistered) / blank.
//
// `Reset filters` button calls `resetFilters()` from the hook, which clears
// every axis + pagination on the URL.
//
// Frozen UI strings — kept as module-level `const`s referenced by both the
// component AND the test file (`FilterPanel.test.tsx`); any drift trips the
// gate. The `FILTER_LABELS` set is the canonical 8-label dictionary
// referenced from the route's success-branch test too.
//
// Token discipline (CLAUDE.md hard rules):
//   - Chakra v3 components only (no raw HTML where Chakra has equivalent).
//   - Theme tokens — no hardcoded hex.
//   - Desktop-only — no mobile-responsive layouts.
//
// Production-router-wiring caveat: this component writes URL search via
// `useBrandModelFilters`, which routes through TanStack Router's
// `useNavigate`. For array values (e.g. `brand: ["BMW", "AUDI"]`) to render
// as repeated query keys (`?brand=BMW&brand=AUDI`) the production router
// in `main.tsx` MUST be configured with `stringifySearch: qss.encode` (per
// notes.md § T09). That wiring is OUTSIDE T11's boundary and surfaces in
// notes.md § T11. The component's tests configure the test-only router
// with the qss override so they exercise the wired-up flow.

import { Box, Button, chakra, HStack, Input, NativeSelect, Text, VStack } from "@chakra-ui/react"
import { useEffect, useState } from "react"

import { useBrandModelFilters } from "@/hooks/useBrandModelFilters"
import { useDebouncedValue } from "@/hooks/useDebouncedValue"

// Polymorphic `<label>` styled via Chakra's `chakra` factory — preserves
// theme tokens AND keeps the native `htmlFor` available. Same idiom used
// by `FleetDatabase/FilterModal.tsx`.
const ChakraLabel = chakra("label")

// ---------------------------------------------------------------------------
// Frozen UI strings (referenced by FilterPanel.test.tsx + the route file)
// ---------------------------------------------------------------------------

// FILTER_LABELS / RESET_BUTTON_LABEL are NOT exported — the route file (T11)
// declares its own byte-exact copies and asserts via DOM querying so the
// strings stay frozen across both modules without an `import` dependency
// (knip flags un-consumed exports). If a future task needs cross-file
// reference, promote to `export` then.
const FILTER_LABELS = {
  brand: "Brand",
  model: "Model",
  year_from: "Year from",
  year_to: "Year to",
  region: "Region",
  fuel: "Fuel",
  owner_type: "Owner type",
  status: "Status",
} as const

const RESET_BUTTON_LABEL = "Reset filters"

const MODEL_DISABLED_TOOLTIP = "Select at least one brand to filter by model"

// 250 ms debounce window for the brand input (REQ-14 / tasks.md T11).
const BRAND_DEBOUNCE_MS = 250

// ---------------------------------------------------------------------------
// Helpers — comma-separated string ↔ string[] codec (the URL hook's contract
// is array; the input's contract is one comma-separated string).
// ---------------------------------------------------------------------------

function listToString(values: string[] | undefined): string {
  if (!values || values.length === 0) return ""
  return values.join(", ")
}

function stringToList(raw: string): string[] | undefined {
  const parts = raw
    .split(",")
    .map((s) => s.trim())
    .filter((s) => s.length > 0)
  return parts.length > 0 ? parts : undefined
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export function FilterPanel() {
  const { filters, setFilter, resetFilters } = useBrandModelFilters()

  // ---- Brand: debounced -----------------------------------------------------
  // The brand input is controlled by a local state mirror so the user can type
  // without the URL re-rendering on every keystroke; `useDebouncedValue` then
  // promotes the latest value 250 ms after the last edit, and an effect
  // writes it back to the URL.
  const [brandRaw, setBrandRaw] = useState<string>(listToString(filters.brand))
  const debouncedBrand = useDebouncedValue(brandRaw, BRAND_DEBOUNCE_MS)

  // Re-seed the local mirror when the URL filters change externally (e.g.
  // Reset filters click, browser back/forward).
  useEffect(() => {
    setBrandRaw(listToString(filters.brand))
    // Intentionally string-keying off the joined list to avoid re-firing
    // the seed on every render with the same array identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listToString(filters.brand)])

  // Promote debounced brand input -> URL, but only when it differs from the
  // current URL state to avoid an infinite ping-pong with the seed effect.
  useEffect(() => {
    const next = stringToList(debouncedBrand)
    const cur = filters.brand
    const sameLen = (next?.length ?? 0) === (cur?.length ?? 0)
    const sameVals = sameLen && (next ?? []).every((v, i) => v === (cur ?? [])[i])
    if (sameVals) return
    setFilter({ brand: next })
    // setFilter identity is stable enough for our purposes; depending on it
    // would re-fire on every render of the parent route.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedBrand])

  // ---- Other multi-value axes (immediate write) ----------------------------

  const handleListChange = (axis: "model" | "region" | "fuel" | "owner_type", value: string) => {
    setFilter({ [axis]: stringToList(value) } as Partial<typeof filters>)
  }

  const handleNumberChange = (axis: "year_from" | "year_to", value: string) => {
    if (value === "") {
      setFilter({ [axis]: undefined } as Partial<typeof filters>)
      return
    }
    const n = Number(value)
    if (!Number.isFinite(n)) return
    setFilter({ [axis]: n } as Partial<typeof filters>)
  }

  const handleStatusChange = (value: string) => {
    if (value === "T" || value === "N") {
      setFilter({ status: value })
    } else {
      setFilter({ status: undefined })
    }
  }

  const modelDisabled = !filters.brand || filters.brand.length === 0

  return (
    <Box
      as="aside"
      aria-label="Filters"
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      p={4}
      minW="240px"
    >
      <VStack align="stretch" gap={4}>
        <Text fontSize="md" fontWeight="semibold" color="ui.text.primary">
          Filters
        </Text>

        {/* Brand — debounced text input, multi-value via comma */}
        <Box>
          <ChakraLabel
            htmlFor="filter-brand"
            display="block"
            fontSize="sm"
            color="ui.text.primary"
            mb={1}
          >
            {FILTER_LABELS.brand}
          </ChakraLabel>
          <Input
            id="filter-brand"
            size="sm"
            value={brandRaw}
            onChange={(e) => setBrandRaw(e.target.value)}
            placeholder="e.g. BMW, AUDI"
          />
        </Box>

        {/* Model — disabled until brand axis populated */}
        <Box>
          <ChakraLabel
            htmlFor="filter-model"
            display="block"
            fontSize="sm"
            color="ui.text.primary"
            mb={1}
          >
            {FILTER_LABELS.model}
          </ChakraLabel>
          <Input
            id="filter-model"
            size="sm"
            disabled={modelDisabled}
            aria-disabled={modelDisabled ? "true" : undefined}
            title={modelDisabled ? MODEL_DISABLED_TOOLTIP : undefined}
            value={listToString(filters.model)}
            onChange={(e) => handleListChange("model", e.target.value)}
            placeholder="e.g. 320, A4"
          />
        </Box>

        {/* Year from / Year to */}
        <HStack gap={2}>
          <Box flex={1}>
            <ChakraLabel
              htmlFor="filter-year-from"
              display="block"
              fontSize="sm"
              color="ui.text.primary"
              mb={1}
            >
              {FILTER_LABELS.year_from}
            </ChakraLabel>
            <Input
              id="filter-year-from"
              size="sm"
              type="number"
              value={filters.year_from ?? ""}
              onChange={(e) => handleNumberChange("year_from", e.target.value)}
            />
          </Box>
          <Box flex={1}>
            <ChakraLabel
              htmlFor="filter-year-to"
              display="block"
              fontSize="sm"
              color="ui.text.primary"
              mb={1}
            >
              {FILTER_LABELS.year_to}
            </ChakraLabel>
            <Input
              id="filter-year-to"
              size="sm"
              type="number"
              value={filters.year_to ?? ""}
              onChange={(e) => handleNumberChange("year_to", e.target.value)}
            />
          </Box>
        </HStack>

        {/* Region */}
        <Box>
          <ChakraLabel
            htmlFor="filter-region"
            display="block"
            fontSize="sm"
            color="ui.text.primary"
            mb={1}
          >
            {FILTER_LABELS.region}
          </ChakraLabel>
          <Input
            id="filter-region"
            size="sm"
            value={listToString(filters.region)}
            onChange={(e) => handleListChange("region", e.target.value)}
            placeholder="e.g. KAU, VIL"
          />
        </Box>

        {/* Fuel */}
        <Box>
          <ChakraLabel
            htmlFor="filter-fuel"
            display="block"
            fontSize="sm"
            color="ui.text.primary"
            mb={1}
          >
            {FILTER_LABELS.fuel}
          </ChakraLabel>
          <Input
            id="filter-fuel"
            size="sm"
            value={listToString(filters.fuel)}
            onChange={(e) => handleListChange("fuel", e.target.value)}
            placeholder="e.g. Dyzelinas"
          />
        </Box>

        {/* Owner type */}
        <Box>
          <ChakraLabel
            htmlFor="filter-owner-type"
            display="block"
            fontSize="sm"
            color="ui.text.primary"
            mb={1}
          >
            {FILTER_LABELS.owner_type}
          </ChakraLabel>
          <Input
            id="filter-owner-type"
            size="sm"
            value={listToString(filters.owner_type)}
            onChange={(e) => handleListChange("owner_type", e.target.value)}
            placeholder="e.g. PRIVATUS"
          />
        </Box>

        {/* Status */}
        <Box>
          <ChakraLabel
            htmlFor="filter-status"
            display="block"
            fontSize="sm"
            color="ui.text.primary"
            mb={1}
          >
            {FILTER_LABELS.status}
          </ChakraLabel>
          <NativeSelect.Root size="sm">
            <NativeSelect.Field
              id="filter-status"
              value={filters.status ?? ""}
              onChange={(e) => handleStatusChange(e.target.value)}
            >
              <option value="">Any</option>
              <option value="T">Active</option>
              <option value="N">Deregistered</option>
            </NativeSelect.Field>
            <NativeSelect.Indicator />
          </NativeSelect.Root>
        </Box>

        {/* Reset filters */}
        <Button
          size="sm"
          variant="outline"
          onClick={() => resetFilters()}
          aria-label={RESET_BUTTON_LABEL}
        >
          {RESET_BUTTON_LABEL}
        </Button>
      </VStack>
    </Box>
  )
}
