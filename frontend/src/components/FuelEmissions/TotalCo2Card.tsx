// TotalCo2Card — indicator card for the Fuel & Emissions dashboard
// (REQ-6 / widget #1). Renders the per-km CO₂ proxy for the active fleet
// alongside a frozen disclaimer that explicitly disclaims this is NOT
// actual emitted CO₂ (we have no annual mileage data).
//
// Frozen UI strings live as module-level `const`s exported by name so
// `TotalCo2Card.test.tsx` (and the route-level integration test in T11)
// can assert byte-exact parity. Drift impossible without changing the
// `const`, which fails the unit test.
//
// NOT a Recharts chart — `Stat`-style figure layout inside `Card.Root`,
// using only theme tokens (no hex literals). Per CLAUDE.md hard rules:
// numeric values use `Intl.NumberFormat("en-US")` + `tabular-nums`;
// `ui.text.muted` is reserved for decorative non-text use, so the
// disclaimer + coverage subtext stay on `ui.text.secondary` (still AA-
// contrast on the white surface).

import { Box, Card, Heading, Text } from "@chakra-ui/react"

import type { StatsCo2Total } from "@/lib/dashboard"

// -- Implementation primitives ------------------------------------------

const numberFormatter = new Intl.NumberFormat("en-US")

// -- Frozen UI strings (byte-exact per spec — do NOT edit without an ADR) --

export const TITLE = "Total fleet CO₂ proxy"

export const DISCLAIMER =
  "Per-km proxy only — sum of catalogue CO₂ across active vehicles. Not actual emitted CO₂; we do not have annual mileage data."

export const COVERAGE_FMT = (covered: number, active: number): string =>
  `Based on ${numberFormatter.format(covered)} of ${numberFormatter.format(active)} active vehicles with catalogue CO₂.`

interface TotalCo2CardProps {
  data: StatsCo2Total
}

export function TotalCo2Card({ data }: TotalCo2CardProps) {
  const valueText = `${data.total_co2_tonnes_per_km.toFixed(2)} t/km`

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="card-total-co2"
      role="region"
      aria-label={TITLE}
    >
      <Card.Body p={6}>
        <Heading as="h2" fontSize="md" color="ui.text.primary" mb={2}>
          {TITLE}
        </Heading>
        <Box
          fontSize="3xl"
          fontWeight="semibold"
          color="ui.text.primary"
          style={{ fontVariantNumeric: "tabular-nums" }}
          mb={3}
        >
          {valueText}
        </Box>
        <Text color="ui.text.secondary" fontSize="sm" mb={2}>
          {DISCLAIMER}
        </Text>
        <Text
          color="ui.text.secondary"
          fontSize="sm"
          style={{ fontVariantNumeric: "tabular-nums" }}
        >
          {COVERAGE_FMT(data.covered_vehicle_count, data.active_vehicle_count)}
        </Text>
      </Card.Body>
    </Card.Root>
  )
}
