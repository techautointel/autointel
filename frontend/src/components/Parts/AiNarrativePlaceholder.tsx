// AI-narrative placeholder for the Phase-4 widget (REQ-12 acceptance).
//
// Phase 1 ships an empty card with the byte-exact copy "AI insights
// coming in Phase 4". Phase 4 will replace this with a Gemini-generated
// dashboard summary.

import { Card, Text, VStack } from "@chakra-ui/react"

export const AI_NARRATIVE_PLACEHOLDER_COPY = "AI insights coming in Phase 4"

export function AiNarrativePlaceholder() {
  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-ai-narrative-placeholder"
      role="region"
      aria-label="AI insights"
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          AI insights
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>
        <VStack align="stretch" gap={2}>
          <Text color="ui.text.secondary" fontSize="sm">
            {AI_NARRATIVE_PLACEHOLDER_COPY}
          </Text>
        </VStack>
      </Card.Body>
    </Card.Root>
  )
}
