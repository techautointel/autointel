# Vendored Lithuanian GeoJSON

Vector polygon boundaries for the **Regional Distribution Dashboard**
(`spec.md` REQ-18) — 10 counties (`apskritys`) and 60 municipalities
(`savivaldybės`).

## Files

| File                        | Features | Size on disk | Join key                  |
| --------------------------- | -------- | ------------ | ------------------------- |
| `lt-counties.geojson`       | 10       | 76 KB        | `feature.properties.code` |
| `lt-municipalities.geojson` | 60       | 141 KB       | `feature.properties.name` |

Both files are `FeatureCollection`s suitable for direct consumption by
`react-leaflet`'s `<GeoJSON>` component and can be imported by Vite as
plain JSON modules. They sit well under the spec's 200 KB-per-file cap.

## Source — important note

The original spec (`spec.md` REQ-18) names
`https://github.com/AlgimantasZilinskas/Lithuania-GeoJSON` as the
preferred CC BY 4.0 source. **That repository does not exist** as of
2026-04-28 (HTTP 404 from both `api.github.com/repos/...` and the web
URL). REQ-18 explicitly anticipates this with a fallback clause:

> "If oversize, simplify with mapshaper or fall back to Natural Earth
> subset (document fallback)."

We pursued a similar but distinct fallback: another OSM-derived
LT GeoJSON repository on GitHub. The substitution is documented here.

### Actual source: `seporaitis/lt-geojson`

- **URL**: <https://github.com/seporaitis/lt-geojson>
- **Upstream commit**: `128ac949c893d844ded4ab4d7d2e257cebc5d3dc`
  (master, 2019-01-11)
- **Raw paths fetched**:
  - `geojson/counties.geojson` (5.5 MB raw)
  - `geojson/municipalities.geojson` (9.1 MB raw)
- **Generation method (per upstream README)**: Overpass-Turbo queries
  against OpenStreetMap, filtering by `admin_level=4` for counties and
  `admin_level=5` for municipalities.
- **License**: **OpenStreetMap data, ODbL** — _not_ CC BY 4.0 as the
  original spec hoped. Map data © OpenStreetMap contributors,
  available under the
  [Open Database Licence](https://www.opendatacommons.org/licenses/odbl/).

The `<RegionalMap>` map credit caption (`spec.md` REQ-19) needs to
attribute OSM rather than the AlgimantasZilinskas repo when it lands
in T10 — the credit string should read approximately
`Map data © OpenStreetMap contributors (ODbL)`. T10 will adjust the
frozen UI string accordingly.

## Transformations applied

The raw upstream files were unsuitable for direct use:

1. **Filter to polygon-only features.** The Overpass exports include
   one `Point` feature per administrative unit (label nodes), inflating
   the counts to 20 (counties) and 114 (municipalities). We drop all
   features whose `geometry.type` is not `Polygon` or `MultiPolygon`,
   leaving exactly 10 / 60 polygons.

2. **Rewrite `properties` to publisher format.** OSM features carry
   ~40 OSM-cruft keys per feature (`name:ru`, `wikidata`, `geonames:id`,
   admin tags, etc.). We strip everything and emit a slim shape:
   - **Counties** (`feature.properties`):
     - `code` — 3-letter LT code: `"VIL"`, `"KAU"`, `"KLA"`, `"SIA"`,
       `"PAN"`, `"ALY"`, `"MAR"`, `"TAU"`, `"TEL"`, `"UTE"`. **Matches
       `apskritis.code` in the backend lookup table verbatim.**
     - `name_lt` — `"Vilniaus apskritis"`, etc. (display label)
     - `name_en` — `"Vilnius County"`, etc. (display label)

   - **Municipalities** (`feature.properties`):
     - `name` — abbreviated LT form: `"Vilniaus m. sav."`,
       `"Kauno r. sav."`, `"Birštono sav."`, etc. **Matches the
       publisher's `SAVIVALDYBE` column verbatim** — i.e.
       `VehicleSnapshot.savivaldybe` in the backend.
     - `name_full_lt` — full OSM form (`"Vilniaus miesto savivaldybė"`)
       kept as a debug aid only; the dashboard joins on `name`.

   The OSM→publisher rewrite is mechanical:
   `<X> miesto savivaldybė` → `<X> m. sav.`,
   `<X> rajono savivaldybė` → `<X> r. sav.`,
   `<X> savivaldybė` → `<X> sav.`.

3. **Topology simplification with mapshaper.** Even after property
   stripping the files were 1.7 MB / 2.8 MB. We ran
   `mapshaper -simplify 2% keep-shapes` (Visvalingam, no shape removal).
   `keep-shapes` ensures small islands like Neringa aren't dropped.
   Final sizes (pretty-printed JSON, two-space indent): **77 KB / 144 KB
   — both under the 200 KB cap with comfortable margin.** A more
   geometrically faithful 5% simplification would yield 117 KB / 196 KB
   minified but blow past 200 KB once pretty-printed by the project's
   prettier gate, so we picked 2% to keep the files inside the size cap
   AND prettier-clean simultaneously. T10 (the map renderer) can re-vendor
   at a different simplification level if visual fidelity matters more
   than bytes; the original 5% bake is preserved at
   `seporaitis/lt-geojson@128ac949c89` for any future re-derivation.

The exact transformation script lived at `/tmp/transform-lt-geojson.mjs`
during T08 implementation; it is not vendored because the output files
ARE the source of truth for this project (one-shot vendoring, not an
ongoing build step).

## Join-key contract — case-sensitivity

**The frontend MUST use byte-exact string equality** when joining a
`feature.properties.<key>` against a backend-supplied region code. Both
files preserve **LT diacritics** (`ė`, `š`, `ų`, `ė`, etc.) and
publisher-exact casing/punctuation. There is no normalisation step —
neither the seeding code nor the API response touches casing or
diacritics, and neither must the frontend.

- **Counties join**: `feature.properties.code === apiResponse.region_code`
  where `region_code` is the 3-letter ASCII code from `apskritis.code`.
  Case-sensitive comparison; codes are uppercase ASCII only.
- **Municipalities join**:
  `feature.properties.name === apiResponse.region_code`
  where the API has been carrying the `SAVIVALDYBE` text column
  verbatim (see `regional.py:_stats_by_region_municipality` and the
  T01–T07 backend tests). Case-sensitive AND diacritic-sensitive —
  `Šiaulių m. sav.` is NOT equal to `Siauliu m. sav.`.

The 5 `URBAN_MUNICIPALITIES` entries from `services.URBAN_MUNICIPALITIES`
all appear in `lt-municipalities.geojson` byte-exactly:

- `Vilniaus m. sav.`
- `Kauno m. sav.`
- `Klaipėdos m. sav.`
- `Šiaulių m. sav.`
- `Panevėžio m. sav.`

## Provenance

- Source repo: <https://github.com/seporaitis/lt-geojson>
- Upstream commit: `128ac949c893d844ded4ab4d7d2e257cebc5d3dc`
- Date downloaded: 2026-04-28
- License: ODbL (OpenStreetMap)
- Tool used for simplification: `mapshaper@0.7.3`
  (`mapshaper -simplify 2% keep-shapes`)
- Transformations: see "Transformations applied" above
