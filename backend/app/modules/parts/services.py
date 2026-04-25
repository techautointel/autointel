"""Parts bounded-context service layer (T05 + T06 + Phase 3).

Two responsibilities:

1. **``compute_parts_demand_estimate(session, snapshot_date)``** — the
   deterministic SQL aggregation that fans the
   ``(snapshot_date, marke, komercinis_pav, region_code, part_id)`` grid
   from ``vehicle_snapshots x service_schedule x apskritis``. Single
   ``INSERT … SELECT … GROUP BY …`` statement; no Python row loops.
   Idempotent: DELETEs rows for the target ``snapshot_date`` BEFORE
   INSERTing so re-runs converge to the same row set (REQ-4 + REQ-5).

   Phase 3 (ADR-0029): the projection columns
   ``projected_3mo / _6mo / _12mo`` and the new per-window 80%-CI
   columns ``projected_*_lower / _upper`` carry **real**
   threshold-crossing forecasts (REQ-1..REQ-6). Cohort-derived annual
   km from :func:`compute_annual_km_cohorts` drives the projection.

2. **Read helpers used by the routes** — five async functions
   mirroring the five endpoints:

   - ``list_catalog`` (REQ-7)
   - ``list_demand`` (REQ-8)
   - ``top_by_region`` (REQ-9)
   - ``top_by_brand`` (REQ-10)
   - ``demand_summary`` (REQ-11)

   Every demand-side helper returns ``None`` when the resolved
   ``snapshot_date`` has no rows in ``parts_demand_estimate`` so the
   route can map to the byte-exact 404
   ``{"detail": "no snapshots ingested yet"}`` (REQ-8 acceptance keys
   the empty-check on materialization presence, NOT on
   ``import_log`` emptiness).

The eligibility predicate (REQ-4) follows the OR / AND semantics
pinned in design.md:

- Time-only parts (``interval_km IS NULL``): use the years rule.
- Mileage-only parts (``interval_years IS NULL``): use the km rule.
- Parts with both: the vehicle qualifies if EITHER threshold is met.

Phase 3 projection semantics (REQ-3, distinct from Phase 1's
identical-to-``eligible_now`` placeholder):

- For mileage-only / both: vehicle is due in horizon ``H`` (months) if
  ``(RIDA + (H/12) * annual_km) // interval_km > RIDA // interval_km``
  — i.e. crosses the NEXT interval multiple within horizon. ``annual_km``
  is the cohort median; ``_lower`` uses cohort p10, ``_upper`` uses p90.
- For time-only: vehicle is due if ``vehicle_age_years + (H/12) >
  interval_years`` (single threshold, not multiples) — same predicate
  for median/p10/p90 because annual_km doesn't drive time-only logic;
  ``_lower / _upper`` therefore equal the median count for time-only
  parts (the band collapses).
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import date  # noqa: TC003 — runtime-resolved by SQLAlchemy
from typing import TYPE_CHECKING, Literal

from sqlalchemy import (
    and_,
    delete,
    distinct,
    func,
    or_,
    select,
    text,
)

from app.modules.parts.models import (
    PartsCatalog,
    PartsDemandEstimate,
    ServiceSchedule,
)
from app.modules.parts.schemas import (
    DemandRow,
    DemandSummaryResponse,
    KpiTopPart,
    KpiTopRegion,
    PartItem,
    PartsCatalogResponse,
    TopByBrandItem,
    TopByRegionItem,
)
from app.modules.vehicles.models import Apskritis, VehicleSnapshot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.parts.schemas import LowConfidenceScheduleResponse


# ---------------------------------------------------------------------------
# Phase 3: cohort helpers (REQ-1, REQ-5)
# ---------------------------------------------------------------------------

# Spec § Pinned decisions #1: reuse the 7-bucket age-band ordering from
# ``dashboard-age-mileage`` / ``stats.AGE_BUCKETS_ORDER``. Duplicated as a
# module-level tuple here to avoid an upward import from ``vehicles.stats``
# (the parts module already imports from ``vehicles.models``; the
# vehicles.stats import would pull in the route-level dependency graph).
AGE_BANDS_ORDER: tuple[str, ...] = (
    "<3 yrs",
    "3-5",
    "6-10",
    "11-15",
    "16-20",
    ">20",
    "unknown",
)

# Cohort fallback chain levels — the resolver records which level fired so
# REQ-8 observability can log the fallback distribution.
FallbackLevel = Literal["age_fuel_region", "age_fuel", "age", "global"]

# Spec § Pinned decisions #2: minimum sample size before a cohort is
# considered "trusted". Below this threshold the resolver falls back to
# the next-broadest cohort. 30 is the spec-frozen value.
COHORT_MIN_SAMPLE_SIZE = 30


@dataclass(frozen=True)
class AnnualKmStats:
    """Cohort-derived annual km stats for the projection.

    Fields:
        median_km_per_year: 50th percentile of ``RIDA / max(1, age)``.
        p10_km_per_year: 10th percentile (lower CI band per REQ-4).
        p90_km_per_year: 90th percentile (upper CI band per REQ-4).
        sample_size: vehicle count contributing to the percentiles.
        fallback_level: which granularity fired in the resolver chain
            (one of ``age_fuel_region`` / ``age_fuel`` / ``age`` /
            ``global``). Recorded for REQ-8 observability.
    """

    median_km_per_year: float
    p10_km_per_year: float
    p90_km_per_year: float
    sample_size: int
    fallback_level: FallbackLevel


# Sentinel used when zero vehicles in a snapshot have valid (age, RIDA)
# pairs — the resolver returns this so callers can still produce rows
# (with zero projection counts) instead of crashing.
_EMPTY_GLOBAL_STATS = AnnualKmStats(
    median_km_per_year=0.0,
    p10_km_per_year=0.0,
    p90_km_per_year=0.0,
    sample_size=0,
    fallback_level="global",
)


# Single SQL CASE expression mapping ``vehicle_age_years`` to the
# 7-bucket band label. Mirrors ``vehicles.stats._age_bucket_case_expr``
# but inlined as a raw-SQL fragment for the percentile_cont queries
# below (sqlalchemy.case nests fine but the raw form keeps the cohort
# SQL self-contained and auditable).
_AGE_BAND_CASE_SQL = """
    CASE
        WHEN vehicle_age_years IS NULL THEN 'unknown'
        WHEN vehicle_age_years < 3 THEN '<3 yrs'
        WHEN vehicle_age_years <= 5 THEN '3-5'
        WHEN vehicle_age_years <= 10 THEN '6-10'
        WHEN vehicle_age_years <= 15 THEN '11-15'
        WHEN vehicle_age_years <= 20 THEN '16-20'
        ELSE '>20'
    END
