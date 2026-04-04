// Tests for `lib/fleetSearchParams.ts` — the URL ↔ FilterSpec codec for
// the Fleet Database route (fleet-database REQ-6).
//
// Coverage (per docs/specs/fleet-database/tasks.md § T06):
//   1. URL `?marke=BMW,AUDI` → FilterSpec({marke: {in: [...]}}).
//   2. URL `?gamybos_metai_min=2020&gamybos_metai_max=2026` →
//      FilterSpec({gamybos_metai: {gte: 2020, lte: 2026}}).
//   3. URL `?dae_statusas_code=T` → FilterSpec({dae_statusas_code: {eq: "T"}}).
//   4. URL `?komercinis_pav=M3` → FilterSpec({komercinis_pav: {contains: "M3"}}).
//   5. URL `?pirm_reg_data_lt_min=2024-01-01&pirm_reg_data_lt_max=2026-04-01`
//      → FilterSpec({pirm_reg_data_lt: {gte: "2024-01-01", lte: "2026-04-01"}}).
//   6. Round-trip lossless: filterSpecToSearchParams ∘ searchParamsToFilterSpec
//      reproduces the input URL key set (modulo key order).
//   7. addFilter is pure — original spec unmutated.
//   8. removeFilter returns new spec with the dimension undefined.
//   9. clearFilters returns {}.
//  10. validateSearch strips unknown URL keys.
//
// Plus extras the spec implies but doesn't enumerate:
//   - Empty / whitespace-only CSV → no filter set (not {in: []}).
//   - Range with only _min (no _max) → {gte: X} only.
//   - Numeric range coercion: gamybos_metai_min as string from URL → Number.
//   - Bad numeric input (gamybos_metai_min="abc") → drop the filter.
//   - CSV-with-commas (encoded via encodeURIComponent per-value).
//   - All InFilter dimensions covered (cross-checked vs OPERATOR_REGISTRY).

import { describe, expect, it } from "vitest"

import type { FilterSpec } from "./fleet"
import {
  addFilter,
  clearFilters,
  type FleetSearchParams,
  fleetSearchSchema,
  filterSpecToSearchParams,
  removeFilter,
  searchParamsToFilterSpec,
} from "./fleetSearchParams"

// ---------------------------------------------------------------------------
// 1. searchParamsToFilterSpec — basic decoding cases (REQ-6 acceptance bullets)
// ---------------------------------------------------------------------------

describe("searchParamsToFilterSpec — in-operator dimensions", () => {
  it("decodes ?marke=BMW,AUDI → {marke: {in: ['BMW', 'AUDI']}}", () => {
    const spec = searchParamsToFilterSpec({ marke: "BMW,AUDI" })
    expect(spec).toEqual({ marke: { in: ["BMW", "AUDI"] } })
  })

  it("decodes a single-value CSV ?marke=BMW → {marke: {in: ['BMW']}}", () => {
    const spec = searchParamsToFilterSpec({ marke: "BMW" })
    expect(spec).toEqual({ marke: { in: ["BMW"] } })
  })

  it("decodes ?fuel_category=petrol,diesel,electric (3 values)", () => {
    const spec = searchParamsToFilterSpec({ fuel_category: "petrol,diesel,electric" })
    expect(spec).toEqual({ fuel_category: { in: ["petrol", "diesel", "electric"] } })
  })

  it("decodes every InFilter dimension (registry cross-check)", () => {
    const spec = searchParamsToFilterSpec({
      marke: "BMW",
      kategorija_klase_code: "M1",
      apskritis_code: "VIL,KAU",
      savivaldybe: "Vilniaus m. sav.",
      fuel_category: "petrol",
      kilmes_salis: "DE,JP",
      spalva: "balta",
    })
    expect(spec).toEqual({
      marke: { in: ["BMW"] },
      kategorija_klase_code: { in: ["M1"] },
      apskritis_code: { in: ["VIL", "KAU"] },
      savivaldybe: { in: ["Vilniaus m. sav."] },
      fuel_category: { in: ["petrol"] },
      kilmes_salis: { in: ["DE", "JP"] },
      spalva: { in: ["balta"] },
    })
  })

  it("URL-decodes percent-encoded comma-bearing CSV values (CSV escaping)", () => {
    // Pinned encoding choice: per-value encodeURIComponent. A value
    // containing a literal "," is encoded as "%2C" so the splitter can
    // continue to use a bare "," as the separator without ambiguity.
    // URL: ?savivaldybe=Vilniaus%2C%20miestas,Kauno%20m.
    // Decoded URL search param value (the router hands us decoded
    // strings, but a raw URL string would carry %2C — we test BOTH).
    const decoded = searchParamsToFilterSpec({
      savivaldybe: encodeURIComponent("Vilniaus, miestas") + "," + encodeURIComponent("Kauno m."),
    })
    expect(decoded).toEqual({
      savivaldybe: { in: ["Vilniaus, miestas", "Kauno m."] },
    })
  })

  it("treats empty CSV ('') as no filter set (NOT {in: []})", () => {
    const spec = searchParamsToFilterSpec({ marke: "" })
    expect(spec).toEqual({})
    expect(spec.marke).toBeUndefined()
  })

  it("treats whitespace-only CSV as no filter set", () => {
    const spec = searchParamsToFilterSpec({ marke: "   " })
    expect(spec).toEqual({})
  })

  it("trims whitespace around individual CSV values", () => {
    const spec = searchParamsToFilterSpec({ marke: " BMW , AUDI " })
    expect(spec).toEqual({ marke: { in: ["BMW", "AUDI"] } })
  })
})

