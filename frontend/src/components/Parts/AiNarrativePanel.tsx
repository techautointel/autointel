// Phase 4 (ai-1-parts-demand-narrative) — AI narrative panel.
//
// Replaces the Phase-1 `AiNarrativePlaceholder`. Consumes
// `GET /api/v1/parts/narrative` via `partsNarrativeQueryOptions` and
// renders the 3-paragraph response (top demand / anomalies /
// recommendations) plus a subtle "cached" indicator + last-generated
// timestamp.
//
// Failure modes (REQ-7): a 503 from the backend surfaces as a typed
// `PartsNarrativeUnavailableError` from the query layer; we render the
// byte-exact friendly-fallback copy in that case so the rest of the
// dashboard remains operational.

import { Badge, Card, HStack, Spinner, Text, VStack } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"

import {
  partsNarrativeQueryOptions,
  PartsEmptyError,
  PartsNarrativeUnavailableError,
} from "@/lib/parts"

// Frozen UI strings — match the panel's tests verbatim.
const AI_NARRATIVE_PANEL_TITLE = "AI insights"
export const AI_NARRATIVE_TOP_DEMAND_HEADING = "Top demand areas"
export const AI_NARRATIVE_ANOMALIES_HEADING = "Anomalies"
export const AI_NARRATIVE_RECOMMENDATIONS_HEADING = "Recommendations"
export const AI_NARRATIVE_UNAVAILABLE_COPY =
  "AI narrative temporarily unavailable, dashboard data is still accurate"
const AI_NARRATIVE_LOADING_LABEL = "Loading AI insights"
const AI_NARRATIVE_CACHED_BADGE = "Cached"
export const AI_NARRATIVE_FRESH_BADGE = "Fresh"

interface AiNarrativePanelProps {
  /** Snapshot date pinning the narrative; undefined → backend uses the latest. */
  snapshotDate?: string
}

const generatedAtFormatter = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
})

function formatGeneratedAt(iso: string): string {
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return iso
  return generatedAtFormatter.format(parsed)
}

export function AiNarrativePanel({ snapshotDate }: AiNarrativePanelProps) {
  const query = useQuery(partsNarrativeQueryOptions(snapshotDate))

  const body = (() => {
    // Friendly-fallback for the 503 narrative-unavailable path. Frozen
    // copy matches the backend body byte-for-byte (REQ-7 + REQ-8).
    if (query.isError && query.error instanceof PartsNarrativeUnavailableError) {
      return (
        <Text color="ui.text.secondary" fontSize="sm" data-testid="ai-narrative-unavailable">
          {AI_NARRATIVE_UNAVAILABLE_COPY}
        </Text>
      )
    }

    // 404 (no snapshot yet) — share the parts-empty path; keep the panel
    // muted so the dashboard's primary empty-state copy is still
    // authoritative.
    if (query.isError && query.error instanceof PartsEmptyError) {
      return null
    }

    // Other errors — degrade gracefully too. We never surface the raw
    // network error in the narrative panel because the rest of the
    // dashboard will already be showing its own error UI.
    if (query.isError) {
      return (
        <Text color="ui.text.secondary" fontSize="sm">
          {AI_NARRATIVE_UNAVAILABLE_COPY}
        </Text>
      )
    }

    if (query.isPending) {
      return (
        <HStack gap={2}>
          <Spinner size="sm" aria-label={AI_NARRATIVE_LOADING_LABEL} />
          <Text color="ui.text.secondary" fontSize="sm">
            {AI_NARRATIVE_LOADING_LABEL}
          </Text>
        </HStack>
      )
    }

    const data = query.data
    if (data === undefined) {
      return null
    }

    return (
      <VStack align="stretch" gap={4}>
        <NarrativeSection
          heading={AI_NARRATIVE_TOP_DEMAND_HEADING}
          paragraph={data.top_demand_paragraph}
          testId="ai-narrative-top-demand"
        />
        <NarrativeSection
          heading={AI_NARRATIVE_ANOMALIES_HEADING}
          paragraph={data.anomalies_paragraph}
          testId="ai-narrative-anomalies"
        />
        <NarrativeSection
          heading={AI_NARRATIVE_RECOMMENDATIONS_HEADING}
          paragraph={data.recommendations_paragraph}
          testId="ai-narrative-recommendations"
        />
        <HStack gap={2} fontSize="xs" color="ui.text.secondary">
          <Badge
            variant="outline"
            colorPalette={data.cache_hit ? "gray" : "green"}
            data-testid="ai-narrative-cache-badge"
          >
            {data.cache_hit ? AI_NARRATIVE_CACHED_BADGE : AI_NARRATIVE_FRESH_BADGE}
          </Badge>
          <Text data-testid="ai-narrative-generated-at">
            Generated {formatGeneratedAt(data.generated_at)}
          </Text>
        </HStack>
      </VStack>
    )
  })()

  if (body === null) return null

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-ai-narrative"
      role="region"
      aria-label={AI_NARRATIVE_PANEL_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {AI_NARRATIVE_PANEL_TITLE}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4}>{body}</Card.Body>
    </Card.Root>
  )
}

interface NarrativeSectionProps {
  heading: string
  paragraph: string
  testId: string
}

function NarrativeSection({ heading, paragraph, testId }: NarrativeSectionProps) {
  return (
    <VStack align="stretch" gap={1} data-testid={testId}>
      <Text fontSize="sm" fontWeight="semibold" color="ui.text.primary">
        {heading}
      </Text>
      <Text fontSize="sm" color="ui.text.primary" lineHeight="tall">
        {paragraph}
      </Text>
    </VStack>
  )
}
