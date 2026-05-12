// T11 + T12: EV Charging dashboard shell.
//
// T11 stubbed the panel as a single placeholder card. T12 wires the KPI
// tile row at the top of the panel via `useQuery(evStatsSummaryQueryOptions())`.
// Map (T13), stations table + FilterModal (T14), breakdown charts (T15),
// and the station detail drawer (T16) all land in follow-up tasks.
//
// Loading / error handling is intentionally minimal in this task — the
// integration test (T17) and design review (Tdesign-1) will pin the final
// shell. While the summary query is pending we render nothing for the KPI
// row so the rest of the panel can mount without flicker.

import { useQuery } from "@tanstack/react-query"
import { Card, Text, VStack } from "@chakra-ui/react"

import { evStatsSummaryQueryOptions } from "@/lib/evCharging"

import { EvKpiTiles } from "./EvKpiTiles"

export function EVChargingPanel() {
  const { data: summary } = useQuery(evStatsSummaryQueryOptions())

  return (
    <VStack align="stretch" gap={8}>
      {summary ? <EvKpiTiles data={summary} /> : null}
      <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
        <Card.Body p={8}>
          <Text color="ui.text.primary">EV Charging dashboard</Text>
        </Card.Body>
      </Card.Root>
    </VStack>
  )
}
