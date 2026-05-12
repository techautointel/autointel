import { Container, Tabs } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

import { AnalyticsAIPanel } from "@/components/Analytics/AnalyticsAIPanel"
import { EVChargingPanel } from "@/components/Analytics/EVCharging/EVChargingPanel"
import { TAB_LABEL_AI, TAB_LABEL_EV_CHARGING } from "@/components/Analytics/EVCharging/strings"

export const Route = createFileRoute("/_layout/analytics")({
  component: AnalyticsPage,
})

function AnalyticsPage() {
  // REQ-10: 2-tab layout. Default landing tab is "AI" so any pre-refactor
  // bookmark lands on the unchanged AI content. Selected-tab persistence via
  // URL search param is OPTIONAL per REQ-10 and is deferred to a later task.
  return (
    <Container maxW="full" p={0}>
      <Tabs.Root defaultValue="ai" variant="line">
        <Tabs.List>
          <Tabs.Trigger value="ai">{TAB_LABEL_AI}</Tabs.Trigger>
          <Tabs.Trigger value="ev">{TAB_LABEL_EV_CHARGING}</Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="ai" pt={6}>
          <AnalyticsAIPanel />
        </Tabs.Content>
        <Tabs.Content value="ev" pt={6}>
          <EVChargingPanel />
        </Tabs.Content>
      </Tabs.Root>
    </Container>
  )
}
