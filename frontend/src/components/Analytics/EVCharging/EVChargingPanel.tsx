// T11: Minimal placeholder shell for the EV Charging tab. KPI tiles (T12),
// map (T13), stations table + FilterModal (T14), breakdown charts (T15),
// and the station detail drawer (T16) all land in follow-up tasks. The
// placeholder body keeps the tab rendering during the T11 refactor so the
// tabbed-route integration test (T17) has a valid surface to mount against.
import { Card, Text, VStack } from "@chakra-ui/react"

export function EVChargingPanel() {
  return (
    <VStack align="stretch" gap={8}>
      <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
        <Card.Body p={8}>
          <Text color="ui.text.primary">EV Charging dashboard</Text>
        </Card.Body>
      </Card.Root>
    </VStack>
  )
}
