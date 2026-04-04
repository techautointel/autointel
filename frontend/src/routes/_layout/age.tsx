import { Box, Card, Container, Text, VStack } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

export const Route = createFileRoute("/_layout/age")({
  component: AgePage,
})

function AgePage() {
  return (
    <Container maxW="full" p={0}>
      <VStack align="stretch" gap={8}>
        <Box>
          <Text fontSize="3xl" fontWeight="bold" color="ui.text.primary" mb={2}>
            Age & Mileage
          </Text>
          <Text fontSize="lg" color="ui.text.secondary">
            Vehicle age distribution and wear analysis — foundation for parts demand
          </Text>
        </Box>

        <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
          <Card.Body p={8}>
            <Text color="ui.text.muted">
              Age histogram, mileage distribution, age x mileage heatmap — coming soon.
            </Text>
          </Card.Body>
        </Card.Root>
      </VStack>
    </Container>
  )
}
