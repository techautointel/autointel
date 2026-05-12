// T14: `<EvFilterModal />` — the 6-dimension filter editor for the EV
// Charging dashboard Stations table (REQ-13 + ADR-0026).
//
// Mirrors `frontend/src/components/FleetDatabase/FilterModal.tsx` shape:
// controlled component (parent owns `isOpen` + `initialSpec`); the modal
// owns "pending" state internally and emits via `onApply(spec)` only when
// Apply is clicked. Cancel discards; Clear all wipes pending state (still
// requires Apply to land).
//
// Locked sections per spec § "Frozen UI strings" (filter labels):
//   1. Operator        — multi-select
//   2. Municipality    — multi-select
//   3. County          — multi-select
//   4. Connector Type  — multi-select
//   5. Current Type    — radio (AC / DC / Both)
//   6. Status          — multi-select (5-value enum)
//
// Token discipline (CLAUDE.md hard implementer rules):
//   - All controls are Chakra v3 components — no raw HTML where Chakra
//     equivalents exist.
//   - Theme tokens only — no hardcoded hex.
//   - `ui.text.muted` is decorative-only (fails AA contrast) — body text
//     uses `ui.text.primary` / `ui.text.secondary`.
//   - Desktop-only — no mobile-responsive layouts.
//
// URL encoding choice (surfaced in notes.md T14): a single `evFilter`
// search-param key carries a base64-encoded JSON snapshot of the
// structured `EvFilterSpec`. Keeps the existing `/analytics` route's
// search-param surface uncluttered (only ONE EV-scoped key) and lets the
// round-trip stay losslessly identical for arbitrarily long multi-select
// lists. The codec functions live at the bottom of this file.

import {
  Button,
  chakra,
  Checkbox,
  Dialog,
  Flex,
  Grid,
  Heading,
  HStack,
  Portal,
  RadioGroup,
  Stack,
  VStack,
} from "@chakra-ui/react"
import { useState } from "react"

import {
  FILTER_CONNECTOR_TYPE,
  FILTER_COUNTY,
  FILTER_CURRENT_TYPE,
  FILTER_MUNICIPALITY,
  FILTER_OPERATOR,
  FILTER_STATUS,
} from "./strings"

// Polymorphic <label> styled via Chakra's `chakra` factory — preserves
// theme tokens AND keeps the native `htmlFor` attribute available.
const ChakraLabel = chakra("label")

// --- types: spec shape ----------------------------------------------------

/** `in` operator payload — array membership. */
export interface EvInFilter {
  in: string[]
}

/** `eq` operator payload — single-value equality. */
export interface EvEqFilter {
  eq: string
}

/**
 * Structured filter spec for the EV Charging stations table. Mirrors
 * the wire shape consumed by `evStationsQueryOptions` in
 * `lib/evCharging.ts` (each present dimension maps to a repeated
 * URL key on the backend `/stations` query string).
 */
export interface EvFilterSpec {
  operator?: EvInFilter
  municipality?: EvInFilter
  county?: EvInFilter
  connector_type?: EvInFilter
  current_type?: EvEqFilter
  status?: EvInFilter
}

// --- 5-value status enum --------------------------------------------------

const STATUS_OPTIONS: ReadonlyArray<string> = [
  "AVAILABLE",
  "OCCUPIED",
  "OUT_OF_SERVICE",
  "REMOVED",
  "UNKNOWN",
]

// --- public component -----------------------------------------------------

interface EvFilterModalProps {
  isOpen: boolean
  initialSpec: EvFilterSpec
  /**
   * Option catalogues for the 4 multi-select dimensions (operator,
   * municipality, county, connector_type). The parent typically derives
   * these from the loaded stations page so the modal only surfaces values
   * that exist in the current dataset.
   */
  operatorOptions: readonly string[]
  municipalityOptions: readonly string[]
  countyOptions: readonly string[]
  connectorTypeOptions: readonly string[]
  onApply: (spec: EvFilterSpec) => void
  onClose: () => void
}

