// T11: AI panel content lifted VERBATIM from
// `frontend/src/routes/_layout/analytics.tsx` (pre-refactor). No copy edits,
// no token changes, no Chakra-version drift — per spec REQ-10 acceptance
// "lifted verbatim into the AI tab panel". The byte-exact regression in
// `AnalyticsAIPanel.test.tsx` pins this.
import { Box, Card, Text, VStack } from "@chakra-ui/react"

export function AnalyticsAIPanel() {
  return (
    <VStack align="stretch" gap={8}>
      <Box>
        <Text fontSize="3xl" fontWeight="bold" color="ui.text.primary" mb={2}>
          AI Analytics
        </Text>
        <Text fontSize="lg" color="ui.text.secondary">
          AI-driven insights, parts demand estimation, and recommendations
        </Text>
      </Box>

      <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
        <Card.Body p={8}>
          <Text color="ui.text.muted">
            Parts demand estimation, market insights, stocking recommendations — coming soon.
          </Text>
        </Card.Body>
      </Card.Root>
    </VStack>
  )
}
