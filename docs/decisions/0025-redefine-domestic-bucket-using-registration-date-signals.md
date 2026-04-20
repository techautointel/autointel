# 0025 — Redefine Domestic bucket using registration-date signals

> Status: accepted
> Date: 2026-04-29
> Deciders: autonomous loop

## Context

The current Import Origins bloc CASE in `backend/app/modules/vehicles/services.py` reads `KILMES_SALIS == 'LTU' → Domestic`, but the publisher's metadata defines `KILMES_SALIS` as the foreign-country code from the registration documents — by definition Lithuanian-origin vehicles have NULL `KILMES_SALIS`, never `'LTU'`. CSV analysis in `docs/data-analysis/tp-parko-report.md` confirms `KILMES_SALIS` is 33.1% NULL across 2.4M rows and `LTU` is absent from the top values list, so the Domestic bucket is structurally always zero. The 6 origin endpoints all consume this rule; user feedback 2026-04-29 flagged it, and Wave 1 `polish-data-quality` needs the canonical replacement before it can ship.

## Decision

Redefine bloc classification to derive `Domestic` from registration-date columns instead of the foreign-origin code, using a 4-bucket rule with the existing `EU_MEMBER_ISO3` frozenset for EU.

- **Domestic**: `PIRM_REG_DATA_LT IS NOT NULL AND (PIRM_REG_DATA IS NULL OR PIRM_REG_DATA = PIRM_REG_DATA_LT) AND (KILMES_SALIS IS NULL OR KILMES_SALIS = '')` — first registration was in Lithuania and there is no foreign-origin signal. The KILMES_SALIS NULL/empty guard prevents re-imported re-export edge cases from being double-classified.
- **EU**: `KILMES_SALIS IN EU_MEMBER_ISO3` (the 26-country frozenset already in `services.py`).
- **Non-EU**: `KILMES_SALIS` is set, not in `EU_MEMBER_ISO3`, and not `'LTU'` (LTU passthrough is rare but possible if upstream data improves; treat it as Non-EU rather than re-routing back to Domestic, because we have no LT-side registration signal in that case).
- **Unknown**: residual — both `PIRM_REG_DATA_LT` and `KILMES_SALIS` are missing. Genuinely no signal either way.

This supersedes the current rule in `stats_origin_bloc_breakdown` and partially supersedes the documented semantics of `EU_MEMBER_ISO3` (the inline comment "LTU intentionally excluded — it's the Domestic bucket" no longer holds; LTU is excluded but routes to Non-EU when present).

## Consequences

### Positive

- The Domestic bucket reflects reality (a meaningful share of the fleet) instead of being structurally zero.
- The rule is purely composable from columns we already index; no schema changes required.
- All 6 origin endpoints share one source of truth (single helper expression), so Wave 2 polish specs only have to verify, not re-derive.

### Negative / tradeoffs

- The rule is a heuristic, not a publisher-asserted truth. A vehicle re-imported into Lithuania after first registration abroad will land in Non-EU/EU per `KILMES_SALIS` even though it now lives in LT — that is correct for "import origin" semantics but may surprise users expecting "where is it registered today".
- The Unknown bucket is non-trivial (~tens of thousands of rows) and must be surfaced in the UI rather than silently dropped.
- Existing snapshot tests against `stats_origin_bloc_breakdown` will need refreshed fixtures; the bucket distribution shifts substantially.

### Neutral

- Raw `KILMES_SALIS` and the `EU_MEMBER_ISO3` frozenset stay in the codebase; only the CASE branching changes.
- Frontend chart components do not change shape — the bucket labels and ordering are identical.

## Alternatives considered

- **Keep the `KILMES_SALIS == 'LTU'` rule and document Domestic as "always 0 by source-data design"**: rejected — this leaves a permanently broken-looking dashboard; user feedback 2026-04-29 explicitly flagged it, and the metadata file's definition makes the rule incorrect, not just empty.
- **Domestic = `PIRM_REG_DATA_LT IS NOT NULL` (single condition)**: rejected — over-classifies; any vehicle ever registered in Lithuania (including foreign-origin imports) would count as Domestic, which conflicts with the "import origin" semantics of the dashboard.
- **Add a publisher-side enrichment request for an explicit origin column**: rejected for now — the open-data publisher's release cadence is quarterly and we do not control the schema; we will revisit if/when the publisher exposes a first-class origin field.

## References

- `docs/data-analysis/tp-parko-report.md` — NULL-rate evidence (`KILMES_SALIS` 33.1% NULL, LTU absent)
- `backend/app/modules/vehicles/services.py` — current `EU_MEMBER_ISO3` frozenset and `stats_origin_bloc_breakdown` CASE
- ADR-0011 — observability; the Domestic-bucket cutover should land with a Logfire-tracked diff in bucket counts
- Wave 1 spec `docs/specs/polish-data-quality/` (forthcoming) — implements this decision