describe("searchParamsToFilterSpec — eq-operator dimensions", () => {
  it("decodes ?dae_statusas_code=T → {dae_statusas_code: {eq: 'T'}}", () => {
    const spec = searchParamsToFilterSpec({ dae_statusas_code: "T" })
    expect(spec).toEqual({ dae_statusas_code: { eq: "T" } })
  })

  it("treats empty eq value as no filter set", () => {
    const spec = searchParamsToFilterSpec({ dae_statusas_code: "" })
    expect(spec).toEqual({})
  })
})

describe("searchParamsToFilterSpec — contains-operator dimensions", () => {
  it("decodes ?komercinis_pav=M3 → {komercinis_pav: {contains: 'M3'}}", () => {
    const spec = searchParamsToFilterSpec({ komercinis_pav: "M3" })
    expect(spec).toEqual({ komercinis_pav: { contains: "M3" } })
  })

  it("preserves spaces in the contains value (URL search-param decoding)", () => {
    const spec = searchParamsToFilterSpec({ komercinis_pav: "Series 3" })
    expect(spec).toEqual({ komercinis_pav: { contains: "Series 3" } })
  })

  it("treats empty contains value as no filter set", () => {
    const spec = searchParamsToFilterSpec({ komercinis_pav: "" })
    expect(spec).toEqual({})
  })
})

describe("searchParamsToFilterSpec — vald_tipas_code (mixed in/eq)", () => {
  // OPERATOR_REGISTRY allows either 'in' or 'eq' on this dim. The codec
  // emits the 'in' form (CSV) for symmetry with the other in-dimensions;
  // the route layer accepts both.
  it("decodes ?vald_tipas_code=Fizinis → {vald_tipas_code: {in: ['Fizinis']}}", () => {
    const spec = searchParamsToFilterSpec({ vald_tipas_code: "Fizinis" })
    expect(spec).toEqual({ vald_tipas_code: { in: ["Fizinis"] } })
  })

  it("decodes a CSV pair ?vald_tipas_code=Fizinis,Juridinis", () => {
    const spec = searchParamsToFilterSpec({ vald_tipas_code: "Fizinis,Juridinis" })
    expect(spec).toEqual({ vald_tipas_code: { in: ["Fizinis", "Juridinis"] } })
  })
})

// ---------------------------------------------------------------------------
// 2. searchParamsToFilterSpec — range-operator dimensions
// ---------------------------------------------------------------------------

