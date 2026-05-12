import { Box, Container, Heading, Tabs } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

import { AnalyticsAIPanel } from "@/components/Analytics/AnalyticsAIPanel"
import { EVChargingPanel } from "@/components/Analytics/EVCharging/EVChargingPanel"
import { TAB_LABEL_AI, TAB_LABEL_EV_CHARGING } from "@/components/Analytics/EVCharging/strings"

export const Route = createFileRoute("/_layout/analytics")({
  component: AnalyticsPage,
})

// Tdesign-1 Fix 6 — visually-hidden style for the off-screen <h1>. Chakra
// v3 does not ship a typed `srOnly` prop on `<Heading>`, so we collapse
// the heading into the standard clip rectangle so screen readers still
// announce "Analytics" while the visual layout stays unchanged.
const SR_ONLY_STYLE = {
  position: "absolute" as const,
  width: "1px",
  height: "1px",
  padding: 0,
  margin: "-1px",
  overflow: "hidden",
  clip: "rect(0, 0, 0, 0)",
  whiteSpace: "nowrap" as const,
  border: 0,
}

function AnalyticsPage() {
  // REQ-10: 2-tab layout. Default landing tab is "AI" so any pre-refactor
  // bookmark lands on the unchanged AI content. Selected-tab persistence via
  // URL search param is OPTIONAL per REQ-10 and is deferred to a later task.
  //
  // Tdesign-1 Fix 6 — wrap the tabs in a `<main>` landmark + add a
  // visually-hidden `<h1>` so axe-core's `landmark-one-main`,
  // `page-has-heading-one`, and `region` violations clear. The visible
  // layout is unchanged.
  return (
    <Container maxW="full" p={0}>
      <Box as="main">
        <Heading as="h1" style={SR_ONLY_STYLE}>
          Analytics
        </Heading>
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
      </Box>
    </Container>
  )
}