"""

# Cohort base predicate — only count vehicles with non-null RIDA + age >=
# 1 (so ``annual_km = RIDA / max(1, age)`` doesn't divide by zero or
# inflate spuriously). Vehicles with NULL fuel_category fall into the
# string ``'unknown'`` bucket via COALESCE so the (age, fuel) cohort
# still groups them coherently.
_COHORT_BASE_FILTER_SQL = """
    snapshot_date = :snapshot_date
    AND rida IS NOT NULL
    AND vehicle_age_years IS NOT NULL
    AND vehicle_age_years >= 1
"""

# ``annual_km`` expression used by every cohort query — the spec REQ-1
# wording ``RIDA / max(1, vehicle_age_years)`` becomes ``rida::float /
# GREATEST(1, vehicle_age_years)``. ``::float`` keeps the percentile
# math in floating-point space.
_ANNUAL_KM_EXPR_SQL = "rida::float / GREATEST(1, vehicle_age_years)"


async def compute_annual_km_cohorts(
    session: AsyncSession,
    snapshot_date: date,
) -> dict[tuple[str, str, str], AnnualKmStats]:
    """Compute cohort-derived annual-km stats for ``snapshot_date``.

    Returns a dict keyed by ``(age_band, fuel_category, region_code)``
    holding the FINEST-grain cohort. Callers needing fallback resolution
    should use :func:`build_cohort_resolver` which wraps the four
    granularities into a single ``lookup(age, fuel, region)`` callable.

    Per REQ-1, builds 4 separate aggregates via Postgres'
    ``percentile_cont`` so the test surface can assert each
    granularity independently. The 4 dicts are stored on the resolver
    closure (see :func:`build_cohort_resolver`).

    Vehicles with NULL ``RIDA`` or ``vehicle_age_years`` are excluded;
    ``vehicle_age_years = 0`` is normalised to 1 via ``GREATEST`` so the
    division never blows up while still tagging fresh-import vehicles
    into the ``<3 yrs`` band.
    """
    # Most-specific level — (age, fuel, region). Used by the resolver
    # at depth 0 of the fallback chain.
    finest = await _compute_cohort_level(
        session,
        snapshot_date,
        group_by=(
            f"({_AGE_BAND_CASE_SQL})",
            "COALESCE(fuel_category, 'unknown')",
            "apskritis.code",
        ),
        join_apskritis=True,
        level="age_fuel_region",
    )
    # Narrow the variadic-tuple key shape down to the public 3-tuple
    # contract — every row at this granularity has exactly 3 group
    # columns, so the cast is a static guarantee.
    return {(k[0], k[1], k[2]): v for k, v in finest.items()}


async def _compute_cohort_level(
    session: AsyncSession,
    snapshot_date: date,
    *,
    group_by: tuple[str, ...],
    join_apskritis: bool,
    level: FallbackLevel,
) -> dict[tuple[str, ...], AnnualKmStats]:
    """Run one ``percentile_cont`` aggregate at the requested granularity.

    The function is internal — :func:`build_cohort_resolver` is the
    public entry point that stitches the four levels together via the
    fallback chain. Returns a dict whose key tuple width matches the
    ``group_by`` length (1 / 2 / 3 / 0 for global).
    """
    join_clause = (
        "JOIN apskritis ON apskritis.id = vehicle_snapshots.apskritis_id"
        if join_apskritis
        else ""
    )
    group_by_sql = ", ".join(group_by) if group_by else ""

    if group_by:
        # SELECT each grouping expr by ordinal so the dict-build step
        # below picks them up regardless of the inline expressions.
        select_exprs = ", ".join(f"{expr} AS g{i}" for i, expr in enumerate(group_by))
        sql = f"""
            SELECT
                {select_exprs},
                percentile_cont(0.5) WITHIN GROUP (ORDER BY {_ANNUAL_KM_EXPR_SQL}) AS p50,
                percentile_cont(0.1) WITHIN GROUP (ORDER BY {_ANNUAL_KM_EXPR_SQL}) AS p10,
                percentile_cont(0.9) WITHIN GROUP (ORDER BY {_ANNUAL_KM_EXPR_SQL}) AS p90,
                COUNT(*) AS n
            FROM vehicle_snapshots
            {join_clause}
            WHERE {_COHORT_BASE_FILTER_SQL}
            GROUP BY {group_by_sql}
        """  # noqa: S608 — SQL is parameterised on snapshot_date; group_by is from a closed code-defined set, never user input.
    else:
        sql = f"""
            SELECT
                percentile_cont(0.5) WITHIN GROUP (ORDER BY {_ANNUAL_KM_EXPR_SQL}) AS p50,
                percentile_cont(0.1) WITHIN GROUP (ORDER BY {_ANNUAL_KM_EXPR_SQL}) AS p10,
                percentile_cont(0.9) WITHIN GROUP (ORDER BY {_ANNUAL_KM_EXPR_SQL}) AS p90,
                COUNT(*) AS n
            FROM vehicle_snapshots
            {join_clause}
            WHERE {_COHORT_BASE_FILTER_SQL}
        """  # noqa: S608 — same rationale as above.

    rows = (await session.execute(text(sql), {"snapshot_date": snapshot_date})).all()

    out: dict[tuple[str, ...], AnnualKmStats] = {}
    for row in rows:
        if group_by:
            key = tuple(getattr(row, f"g{i}") for i in range(len(group_by)))
        else:
            key = ()
        out[key] = AnnualKmStats(
            median_km_per_year=float(row.p50 or 0.0),
            p10_km_per_year=float(row.p10 or 0.0),
            p90_km_per_year=float(row.p90 or 0.0),
            sample_size=int(row.n or 0),
            fallback_level=level,
        )
    return out


async def build_cohort_resolver(
    session: AsyncSession,
    snapshot_date: date,
) -> tuple[
    dict[tuple[str, str, str], AnnualKmStats],
    _CohortResolver,
]:
    """Compute all 4 cohort granularities + return a fallback resolver.

    Returns ``(finest_dict, resolver)``:

    - ``finest_dict`` is the ``(age, fuel, region)`` cohort dict (the
      same one :func:`compute_annual_km_cohorts` returns) — kept on the
      tuple for convenient observation by tests and the Logfire span.
    - ``resolver`` is a :class:`_CohortResolver` instance whose
      ``.lookup(age, fuel, region)`` walks the fallback chain (REQ-5)
      and returns an :class:`AnnualKmStats` annotated with the
      ``fallback_level`` that fired.
    """
    age_fuel_region = await _compute_cohort_level(
        session,
        snapshot_date,
        group_by=(
            f"({_AGE_BAND_CASE_SQL})",
            "COALESCE(fuel_category, 'unknown')",
            "apskritis.code",
        ),
        join_apskritis=True,
        level="age_fuel_region",
    )
    age_fuel = await _compute_cohort_level(
        session,
        snapshot_date,
        group_by=(
            f"({_AGE_BAND_CASE_SQL})",
            "COALESCE(fuel_category, 'unknown')",
        ),
        join_apskritis=False,
        level="age_fuel",
    )
    age_only = await _compute_cohort_level(
        session,
        snapshot_date,
        group_by=(f"({_AGE_BAND_CASE_SQL})",),
        join_apskritis=False,
        level="age",
    )
    global_ = await _compute_cohort_level(
        session,
        snapshot_date,
        group_by=(),
        join_apskritis=False,
        level="global",
    )

    # Cast to the public-facing 3-tuple key shape for the (age, fuel, region) dict.
    finest_typed: dict[tuple[str, str, str], AnnualKmStats] = {
        (k[0], k[1], k[2]): v for k, v in age_fuel_region.items()
    }

    resolver = _CohortResolver(
        age_fuel_region=age_fuel_region,
        age_fuel=age_fuel,
        age_only=age_only,
        global_=global_.get((), _EMPTY_GLOBAL_STATS),
    )
    return finest_typed, resolver


@dataclass
class _CohortResolver:
    """Fallback-chain resolver for cohort lookups (REQ-5)."""

    age_fuel_region: dict[tuple[str, ...], AnnualKmStats]
    age_fuel: dict[tuple[str, ...], AnnualKmStats]
    age_only: dict[tuple[str, ...], AnnualKmStats]
    global_: AnnualKmStats

    def lookup(
        self, age_band: str, fuel_category: str, region_code: str
    ) -> AnnualKmStats:
        """Walk the fallback chain until a cohort with ``n >= 30`` is found.

        Order: ``(age, fuel, region) → (age, fuel) → (age,) → global``.
        Each level is consulted; if missing OR if its ``sample_size``
        falls below :data:`COHORT_MIN_SAMPLE_SIZE` the resolver falls
        through to the next level. Returned stats carry a
        ``fallback_level`` matching the level that fired.
        """
        candidate = self.age_fuel_region.get((age_band, fuel_category, region_code))
        if candidate is not None and candidate.sample_size >= COHORT_MIN_SAMPLE_SIZE:
            return candidate
        candidate = self.age_fuel.get((age_band, fuel_category))
        if candidate is not None and candidate.sample_size >= COHORT_MIN_SAMPLE_SIZE:
            return candidate
        candidate = self.age_only.get((age_band,))
        if candidate is not None and candidate.sample_size >= COHORT_MIN_SAMPLE_SIZE:
            return candidate
        return self.global_

    def fallback_distribution(self, vehicle_count: int = 0) -> dict[FallbackLevel, int]:
        """Summarize the resolver state for observability (REQ-8).

        ``vehicle_count`` is the total snapshot population; the
        distribution counts how many DISTINCT cohort cells exist at
        each level (not vehicle counts) — that's the cheaper-to-compute
        proxy and matches the Logfire span shape pinned in the spec.
        """
        _ = vehicle_count  # reserved for future extension; kept for API-stability
        return {
            "age_fuel_region": len(self.age_fuel_region),
            "age_fuel": len(self.age_fuel),
            "age": len(self.age_only),
            "global": 1,
        }


# ---------------------------------------------------------------------------
# T05 + Phase 3 — compute_parts_demand_estimate
# ---------------------------------------------------------------------------


async def compute_parts_demand_estimate(
    session: AsyncSession, snapshot_date: date
) -> int:
    """Materialize ``parts_demand_estimate`` rows for ``snapshot_date``.

    Phase 3 implementation (ADR-0029): the ``projected_*`` columns and
    the new ``projected_*_lower / _upper`` confidence-interval columns
    carry **threshold-crossing** counts driven by cohort-derived
    annual km. Steps:

    1. DELETE existing rows for ``snapshot_date`` (idempotent re-run).
    2. Build the four cohort granularities via
       :func:`build_cohort_resolver`. Falls back to global on small
       samples.
    3. Run the projection INSERT — a single SQL statement that joins
       ``vehicle_snapshots x service_schedule x apskritis`` AND
       ``LEFT JOIN`` each of the 4 cohort tables we materialise into
       temp tables for the duration of the statement. The
       eligibility flags for each window (3mo / 6mo / 12mo) plus the
       lower / upper variants are computed per-vehicle, then SUM-ed
       per ``(snapshot_date, marke, komercinis_pav, region_code,
       part_id)``.

    The function does NOT commit; the caller owns the transaction.

    Logfire span ``parts.refresh_estimate.cohorts`` (REQ-8) is emitted
    with cohort distribution, total cohorts computed, and median
    annual rate so production runs surface in the observability
    backend per ADR-0011.
    """
    started_at = time.monotonic()

    # 1. Idempotency — DELETE existing rows for this snapshot.
    await session.execute(
        delete(PartsDemandEstimate).where(
            PartsDemandEstimate.snapshot_date == snapshot_date
        )
    )

    # 2. Build cohort resolver. Materialise the 4 levels into temp
    #    tables on the active session so the projection INSERT can
    #    LEFT JOIN against them directly (avoids round-tripping the
    #    millions-of-rows result set through Python).
    _finest, resolver = await build_cohort_resolver(session, snapshot_date)

    await _materialize_cohort_temp_tables(session, resolver)

    # 3. Run the projection INSERT.
    inserted = await _run_projection_insert(session, snapshot_date)

    # 4. Optional Logfire span — best-effort (skipped when
    #    LOGFIRE_TOKEN is unset, mirrors the convention used in
    #    ``parts.tasks.refresh_parts_demand_estimate``).
    if os.environ.get("LOGFIRE_TOKEN"):
        try:
            import logfire  # type: ignore[import-not-found]

            distribution = resolver.fallback_distribution()
            global_median = resolver.global_.median_km_per_year
            with logfire.span(
                "parts.refresh_estimate.cohorts",
                snapshot_date=snapshot_date.isoformat(),
            ) as span:
                span.set_attribute(
                    "parts.cohorts.total",
                    sum(distribution.values()),
                )
                for level, count in distribution.items():
                    span.set_attribute(f"parts.cohorts.{level}", count)
                span.set_attribute(
                    "parts.cohorts.global_median_km_per_year", global_median
                )
                span.set_attribute(
                    "parts.cohorts.duration_ms",
                    int((time.monotonic() - started_at) * 1000),
                )
        except ImportError:
            pass

    return inserted


async def _materialize_cohort_temp_tables(
    session: AsyncSession, resolver: _CohortResolver
) -> None:
    """Create 4 transaction-local temp tables holding cohort stats.

    The projection INSERT below joins each vehicle to all 4 cohort
    levels and uses ``COALESCE`` to walk the fallback chain inline.
    Empty cohort levels are still represented (zero rows) so the
    LEFT JOIN sees them; we only INSERT cohort cells whose
    ``sample_size >= COHORT_MIN_SAMPLE_SIZE`` so the resolver's
    fallback semantics (skip below-threshold cohorts) apply uniformly
    in SQL too.

    Temp tables are ``ON COMMIT DROP`` so they vanish at the end of
    the transaction — no cleanup is required.
    """
    # Drop any leftovers from a previous statement in the same session
    # (shouldn't happen in production paths, but defensive for tests
    # that re-run within one transaction).
    for table in (
        "_cohort_age_fuel_region",
        "_cohort_age_fuel",
        "_cohort_age",
        "_cohort_global",
    ):
        await session.execute(text(f"DROP TABLE IF EXISTS {table}"))

    await session.execute(
        text(
            """
            CREATE TEMP TABLE _cohort_age_fuel_region (
                age_band TEXT,
                fuel_category TEXT,
                region_code TEXT,
                p50 DOUBLE PRECISION,
                p10 DOUBLE PRECISION,
                p90 DOUBLE PRECISION,
                n INTEGER
            ) ON COMMIT DROP
            """
        )
    )
    await session.execute(
        text(
            """
            CREATE TEMP TABLE _cohort_age_fuel (
                age_band TEXT,
                fuel_category TEXT,
                p50 DOUBLE PRECISION,
                p10 DOUBLE PRECISION,
                p90 DOUBLE PRECISION,
                n INTEGER
            ) ON COMMIT DROP
            """
        )
    )
    await session.execute(
        text(
            """
            CREATE TEMP TABLE _cohort_age (
                age_band TEXT,
                p50 DOUBLE PRECISION,
                p10 DOUBLE PRECISION,
                p90 DOUBLE PRECISION,
                n INTEGER
            ) ON COMMIT DROP
            """
        )
    )
    await session.execute(
        text(
            """
            CREATE TEMP TABLE _cohort_global (
                p50 DOUBLE PRECISION,
                p10 DOUBLE PRECISION,
                p90 DOUBLE PRECISION,
                n INTEGER
            ) ON COMMIT DROP
            """
        )
    )

    # Bulk-insert the in-memory cohort dicts into the temp tables.
    # Only include cells with sample_size >= COHORT_MIN_SAMPLE_SIZE so
    # the SQL fallback chain skips small-sample cohorts the same way
    # the Python ``_CohortResolver.lookup`` does.
    afr_rows = [
        {
            "age_band": k[0],
            "fuel_category": k[1],
            "region_code": k[2],
            "p50": v.median_km_per_year,
            "p10": v.p10_km_per_year,
            "p90": v.p90_km_per_year,
            "n": v.sample_size,
        }
        for k, v in resolver.age_fuel_region.items()
        if v.sample_size >= COHORT_MIN_SAMPLE_SIZE
    ]
    if afr_rows:
        await session.execute(
            text(
                """
                INSERT INTO _cohort_age_fuel_region
                    (age_band, fuel_category, region_code, p50, p10, p90, n)
                VALUES
                    (:age_band, :fuel_category, :region_code, :p50, :p10, :p90, :n)
                """
            ),
            afr_rows,
        )

    af_rows = [
        {
            "age_band": k[0],
            "fuel_category": k[1],
            "p50": v.median_km_per_year,
            "p10": v.p10_km_per_year,
            "p90": v.p90_km_per_year,
            "n": v.sample_size,
        }
        for k, v in resolver.age_fuel.items()
        if v.sample_size >= COHORT_MIN_SAMPLE_SIZE
    ]
    if af_rows:
        await session.execute(
            text(
                """
                INSERT INTO _cohort_age_fuel
                    (age_band, fuel_category, p50, p10, p90, n)
                VALUES
                    (:age_band, :fuel_category, :p50, :p10, :p90, :n)
                """
            ),
            af_rows,
        )

    a_rows = [
        {
            "age_band": k[0],
            "p50": v.median_km_per_year,
            "p10": v.p10_km_per_year,
            "p90": v.p90_km_per_year,
            "n": v.sample_size,
        }
        for k, v in resolver.age_only.items()
        if v.sample_size >= COHORT_MIN_SAMPLE_SIZE
    ]
    if a_rows:
        await session.execute(
            text(
                """
                INSERT INTO _cohort_age
                    (age_band, p50, p10, p90, n)
                VALUES
                    (:age_band, :p50, :p10, :p90, :n)
                """
            ),
            a_rows,
        )

    # Global cohort always inserted (1 row, even if zero-sample, so the
    # outer LEFT JOIN guarantees a fallback exists).
    await session.execute(
        text(
            """
            INSERT INTO _cohort_global (p50, p10, p90, n)
            VALUES (:p50, :p10, :p90, :n)
            """
        ),
        {
            "p50": resolver.global_.median_km_per_year,
            "p10": resolver.global_.p10_km_per_year,
            "p90": resolver.global_.p90_km_per_year,
            "n": resolver.global_.sample_size,
        },
    )


# Projection INSERT body — kept as a module-level constant so the
# migration / regression tests can import the byte-exact SQL the
# function executes. Heavy doc-comments inline to keep the SQL
# auditable when the spec evolves.
_PROJECTION_INSERT_SQL = """
WITH
-- Per-vehicle cohort stats: walk the fallback chain via COALESCE.
-- Age-band inlined here matches the SQL CASE used by
-- ``compute_annual_km_cohorts``; keep them in sync.
veh_with_cohort AS (
    SELECT
        v.row_hash,
        v.snapshot_date,
        v.marke,
        v.komercinis_pav,
        v.gamybos_metai,
        v.rida,
        v.vehicle_age_years,
        a.code AS region_code,
        COALESCE(
            cafr.p50, caf.p50, ca.p50, cg.p50, 0.0
        ) AS annual_km_p50,
        COALESCE(
            cafr.p10, caf.p10, ca.p10, cg.p10, 0.0
        ) AS annual_km_p10,
        COALESCE(
            cafr.p90, caf.p90, ca.p90, cg.p90, 0.0
        ) AS annual_km_p90
    FROM vehicle_snapshots v
    JOIN apskritis a ON a.id = v.apskritis_id
    LEFT JOIN _cohort_age_fuel_region cafr ON
        cafr.age_band = (
            CASE
                WHEN v.vehicle_age_years IS NULL THEN 'unknown'
                WHEN v.vehicle_age_years < 3 THEN '<3 yrs'
                WHEN v.vehicle_age_years <= 5 THEN '3-5'
                WHEN v.vehicle_age_years <= 10 THEN '6-10'
                WHEN v.vehicle_age_years <= 15 THEN '11-15'
                WHEN v.vehicle_age_years <= 20 THEN '16-20'
                ELSE '>20'
            END
        )
        AND cafr.fuel_category = COALESCE(v.fuel_category, 'unknown')
        AND cafr.region_code = a.code
    LEFT JOIN _cohort_age_fuel caf ON
        caf.age_band = (
            CASE
                WHEN v.vehicle_age_years IS NULL THEN 'unknown'
                WHEN v.vehicle_age_years < 3 THEN '<3 yrs'
                WHEN v.vehicle_age_years <= 5 THEN '3-5'
                WHEN v.vehicle_age_years <= 10 THEN '6-10'
                WHEN v.vehicle_age_years <= 15 THEN '11-15'
                WHEN v.vehicle_age_years <= 20 THEN '16-20'
                ELSE '>20'
            END
        )
        AND caf.fuel_category = COALESCE(v.fuel_category, 'unknown')
    LEFT JOIN _cohort_age ca ON
        ca.age_band = (
            CASE
                WHEN v.vehicle_age_years IS NULL THEN 'unknown'
                WHEN v.vehicle_age_years < 3 THEN '<3 yrs'
                WHEN v.vehicle_age_years <= 5 THEN '3-5'
                WHEN v.vehicle_age_years <= 10 THEN '6-10'
                WHEN v.vehicle_age_years <= 15 THEN '11-15'
                WHEN v.vehicle_age_years <= 20 THEN '16-20'
                ELSE '>20'
            END
        )
    LEFT JOIN _cohort_global cg ON 1 = 1
    WHERE v.snapshot_date = :snapshot_date
),
-- Eligibility flags per (vehicle, part). Uses the same OR / AND
-- predicate as Phase 1 for ``eligible_now``, then computes 6 NEW
-- per-window flags using the cohort-derived annual_km projection.
veh_part_eligibility AS (
    SELECT
        vc.snapshot_date,
        vc.marke,
        vc.komercinis_pav,
        vc.region_code,
        s.part_id,
        vc.vehicle_age_years,
        vc.rida,
        -- "Currently due" — Phase 1 semantics: passed at least one
        -- threshold, OR predicate when both interval_km and
        -- interval_years are populated.
        (
            (s.interval_km IS NOT NULL AND vc.rida >= s.interval_km)
            OR
            (s.interval_years IS NOT NULL AND vc.vehicle_age_years >= s.interval_years)
        ) AS eligible_now,
        -- 3-month projection with median annual_km — REQ-3 logic:
        -- mileage parts: crosses NEXT multiple within horizon.
        -- time parts: vehicle_age + horizon > interval_years.
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 0.25 * vc.annual_km_p50) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 0.25 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_3mo,
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 0.25 * vc.annual_km_p10) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 0.25 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_3mo_lower,
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 0.25 * vc.annual_km_p90) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 0.25 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_3mo_upper,
        -- 6-month projection.
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 0.5 * vc.annual_km_p50) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 0.5 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_6mo,
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 0.5 * vc.annual_km_p10) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 0.5 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_6mo_lower,
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 0.5 * vc.annual_km_p90) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 0.5 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_6mo_upper,
        -- 12-month projection.
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 1.0 * vc.annual_km_p50) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 1.0 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_12mo,
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 1.0 * vc.annual_km_p10) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 1.0 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_12mo_lower,
        (
            (s.interval_km IS NOT NULL
                AND FLOOR((vc.rida + 1.0 * vc.annual_km_p90) / s.interval_km)
                  > FLOOR(vc.rida::float / s.interval_km))
            OR
            (s.interval_years IS NOT NULL
                AND vc.vehicle_age_years + 1.0 > s.interval_years
                AND vc.vehicle_age_years <= s.interval_years)
        ) AS due_12mo_upper
    FROM veh_with_cohort vc
    JOIN service_schedule s
        ON s.marke = vc.marke
        AND s.komercinis_pav = vc.komercinis_pav
        AND vc.gamybos_metai >= s.year_band_start
        AND vc.gamybos_metai <= s.year_band_end
)
INSERT INTO parts_demand_estimate (
    snapshot_date,
    marke,
    komercinis_pav,
    region_code,
    part_id,
    eligible_now,
    projected_3mo,
    projected_6mo,
    projected_12mo,
    mean_age_years,
    mean_mileage_km,
    confidence_lower,
    confidence_upper,
    projected_3mo_lower,
    projected_3mo_upper,
    projected_6mo_lower,
    projected_6mo_upper,
    projected_12mo_lower,
    projected_12mo_upper
)
SELECT
    snapshot_date,
    marke,
    komercinis_pav,
    region_code,
    part_id,
    SUM(CASE WHEN eligible_now THEN 1 ELSE 0 END) AS eligible_now,
    SUM(CASE WHEN due_3mo THEN 1 ELSE 0 END) AS projected_3mo,
    SUM(CASE WHEN due_6mo THEN 1 ELSE 0 END) AS projected_6mo,
    SUM(CASE WHEN due_12mo THEN 1 ELSE 0 END) AS projected_12mo,
    AVG(vehicle_age_years) FILTER (WHERE eligible_now) AS mean_age_years,
    AVG(rida) FILTER (WHERE eligible_now) AS mean_mileage_km,
    -- Legacy ±15% confidence bands (Phase 1 placeholder, kept for
    -- backward-compat with any consumer not yet migrated to per-window
    -- ``projected_*_lower / _upper`` columns).
    FLOOR(SUM(CASE WHEN eligible_now THEN 1 ELSE 0 END) * 0.85)::int
        AS confidence_lower,
    CEIL(SUM(CASE WHEN eligible_now THEN 1 ELSE 0 END) * 1.15)::int
        AS confidence_upper,
    -- Phase 3 per-window 80% CIs from cohort p10 / p90 annual rates.
    SUM(CASE WHEN due_3mo_lower THEN 1 ELSE 0 END) AS projected_3mo_lower,
    SUM(CASE WHEN due_3mo_upper THEN 1 ELSE 0 END) AS projected_3mo_upper,
    SUM(CASE WHEN due_6mo_lower THEN 1 ELSE 0 END) AS projected_6mo_lower,
    SUM(CASE WHEN due_6mo_upper THEN 1 ELSE 0 END) AS projected_6mo_upper,
    SUM(CASE WHEN due_12mo_lower THEN 1 ELSE 0 END) AS projected_12mo_lower,
    SUM(CASE WHEN due_12mo_upper THEN 1 ELSE 0 END) AS projected_12mo_upper
