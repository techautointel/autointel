// `<RegionalMap>` — choropleth map of Lithuania for the Regional
// Distribution dashboard (`spec.md` REQ-17, REQ-18, REQ-19 unit-side).
//
// Composition (per spec § Constraints "Vitest map testing strategy" +
// REQ-17 acceptance):
//   - `MapContainer` from react-leaflet hosts the map.
//   - `TileLayer` renders OpenStreetMap raster tiles via the byte-exact
//     `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png` URL with the
//     byte-exact attribution string the OSM tile usage policy requires.
//   - `GeoJSON` renders the LT polygon layer; the `data` prop swaps
//     between the vendored counties (10 features, joined on
//     `feature.properties.code`) and municipalities (60 features,
//     joined on `feature.properties.name`) per granularity. Join keys
//     and case-sensitivity contract are documented in
//     `frontend/src/assets/geo/README.md`.
//
// Polygon click → `onRegionSelect(<region_code>)` (caller owns URL state).
// Selected polygon receives a distinct stroke + weight via the `style`
// callback. Fill colour is determined by a 5-bucket linear scale over
// `counts` (count = 0 yields the "no data" tint).
//
// jsdom does not meaningfully render Leaflet tiles or SVG paths so the
// vitest test mocks all three react-leaflet primitives. Real visual
// assertions live in the qa-engineer browser-probe (REQ-16, REQ-19).

import { Box } from "@chakra-ui/react"
import "leaflet/dist/leaflet.css"
import type { Layer, PathOptions } from "leaflet"
import { GeoJSON, MapContainer, TileLayer } from "react-leaflet"

// Minimal structural GeoJSON types — we only need `properties` access on
// each feature. Avoiding the full `geojson` package import keeps knip's
// dependency check clean (`geojson` is a transitive dep of
// `@types/leaflet`, not a direct project dep).
interface Feature<P> {
  type: "Feature"
  properties: P
  geometry: unknown
}

interface FeatureCollection<P> {
  type: "FeatureCollection"
  features: Feature<P>[]
}

import countiesRaw from "@/assets/geo/lt-counties.geojson?raw"
import municipalitiesRaw from "@/assets/geo/lt-municipalities.geojson?raw"
import type { Granularity, RegionalCountItem } from "@/lib/regional"
import { system } from "@/theme"

// ---------------------------------------------------------------------------
// Frozen UI strings — module-level so the test file imports the SAME
// constants and pins drift. Editing the strings below trips the vitest
// gate (`RegionalMap.test.tsx` describe block "frozen UI strings").
// ---------------------------------------------------------------------------

export const REGIONAL_MAP_TILE_URL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
export const REGIONAL_MAP_TILE_ATTRIBUTION =
  '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
export const REGIONAL_MAP_CREDIT_CAPTION = "Map data © OpenStreetMap contributors (ODbL)"

// ---------------------------------------------------------------------------
// GeoJSON loading. Vite serves `.geojson` as a static asset (URL string)
// rather than auto-parsing as JSON, so we use `?raw` + JSON.parse at
// module-load time — runs once, vendored data is small (77 KB / 144 KB
// pretty-printed).
// ---------------------------------------------------------------------------

interface CountyProperties {
  code: string
  name_lt?: string
  name_en?: string
}

interface MunicipalityProperties {
  name: string
  name_full_lt?: string
}

const COUNTIES_GEOJSON = JSON.parse(countiesRaw) as FeatureCollection<CountyProperties>
const MUNICIPALITIES_GEOJSON = JSON.parse(
  municipalitiesRaw,
) as FeatureCollection<MunicipalityProperties>

// ---------------------------------------------------------------------------
// Theme tokens — chart-style colour resolution via the system. `ui.primary`
// is the canonical chart fill; `ui.border` is the polygon outline.
// ---------------------------------------------------------------------------

const PRIMARY_FILL = system.token.var("colors.ui.primary")
const BORDER_STROKE = system.token.var("colors.ui.border")
const PRIMARY_TEXT = system.token.var("colors.ui.text.primary")

// ---------------------------------------------------------------------------
// Helpers — region-code extraction + fill bucket scale.
// ---------------------------------------------------------------------------

function extractRegionCode(
  granularity: Granularity,
  feature: Feature<CountyProperties | MunicipalityProperties>,
): string | undefined {
  if (granularity === "county") {
    return (feature.properties as CountyProperties)?.code
  }
  // The publisher CSV ships `SAVIVALDYBE` UPPERCASE (e.g.
  // `TAURAGĖS R. SAV.`) and the DB stores it verbatim. The vendored
  // GeoJSON's `properties.name` is title case (`Tauragės r. sav.`),
  // so we upper-case here so map-driven joins (count lookup, polygon
  // highlight, drill-down fetch) match the API's `region_code`
  // produced by `_stats_by_region_municipality`. `lt` locale handles
  // diacritics correctly.
  const name = (feature.properties as MunicipalityProperties)?.name
  return name?.toLocaleUpperCase("lt")
}

