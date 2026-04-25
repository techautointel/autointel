// AI-1 Phase 5 admin review — low-confidence service-schedule entries.
// Read-only table sourced from `/api/v1/parts/admin/low-confidence-schedules`.
// Editing happens via Phase 5 follow-up; for v1 we surface the review queue
// so admins can spot-check Gemini-derived entries flagged with
// `source_confidence='low'`.

import { Box, Heading, Spinner, Table, Text, VStack } from "@chakra-ui/react"
import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

import { lowConfidenceSchedulesQueryOptions } from "@/lib/parts"

export const PARTS_ADMIN_HEADER = "Parts schedule — low-confidence review"
export const PARTS_ADMIN_LOADING_LABEL = "Loading low-confidence schedule entries"
export const PARTS_ADMIN_ERROR_COPY = "Failed to load low-confidence schedule entries."
export const PARTS_ADMIN_EMPTY_COPY =
  "No low-confidence service-schedule entries — all entries are either manually curated or Gemini-converged at high/medium confidence."

export const Route = createFileRoute("/_layout/parts-admin")({
  component: PartsAdminPage,
})

function PartsAdminPage() {
  const query = useQuery(lowConfidenceSchedulesQueryOptions())

  if (query.isPending) {
    return <Spinner aria-label={PARTS_ADMIN_LOADING_LABEL} />
  }
  if (query.isError) {
    return (
      <Text color="ui.error" data-testid="parts-admin-error">
        {PARTS_ADMIN_ERROR_COPY}
      </Text>
    )
  }

  const items = query.data?.items ?? []

  return (
    <Box maxW="7xl" mx="auto" px={6} py={6}>
      <VStack align="stretch" gap={6}>
        <Heading as="h1" size="2xl" color="ui.text.primary">
          {PARTS_ADMIN_HEADER}
        </Heading>
        <Text color="ui.text.secondary">
          {items.length} entries flagged. Review and override via the CLI:{" "}
          <code>parts schedule-override</code>.
        </Text>
        {items.length === 0 ? (
          <Text color="ui.text.secondary" data-testid="parts-admin-empty">
            {PARTS_ADMIN_EMPTY_COPY}
          </Text>
        ) : (
          <Table.Root size="sm" variant="line" data-testid="parts-admin-table">
            <Table.Header>
              <Table.Row>
                <Table.ColumnHeader>Brand</Table.ColumnHeader>
                <Table.ColumnHeader>Model</Table.ColumnHeader>
                <Table.ColumnHeader>Year band</Table.ColumnHeader>
                <Table.ColumnHeader>Part</Table.ColumnHeader>
                <Table.ColumnHeader textAlign="end">Interval (km)</Table.ColumnHeader>
                <Table.ColumnHeader textAlign="end">Interval (years)</Table.ColumnHeader>
                <Table.ColumnHeader>Source</Table.ColumnHeader>
                <Table.ColumnHeader>Confidence</Table.ColumnHeader>
              </Table.Row>
            </Table.Header>
            <Table.Body>
              {items.map((row, idx) => (
                <Table.Row
                  key={`${row.marke}-${row.komercinis_pav}-${row.year_band_start}-${row.part_code}-${idx}`}
                >
                  <Table.Cell>{row.marke}</Table.Cell>
                  <Table.Cell>{row.komercinis_pav}</Table.Cell>
                  <Table.Cell>
                    {row.year_band_start}–{row.year_band_end}
                  </Table.Cell>
                  <Table.Cell>{row.part_name_en}</Table.Cell>
                  <Table.Cell textAlign="end" style={{ fontVariantNumeric: "tabular-nums" }}>
                    {row.interval_km ?? "—"}
                  </Table.Cell>
                  <Table.Cell textAlign="end" style={{ fontVariantNumeric: "tabular-nums" }}>
                    {row.interval_years ?? "—"}
                  </Table.Cell>
                  <Table.Cell>{row.source}</Table.Cell>
                  <Table.Cell>{row.source_confidence}</Table.Cell>
                </Table.Row>
              ))}
            </Table.Body>
          </Table.Root>
        )}
      </VStack>
    </Box>
  )
}
