// AI-1 Phase 5: chat-shortcut button on the parts-forecast dashboard.
// Opens the existing ChatDrawer (mounted at the route root) with a
// prefilled question. Reuses ai-fleet-chat plumbing — no new endpoints,
// no new model. Enabled only when a snapshot is loaded.

import { Button, Icon } from "@chakra-ui/react"
import { FiMessageCircle } from "react-icons/fi"

import { useOptionalChatContext } from "@/contexts/ChatContext"

const DEFAULT_PROMPT =
  "Looking at the parts forecast dashboard, which parts will see the highest demand in the next 6 months? Highlight any regional anomalies or unusual brand-level concentrations a parts wholesaler should know about."

interface AskAiButtonProps {
  /** Optional override for the prefilled prompt. */
  prompt?: string
  /** Optional snapshot date to mention; appended to the default prompt. */
  snapshotDate?: string
}

export function AskAiButton({ prompt, snapshotDate }: AskAiButtonProps) {
  const chat = useOptionalChatContext()

  const handleClick = async () => {
    if (!chat) return
    chat.openDrawer()
    const text =
      prompt ?? (snapshotDate ? `${DEFAULT_PROMPT} (snapshot: ${snapshotDate})` : DEFAULT_PROMPT)
    if (!chat.isStreaming) {
      await chat.sendMessage(text)
    }
  }

  return (
    <Button
      onClick={handleClick}
      variant="outline"
      size="sm"
      colorPalette="blue"
      data-testid="parts-ask-ai-button"
      aria-label="Ask AI about parts forecast"
    >
      <Icon as={FiMessageCircle} mr={2} />
      Ask AI about this forecast
    </Button>
  )
}