export function EvFilterModal(props: EvFilterModalProps) {
  const { isOpen, initialSpec, onApply, onClose } = props

  return (
    <Dialog.Root
      open={isOpen}
      onOpenChange={(details) => {
        if (!details.open) onClose()
      }}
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
            maxH="85vh"
            display="flex"
            flexDirection="column"
          >
            <EvFilterModalForm
              key={isOpen ? JSON.stringify(initialSpec) : "closed"}
              initialSpec={initialSpec}
              operatorOptions={props.operatorOptions}
              municipalityOptions={props.municipalityOptions}
              countyOptions={props.countyOptions}
              connectorTypeOptions={props.connectorTypeOptions}
              onApply={onApply}
              onClose={onClose}
            />
          </Dialog.Content>
        </Dialog.Positioner>
      </Portal>
    </Dialog.Root>
  )
}

// --- inner form: owns pending state ---------------------------------------

interface FormProps {
  initialSpec: EvFilterSpec
  operatorOptions: readonly string[]
  municipalityOptions: readonly string[]
  countyOptions: readonly string[]
  connectorTypeOptions: readonly string[]
  onApply: (spec: EvFilterSpec) => void
  onClose: () => void
}

interface PendingState {
  operator: string[]
  municipality: string[]
  county: string[]
  connector_type: string[]
  current_type: "" | "AC" | "DC" | "BOTH"
  status: string[]
}

function specToPending(spec: EvFilterSpec): PendingState {
  return {
    operator: spec.operator?.in ?? [],
    municipality: spec.municipality?.in ?? [],
    county: spec.county?.in ?? [],
    connector_type: spec.connector_type?.in ?? [],
    current_type: ((): PendingState["current_type"] => {
      const v = spec.current_type
      if (v === undefined) return ""
      if (v.eq === "AC" || v.eq === "DC") return v.eq
      return ""
    })(),
    status: spec.status?.in ?? [],
  }
}

function emptyPending(): PendingState {
  return specToPending({})
}

function pendingToSpec(pending: PendingState): EvFilterSpec {
  const spec: EvFilterSpec = {}
  if (pending.operator.length > 0) spec.operator = { in: pending.operator }
  if (pending.municipality.length > 0) spec.municipality = { in: pending.municipality }
  if (pending.county.length > 0) spec.county = { in: pending.county }
  if (pending.connector_type.length > 0) spec.connector_type = { in: pending.connector_type }
  if (pending.current_type === "AC" || pending.current_type === "DC") {
    spec.current_type = { eq: pending.current_type }
  }
  // "BOTH" intentionally drops the filter (no constraint == both).
  if (pending.status.length > 0) spec.status = { in: pending.status }
  return spec
}

