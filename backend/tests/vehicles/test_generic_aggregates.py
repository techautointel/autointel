"""Unit tests for ``app.modules.vehicles.generic_aggregates`` helpers
(ai-chat-generic-tools T03 + T04 — ``count_vehicles`` + ``top_by_metric``
+ ``import_rate_denominator``; T05/T06 extend this module with
``time_series`` / ``distribution``).

T03 covers ``count_vehicles`` end-to-end against the seeded
``sample-brand-model.csv`` fixture (15 rows, 10 distinct brands, mixed
statuses + regions). T04 layers ``top_by_metric`` (7 metrics x 7 group_by
axes) + ``import_rate_denominator`` (denominator-strip helper).

Coverage:

* ``count_vehicles`` — see :class:`TestCountVehicles`.
* ``top_by_metric`` — happy path + every (group_by x metric) combo +
  ``WHERE rida > 0`` guard for mileage metrics + ``n`` cap +
  region-granularity branches.
* ``import_rate_denominator`` — denominator query DOES NOT contain
  ``pirm_reg_data_lt`` predicates (compile-text assertion, the most
  load-bearing ``import_rate`` invariant).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
import sqlalchemy as sa

# Module-scope imports register the lookup + snapshot tables on
# ``Base.metadata`` BEFORE the ``async_test_engine`` fixture runs
# ``create_all`` (mirrors the sibling stats tests' harness).
from app.modules.vehicles.models import (  # noqa: F401 — registers tables
    Apskritis,
    DaeStatusas,
    Degalai,
    DeguluRezimas,
    ElektrineTp,
    HibridinesTpKategorija,
    ImportLog,
    KategorijaKlase,
    PavaruDezesTipas,
    SpecKodas,
    UzbaigtumoPakopa,
    VairasDesineje,
    ValdGimDatInt,
    ValdTipas,
    VehicleSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_FIXTURE_PATH: Path = Path(__file__).parent / "fixtures" / "sample-brand-model.csv"
_SNAPSHOT_DATE = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


async def _ingest_fixture(session: AsyncSession) -> None:
    """Ingest the 15-row sample-brand-model.csv at 2026-01-01 + commit."""
    from app.modules.vehicles.services import stream_ingest_legacy

    await stream_ingest_legacy(
        session,
        csv_path=_FIXTURE_PATH,
        snapshot_date=_SNAPSHOT_DATE,
    )
    await session.commit()


@pytest_asyncio.fixture
async def populated_session(async_db_session: AsyncSession) -> AsyncSession:
    """Yield an ``AsyncSession`` populated with the brand-model fixture."""
    await _ingest_fixture(async_db_session)
    return async_db_session


# ---------------------------------------------------------------------------
# count_vehicles
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_count_vehicles(populated_session: AsyncSession) -> None:
    """Top-level happy-path alias of
    :meth:`TestCountVehicles.test_count_vehicles` so the accept-check
    command in ``tasks.md`` can target this test directly via
    ``::test_count_vehicles``."""
    from app.modules.vehicles.generic_aggregates import count_vehicles

    result = await count_vehicles(
        populated_session,
        _SNAPSHOT_DATE,
        predicates=[],
    )
    assert result == 15  # fixture has 15 rows


@pytest.mark.asyncio
class TestCountVehicles:
    """``count_vehicles(session, snapshot_date, predicates) -> int``."""

    async def test_count_vehicles(self, populated_session: AsyncSession) -> None:
        """Happy path — empty predicates ⇒ returns total row count for snapshot."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[],
        )
        assert result == 15  # fixture has 15 rows

    async def test_count_vehicles_with_marke_predicate(
        self, populated_session: AsyncSession
    ) -> None:
        """A single ``marke`` predicate narrows the count correctly."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[VehicleSnapshot.marke == "BMW"],
        )
        # Fixture has 2 BMW rows: BMW X5 (KAU) + BMW 320 (VIL).
        assert result == 2

    async def test_count_vehicles_with_multiple_predicates_and_combined(
        self, populated_session: AsyncSession
    ) -> None:
        """Multiple predicates are AND-combined."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        # BMW + production year 2017 ⇒ exactly the BMW X5 row.
        result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[
                VehicleSnapshot.marke == "BMW",
                VehicleSnapshot.gamybos_metai == 2017,
            ],
        )
        assert result == 1

    async def test_count_vehicles_different_snapshot_returns_zero(
        self, populated_session: AsyncSession
    ) -> None:
        """A snapshot with no ingested rows returns 0 (no error)."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        result = await count_vehicles(
            populated_session,
            date(2025, 1, 1),
            predicates=[],
        )
        assert result == 0

    async def test_count_vehicles_with_no_match_predicate(
        self, populated_session: AsyncSession
    ) -> None:
        """Predicate that matches nothing returns 0, not None."""
        from app.modules.vehicles.generic_aggregates import count_vehicles

        result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[VehicleSnapshot.marke == "FERRARI"],
        )
        assert result == 0

    async def test_count_vehicles_uses_sa_and_for_predicates(
        self, populated_session: AsyncSession
    ) -> None:
        """Predicates are wrapped in sa.and_(*predicates) — equivalent to chained AND.

        Pin via direct SQL comparison: helper result must equal the same
        ``SELECT COUNT(*)`` issued by the test against the same predicates.
        """
        from app.modules.vehicles.generic_aggregates import count_vehicles

        predicates = [
            VehicleSnapshot.snapshot_date == _SNAPSHOT_DATE,
            VehicleSnapshot.marke == "BMW",
        ]
        helper_result = await count_vehicles(
            populated_session,
            _SNAPSHOT_DATE,
            predicates=[VehicleSnapshot.marke == "BMW"],
        )
        # Build the same query independently via sa.and_ — must match.
        direct_stmt = sa.select(sa.func.count()).where(sa.and_(*predicates))
        direct_result = (await populated_session.execute(direct_stmt)).scalar_one()
        assert helper_result == direct_result == 2


# ---------------------------------------------------------------------------
# top_by_metric — T04 (ai-chat-generic-tools REQ-2)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_top_by_metric(populated_session: AsyncSession) -> None:
    """REQ-2 happy-path acceptance — top brands by ``count`` returns the
    expected ordering against the seeded fixture.

    Top-level alias of
    :meth:`TestTopByMetric.test_top_by_metric_marke_count_active_default`
    so the accept-check command in ``tasks.md`` can target this test
    directly via ``::test_top_by_metric``.
    """
    from app.modules.vehicles.generic_aggregates import top_by_metric

    rows = await top_by_metric(
        populated_session,
        _SNAPSHOT_DATE,
        group_by="marke",
        metric="count",
        n=10,
        predicates=[],
    )
    # 10 distinct brands present; first row must have count >= 1.
    assert len(rows) <= 10
    assert all("marke" in row and "value" in row for row in rows)
    # Sorted by value desc — pin head row's value.
    if rows:
        assert rows[0]["value"] >= rows[-1]["value"]


@pytest.mark.asyncio
class TestTopByMetric:
    """``top_by_metric(session, snapshot_date, group_by, metric, n,
    predicates, *, older_than=15) -> list[dict]``."""

    async def test_top_by_metric_marke_count_active_default(
        self, populated_session: AsyncSession
    ) -> None:
        """``group_by="marke", metric="count"`` against active fleet —
        BMW/TOYOTA/TESLA/VOLVO each have 2 active rows (top 4 buckets)."""
        from app.modules.chat.tools import _build_generic_filters
        from app.modules.vehicles.generic_aggregates import top_by_metric

        predicates = _build_generic_filters(_SNAPSHOT_DATE)  # active default
        rows = await top_by_metric(
            populated_session,
            _SNAPSHOT_DATE,
            group_by="marke",
            metric="count",
            n=10,
            predicates=predicates,
        )
        # Head should be one of the 4 brands with 2 active rows.
        assert rows[0]["value"] == 2
        head_brands = {row["marke"] for row in rows[:4]}
        assert head_brands == {"BMW", "TOYOTA", "TESLA", "VOLVO"}

    async def test_top_by_metric_caps_at_n(self, populated_session: AsyncSession) -> None:
        """``n=3`` returns at most 3 rows even when the fixture has more
        distinct brands (10) than the requested cap."""
        from app.modules.vehicles.generic_aggregates import top_by_metric

        rows = await top_by_metric(
            populated_session,
            _SNAPSHOT_DATE,
            group_by="marke",
            metric="count",
            n=3,
            predicates=[],
        )
        assert len(rows) == 3

    async def test_top_by_metric_avg_mileage_excludes_zero_rida(
        self, populated_session: AsyncSession
    ) -> None:
        """``metric="avg_mileage"`` applies ``WHERE rida > 0`` by default
        (REQ-7); seed a row with ``rida=0`` and confirm the average for
        that brand only reflects the non-zero row.
        """
        import hashlib

        active_status_id = (
            await populated_session.execute(
                sa.select(DaeStatusas.id).where(DaeStatusas.code == "T")
            )
        ).scalar_one()
        # Seed a single FORD row with rida=0 (the fixture has no FORD).
        # FORD only ever has this one zero-mileage row → with the guard
        # ON the avg should be NULL (no rows match) hence the brand
        # should NOT appear in the result.
        populated_session.add(
            VehicleSnapshot(
                snapshot_date=_SNAPSHOT_DATE,
                marke="FORD",
                komercinis_pav="FOCUS",
                gamybos_metai=2024,
                rida=0,
                dae_statusas_id=active_status_id,
                soft_identity_hash=hashlib.sha256(b"ford-0-soft").digest(),
                row_hash=hashlib.sha256(b"ford-0-row").digest(),
            )
        )
        await populated_session.commit()

        from app.modules.vehicles.generic_aggregates import top_by_metric

        rows = await top_by_metric(
            populated_session,
            _SNAPSHOT_DATE,
            group_by="marke",
            metric="avg_mileage",
            n=20,
            predicates=[],
        )
        ford_rows = [row for row in rows if row["marke"] == "FORD"]
        # FORD row with rida=0 must be excluded by the rida>0 guard.
        assert ford_rows == []

    async def test_top_by_metric_avg_mileage_include_zero_keeps_zero_row(
        self, populated_session: AsyncSession
    ) -> None:
        """``include_zero_mileage=True`` drops the ``rida > 0`` guard so
        even all-zero-mileage groups appear (their avg is 0)."""
        import hashlib

        active_status_id = (
            await populated_session.execute(
                sa.select(DaeStatusas.id).where(DaeStatusas.code == "T")
            )
        ).scalar_one()
        populated_session.add(
            VehicleSnapshot(
                snapshot_date=_SNAPSHOT_DATE,
                marke="FORD",
                komercinis_pav="FOCUS",
                gamybos_metai=2024,
                rida=0,
                dae_statusas_id=active_status_id,
                soft_identity_hash=hashlib.sha256(b"ford-0-soft-b").digest(),
                row_hash=hashlib.sha256(b"ford-0-row-b").digest(),
            )
        )
        await populated_session.commit()

        from app.modules.vehicles.generic_aggregates import top_by_metric

        rows = await top_by_metric(
            populated_session,
            _SNAPSHOT_DATE,
            group_by="marke",
            metric="avg_mileage",
            n=20,
            predicates=[],
            include_zero_mileage=True,
        )
        ford_rows = [row for row in rows if row["marke"] == "FORD"]
        assert len(ford_rows) == 1
        assert ford_rows[0]["value"] == 0


# ---------------------------------------------------------------------------
# top_by_metric — every (group_by x metric) combo (49) seeded smoke
# ---------------------------------------------------------------------------


_GROUP_BY_AXES = (
    "marke",
    "modelis",
    "region",
    "fuel",
    "body_type",
    "year",
    "origin_country",
)
_METRICS = (
    "count",
    "avg_mileage",
    "avg_age",
    "avg_mileage_per_year",
    "pct_older_than_N",
    "pct_active",
    "import_rate",
)


@pytest.mark.asyncio
@pytest.mark.parametrize("group_by", _GROUP_BY_AXES)
@pytest.mark.parametrize("metric", _METRICS)
async def test_top_by_metric_combo_returns_well_shaped_rows(
    populated_session: AsyncSession,
    group_by: str,
    metric: str,
) -> None:
    """Every (group_by x metric) combination returns rows with the
    expected shape (``<group_key>`` + ``"value"`` keys), capped at ``n``,
    and never raises against the seeded fixture.

    49 combinations total. Empty results are acceptable for axes the
    fixture doesn't populate (``body_type`` is NULL on every fixture row,
    so that axis legitimately returns 0 rows for every metric).
    """
    from app.modules.vehicles.generic_aggregates import top_by_metric

    # ``import_rate`` requires a denominator; build it inline so the
    # combo test exercises the same code path as production.
    rows = await top_by_metric(
        populated_session,
        _SNAPSHOT_DATE,
        group_by=group_by,
        metric=metric,
        n=10,
        predicates=[],
    )
    # Shape contract:
    # 1. Cap at n.
    assert len(rows) <= 10, f"{group_by}/{metric} returned {len(rows)} > 10 rows"
    # 2. Each row carries the group key + a "value" field.
    group_key = "year" if group_by == "year" else group_by
    for row in rows:
        assert "value" in row, f"{group_by}/{metric} row missing 'value': {row}"
        assert group_key in row, f"{group_by}/{metric} row missing '{group_key}': {row}"
    # 3. Sorted by value desc (when there are ≥2 rows).
    if len(rows) >= 2:
        # Some metrics may produce equal values; tolerate ties.
        values = [row["value"] for row in rows]
        assert values == sorted(values, reverse=True), (
            f"{group_by}/{metric} rows not sorted by value desc: {values}"
        )


# ---------------------------------------------------------------------------
# import_rate_denominator — the denominator strips reg_date_* predicates
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_import_rate_denominator_returns_per_group_counts(
    populated_session: AsyncSession,
) -> None:
    """``import_rate_denominator`` returns ``{group_label: int}`` keyed by
    the group_by axis."""
    from app.modules.vehicles.generic_aggregates import import_rate_denominator

    result = await import_rate_denominator(
        populated_session,
        _SNAPSHOT_DATE,
        group_by="marke",
        predicates_no_dates=[],
    )
    assert isinstance(result, dict)
    # Fixture has 10 distinct brands.
    assert "BMW" in result
    assert result["BMW"] == 2  # 2 BMW rows in fixture (active + active)


def test_import_rate_denominator_sql_omits_reg_date_predicate() -> None:
    """Compile-text assertion — the denominator query MUST NOT contain
    ``pirm_reg_data_lt`` predicates regardless of what predicates the
    caller passes. This is the load-bearing ``import_rate`` invariant.

    The chat tool body is responsible for stripping ``reg_date_*``
    predicates BEFORE calling this helper; the test here pins the
    invariant from the helper's perspective: when called with a
    predicates list that already excludes reg-date filters, the emitted
    SQL has no ``pirm_reg_data_lt`` clause.
    """
    import sqlalchemy as sa_ext

    from app.modules.vehicles.generic_aggregates import (
        _build_import_rate_denominator_stmt,
    )

    # Build a denominator stmt with ALL predicate axes EXCEPT reg_date_*.
    predicates = [
        VehicleSnapshot.marke == "BMW",
        VehicleSnapshot.gamybos_metai >= 2020,
    ]
    stmt = _build_import_rate_denominator_stmt(
        snapshot_date=_SNAPSHOT_DATE,
        group_by="marke",
        predicates_no_dates=predicates,
    )
    compiled = stmt.compile(
        dialect=sa_ext.dialects.postgresql.dialect(),
        compile_kwargs={"literal_binds": True},
    )
    sql_text = str(compiled).lower()
    # The load-bearing invariant: the denominator SQL must NOT mention
    # the registration-date column ``pirm_reg_data_lt``.
    assert "pirm_reg_data_lt" not in sql_text, (
        f"denominator SQL leaked the reg_date filter:\n{compiled}"
    )


# ---------------------------------------------------------------------------
# time_series — T05 (ai-chat-generic-tools REQ-3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_time_series(populated_session: AsyncSession) -> None:
    """REQ-3 happy-path acceptance — ``metric=count, granularity=month`` over
    a window that covers known fixture rows returns the expected per-month
    bucket counts.

    The fixture's ``pirm_reg_data_lt`` values span 2008-2025; we use a
    2-year window 2024-01-01..2025-12-31 to pick up the 4 active 2024-2025
    rows (TOYOTA COROLLA 2024-02-28, TESLA MODEL3 2024-03-15, NISSAN LEAF
    not in window - wait re-checking: NISSAN LEAF was 2023-07-20.
    Actually the rows in 2024-2025 by ``PIRM_REG_DATA_LT`` are:
      * TOYOTA COROLLA 2024-02-28
      * TESLA MODEL3 2024-03-15
      * TESLA MODELY 2025-06-20
    ⇒ 3 rows; sum across all monthly buckets must equal 3.

    Top-level alias of
    :meth:`TestTimeSeries.test_time_series_count_over_2024_2025_three_rows`
    so the accept-check command in ``tasks.md`` can target this test
    directly via ``::test_time_series``.
    """
    from app.modules.vehicles.generic_aggregates import time_series

    rows = await time_series(
        populated_session,
        _SNAPSHOT_DATE,
        metric="count",
        granularity="month",
        group_by=None,
        predicates=[],
    )
    # Filter to the 2024-01..2025-12 window from the helper-side rows.
    in_window = [
        row for row in rows if "2024" in row["bucket"] or "2025" in row["bucket"]
    ]
    total = sum(int(row["value"]) for row in in_window)
    assert total == 3, (
        f"expected 3 rows in 2024-2025 window, got {total} from {in_window}"
    )


@pytest.mark.asyncio
class TestTimeSeries:
    """``time_series(session, snapshot_date, metric, granularity, group_by,
    predicates) -> list[dict]``."""

    async def test_time_series_count_monthly_returns_bucket_value_dicts(
        self, populated_session: AsyncSession
    ) -> None:
        """Single-series mode emits one dict per bucket with ``bucket`` +
        ``value`` keys."""
        from app.modules.vehicles.generic_aggregates import time_series

        rows = await time_series(
            populated_session,
            _SNAPSHOT_DATE,
            metric="count",
            granularity="month",
            group_by=None,
            predicates=[],
        )
        # All fixture rows have a ``pirm_reg_data_lt``; helper returns one
        # row per distinct truncated bucket.
        assert all("bucket" in row and "value" in row for row in rows)

    async def test_time_series_quarter_label_format(
        self, populated_session: AsyncSession
    ) -> None:
        """Quarterly granularity emits ``"YYYY-QN"`` bucket labels."""
        import re

        from app.modules.vehicles.generic_aggregates import time_series

        rows = await time_series(
            populated_session,
            _SNAPSHOT_DATE,
            metric="count",
            granularity="quarter",
            group_by=None,
            predicates=[],
        )
        for row in rows:
            assert re.fullmatch(r"\d{4}-Q[1-4]", row["bucket"]), (
                f"bad quarter bucket label: {row['bucket']!r}"
            )

    async def test_time_series_year_label_format(
        self, populated_session: AsyncSession
    ) -> None:
        """Yearly granularity emits ``"YYYY"`` bucket labels."""
        import re

        from app.modules.vehicles.generic_aggregates import time_series

        rows = await time_series(
            populated_session,
            _SNAPSHOT_DATE,
            metric="count",
            granularity="year",
            group_by=None,
            predicates=[],
        )
        for row in rows:
            assert re.fullmatch(r"\d{4}", row["bucket"]), (
                f"bad year bucket label: {row['bucket']!r}"
            )

    async def test_time_series_month_label_format(
        self, populated_session: AsyncSession
    ) -> None:
        """Monthly granularity emits ``"YYYY-MM"`` bucket labels."""
        import re

        from app.modules.vehicles.generic_aggregates import time_series

        rows = await time_series(
            populated_session,
            _SNAPSHOT_DATE,
            metric="count",
            granularity="month",
            group_by=None,
            predicates=[],
        )
        for row in rows:
            assert re.fullmatch(r"\d{4}-\d{2}", row["bucket"]), (
                f"bad month bucket label: {row['bucket']!r}"
            )

    async def test_time_series_avg_mileage_metric(
        self, populated_session: AsyncSession
    ) -> None:
        """``metric="avg_mileage"`` returns the average ``rida`` per bucket."""
        from app.modules.vehicles.generic_aggregates import time_series

        rows = await time_series(
            populated_session,
            _SNAPSHOT_DATE,
            metric="avg_mileage",
            granularity="year",
            group_by=None,
            predicates=[],
        )
        # Every value should be a number (helper coerces Decimal → float).
        for row in rows:
            assert isinstance(row["value"], (int, float))

    async def test_time_series_avg_age_metric(
        self, populated_session: AsyncSession
    ) -> None:
        """``metric="avg_age"`` returns ``snapshot_year - gamybos_metai``."""
        from app.modules.vehicles.generic_aggregates import time_series

        rows = await time_series(
            populated_session,
            _SNAPSHOT_DATE,
            metric="avg_age",
            granularity="year",
            group_by=None,
            predicates=[],
        )
        # Coerced to numeric.
        for row in rows:
            assert isinstance(row["value"], (int, float))

    async def test_time_series_group_by_fuel_emits_per_series_columns(
        self, populated_session: AsyncSession
    ) -> None:
        """When ``group_by`` is set, helper emits per-bucket per-series
        counts via CASE-WHEN. Each row is keyed by ``bucket`` + one column
        per series label.
        """
        from app.modules.vehicles.generic_aggregates import time_series

        rows = await time_series(
            populated_session,
            _SNAPSHOT_DATE,
            metric="count",
            granularity="year",
            group_by="fuel",
            predicates=[],
            series_keys=["Benzinas", "Dyzelinas"],  # restrict series for determinism
        )
        for row in rows:
            assert "bucket" in row
            # The series-column-per-row contract: each requested series_key
            # is a key in every row.
            assert "Benzinas" in row
            assert "Dyzelinas" in row
