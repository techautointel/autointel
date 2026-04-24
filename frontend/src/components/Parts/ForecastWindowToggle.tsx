// 3/6/12-month forecast-window toggle (REQ-13).
//
// Phase 1: all three buckets render identical values (the SQL sets
// ``projected_3mo == projected_6mo == projected_12mo == eligible_now``).
// The toggle still functions — Phase 3 will populate distinct
// projection values and the toggle will start to differentiate.

import { Box, Button, HStack, Text } from "@chakra-ui/react"

import type { ForecastWindow } from "./Top15PartsBarChart"

export const TOGGLE_LABEL_3MO = "3 months"
export const TOGGLE_LABEL_6MO = "6 months"
export const TOGGLE_LABEL_12MO = "12 months"

interface ForecastWindowToggleProps {
  value: ForecastWindow
  onChange: (next: ForecastWindow) => void
}

interface Option {
  key: ForecastWindow
  label: string
  testId: string
}

const OPTIONS: Option[] = [
  { key: "3mo", label: TOGGLE_LABEL_3MO, testId: "forecast-window-3mo" },
  { key: "6mo", label: TOGGLE_LABEL_6MO, testId: "forecast-window-6mo" },
  { key: "12mo", label: TOGGLE_LABEL_12MO, testId: "forecast-window-12mo" },
]

export function ForecastWindowToggle({ value, onChange }: ForecastWindowToggleProps) {
  return (
    <Box data-testid="forecast-window-toggle">
      <Text fontSize="xs" color="ui.text.secondary" mb={2}>
        Forecast window
      </Text>
      <HStack gap={2} role="tablist" aria-label="Forecast window">
        {OPTIONS.map((opt) => {
          const isSelected = opt.key === value
          return (
            <Button
              key={opt.key}
              role="tab"
              aria-selected={isSelected}
              data-testid={opt.testId}
              size="sm"
              variant={isSelected ? "solid" : "outline"}
              colorPalette={isSelected ? "blue" : "gray"}
              onClick={() => onChange(opt.key)}
            >
              {opt.label}
            </Button>
          )
        })}
      </HStack>
    </Box>
  )
}