describe("searchParamsToFilterSpec — numeric range dimensions (gamybos_metai/rida/galia)", () => {
  it("decodes ?gamybos_metai_min=2020&gamybos_metai_max=2026 → {gte:2020,lte:2026}", () => {
    const spec = searchParamsToFilterSpec({
      gamybos_metai_min: "2020",
      gamybos_metai_max: "2026",
    })
    expect(spec).toEqual({ gamybos_metai: { gte: 2020, lte: 2026 } })
  })

  it("coerces _min from string-from-URL to number (NOT string)", () => {
    const spec = searchParamsToFilterSpec({ gamybos_metai_min: "2020" })
    expect(spec.gamybos_metai?.gte).toBe(2020)
    expect(typeof spec.gamybos_metai?.gte).toBe("number")
  })

  it("emits {gte: X} only when _min present without _max", () => {
    const spec = searchParamsToFilterSpec({ gamybos_metai_min: "2020" })
    expect(spec).toEqual({ gamybos_metai: { gte: 2020 } })
    expect(spec.gamybos_metai?.lte).toBeUndefined()
  })

  it("emits {lte: X} only when _max present without _min", () => {
    const spec = searchParamsToFilterSpec({ rida_max: "150000" })
    expect(spec).toEqual({ rida: { lte: 150000 } })
  })

  it("drops the filter when numeric input is non-numeric (e.g. 'abc')", () => {
    const spec = searchParamsToFilterSpec({ gamybos_metai_min: "abc" })
    expect(spec).toEqual({})
  })

  it("drops the filter when numeric input is empty string", () => {
    const spec = searchParamsToFilterSpec({ gamybos_metai_min: "" })
    expect(spec).toEqual({})
  })

  it("decodes galia and rida ranges identically to gamybos_metai", () => {
    const spec = searchParamsToFilterSpec({
      galia_min: "100",
      galia_max: "300",
      rida_min: "0",
      rida_max: "200000",
    })
    expect(spec).toEqual({
      galia: { gte: 100, lte: 300 },
      rida: { gte: 0, lte: 200000 },
    })
  })
})

describe("searchParamsToFilterSpec — date range dimension (pirm_reg_data_lt)", () => {
  it("decodes ?pirm_reg_data_lt_min=2024-01-01&pirm_reg_data_lt_max=2026-04-01", () => {
    const spec = searchParamsToFilterSpec({
      pirm_reg_data_lt_min: "2024-01-01",
      pirm_reg_data_lt_max: "2026-04-01",
    })
    expect(spec).toEqual({
      pirm_reg_data_lt: { gte: "2024-01-01", lte: "2026-04-01" },
    })
  })

  it("preserves ISO date as a string (NOT coerced to Date or Number)", () => {
    const spec = searchParamsToFilterSpec({ pirm_reg_data_lt_min: "2024-01-01" })
    expect(spec.pirm_reg_data_lt?.gte).toBe("2024-01-01")
    expect(typeof spec.pirm_reg_data_lt?.gte).toBe("string")
  })

  it("emits {gte} only when _min present without _max", () => {
    const spec = searchParamsToFilterSpec({ pirm_reg_data_lt_min: "2024-01-01" })
    expect(spec).toEqual({ pirm_reg_data_lt: { gte: "2024-01-01" } })
  })
})

// ---------------------------------------------------------------------------
// 3. filterSpecToSearchParams — reverse codec
// ---------------------------------------------------------------------------

describe("filterSpecToSearchParams — basic encoding", () => {
  it("encodes {marke: {in: ['BMW', 'AUDI']}} → {marke: 'BMW,AUDI'}", () => {
    const search = filterSpecToSearchParams({ marke: { in: ["BMW", "AUDI"] } })
    expect(search).toEqual({ marke: "BMW,AUDI" })
  })

  it("encodes range to _min / _max keys", () => {
    const search = filterSpecToSearchParams({
      gamybos_metai: { gte: 2020, lte: 2026 },
    })
    expect(search).toEqual({
      gamybos_metai_min: "2020",
      gamybos_metai_max: "2026",
    })
  })

  it("encodes only _min when only gte set", () => {
    const search = filterSpecToSearchParams({ gamybos_metai: { gte: 2020 } })
    expect(search).toEqual({ gamybos_metai_min: "2020" })
    expect(search.gamybos_metai_max).toBeUndefined()
  })

  it("encodes eq dimension as bare string", () => {
    const search = filterSpecToSearchParams({ dae_statusas_code: { eq: "T" } })
    expect(search).toEqual({ dae_statusas_code: "T" })
  })

  it("encodes contains dimension as bare string", () => {
    const search = filterSpecToSearchParams({ komercinis_pav: { contains: "M3" } })
    expect(search).toEqual({ komercinis_pav: "M3" })
  })

  it("encodes pirm_reg_data_lt date range with ISO strings preserved", () => {
    const search = filterSpecToSearchParams({
      pirm_reg_data_lt: { gte: "2024-01-01", lte: "2026-04-01" },
    })
    expect(search).toEqual({
      pirm_reg_data_lt_min: "2024-01-01",
      pirm_reg_data_lt_max: "2026-04-01",
    })
  })

  it("URL-encodes comma-bearing values when emitting CSV", () => {
    const search = filterSpecToSearchParams({
      savivaldybe: { in: ["Vilniaus, miestas", "Kauno m."] },
    })
    // First value contains "," → must be %2C-escaped so the splitter can
    // continue to use bare "," as the value separator.
    expect(search.savivaldybe).toBe(
      encodeURIComponent("Vilniaus, miestas") + "," + encodeURIComponent("Kauno m."),
    )
  })

  it("returns {} for an empty FilterSpec", () => {
    const search = filterSpecToSearchParams({})
    expect(search).toEqual({})
  })

  it("encodes vald_tipas_code in-form as CSV", () => {
    const search = filterSpecToSearchParams({
      vald_tipas_code: { in: ["Fizinis", "Juridinis"] },
    })
    expect(search).toEqual({ vald_tipas_code: "Fizinis,Juridinis" })
  })

  it("encodes vald_tipas_code eq-form as bare string", () => {
    const search = filterSpecToSearchParams({
      vald_tipas_code: { eq: "Fizinis" },
    })
    expect(search).toEqual({ vald_tipas_code: "Fizinis" })
  })
})

