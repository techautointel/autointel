import { Container, Heading, Spinner, Text, VStack } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

import { settingsQueryOptions } from "@/lib/settings"

// Settings placeholder page (REQ-7). The heading + literal paragraph below
// are spec-frozen — REQ-7 acceptance and the T10 integration test assert the
// exact strings. Do not rephrase or add fabricated sub-sections (no
// "Profile" / "Notifications" / "Display" headings — those would imply
// settings that do not yet exist; see Non-goals in spec.md).
//
// REQ-8 (unauth -> /login redirect) is handled by the parent `_layout.tsx`
// guard from auth-1-frontend-login; this route deliberately ships no
// auth-guard code of its own.
export const Route = createFileRoute("/_layout/settings")({
  component: SettingsPage,
})

export function SettingsPage() {
  const query = useQuery(settingsQueryOptions())

  return (
    <Container maxW="full" p={0}>
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          Settings
        </Heading>
        {query.isLoading ? (
          <Spinner aria-label="Loading settings" />
        ) : (
          <Text color="ui.text.secondary">Settings will appear here as features are added.</Text>
        )}
      </VStack>
    </Container>
  )
}