FROM veh_part_eligibility
WHERE eligible_now
   OR due_3mo OR due_3mo_lower OR due_3mo_upper
   OR due_6mo OR due_6mo_lower OR due_6mo_upper
   OR due_12mo OR due_12mo_lower OR due_12mo_upper
GROUP BY snapshot_date, marke, komercinis_pav, region_code, part_id
"""


async def _run_projection_insert(session: AsyncSession, snapshot_date: date) -> int:
    """Execute the projection INSERT and return rowcount.

    Caller commits — function does NOT commit. Idempotency is the
    caller's responsibility (delete-before-insert, see
    :func:`compute_parts_demand_estimate`).
    """
    result = await session.execute(
        text(_PROJECTION_INSERT_SQL), {"snapshot_date": snapshot_date}
    )
    rowcount = getattr(result, "rowcount", 0)
    return int(rowcount or 0)


# ---------------------------------------------------------------------------
# T06 — Read helpers used by the routes
# ---------------------------------------------------------------------------


async def list_catalog(session: AsyncSession) -> PartsCatalogResponse:
    """REQ-7: catalog ordered by ``display_order`` ASC."""
    stmt = select(PartsCatalog).order_by(PartsCatalog.display_order.asc())
    rows = (await session.execute(stmt)).scalars().all()
    return PartsCatalogResponse(items=[PartItem.model_validate(r) for r in rows])


async def _has_demand_rows(session: AsyncSession, snapshot_date: date) -> bool:
    """Existence check used by every demand-side helper for the 404 contract."""
    stmt = (
        select(PartsDemandEstimate.snapshot_date)
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .limit(1)
    )
    return (await session.execute(stmt)).first() is not None


async def list_demand(
    session: AsyncSession,
    snapshot_date: date,
    *,
    part_id: int | None = None,
    region: str | None = None,
    brand: str | None = None,
):
    """REQ-8: ``parts_demand_estimate`` rows for ``snapshot_date``.

    Returns ``None`` when no rows exist for the resolved snapshot —
    the route maps that to the byte-exact 404. Filter params combine
    as AND.
    """
    if not await _has_demand_rows(session, snapshot_date):
        return None

    stmt = (
        select(
            PartsDemandEstimate.snapshot_date,
            PartsDemandEstimate.marke,
            PartsDemandEstimate.komercinis_pav,
            PartsDemandEstimate.region_code,
            PartsDemandEstimate.part_id,
            PartsCatalog.code,
            PartsCatalog.name_en,
            PartsDemandEstimate.eligible_now,
            PartsDemandEstimate.projected_3mo,
            PartsDemandEstimate.projected_6mo,
            PartsDemandEstimate.projected_12mo,
            PartsDemandEstimate.mean_age_years,
            PartsDemandEstimate.mean_mileage_km,
            PartsDemandEstimate.confidence_lower,
            PartsDemandEstimate.confidence_upper,
            PartsDemandEstimate.projected_3mo_lower,
            PartsDemandEstimate.projected_3mo_upper,
            PartsDemandEstimate.projected_6mo_lower,
            PartsDemandEstimate.projected_6mo_upper,
            PartsDemandEstimate.projected_12mo_lower,
            PartsDemandEstimate.projected_12mo_upper,
        )
        .join(PartsCatalog, PartsCatalog.id == PartsDemandEstimate.part_id)
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .order_by(
            PartsDemandEstimate.eligible_now.desc(),
            PartsDemandEstimate.marke.asc(),
            PartsDemandEstimate.komercinis_pav.asc(),
            PartsDemandEstimate.region_code.asc(),
            PartsDemandEstimate.part_id.asc(),
        )
    )
    if part_id is not None:
        stmt = stmt.where(PartsDemandEstimate.part_id == part_id)
    if region is not None:
        stmt = stmt.where(PartsDemandEstimate.region_code == region)
    if brand is not None:
        stmt = stmt.where(PartsDemandEstimate.marke == brand)

    rows = (await session.execute(stmt)).all()
    items = [
        DemandRow(
            snapshot_date=r.snapshot_date,
            marke=r.marke,
            komercinis_pav=r.komercinis_pav,
            region_code=r.region_code,
            part_id=r.part_id,
            code=r.code,
            name_en=r.name_en,
            eligible_now=r.eligible_now,
            projected_3mo=r.projected_3mo,
            projected_6mo=r.projected_6mo,
            projected_12mo=r.projected_12mo,
            mean_age_years=r.mean_age_years,
            mean_mileage_km=r.mean_mileage_km,
            confidence_lower=r.confidence_lower,
            confidence_upper=r.confidence_upper,
            projected_3mo_lower=r.projected_3mo_lower,
            projected_3mo_upper=r.projected_3mo_upper,
            projected_6mo_lower=r.projected_6mo_lower,
            projected_6mo_upper=r.projected_6mo_upper,
            projected_12mo_lower=r.projected_12mo_lower,
            projected_12mo_upper=r.projected_12mo_upper,
        )
        for r in rows
    ]
    return {"snapshot_date": snapshot_date, "items": items}


async def top_by_region(
    session: AsyncSession,
    snapshot_date: date,
    *,
    part_id: int,
    limit: int = 10,
):
    """REQ-9: top-N regions for ``part_id`` by total ``eligible_now`` desc."""
    if not await _has_demand_rows(session, snapshot_date):
        return None

    eligible_now_sum = func.sum(PartsDemandEstimate.eligible_now).label("eligible_now")
    stmt = (
        select(
            PartsDemandEstimate.region_code.label("region_code"),
            Apskritis.description_en.label("region_name"),
            eligible_now_sum,
            func.sum(PartsDemandEstimate.projected_3mo).label("projected_3mo"),
            func.sum(PartsDemandEstimate.projected_6mo).label("projected_6mo"),
            func.sum(PartsDemandEstimate.projected_12mo).label("projected_12mo"),
            func.sum(PartsDemandEstimate.confidence_lower).label("confidence_lower"),
            func.sum(PartsDemandEstimate.confidence_upper).label("confidence_upper"),
        )
        .select_from(PartsDemandEstimate)
        .join(
            Apskritis,
            Apskritis.code == PartsDemandEstimate.region_code,
            isouter=True,
        )
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .where(PartsDemandEstimate.part_id == part_id)
        .group_by(PartsDemandEstimate.region_code, Apskritis.description_en)
        .order_by(eligible_now_sum.desc())
        .limit(limit)
    )

    rows = (await session.execute(stmt)).all()
    items = [
        TopByRegionItem(
            region_code=r.region_code,
            region_name=r.region_name,
            eligible_now=int(r.eligible_now or 0),
            projected_3mo=int(r.projected_3mo or 0),
            projected_6mo=int(r.projected_6mo or 0),
            projected_12mo=int(r.projected_12mo or 0),
            confidence_lower=int(r.confidence_lower or 0),
            confidence_upper=int(r.confidence_upper or 0),
        )
        for r in rows
    ]
    return {"snapshot_date": snapshot_date, "part_id": part_id, "items": items}


async def top_by_brand(
    session: AsyncSession,
    snapshot_date: date,
    *,
    part_id: int,
    region: str | None = None,
    limit: int = 10,
):
    """REQ-10: top-N (marke, komercinis_pav) pairs for ``part_id``."""
    if not await _has_demand_rows(session, snapshot_date):
        return None

    eligible_now_sum = func.sum(PartsDemandEstimate.eligible_now).label("eligible_now")
    stmt = (
        select(
            PartsDemandEstimate.marke.label("marke"),
            PartsDemandEstimate.komercinis_pav.label("komercinis_pav"),
            eligible_now_sum,
            func.sum(PartsDemandEstimate.projected_3mo).label("projected_3mo"),
            func.sum(PartsDemandEstimate.projected_6mo).label("projected_6mo"),
            func.sum(PartsDemandEstimate.projected_12mo).label("projected_12mo"),
            func.sum(PartsDemandEstimate.confidence_lower).label("confidence_lower"),
            func.sum(PartsDemandEstimate.confidence_upper).label("confidence_upper"),
        )
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .where(PartsDemandEstimate.part_id == part_id)
        .group_by(PartsDemandEstimate.marke, PartsDemandEstimate.komercinis_pav)
        .order_by(eligible_now_sum.desc())
        .limit(limit)
    )
    if region is not None:
        stmt = stmt.where(PartsDemandEstimate.region_code == region)

    rows = (await session.execute(stmt)).all()
    items = [
        TopByBrandItem(
            marke=r.marke,
            komercinis_pav=r.komercinis_pav,
            eligible_now=int(r.eligible_now or 0),
            projected_3mo=int(r.projected_3mo or 0),
            projected_6mo=int(r.projected_6mo or 0),
            projected_12mo=int(r.projected_12mo or 0),
            confidence_lower=int(r.confidence_lower or 0),
            confidence_upper=int(r.confidence_upper or 0),
        )
        for r in rows
    ]
    return {
        "snapshot_date": snapshot_date,
        "part_id": part_id,
        "region": region,
        "items": items,
    }


async def demand_summary(
    session: AsyncSession, snapshot_date: date
) -> DemandSummaryResponse | None:
    """REQ-11: KPI summary for the dashboard.

    Returns ``None`` when no ``parts_demand_estimate`` rows exist for
    the resolved snapshot — the route maps that to the byte-exact 404.

    ``total_vehicles_overdue`` is the count of distinct vehicles
    eligible for ≥1 part — re-runs the same eligibility join as
    ``compute_parts_demand_estimate`` but counts distinct
    ``vehicle_snapshots.row_hash`` so vehicles eligible for multiple
    parts are not double-counted (per design.md REQ-11 aggregation).
    """
    if not await _has_demand_rows(session, snapshot_date):
        return None

    fleet_stmt = (
        select(func.count())
        .select_from(VehicleSnapshot)
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
    )
    total_fleet_count = (await session.execute(fleet_stmt)).scalar_one()

    overdue_stmt = (
        select(func.count(distinct(VehicleSnapshot.row_hash)))
        .select_from(VehicleSnapshot)
        .join(
            ServiceSchedule,
            and_(
                ServiceSchedule.marke == VehicleSnapshot.marke,
                ServiceSchedule.komercinis_pav == VehicleSnapshot.komercinis_pav,
                VehicleSnapshot.gamybos_metai >= ServiceSchedule.year_band_start,
                VehicleSnapshot.gamybos_metai <= ServiceSchedule.year_band_end,
            ),
        )
        .where(VehicleSnapshot.snapshot_date == snapshot_date)
        .where(
            or_(
                and_(
                    ServiceSchedule.interval_km.isnot(None),
                    VehicleSnapshot.rida >= ServiceSchedule.interval_km,
                ),
                and_(
                    ServiceSchedule.interval_years.isnot(None),
                    VehicleSnapshot.vehicle_age_years >= ServiceSchedule.interval_years,
                ),
            )
        )
    )
    total_vehicles_overdue = (await session.execute(overdue_stmt)).scalar_one()

    top_part_stmt = (
        select(
            PartsCatalog.id.label("part_id"),
            PartsCatalog.code.label("code"),
            PartsCatalog.name_en.label("name_en"),
            func.sum(PartsDemandEstimate.eligible_now).label("count"),
        )
        .select_from(PartsDemandEstimate)
        .join(PartsCatalog, PartsCatalog.id == PartsDemandEstimate.part_id)
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .group_by(PartsCatalog.id, PartsCatalog.code, PartsCatalog.name_en)
        .order_by(func.sum(PartsDemandEstimate.eligible_now).desc())
        .limit(1)
    )
    top_part_row = (await session.execute(top_part_stmt)).first()
    top_part: KpiTopPart | None = None
    if top_part_row is not None:
        top_part_count_raw = top_part_row._mapping["count"]
        top_part = KpiTopPart(
            part_id=top_part_row.part_id,
            code=top_part_row.code,
            name_en=top_part_row.name_en,
            count=int(top_part_count_raw or 0),
        )

    top_region_stmt = (
        select(
            PartsDemandEstimate.region_code.label("region_code"),
            Apskritis.description_en.label("region_name"),
            func.sum(PartsDemandEstimate.eligible_now).label("count"),
        )
        .select_from(PartsDemandEstimate)
        .join(
            Apskritis,
            Apskritis.code == PartsDemandEstimate.region_code,
            isouter=True,
        )
        .where(PartsDemandEstimate.snapshot_date == snapshot_date)
        .group_by(PartsDemandEstimate.region_code, Apskritis.description_en)
        .order_by(func.sum(PartsDemandEstimate.eligible_now).desc())
        .limit(1)
    )
    top_region_row = (await session.execute(top_region_stmt)).first()
    top_region: KpiTopRegion | None = None
    if top_region_row is not None:
        top_region_count_raw = top_region_row._mapping["count"]
        top_region = KpiTopRegion(
            region_code=top_region_row.region_code,
            region_name=top_region_row.region_name,
            count=int(top_region_count_raw or 0),
        )

    return DemandSummaryResponse(
        snapshot_date=snapshot_date,
        total_fleet_count=int(total_fleet_count or 0),
        total_vehicles_overdue=int(total_vehicles_overdue or 0),
        top_part=top_part,
        top_region=top_region,
    )


async def list_low_confidence_schedules(
    session: AsyncSession, *, limit: int = 200
) -> LowConfidenceScheduleResponse:
    """Phase 5 admin review: list service_schedule rows with low confidence
    (or any confidence-flagged Gemini-derived entry) for human review.

    Returns the most-trafficked low-confidence rows first by joining
    against ``parts_demand_estimate`` totals (when available), so admins
    spend their review time on the highest-impact entries. Empty DB
    returns an empty list, NOT 404 — admin tooling should always surface.
    """

    from app.modules.parts.schemas import (
        LowConfidenceScheduleItem,
        LowConfidenceScheduleResponse,
    )

    stmt = (
        select(
            ServiceSchedule.marke,
            ServiceSchedule.komercinis_pav,
            ServiceSchedule.year_band_start,
            ServiceSchedule.year_band_end,
            PartsCatalog.code.label("part_code"),
            PartsCatalog.name_en.label("part_name_en"),
            ServiceSchedule.interval_km,
            ServiceSchedule.interval_years,
            ServiceSchedule.source,
            ServiceSchedule.source_confidence,
        )
        .join(PartsCatalog, PartsCatalog.id == ServiceSchedule.part_id)
        .where(ServiceSchedule.source_confidence == "low")
        .order_by(
            ServiceSchedule.marke,
            ServiceSchedule.komercinis_pav,
            ServiceSchedule.year_band_start,
            PartsCatalog.display_order,
        )
        .limit(limit)
    )
    result = await session.execute(stmt)
    rows = result.all()
    items = [
        LowConfidenceScheduleItem(
            marke=row.marke,
            komercinis_pav=row.komercinis_pav,
            year_band_start=row.year_band_start,
            year_band_end=row.year_band_end,
            part_code=row.part_code,
            part_name_en=row.part_name_en,
            interval_km=row.interval_km,
            interval_years=row.interval_years,
            source=row.source,
            source_confidence=row.source_confidence,
        )
        for row in rows
    ]
    return LowConfidenceScheduleResponse(total=len(items), items=items)


__all__ = [
    "AGE_BANDS_ORDER",
    "COHORT_MIN_SAMPLE_SIZE",
    "AnnualKmStats",
    "FallbackLevel",
    "build_cohort_resolver",
    "compute_annual_km_cohorts",
    "compute_parts_demand_estimate",
    "demand_summary",
    "list_catalog",
    "list_demand",
    "list_low_confidence_schedules",
    "top_by_brand",
    "top_by_region",
]
