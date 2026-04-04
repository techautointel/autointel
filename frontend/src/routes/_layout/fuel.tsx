import { Box, Card, Container, Text, VStack } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

export const Route = createFileRoute("/_layout/fuel")({
  component: FuelPage,
})

function FuelPage() {
  return (
    <Container maxW="full" p={0}>
      <VStack align="stretch" gap={8}>
        <Box>
          <Text fontSize="3xl" fontWeight="bold" color="ui.text.primary" mb={2}>
            Fuel & Emissions
          </Text>
          <Text fontSize="lg" color="ui.text.secondary">
            Fleet composition by powertrain and environmental impact
          </Text>
        </Box>

        <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
          <Card.Body p={8}>
            <Text color="ui.text.muted">
              Fuel type distribution, EV/hybrid trends, emission standards — coming soon.
            </Text>
          </Card.Body>
        </Card.Root>
      </VStack>
    </Container>
  )
}
