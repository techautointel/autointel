import { Box, chakra, Flex, Text, VStack } from "@chakra-ui/react"
import { Link, useRouterState } from "@tanstack/react-router"
import {
  FiActivity,
  FiBarChart2,
  FiClock,
  FiDatabase,
  FiGlobe,
  FiHome,
  FiMap,
  FiSettings,
  FiTruck,
  FiZap,
} from "react-icons/fi"

import { SIDEBAR_AI_LABEL } from "@/components/Chat/strings"
import { useOptionalChatContext } from "@/contexts/ChatContext"

interface NavItem {
  label: string
  icon: React.ElementType
  to: string
}

// Order matters: the visual layout of the sidebar mirrors this array.
// The "AI" row (T09) is intentionally NOT a member of this list — it's
// rendered as a sibling sub-block below the loop because:
//   - It does not navigate (no `to` route).
//   - Its active-state predicate is `isOpen` from `ChatContext`, not
//     `currentPath === item.to`.
// Inlining it as a special-case branch inside the iteration would couple
// two unrelated active-state predicates; the sibling-block model keeps
// each predicate scoped to its own JSX.
const navItems: NavItem[] = [
  { label: "Fleet Overview", icon: FiHome, to: "/" },
  { label: "Fleet Database", icon: FiDatabase, to: "/fleet/explore" },
  { label: "Fuel & Emissions", icon: FiActivity, to: "/fuel-emissions" },
  { label: "Brand & Model", icon: FiTruck, to: "/brand-model" },
  { label: "Regional Distribution", icon: FiMap, to: "/regional" },
  { label: "Age & Mileage", icon: FiClock, to: "/age-mileage" },
  { label: "Import Origins", icon: FiGlobe, to: "/import-origins" },
  { label: "Analytics", icon: FiBarChart2, to: "/analytics" },
  { label: "Settings", icon: FiSettings, to: "/settings" },
]

// Index of the "Settings" entry — the AI sibling row renders directly
// before it so the visual order is `… Analytics → AI → Settings`.
const SETTINGS_INDEX = navItems.findIndex((i) => i.to === "/settings")

// `chakra("button", ...)` factory for the AI nav row — gives us a real
// `<button type="button">` (so the test's `tagName !== "a"` assertion
// holds and the row participates in the keyboard-tab order) while keeping
// the same hover / focus-visible affordances as the other nav links. The
// per-instance `bg` / `color` / `fontWeight` (active-state) are passed as
// inline style props on the inner Flex, mirroring the link rows.
const AiSidebarButton = chakra("button", {
  base: {
    width: "100%",
    textAlign: "left",
    background: "transparent",
    border: "none",
    padding: 0,
    cursor: "pointer",
    _focusVisible: {
      outline: "2px solid",
      outlineColor: "ui.primary",
      outlineOffset: "2px",
    },
  },
})

const Sidebar = () => {
  const routerState = useRouterState()
  const currentPath = routerState.location.pathname
  // T09: the AI row toggles the chat drawer's `isOpen` state. We read the
  // context via the non-strict `useOptionalChatContext()` so the Sidebar
  // can render outside a `<ChatProvider>` — the strict variant would
  // throw and break every legacy synthetic-router integration test that
  // mounts `_layout` without the chat root. In production, `__root.tsx`
  // always mounts a provider; outside it (tests only), the AI button
  // falls back to a no-op `toggleDrawer` and `isOpen=false`.
  const chatCtx = useOptionalChatContext()
  const isChatDrawerOpen = chatCtx?.isOpen ?? false
  const toggleDrawer = chatCtx?.toggleDrawer ?? (() => {})

  return (
    <Box
      as="nav"
      aria-label="Primary"
      display={{ base: "none", md: "flex" }}
      flexDirection="column"
      position="sticky"
      top={0}
      w="260px"
      h="100vh"
      bg="ui.surface"
      borderRightWidth="1px"
      borderRightColor="ui.border"
      overflow="hidden"
    >
      <Flex flexDir="column" w="100%" p={6}>
        {/* Logo */}
        <Box py={4} borderBottom="1px solid" borderColor="ui.border" mb={6}>
          <img
            src="/logo.png"
            alt="AutoIntel.lt"
            style={{
              width: "100%",
              maxWidth: "360px",
              display: "block",
              margin: "0 auto",
            }}
          />
        </Box>

        {/* Navigation */}
        <VStack align="stretch" gap={1}>
          {navItems.map((item, idx) => {
            const isActive = currentPath === item.to
            const linkRow = (
              <Link key={item.to} to={item.to} style={{ textDecoration: "none" }}>
                <Flex
                  align="center"
                  gap={3}
                  px={4}
                  py={3}
                  borderRadius="lg"
                  bg={isActive ? "blue.50" : "transparent"}
                  color={isActive ? "ui.primary" : "ui.text.secondary"}
                  fontWeight={isActive ? "semibold" : "normal"}
                  _hover={{ bg: isActive ? "blue.50" : "gray.50" }}
                  transition="all 0.2s"
                >
                  <item.icon size={18} />
                  <Text fontSize="sm">{item.label}</Text>
                </Flex>
              </Link>
            )

            // Render the AI sibling row immediately before the Settings
            // entry so the visual order is `… Analytics → AI → Settings`.
            if (idx === SETTINGS_INDEX) {
              return (
                <Box key="__ai-and-settings__" display="contents">
                  <AiSidebarButton
                    type="button"
                    aria-label={SIDEBAR_AI_LABEL}
                    onClick={toggleDrawer}
                  >
                    <Flex
                      align="center"
                      gap={3}
                      px={4}
                      py={3}
                      borderRadius="lg"
                      bg={isChatDrawerOpen ? "blue.50" : "transparent"}
                      color={isChatDrawerOpen ? "ui.primary" : "ui.text.secondary"}
                      fontWeight={isChatDrawerOpen ? "semibold" : "normal"}
                      _hover={{ bg: isChatDrawerOpen ? "blue.50" : "gray.50" }}
                      transition="all 0.2s"
                    >
                      <Box as="span" data-icon="FiZap" display="inline-flex">
                        <FiZap size={18} />
                      </Box>
                      <Text fontSize="sm">{SIDEBAR_AI_LABEL}</Text>
                    </Flex>
                  </AiSidebarButton>
                  {linkRow}
                </Box>
              )
            }
            return linkRow
          })}
        </VStack>
      </Flex>
    </Box>
  )
}

export default Sidebar
