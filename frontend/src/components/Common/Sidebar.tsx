import { Box, Flex, Text, VStack } from "@chakra-ui/react"
import { Link, useRouterState } from "@tanstack/react-router"
import {
  FiActivity,
  FiBarChart2,
  FiDatabase,
  FiGlobe,
  FiHome,
  FiMap,
  FiSettings,
  FiTruck,
  FiClock,
} from "react-icons/fi"

interface NavItem {
  label: string
  icon: React.ElementType
  to: string
}

const navItems: NavItem[] = [
  { label: "Fleet Overview", icon: FiHome, to: "/" },
  { label: "Fleet Database", icon: FiDatabase, to: "/fleet/explore" },
  { label: "Fuel & Emissions", icon: FiActivity, to: "/fuel-emissions" },
  { label: "Brand & Model", icon: FiTruck, to: "/brand-model" },
  { label: "Regional Distribution", icon: FiMap, to: "/regional" },
  { label: "Age & Mileage", icon: FiClock, to: "/age-mileage" },
  { label: "Import Origins", icon: FiGlobe, to: "/origins" },
  // dashboard-import-origins T15 — new dashboard entry pointing at the
  // /import-origins route shipped by T14. Placed beneath the legacy
  // placeholder row to keep both in the same dashboard group.
  { label: "Import Origins", icon: FiGlobe, to: "/import-origins" },
  { label: "Analytics", icon: FiBarChart2, to: "/analytics" },
  { label: "Settings", icon: FiSettings, to: "/settings" },
]

const Sidebar = () => {
  const routerState = useRouterState()
  const currentPath = routerState.location.pathname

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
          {navItems.map((item) => {
            const isActive = currentPath === item.to
            return (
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
          })}
        </VStack>
      </Flex>
    </Box>
  )
}

export default Sidebar
