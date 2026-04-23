// `<UnknownToggle>` — shared toggle for opt-in inclusion of anonymized
// (Nuasmeninta) rows on dashboards (polish-brand-model T01-T02).
//
// Owned by `polish-brand-model` per its design.md § "Cross-spec
// coordination". Sibling `polish-fuel-emissions` is the second consumer
// and imports from this exact path. The contract:
//   - `label: string` — visible label rendered to the right of the
//     switch. Brand & Model passes "Show anonymized records".
//   - `checked: boolean` — controlled state. Parent owns URL persistence.
//   - `onChange: (next: boolean) => void` — fired on user toggle.
//   - `helpText?: string` — optional hint below the toggle in
//     `ui.text.secondary`.
//
// Theme-token-only: checked color = `ui.primary`. No hex literals. No
// internal state — controlled component; URL is the source of truth.

import { Switch, Text, VStack } from "@chakra-ui/react"

export interface UnknownToggleProps {
  /** Visible label rendered to the right of the switch — byte-exact. */
  label: string
  /** Current toggle state — controlled by parent (URL is source of truth). */
  checked: boolean
  /** Fired on user change; parent persists to URL via its own hook. */
  onChange: (next: boolean) => void
  /** Optional helper text rendered below the toggle in `ui.text.secondary`. */
  helpText?: string
}

export function UnknownToggle(props: UnknownToggleProps) {
  const { label, checked, onChange, helpText } = props

  return (
    <VStack align="flex-start" gap={1}>
      <Switch.Root
        checked={checked}
        onCheckedChange={(details) => onChange(details.checked)}
        colorPalette="blue"
      >
        <Switch.HiddenInput aria-label={label} />
        <Switch.Control>
          <Switch.Thumb />
        </Switch.Control>
        <Switch.Label color="ui.text.primary">{label}</Switch.Label>
      </Switch.Root>
      {helpText !== undefined && (
        <Text fontSize="sm" color="ui.text.secondary">
          {helpText}
        </Text>
      )}
    </VStack>
  )
}
