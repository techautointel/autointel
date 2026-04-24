import { Box, chakra, Flex, Text, VStack } from "@chakra-ui/react"
import { Link, useRouterState } from "@tanstack/react-router"
import {
  FiActivity,
  FiBarChart2,
  FiChevronRight,
  FiClock,
  FiDatabase,
  FiGlobe,
  FiHome,
  FiMap,
  FiSettings,
  FiTool,
  FiTruck,
} from "react-icons/fi"

import { SIDEBAR_AI_LABEL } from "@/components/Chat/strings"
import { useOptionalChatContext } from "@/contexts/ChatContext"

import { AiLettermark, SparkleGlyph } from "./AiButtonIcons"

interface NavItem {
  label: string
  icon: React.ElementType
  to: string
}

// Order matters: the visual layout of the sidebar mirrors this array.
// The "AI" row is intentionally NOT a member of this list — it lives in
// its own pinned-to-bottom sibling block below the navigation, with an
// AI-themed purple→pink gradient + a right-chevron affordance so it
// reads as "opens a side panel" rather than a sibling nav item.
const navItems: NavItem[] = [
  { label: "Fleet Overview", icon: FiHome, to: "/" },
  { label: "Fleet Database", icon: FiDatabase, to: "/fleet/explore" },
  { label: "Fuel & Emissions", icon: FiActivity, to: "/fuel-emissions" },
  { label: "Brand & Model", icon: FiTruck, to: "/brand-model" },
  { label: "Regional Distribution", icon: FiMap, to: "/regional" },
  { label: "Age & Mileage", icon: FiClock, to: "/age-mileage" },
  { label: "Import Origins", icon: FiGlobe, to: "/import-origins" },
  { label: "Analytics", icon: FiBarChart2, to: "/analytics" },
  { label: "Parts Forecast", icon: FiTool, to: "/parts-forecast" },
  { label: "Settings", icon: FiSettings, to: "/settings" },
]

// `chakra("button", ...)` factory for the AI hero button — gives us a
// real `<button type="button">` (so the test's `tagName !== "a"`
// assertion holds and the row participates in keyboard-tab order)
// while keeping a custom AI-themed gradient identity.
//
// Gradient palette is the de-facto "AI" convention used across modern
// developer tooling (v0, Cursor, Linear AI, etc.) — Chakra's default
// `purple.500` → `pink.500` reads as "AI" at a glance without needing
// a custom theme token. White foreground is mandatory for AA contrast
// against the saturated gradient.
const AiSidebarButton = chakra("button", {
  base: {
    width: "100%",
    textAlign: "left",
    border: "none",
    padding: 0,
    cursor: "pointer",
    borderRadius: "lg",
    background:
      "linear-gradient(135deg, var(--chakra-colors-purple-500) 0%, var(--chakra-colors-pink-500) 100%)",
    color: "white",
    boxShadow: "sm",
    transition: "all 0.2s",
    _hover: {
      background:
        "linear-gradient(135deg, var(--chakra-colors-purple-600) 0%, var(--chakra-colors-pink-600) 100%)",
      boxShadow: "md",
      transform: "translateY(-1px)",
    },
    _focusVisible: {
      outline: "2px solid",
      outlineColor: "purple.300",
      outlineOffset: "2px",
    },
  },
})

const Sidebar = () => {
  const routerState = useRouterState()
  const currentPath = routerState.location.pathname
  // The AI row toggles the chat drawer's `isOpen` state. We read the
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
      <Flex flexDir="column" w="100%" h="100%" px={4} py={4}>
        {/* Logo — compacted: max-width halved (360→200) and chrome
            tightened (`py={2}`, `mb={3}`) so the 9 nav items + the
            AI hero button fit a 720px viewport without scroll. */}
        <Box py={2} borderBottom="1px solid" borderColor="ui.border" mb={3}>
          <img
            src="/logo.png"
            alt="AutoIntel.lt"
            style={{
              width: "100%",
              maxWidth: "200px",
              display: "block",
              margin: "0 auto",
            }}
          />
        </Box>

        {/* Main navigation — `py={2}` per row (was 3) shaves ~9px
            per item × 9 items = 81px reclaim, freeing room for the
            pinned AI button at the bottom. */}
        <VStack align="stretch" gap={0.5}>
          {navItems.map((item) => {
            const isActive = currentPath === item.to
            return (
              <Link key={item.to} to={item.to} style={{ textDecoration: "none" }}>
                <Flex
                  align="center"
                  gap={3}
                  px={3}
                  py={2}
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
          })}
        </VStack>

        {/* `mt="auto"` pushes the AI button to the bottom of the
            sidebar regardless of the nav-list height. The dashed
            divider above it visually separates the hero affordance
            from the main menu. The `<FiChevronRight>` glyph hints
            that clicking opens a side panel (the chat drawer slides
            in from the right). */}
        <Box mt="auto" pt={3}>
          <Box borderTop="1px dashed" borderColor="ui.border" mb={3} />
          <AiSidebarButton
            type="button"
            aria-label={SIDEBAR_AI_LABEL}
            aria-pressed={isChatDrawerOpen}
            onClick={toggleDrawer}
            data-active={isChatDrawerOpen ? "true" : undefined}
            css={{
              "&[data-active='true']": {
                boxShadow: "0 0 0 3px var(--chakra-colors-purple-200)",
              },
            }}
          >
            <Flex align="center" gap={3} px={4} py={4}>
              <Box as="span" data-icon="AnalyticSparkle" display="inline-flex">
                <SparkleGlyph size={20} />
              </Box>
              <Text fontSize="sm" fontWeight="semibold" letterSpacing="wide">
                {SIDEBAR_AI_LABEL}
              </Text>
              <Box as="span" data-icon="AiLettermark" display="inline-flex" aria-hidden="true">
                <AiLettermark size={22} />
              </Box>
              <Box
                as="span"
                data-icon="FiChevronRight"
                display="inline-flex"
                ml="auto"
                aria-hidden="true"
              >
                <FiChevronRight size={18} />
              </Box>
            </Flex>
          </AiSidebarButton>
        </Box>
      </Flex>
    </Box>
  )
}

export default Sidebar
