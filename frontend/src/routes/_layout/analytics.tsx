import { Box, Card, Container, Text, VStack } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

export const Route = createFileRoute("/_layout/analytics")({
  component: AnalyticsPage,
})

function AnalyticsPage() {
  return (
    <Container maxW="full" p={0}>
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
    </Container>
  )
}