// ---------------------------------------------------------------------------
// 4. Round-trip lossless (REQ-6 acceptance: bookmark / share)
// ---------------------------------------------------------------------------

describe("round-trip: filterSpecToSearchParams ∘ searchParamsToFilterSpec", () => {
  const cases: { name: string; spec: FilterSpec }[] = [
    { name: "single in dim", spec: { marke: { in: ["BMW", "AUDI"] } } },
    {
      name: "range dim (both bounds)",
      spec: { gamybos_metai: { gte: 2020, lte: 2026 } },
    },
    { name: "range dim (gte only)", spec: { rida: { gte: 50000 } } },
    { name: "range dim (lte only)", spec: { galia: { lte: 200 } } },
    { name: "eq dim", spec: { dae_statusas_code: { eq: "T" } } },
    { name: "contains dim", spec: { komercinis_pav: { contains: "Series 3" } } },
    {
      name: "date range dim",
      spec: {
        pirm_reg_data_lt: { gte: "2024-01-01", lte: "2026-04-01" },
      },
    },
    {
      name: "comma-bearing in value",
      spec: { savivaldybe: { in: ["Vilniaus, miestas", "Kauno m."] } },
    },
    {
      name: "multi-dim spec (mixed operators)",
      spec: {
        marke: { in: ["BMW", "AUDI"] },
        gamybos_metai: { gte: 2020, lte: 2026 },
        dae_statusas_code: { eq: "T" },
        komercinis_pav: { contains: "M3" },
        apskritis_code: { in: ["VIL", "KAU"] },
        pirm_reg_data_lt: { gte: "2024-01-01", lte: "2026-04-01" },
      },
    },
    { name: "empty spec", spec: {} },
  ]

  it.each(cases)("round-trips: $name", ({ spec }) => {
    const url = filterSpecToSearchParams(spec)
    const back = searchParamsToFilterSpec(url)
    expect(back).toEqual(spec)
  })

  it("URL key set survives the round-trip (modulo key order)", () => {
    const url: FleetSearchParams = {
      marke: "BMW,AUDI",
      gamybos_metai_min: "2020",
      gamybos_metai_max: "2026",
      dae_statusas_code: "T",
    }
    const spec = searchParamsToFilterSpec(url)
    const back = filterSpecToSearchParams(spec)
    expect(new Set(Object.keys(back))).toEqual(new Set(Object.keys(url)))
  })
})

// ---------------------------------------------------------------------------
// 5. Reducer helpers — addFilter, removeFilter, clearFilters
// ---------------------------------------------------------------------------

describe("addFilter — pure reducer for in-dimensions", () => {
  it("returns a new spec with marke.in set when called with a string[]", () => {
    const before: FilterSpec = {}
    const after = addFilter(before, "marke", { in: ["BMW", "AUDI"] })
    expect(after).toEqual({ marke: { in: ["BMW", "AUDI"] } })
  })

  it("does NOT mutate the original spec (purity check via deep-equal)", () => {
    const before: FilterSpec = { gamybos_metai: { gte: 2020 } }
    const snapshot = JSON.parse(JSON.stringify(before)) as FilterSpec
    addFilter(before, "marke", { in: ["BMW"] })
    expect(before).toEqual(snapshot)
  })

  it("returns a NEW reference (not the same object)", () => {
    const before: FilterSpec = {}
    const after = addFilter(before, "marke", { in: ["BMW"] })
    expect(after).not.toBe(before)
  })

  it("overwrites a previously-set dimension", () => {
    const before: FilterSpec = { marke: { in: ["BMW"] } }
    const after = addFilter(before, "marke", { in: ["AUDI"] })
    expect(after).toEqual({ marke: { in: ["AUDI"] } })
  })

  it("preserves other dimensions when adding a new one", () => {
    const before: FilterSpec = { gamybos_metai: { gte: 2020 } }
    const after = addFilter(before, "marke", { in: ["BMW"] })
    expect(after).toEqual({
      gamybos_metai: { gte: 2020 },
      marke: { in: ["BMW"] },
    })
  })

  it("supports range dimensions (gamybos_metai)", () => {
    const after = addFilter({}, "gamybos_metai", { gte: 2020, lte: 2026 })
    expect(after).toEqual({ gamybos_metai: { gte: 2020, lte: 2026 } })
  })
})

