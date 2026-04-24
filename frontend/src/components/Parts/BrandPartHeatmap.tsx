// Top-15 parts × top-10 brands heatmap matrix (REQ-12 widget #4).
//
// 5-bucket tier-intensity scale using `system.token.var("colors.ui.primary")`
// + opacity. No hex literals. Card.Root + cursor="default".

import { Box, Card, Grid, Text } from "@chakra-ui/react"

import type { DemandRow } from "@/lib/parts"
import { system } from "@/theme"

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const numberFormatter = new Intl.NumberFormat("en-US")

export const BRAND_PART_HEATMAP_TITLE = "Demand by brand × part"

interface BrandPartHeatmapProps {
  rows: DemandRow[]
}

interface CellKey {
  brand: string
  part_id: number
  part_name: string
  count: number
}

function aggregate(rows: DemandRow[]): {
  brands: string[]
  parts: { id: number; name: string }[]
  cells: Map<string, number>
} {
  const cells = new Map<string, number>()
  const brandTotals = new Map<string, number>()
  const partTotals = new Map<number, { name: string; total: number }>()

  for (const row of rows) {
    const key = `${row.marke}::${row.part_id}`
    cells.set(key, (cells.get(key) ?? 0) + row.eligible_now)
    brandTotals.set(row.marke, (brandTotals.get(row.marke) ?? 0) + row.eligible_now)
    const existing = partTotals.get(row.part_id)
    partTotals.set(row.part_id, {
      name: row.name_en,
      total: (existing?.total ?? 0) + row.eligible_now,
    })
  }

  const brands = Array.from(brandTotals.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 10)
    .map(([b]) => b)
  const parts = Array.from(partTotals.entries())
    .sort((a, b) => b[1].total - a[1].total)
    .slice(0, 15)
    .map(([id, v]) => ({ id, name: v.name }))

  return { brands, parts, cells }
}

function bucketOpacity(value: number, max: number): number {
  if (max <= 0 || value === 0) return 0.06
  const ratio = value / max
  if (ratio < 0.2) return 0.2
  if (ratio < 0.4) return 0.4
  if (ratio < 0.6) return 0.6
  if (ratio < 0.8) return 0.8
  return 1.0
}

export function BrandPartHeatmap({ rows }: BrandPartHeatmapProps) {
  const { brands, parts, cells } = aggregate(rows)
  const allValues: number[] = []
  for (const v of cells.values()) allValues.push(v)
  const max = allValues.reduce((acc, v) => (v > acc ? v : acc), 0)

  return (
    <Card.Root
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      cursor="default"
      data-testid="widget-brand-part-heatmap"
      role="region"
      aria-label={BRAND_PART_HEATMAP_TITLE}
    >
      <Card.Header>
        <Card.Title as="h2" fontSize="md" color="ui.text.primary">
          {BRAND_PART_HEATMAP_TITLE}
        </Card.Title>
      </Card.Header>
      <Card.Body p={4} overflowX="auto">
        {brands.length === 0 || parts.length === 0 ? (
          <Text color="ui.text.secondary" fontSize="sm">
            No demand data to display.
          </Text>
        ) : (
          <Grid
            templateColumns={`160px repeat(${brands.length}, minmax(72px, 1fr))`}
            gap={1}
            data-testid="brand-part-heatmap-grid"
          >
            {/* Header row: blank corner cell + brand labels */}
            <Box />
            {brands.map((brand) => (
              <Box
                key={`hdr-${brand}`}
                fontSize="xs"
                color="ui.text.secondary"
                textAlign="center"
                py={1}
              >
                {brand}
              </Box>
            ))}
            {/* Data rows: part name + 10 cells */}
            {parts.map((part) => {
              const row: CellKey[] = brands.map((brand) => ({
                brand,
                part_id: part.id,
                part_name: part.name,
                count: cells.get(`${brand}::${part.id}`) ?? 0,
              }))
              return (
                <Box display="contents" key={`row-${part.id}`}>
                  <Box
                    fontSize="xs"
                    color="ui.text.primary"
                    py={1}
                    textAlign="left"
                    style={{ fontVariantNumeric: "tabular-nums" }}
                  >
                    {part.name}
                  </Box>
                  {row.map((cell) => (
                    <Box
                      key={`cell-${cell.brand}-${cell.part_id}`}
                      bg={PRIMARY_FILL}
                      style={{ opacity: bucketOpacity(cell.count, max) }}
                      borderRadius="sm"
                      minHeight="32px"
                      display="flex"
                      alignItems="center"
                      justifyContent="center"
                      title={`${cell.part_name} × ${cell.brand}: ${numberFormatter.format(
                        cell.count,
                      )}`}
                    >
                      <Text
                        fontSize="2xs"
                        color="ui.text.primary"
                        style={{ fontVariantNumeric: "tabular-nums" }}
                      >
                        {cell.count > 0 ? numberFormatter.format(cell.count) : ""}
                      </Text>
                    </Box>
                  ))}
                </Box>
              )
            })}
          </Grid>
        )}
      </Card.Body>
    </Card.Root>
  )
}