// 5-bucket scale over `counts` — 0/20/40/60/80% of max population for
// the active region. Documented per the task brief: "5-bucket color
// scale based on `counts`." The lowest bucket (count = 0 / no data)
// receives an unsaturated fill so empty regions are visually distinct
// from the populated ones.
//
// Cleanup pass — design-review iter 1 fix #8: switched from a *linear*
// `count / max` scale to a *log* scale on the municipality view. With
// 60 municipalities and Vilnius (~650k) skewing the max, the linear
// scale dumped ~55 of 60 polygons into bucket 0 (`fillOpacity 0.1`) —
// the country read as "no data" tint. Log differentiates the long
// tail without losing the focal "VIL+KAU dominate" reading. County
// view retains linear (10 buckets are evenly spread).
const BUCKET_COUNT = 5
const FILL_OPACITIES = [0.1, 0.25, 0.4, 0.6, 0.8] as const

function bucketIndex(count: number, max: number, granularity: Granularity): number {
  if (max <= 0 || count <= 0) return 0
  const ratio =
    granularity === "municipality" ? Math.log10(count + 1) / Math.log10(max + 1) : count / max
  // Map `ratio` ∈ (0, 1] to bucket index ∈ [0, BUCKET_COUNT - 1].
  const idx = Math.min(BUCKET_COUNT - 1, Math.floor(ratio * BUCKET_COUNT))
  return idx
}

// ---------------------------------------------------------------------------
// Public component.
// ---------------------------------------------------------------------------

interface RegionalMapProps {
  granularity: Granularity
  counts: RegionalCountItem[]
  selectedRegion: string | undefined
  onRegionSelect: (regionCode: string) => void
}

export function RegionalMap({
  granularity,
  counts,
  selectedRegion,
  onRegionSelect,
}: RegionalMapProps) {
  const data = granularity === "county" ? COUNTIES_GEOJSON : MUNICIPALITIES_GEOJSON

  // Index counts by region_code for O(1) join during the per-feature
  // style callback. Empty `counts` is fine — every feature falls into
  // the zero bucket.
  const countsByCode = new Map<string, number>()
  for (const item of counts) countsByCode.set(item.region_code, item.count)
  let maxCount = 0
  for (const item of counts) if (item.count > maxCount) maxCount = item.count

  function styleForFeature(
    feature?: Feature<CountyProperties | MunicipalityProperties>,
  ): PathOptions {
    if (!feature) return { fillColor: PRIMARY_FILL, fillOpacity: 0.1, color: BORDER_STROKE }
    const code = extractRegionCode(granularity, feature)
    const isSelected = code !== undefined && code === selectedRegion
    const count = code !== undefined ? (countsByCode.get(code) ?? 0) : 0
    const opacity = FILL_OPACITIES[bucketIndex(count, maxCount, granularity)]
    return {
      fillColor: PRIMARY_FILL,
      fillOpacity: opacity,
      color: isSelected ? PRIMARY_TEXT : BORDER_STROKE,
      weight: isSelected ? 3 : 1,
    }
  }

  function onEachFeature(
    feature: Feature<CountyProperties | MunicipalityProperties>,
    layer: Layer,
  ) {
    const code = extractRegionCode(granularity, feature)
    if (code === undefined) return
    layer.on("click", () => onRegionSelect(code))
  }

  return (
    <Box
      bg="ui.surface"
      borderWidth="1px"
      borderColor="ui.border"
      borderRadius="card"
      data-testid="chart-regional-map"
      role="region"
      aria-label="Regional vehicle distribution map"
      overflow="hidden"
    >
      <Box height="600px">
        <MapContainer
          // Lithuania centre + zoom that fits the country in a ~500px tall
          // viewport. Real visual tuning belongs to the qa-engineer probe.
          center={[55.3, 23.9]}
          zoom={7}
          style={{ height: "100%", width: "100%" }}
          // Re-key the MapContainer when granularity flips so Leaflet
          // remounts the GeoJSON layer cleanly (avoids stale-feature
          // re-binding glitches when the data prop swaps shape).
          key={granularity}
        >
          <TileLayer url={REGIONAL_MAP_TILE_URL} attribution={REGIONAL_MAP_TILE_ATTRIBUTION} />
          <GeoJSON data={data} style={styleForFeature} onEachFeature={onEachFeature} />
        </MapContainer>
      </Box>
      <Box
        px={4}
        py={2}
        fontSize="xs"
        color="ui.text.secondary"
        borderTopWidth="1px"
        borderTopColor="ui.border"
        bg="ui.surface"
      >
        {REGIONAL_MAP_CREDIT_CAPTION}
      </Box>
    </Box>
  )
}