describe("removeFilter — pure reducer", () => {
  it("returns a new spec with the given dimension dropped", () => {
    const before: FilterSpec = {
      marke: { in: ["BMW"] },
      gamybos_metai: { gte: 2020 },
    }
    const after = removeFilter(before, "marke")
    expect(after).toEqual({ gamybos_metai: { gte: 2020 } })
    expect(after.marke).toBeUndefined()
  })

  it("does NOT mutate the original spec", () => {
    const before: FilterSpec = { marke: { in: ["BMW"] } }
    const snapshot = JSON.parse(JSON.stringify(before)) as FilterSpec
    removeFilter(before, "marke")
    expect(before).toEqual(snapshot)
  })

  it("returns a new reference", () => {
    const before: FilterSpec = { marke: { in: ["BMW"] } }
    const after = removeFilter(before, "marke")
    expect(after).not.toBe(before)
  })

  it("is a no-op when the dimension is not set (returns equivalent spec)", () => {
    const before: FilterSpec = { gamybos_metai: { gte: 2020 } }
    const after = removeFilter(before, "marke")
    expect(after).toEqual({ gamybos_metai: { gte: 2020 } })
  })
})

describe("clearFilters — pure reducer", () => {
  it("returns an empty FilterSpec ({})", () => {
    const before: FilterSpec = {
      marke: { in: ["BMW"] },
      gamybos_metai: { gte: 2020 },
      dae_statusas_code: { eq: "T" },
    }
    expect(clearFilters(before)).toEqual({})
  })

  it("does NOT mutate the original spec", () => {
    const before: FilterSpec = { marke: { in: ["BMW"] } }
    const snapshot = JSON.parse(JSON.stringify(before)) as FilterSpec
    clearFilters(before)
    expect(before).toEqual(snapshot)
  })

  it("returns a new reference", () => {
    const before: FilterSpec = { marke: { in: ["BMW"] } }
    const after = clearFilters(before)
    expect(after).not.toBe(before)
  })
})

// ---------------------------------------------------------------------------
// 6. fleetSearchSchema — TanStack Router validateSearch
// ---------------------------------------------------------------------------

describe("fleetSearchSchema (validateSearch)", () => {
  it("strips unknown URL keys (random_key absent from output)", () => {
    const out = fleetSearchSchema({ marke: "BMW", random_key: "value" })
    expect(out).toEqual({ marke: "BMW" })
    expect("random_key" in out).toBe(false)
  })

  it("preserves all 14 known dimensions' URL-key forms", () => {
    const raw = {
      marke: "BMW",
      komercinis_pav: "M3",
      kategorija_klase_code: "M1",
      apskritis_code: "VIL",
      savivaldybe: "Vilniaus m. sav.",
      fuel_category: "petrol",
      vald_tipas_code: "Fizinis",
      dae_statusas_code: "T",
      kilmes_salis: "DE",
      spalva: "balta",
      gamybos_metai_min: "2020",
      gamybos_metai_max: "2026",
      rida_min: "0",
      rida_max: "100000",
      galia_min: "100",
      galia_max: "300",
      pirm_reg_data_lt_min: "2024-01-01",
      pirm_reg_data_lt_max: "2026-04-01",
    }
    const out = fleetSearchSchema(raw)
    expect(out).toEqual(raw)
  })

  it("drops non-string values (defensive against router type drift)", () => {
    const out = fleetSearchSchema({
      marke: 123 as unknown as string,
      gamybos_metai_min: "2020",
    })
    expect(out).toEqual({ gamybos_metai_min: "2020" })
  })

  it("returns {} for an empty input", () => {
    expect(fleetSearchSchema({})).toEqual({})
  })

  it("strips any key not in the explicit URL allow-list", () => {
    // Use a name that LOOKS like a known dim but isn't.
    const out = fleetSearchSchema({
      marke_in: "BMW", // not the right key (the real key is "marke")
      foo: "bar",
    })
    expect(out).toEqual({})
  })
})