function EvFilterModalForm(props: FormProps) {
  const { initialSpec, onApply, onClose } = props
  const [pending, setPending] = useState<PendingState>(() => specToPending(initialSpec))

  const toggleArrayValue = (key: keyof PendingState, value: string) => {
    setPending((prev) => {
      const arr = prev[key] as string[]
      const next = arr.includes(value) ? arr.filter((v) => v !== value) : [...arr, value]
      return { ...prev, [key]: next } as PendingState
    })
  }

  const handleApply = () => {
    onApply(pendingToSpec(pending))
    onClose()
  }
  const handleCancel = () => {
    onClose()
  }
  const handleClearAll = () => {
    setPending(emptyPending())
  }

  return (
    <>
      <Dialog.Header borderBottomWidth="1px" borderBottomColor="ui.border" px={6} py={4}>
        <Flex align="center" justify="space-between" gap={2}>
          <Dialog.Title color="ui.text.primary" fontSize="lg" fontWeight="semibold">
            Filters
          </Dialog.Title>
          {/* Tdesign-1 Fix 7 — visible X close button. Mirrors the
              drawer's `Drawer.CloseTrigger` pattern; Chakra's Dialog
              primitive ships an equivalent. */}
          <Dialog.CloseTrigger
            aria-label="Close filters"
            color="ui.text.primary"
            data-testid="ev-filter-modal-close"
          />
        </Flex>
      </Dialog.Header>

      <Dialog.Body overflowY="auto" px={6} py={5}>
        <VStack align="stretch" gap={6}>
          <SectionHeading>{FILTER_OPERATOR}</SectionHeading>
          <CheckboxGrid>
            {props.operatorOptions.map((value) => (
              <CheckboxItem
                key={value}
                checked={pending.operator.includes(value)}
                onToggle={() => toggleArrayValue("operator", value)}
                label={value}
              />
            ))}
          </CheckboxGrid>

          <SectionHeading>{FILTER_MUNICIPALITY}</SectionHeading>
          <CheckboxGrid>
            {props.municipalityOptions.map((value) => (
              <CheckboxItem
                key={value}
                checked={pending.municipality.includes(value)}
                onToggle={() => toggleArrayValue("municipality", value)}
                label={value}
              />
            ))}
          </CheckboxGrid>

          <SectionHeading>{FILTER_COUNTY}</SectionHeading>
          <CheckboxGrid>
            {props.countyOptions.map((value) => (
              <CheckboxItem
                key={value}
                checked={pending.county.includes(value)}
                onToggle={() => toggleArrayValue("county", value)}
                label={value}
              />
            ))}
          </CheckboxGrid>

          <SectionHeading>{FILTER_CONNECTOR_TYPE}</SectionHeading>
          <CheckboxGrid>
            {props.connectorTypeOptions.map((value) => (
              <CheckboxItem
                key={value}
                checked={pending.connector_type.includes(value)}
                onToggle={() => toggleArrayValue("connector_type", value)}
                label={value}
              />
            ))}
          </CheckboxGrid>

          <SectionHeading>{FILTER_CURRENT_TYPE}</SectionHeading>
          <RadioGroup.Root
            value={pending.current_type}
            onValueChange={(details) =>
              setPending((p) => ({
                ...p,
                current_type: (details.value as PendingState["current_type"]) ?? "",
              }))
            }
          >
            <HStack gap={6}>
              <RadioRow value="AC" label="AC" />
              <RadioRow value="DC" label="DC" />
              <RadioRow value="BOTH" label="Both" />
            </HStack>
          </RadioGroup.Root>

          <SectionHeading>{FILTER_STATUS}</SectionHeading>
          <CheckboxGrid>
            {STATUS_OPTIONS.map((value) => (
              <CheckboxItem
                key={value}
                checked={pending.status.includes(value)}
                onToggle={() => toggleArrayValue("status", value)}
                label={value}
              />
            ))}
          </CheckboxGrid>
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

// --- section primitives ---------------------------------------------------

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

// ChakraLabel currently used only as a forward-compat seam. Keep the
// import bound so the polymorphic `<label>` helper remains available if
// a future task adds a labelled control here. (eslint-disable-next-line)
void ChakraLabel
// Stack is a peer import for future section expansion (mirrors the
// FleetDatabase FilterModal pattern). Keep imported for parity.
void Stack

// --- URL search-param codec -----------------------------------------------

/**
 * Canonical URL search-param key under which the encoded EV filter spec
 * lives. Single key (NOT per-dimension keys) keeps the parent route's
 * search-param surface clean since the EV dashboard is mounted inside
 * `/analytics` alongside an AI tab.
 */
export const EV_FILTER_SEARCH_PARAM = "evFilter"

/**
 * URL-key shape used by the codec. Mirrors TanStack Router's expected
 * record signature (string values only, optional keys). Module-private
 * at v1: the codec functions narrow to / from this shape internally.
 * Promote to `export` once an external consumer needs to type its own
 * router boundary (knip rule enforces the surface contract).
 */
interface EvFilterSearchParams {
  [EV_FILTER_SEARCH_PARAM]?: string
}

function isEmptySpec(spec: EvFilterSpec): boolean {
  return (
    (spec.operator?.in.length ?? 0) === 0 &&
    (spec.municipality?.in.length ?? 0) === 0 &&
    (spec.county?.in.length ?? 0) === 0 &&
    (spec.connector_type?.in.length ?? 0) === 0 &&
    spec.current_type === undefined &&
    (spec.status?.in.length ?? 0) === 0
  )
}

// `btoa` / `atob` are Web-platform globals (jsdom + browsers both
// implement them). Wrap the JSON in URL-safe base64 (no `+` `/` `=`) so
// the encoded string can land in a URL without further escaping.
function urlSafeEncode(s: string): string {
  const b64 = btoa(unescape(encodeURIComponent(s)))
  return b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "")
}

function urlSafeDecode(s: string): string {
  let b64 = s.replace(/-/g, "+").replace(/_/g, "/")
  const pad = b64.length % 4
  if (pad) b64 += "=".repeat(4 - pad)
  return decodeURIComponent(escape(atob(b64)))
}

/**
 * Encode an `EvFilterSpec` to the URL-search-param record shape. Empty
 * spec → empty record (NO `evFilter` key written).
 */
export function encodeEvFilterToSearchParams(spec: EvFilterSpec): EvFilterSearchParams {
  if (isEmptySpec(spec)) return {}
  const json = JSON.stringify(spec)
  return { [EV_FILTER_SEARCH_PARAM]: urlSafeEncode(json) }
}

/**
 * Decode a URL-search-param record to an `EvFilterSpec`. Missing /
 * malformed `evFilter` value yields an empty spec (defensive — the URL
 * is user-modifiable and downstream code should treat decoding failure
 * as "no filter").
 */
export function decodeEvFilterFromSearchParams(params: EvFilterSearchParams): EvFilterSpec {
  const raw = params[EV_FILTER_SEARCH_PARAM]
  if (raw === undefined || raw === "") return {}
  try {
    const json = urlSafeDecode(raw)
    const parsed = JSON.parse(json) as unknown
    if (parsed === null || typeof parsed !== "object") return {}
    // Defensive: re-narrow the parsed value into a fresh spec, dropping
    // any unexpected keys so a malicious URL can't smuggle arbitrary
    // properties into the spec shape.
    const obj = parsed as Record<string, unknown>
    const out: EvFilterSpec = {}
    if (
      obj.operator &&
      typeof obj.operator === "object" &&
      Array.isArray((obj.operator as { in?: unknown }).in)
    ) {
      out.operator = { in: ((obj.operator as { in: unknown[] }).in as string[]).slice() }
    }
    if (
      obj.municipality &&
      typeof obj.municipality === "object" &&
      Array.isArray((obj.municipality as { in?: unknown }).in)
    ) {
      out.municipality = {
        in: ((obj.municipality as { in: unknown[] }).in as string[]).slice(),
      }
    }
    if (
      obj.county &&
      typeof obj.county === "object" &&
      Array.isArray((obj.county as { in?: unknown }).in)
    ) {
      out.county = { in: ((obj.county as { in: unknown[] }).in as string[]).slice() }
    }
    if (
      obj.connector_type &&
      typeof obj.connector_type === "object" &&
      Array.isArray((obj.connector_type as { in?: unknown }).in)
    ) {
      out.connector_type = {
        in: ((obj.connector_type as { in: unknown[] }).in as string[]).slice(),
      }
    }
    if (
      obj.current_type &&
      typeof obj.current_type === "object" &&
      typeof (obj.current_type as { eq?: unknown }).eq === "string"
    ) {
      const eqValue = (obj.current_type as { eq: string }).eq
      if (eqValue === "AC" || eqValue === "DC") {
        out.current_type = { eq: eqValue }
      }
    }
    if (
      obj.status &&
      typeof obj.status === "object" &&
      Array.isArray((obj.status as { in?: unknown }).in)
    ) {
      out.status = { in: ((obj.status as { in: unknown[] }).in as string[]).slice() }
    }
    return out
  } catch {
    return {}
  }
}

/**
 * Reducer helper: return a NEW spec with `dimension` removed. Pure;
 * never mutates the input.
 */
export function removeEvFilterDimension(
  spec: EvFilterSpec,
  dimension: keyof EvFilterSpec,
): EvFilterSpec {
  const next = { ...spec }
  delete next[dimension]
  return next
}

/**
 * Convert the `EvFilterSpec` into the query shape consumed by
 * `evStationsQueryOptions`. Multi-value `in` filters expand into the
 * backend's repeated-key params; `eq` filters land as single-element
 * arrays.
 */
export function evFilterSpecToStationsQuery(spec: EvFilterSpec): {
  operator?: string[]
  municipality?: string[]
  county?: string[]
  connector_type?: string[]
  current_type?: string[]
  status?: string[]
} {
  const q: ReturnType<typeof evFilterSpecToStationsQuery> = {}
  if (spec.operator) q.operator = spec.operator.in.slice()
  if (spec.municipality) q.municipality = spec.municipality.in.slice()
  if (spec.county) q.county = spec.county.in.slice()
  if (spec.connector_type) q.connector_type = spec.connector_type.in.slice()
  if (spec.current_type) q.current_type = [spec.current_type.eq]
  if (spec.status) q.status = spec.status.in.slice()
  return q
}
