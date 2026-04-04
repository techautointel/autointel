// REQ-5 + REQ-6 of AUTH-1.
//
// The right-hand slot now reflects the signed-in user instead of static "Data
// source" branding: `useAuth()` exposes the cached `/users/me` response and
// `useLogout({ navigate })` posts to `/api/v1/auth/logout`, removes the
// `['currentUser']` cache slot, and routes back to `/login`. The `navigate`
// callback is injected by `useLogout` (per `hooks/useAuth.ts` design) — we
// pull it from TanStack Router's `useNavigate()` here at the call site.
import { Button, Flex, HStack, Text } from "@chakra-ui/react"
import { useNavigate } from "@tanstack/react-router"

import { useAuth, useLogout } from "@/hooks/useAuth"

function Navbar() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const logout = useLogout({ navigate })

  return (
    <Flex
      as="header"
      display={{ base: "none", md: "flex" }}
      justify="space-between"
      position="sticky"
      color="ui.text.primary"
      align="center"
      w="100%"
      top={0}
      p={2}
      px={8}
      bg="transparent"
      borderBottom="1px solid"
      borderColor="ui.border"
      zIndex={10}
    >
      <Text fontSize="sm" color="ui.text.secondary">
        Lithuanian Vehicle Fleet Analytics
      </Text>
      <HStack gap={3}>
        {user?.email !== undefined ? (
          <Text fontSize="xs" color="ui.text.secondary">
            {user.email}
          </Text>
        ) : null}
        <Button
          size="xs"
          variant="ghost"
          onClick={() => logout.mutate()}
          disabled={logout.isPending}
        >
          Log out
        </Button>
      </HStack>
    </Flex>
  )
}

export default Navbar
