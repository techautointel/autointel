import { Box, Card, Container, Text, VStack } from "@chakra-ui/react"
import { createFileRoute } from "@tanstack/react-router"

export const Route = createFileRoute("/_layout/brands")({
  component: BrandsPage,
})

function BrandsPage() {
  return (
    <Container maxW="full" p={0}>
      <VStack align="stretch" gap={8}>
        <Box>
          <Text fontSize="3xl" fontWeight="bold" color="ui.text.primary" mb={2}>
            Brands & Models
          </Text>
          <Text fontSize="lg" color="ui.text.secondary">
            Analyze vehicle registrations by brand and model
          </Text>
        </Box>

        <Card.Root bg="ui.surface" borderWidth="1px" borderColor="ui.border" borderRadius="card">
          <Card.Body p={8}>
            <Text color="ui.text.muted">
              Brand/model filter and analysis dashboard — coming soon. Will support queries like
              "How many BMW 3 series, year 2015-2020, are registered?"
            </Text>
          </Card.Body>
        </Card.Root>
      </VStack>
    </Container>
  )
}
