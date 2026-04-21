"""Unit tests for the four generic chat tools (ai-chat-generic-tools T03+).

T03 covers ``get_count``: REQ-1 happy path + per-axis filter narrowing +
REQ-6 status default / opt-ins + REQ-8 ``Nuasmeninta`` exclusion +
REQ-10 cache-hit determinism. T04/T05/T06 extend this file with the
remaining 3 tools (``get_top_by_metric`` / ``get_time_series`` /
``get_distribution``) — keep tests grouped by tool class.

The tools are exercised by constructing a minimal
:class:`pydantic_ai.RunContext` with the test ``AsyncSession`` baked
into ``deps``; the agent integration belongs to T07/T08.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from pydantic_ai import RunContext
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage

# Module-scope imports register the lookup + snapshot tables on
# ``Base.metadata`` BEFORE the ``async_test_engine`` fixture runs
# ``create_all``.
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


_FIXTURE_PATH: Path = (
    Path(__file__).parent.parent / "vehicles" / "fixtures" / "sample-brand-model.csv"
)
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
    # The snapshot-resolver reads ImportLog rows; commit so subsequent
    # helper calls in the same session see the row.
    await session.commit()


@pytest_asyncio.fixture
async def populated_session(async_db_session: AsyncSession) -> AsyncSession:
    """Yield an ``AsyncSession`` populated with the brand-model fixture."""
    await _ingest_fixture(async_db_session)
    return async_db_session


def _make_ctx(session: AsyncSession):
    """Build a minimal ``RunContext[ChatToolDeps]`` for direct tool calls."""
    from app.modules.chat.tools import ChatToolDeps

    return RunContext(
        deps=ChatToolDeps(session=session),
        model=TestModel(),
        usage=RunUsage(),
    )


# ---------------------------------------------------------------------------
# Registry — get_count is registered alongside the existing 10 tools
# ---------------------------------------------------------------------------


class TestBuildToolsIncludesGetCount:
    """``build_tools()`` returns ≥ 11 tools after T03 (10 narrow + get_count;
    grows in T04+ as more generic tools land)."""

    def test_build_tools_returns_at_least_eleven_after_t03(self) -> None:
        from app.modules.chat.tools import build_tools

        tools = build_tools()
        assert len(tools) >= 11, f"expected at least 11 tools, got {len(tools)}"

    def test_get_count_is_registered(self) -> None:
        from app.modules.chat.tools import build_tools

        names = {tool.name for tool in build_tools()}
        assert "get_count" in names

    def test_get_count_docstring_at_least_twenty_chars(self) -> None:
        """LLM-load-bearing — the tool docstring is the model's only signal."""
        from app.modules.chat.tools import build_tools

        for tool in build_tools():
            if tool.name == "get_count":
                doc = tool.function.__doc__
                assert doc is not None
                assert len(doc.strip()) >= 20
                return
        pytest.fail("get_count tool not in build_tools()")


# ---------------------------------------------------------------------------
# get_count — REQ-1 happy path + per-axis narrowing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_count(populated_session: AsyncSession) -> None:
    """REQ-1 happy-path acceptance — ``marke=["BMW"], region=["KAU"]`` → 1.

    Top-level alias of
    :meth:`TestGetCount.test_get_count_marke_bmw_region_kau_returns_one`
    so the accept-check command in ``tasks.md`` can target this test
    directly via ``::test_get_count``.
    """
    from app.modules.chat.tools import get_count

    result = await get_count(
        _make_ctx(populated_session),
        snapshot_date=_SNAPSHOT_DATE,
        marke=["BMW"],
        region=["KAU"],
    )
    # BMW X5 lives in KAU; BMW 320 lives in VIL ⇒ 1 BMW in KAU.
    assert result == 1


@pytest.mark.asyncio
class TestGetCount:
    """Per-axis behaviour. The fixture (15 rows, 10 distinct brands) breakdown:

    * Brands: BMW(2 — X5/KAU + 320/VIL), AUDI(2 — A4/VIL + Q5/KLA, Q5 deregistered),
      TOYOTA(2 — COROLLA/KAU + PRIUS/VIL), TESLA(2 — MODEL3/VIL + MODELY/KLA),
      VOLVO(2 — XC60/KAU + V70/KAU), MERCEDES(1 — SPRINTER/VIL deregistered),
      PEUGEOT(1), LADA(1), NISSAN(1), RENAULT(1).
    * Status: 2 deregistered (AUDI Q5, MERCEDES SPRINTER) + 13 active.
    * Region: KAU has BMW X5 + TOYOTA COROLLA + VOLVO XC60 + VOLVO V70 +
      LADA + RENAULT = 6 rows total, of which 6 active.
    """

    async def test_get_count_marke_bmw_region_kau_returns_one(
        self, populated_session: AsyncSession
    ) -> None:
        """REQ-1 happy-path acceptance — ``marke=["BMW"], region=["KAU"]`` → 1."""
        from app.modules.chat.tools import get_count

        result = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            marke=["BMW"],
            region=["KAU"],
        )
        # BMW X5 lives in KAU; BMW 320 lives in VIL ⇒ 1 BMW in KAU.
        assert result == 1

    async def test_get_count_no_filters_returns_active_total(
        self, populated_session: AsyncSession
    ) -> None:
        """Default ``status="active"`` ⇒ 13 (15 minus the 2 deregistered)."""
        from app.modules.chat.tools import get_count

        result = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
        )
        # 15 total rows - 2 deregistered (AUDI Q5, MERCEDES SPRINTER).
        assert result == 13

    async def test_get_count_marke_only(self, populated_session: AsyncSession) -> None:
        """``marke=["BMW"]`` returns only BMW rows (2)."""
        from app.modules.chat.tools import get_count

        result = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            marke=["BMW"],
        )
        assert result == 2

    async def test_get_count_region_only(self, populated_session: AsyncSession) -> None:
        """``region=["KAU"]`` (active default) returns only active KAU rows."""
        from app.modules.chat.tools import get_count

        result = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            region=["KAU"],
        )
        # KAU rows: BMW X5, TOYOTA COROLLA, VOLVO XC60, VOLVO V70,
        # LADA SAMARA, RENAULT MEGANE = 6; all are active.
        assert result == 6

    async def test_get_count_year_range(self, populated_session: AsyncSession) -> None:
        """``year_from=2020`` returns rows with ``GAMYBOS_METAI >= 2020``."""
        from app.modules.chat.tools import get_count

        result = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            year_from=2020,
        )
        # 2020+ active: BMW 320(2020), TOYOTA COROLLA(2024), TOYOTA PRIUS(2022),
        # TESLA MODEL3(2024), TESLA MODELY(2025), NISSAN LEAF(2023) = 6.
        assert result == 6

    async def test_get_count_status_default_excludes_deregistered(
        self, populated_session: AsyncSession
    ) -> None:
        """REQ-6 — ``status="active"`` is the default (excludes 2 deregistered)."""
        from app.modules.chat.tools import get_count

        result_default = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
        )
        result_explicit = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            status="active",
        )
        assert result_default == result_explicit == 13

    async def test_get_count_status_all_includes_deregistered(
        self, populated_session: AsyncSession
    ) -> None:
        """REQ-6 — ``status="all"`` opts out of the active filter."""
        from app.modules.chat.tools import get_count

        result = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            status="all",
        )
        assert result == 15

    async def test_get_count_status_deregistered_returns_only_deregistered(
        self, populated_session: AsyncSession
    ) -> None:
        """REQ-6 — ``status="deregistered"`` opts in to ``DAE_STATUSAS = 'N'``."""
        from app.modules.chat.tools import get_count

        result = await get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            status="deregistered",
        )
        # Only AUDI Q5 + MERCEDES SPRINTER are deregistered.
        assert result == 2

    async def test_get_count_nuasmeninta_excluded_from_results(
        self, async_db_session: AsyncSession
    ) -> None:
        """REQ-8 — rows with ``marke = 'Nuasmeninta'`` never count.

        The fixture has no Nuasmeninta rows, so we seed two manually
        directly via the ORM. The default-status counter must skip them.
        """
        # First ingest the standard fixture so we have 15 baseline rows.
        await _ingest_fixture(async_db_session)

        # Pin the active T-status row id once; every Nuasmeninta seed uses
        # the same one so the active-status filter doesn't accidentally
        # exclude them based on status.
        import hashlib

        import sqlalchemy as sa

        active_status_id = (
            await async_db_session.execute(
                sa.select(DaeStatusas.id).where(DaeStatusas.code == "T")
            )
        ).scalar_one()

        # Add 2 Nuasmeninta rows (active status). ``row_hash`` +
        # ``soft_identity_hash`` are NOT NULL in the model — give them
        # distinct sentinel SHA-256 values so the PK doesn't collide
        # and the NOT-NULL constraint is satisfied. These MUST NOT be
        # counted in any get_count result per REQ-8.
        async_db_session.add_all(
            [
                VehicleSnapshot(
                    snapshot_date=_SNAPSHOT_DATE,
                    marke="Nuasmeninta",
                    komercinis_pav="Nuasmeninta",
                    gamybos_metai=2018,
                    rida=50000,
                    dae_statusas_id=active_status_id,
                    soft_identity_hash=hashlib.sha256(b"nuasmeninta-1-soft").digest(),
                    row_hash=hashlib.sha256(b"nuasmeninta-1-row").digest(),
                ),
                VehicleSnapshot(
                    snapshot_date=_SNAPSHOT_DATE,
                    marke="Nuasmeninta",
                    komercinis_pav="Nuasmeninta",
                    gamybos_metai=2019,
                    rida=60000,
                    dae_statusas_id=active_status_id,
                    soft_identity_hash=hashlib.sha256(b"nuasmeninta-2-soft").digest(),
                    row_hash=hashlib.sha256(b"nuasmeninta-2-row").digest(),
                ),
            ]
        )
        await async_db_session.commit()

        from app.modules.chat.tools import get_count

        # Default count is still 13 (the 13 active fixture rows; Nuasmeninta excluded).
        result_default = await get_count(
            _make_ctx(async_db_session),
            snapshot_date=_SNAPSHOT_DATE,
        )
        assert result_default == 13

        # Even with status="all" the Nuasmeninta rows stay excluded.
        result_all = await get_count(
            _make_ctx(async_db_session),
            snapshot_date=_SNAPSHOT_DATE,
            status="all",
        )
        assert result_all == 15  # fixture's 15 rows; Nuasmeninta still excluded


# ---------------------------------------------------------------------------
# get_count — cache-hit determinism (REQ-10)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestGetCountCache:
    """REQ-10 — repeat call with same args skips the SQL helper."""

    async def test_get_count_cache_hit_skips_sql_on_second_call(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Calling ``get_count`` twice with identical args invokes
        ``count_vehicles`` exactly once (second call hits the cache)."""
        from app.modules.chat import tools as tools_module
        from app.modules.vehicles import generic_aggregates

        # Reset the per-process cache before counting invocations so the
        # outcome is deterministic regardless of test ordering.
        tools_module._reset_generic_tools_cache_for_tests()

        call_count = {"n": 0}
        original = generic_aggregates.count_vehicles

        async def _spy_count(*args, **kwargs):  # type: ignore[no-untyped-def]
            call_count["n"] += 1
            return await original(*args, **kwargs)

        monkeypatch.setattr(generic_aggregates, "count_vehicles", _spy_count)

        # Two identical calls.
        first = await tools_module.get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            marke=["BMW"],
            region=["KAU"],
        )
        second = await tools_module.get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            marke=["BMW"],
            region=["KAU"],
        )
        assert first == second == 1
        assert call_count["n"] == 1, (
            f"expected count_vehicles to be invoked exactly once "
            f"(cache hit on 2nd call); got {call_count['n']}"
        )

    async def test_get_count_cache_miss_on_different_args(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Different args ⇒ separate cache key ⇒ helper invoked twice."""
        from app.modules.chat import tools as tools_module
        from app.modules.vehicles import generic_aggregates

        tools_module._reset_generic_tools_cache_for_tests()

        call_count = {"n": 0}
        original = generic_aggregates.count_vehicles

        async def _spy_count(*args, **kwargs):  # type: ignore[no-untyped-def]
            call_count["n"] += 1
            return await original(*args, **kwargs)

        monkeypatch.setattr(generic_aggregates, "count_vehicles", _spy_count)

        await tools_module.get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            marke=["BMW"],
        )
        await tools_module.get_count(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            marke=["AUDI"],
        )
        assert call_count["n"] == 2


# ---------------------------------------------------------------------------
# get_top_by_metric — T04 (ai-chat-generic-tools REQ-2)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_top_by_metric(populated_session: AsyncSession) -> None:
    """REQ-2 happy-path acceptance —
    ``get_top_by_metric(group_by="marke", metric="count", n=5)`` returns a
    bar ChartSpec with up to 5 rows sorted by value desc, and registers
    in ``build_tools()``.

    Top-level alias of
    :meth:`TestGetTopByMetric.test_get_top_by_metric_marke_count_returns_bar_chart_spec`
    so the accept-check command in ``tasks.md`` can target this test
    directly via ``::test_get_top_by_metric``.
    """
    from app.modules.chat.schemas import ChartSpec
    from app.modules.chat.tools import get_top_by_metric

    result = await get_top_by_metric(
        _make_ctx(populated_session),
        snapshot_date=_SNAPSHOT_DATE,
        group_by="marke",
        metric="count",
        n=5,
    )
    assert isinstance(result, ChartSpec)
    assert result.type == "bar"
    assert result.x_key == "marke"
    assert result.y_keys == ["value"]
    assert len(result.data) <= 5
    # Sorted desc.
    if len(result.data) >= 2:
        first_value = result.data[0]["value"]
        last_value = result.data[-1]["value"]
        assert first_value >= last_value


@pytest.mark.asyncio
class TestGetTopByMetric:
    """Per-group_by x per-metric behaviour for ``get_top_by_metric``."""

    async def test_get_top_by_metric_returns_chart_spec(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_top_by_metric

        result = await get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="count",
            n=10,
        )
        assert isinstance(result, ChartSpec)

    async def test_get_top_by_metric_caps_at_n_three(
        self, populated_session: AsyncSession
    ) -> None:
        """``n=3`` returns at most 3 rows in ``data`` (cap pinned)."""
        from app.modules.chat.tools import get_top_by_metric

        result = await get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="count",
            n=3,
        )
        assert len(result.data) == 3

    async def test_get_top_by_metric_avg_mileage_age_5_to_10(
        self, populated_session: AsyncSession
    ) -> None:
        """REQ-2 — ``group_by="marke", metric="avg_mileage", age_min=5,
        age_max=10`` (snapshot=2026-01-01 ⇒ production years 2016..2021)
        narrows to brands manufactured in that window with ``rida > 0``.

        Active rows in the 2016..2021 window:
          * BMW X5 (2017, 110000) → BMW
          * BMW 320 (2020, 80000) → BMW
          * AUDI A4 (2019, 95000) → AUDI
          * VOLVO XC60 (2018, 90000) → VOLVO

        Expected: 3 brands (BMW with avg=95000, AUDI=95000, VOLVO=90000).
        """
        from app.modules.chat.tools import get_top_by_metric

        result = await get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="avg_mileage",
            n=5,
            age_min=5,
            age_max=10,
        )
        # 3 rows expected (BMW, AUDI, VOLVO).
        assert len(result.data) == 3
        brands = {row["marke"] for row in result.data}
        assert brands == {"BMW", "AUDI", "VOLVO"}
        # BMW should have avg = (110000 + 80000) / 2 = 95000.
        bmw_row = next(row for row in result.data if row["marke"] == "BMW")
        assert bmw_row["value"] == pytest.approx(95000)

    async def test_get_top_by_metric_region_county_branch(
        self, populated_session: AsyncSession
    ) -> None:
        """``group_by="region"`` with no region filter ⇒ county granularity.

        Active fleet by county: KAU=6 (BMW X5, TOYOTA COROLLA, VOLVO XC60,
        VOLVO V70, LADA SAMARA, RENAULT MEGANE), VIL=4 (BMW 320, AUDI A4,
        TOYOTA PRIUS, TESLA MODEL3, PEUGEOT 406 = 5; minus AUDI Q5 =
        deregistered KLA — wait re-counting:
          VIL active: BMW 320, AUDI A4, TOYOTA PRIUS, TESLA MODEL3,
                      PEUGEOT 406 = 5
          KAU active: BMW X5, TOYOTA COROLLA, VOLVO XC60, VOLVO V70,
                      LADA SAMARA, RENAULT MEGANE = 6
          KLA active: TESLA MODELY, NISSAN LEAF = 2
        Total = 13 (matches the ``test_get_count_no_filters_returns_active_total``
        baseline).
        """
        from app.modules.chat.tools import get_top_by_metric

        result = await get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="region",
            metric="count",
            n=10,
        )
        assert result.x_key == "region"
        # Three counties present (KAU, VIL, KLA) on active fleet.
        regions = {row["region"] for row in result.data}
        assert regions == {"KAU", "VIL", "KLA"}
        kau = next(row for row in result.data if row["region"] == "KAU")
        assert kau["value"] == 6

    async def test_get_top_by_metric_pct_active_relaxes_status_to_all(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """``metric="pct_active"`` MUST internally relax ``status`` to
        ``"all"`` BEFORE building predicates — otherwise the denominator
        excludes deregistered rows and the result is 100% by definition
        for every group.

        We assert this by spying on ``_build_generic_filters`` and
        confirming it's called with ``status="all"`` regardless of the
        caller's input.
        """
        from app.modules.chat import tools as tools_module

        tools_module._reset_generic_tools_cache_for_tests()

        captured_kwargs: list[dict] = []
        original = tools_module._build_generic_filters

        def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            captured_kwargs.append(dict(kwargs))
            return original(*args, **kwargs)

        monkeypatch.setattr(tools_module, "_build_generic_filters", _spy)

        await tools_module.get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="pct_active",
            n=5,
            status="active",  # caller-supplied default; tool must relax
        )
        # The relaxation point: every captured filter call must carry
        # status="all" so the denominator includes deregistered rows.
        assert captured_kwargs, "spy never invoked"
        for kwargs in captured_kwargs:
            assert kwargs.get("status") == "all", (
                f"pct_active failed to relax status to 'all'; got {kwargs.get('status')}"
            )

    async def test_get_top_by_metric_import_rate_denominator_strips_reg_date(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """``metric="import_rate"`` MUST build the denominator predicates
        WITHOUT ``reg_date_*`` (numerator carries them).

        Spies on ``import_rate_denominator`` to inspect the predicates list
        passed in; confirms no predicate references ``pirm_reg_data_lt``.
        """
        import sqlalchemy as sa_ext

        from app.modules.chat import tools as tools_module
        from app.modules.vehicles import generic_aggregates

        tools_module._reset_generic_tools_cache_for_tests()

        captured_preds: list[list] = []
        original = generic_aggregates.import_rate_denominator

        async def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            captured_preds.append(list(kwargs.get("predicates_no_dates", [])))
            return await original(*args, **kwargs)

        monkeypatch.setattr(generic_aggregates, "import_rate_denominator", _spy)

        from datetime import date as _date

        await tools_module.get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="import_rate",
            n=5,
            reg_date_from=_date(2025, 1, 1),
            reg_date_to=_date(2025, 12, 31),
        )
        assert captured_preds, "import_rate_denominator spy never invoked"
        # Compile every predicate to text and assert NONE mention pirm_reg_data_lt.
        for preds in captured_preds:
            for pred in preds:
                compiled = pred.compile(
                    dialect=sa_ext.dialects.postgresql.dialect(),
                    compile_kwargs={"literal_binds": True},
                )
                assert "pirm_reg_data_lt" not in str(compiled).lower(), (
                    f"import_rate denominator predicate leaked reg_date: {compiled}"
                )


# ---------------------------------------------------------------------------
# get_top_by_metric — cache-hit (REQ-10)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestGetTopByMetricCache:
    """REQ-10 — repeat call with same args skips the SQL helper."""

    async def test_get_top_by_metric_cache_hit_skips_sql_on_second_call(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Calling ``get_top_by_metric`` twice with identical args invokes
        ``top_by_metric`` exactly once (second call hits the cache)."""
        from app.modules.chat import tools as tools_module
        from app.modules.vehicles import generic_aggregates

        tools_module._reset_generic_tools_cache_for_tests()

        call_count = {"n": 0}
        original = generic_aggregates.top_by_metric

        async def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            call_count["n"] += 1
            return await original(*args, **kwargs)

        monkeypatch.setattr(generic_aggregates, "top_by_metric", _spy)

        first = await tools_module.get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="count",
            n=5,
        )
        second = await tools_module.get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="count",
            n=5,
        )
        # Same payload returned, helper called exactly once.
        assert first.data == second.data
        assert call_count["n"] == 1, (
            f"expected top_by_metric to be invoked exactly once "
            f"(cache hit on 2nd call); got {call_count['n']}"
        )

    async def test_get_top_by_metric_cache_miss_on_different_args(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Different args ⇒ separate cache key ⇒ helper invoked twice."""
        from app.modules.chat import tools as tools_module
        from app.modules.vehicles import generic_aggregates

        tools_module._reset_generic_tools_cache_for_tests()

        call_count = {"n": 0}
        original = generic_aggregates.top_by_metric

        async def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            call_count["n"] += 1
            return await original(*args, **kwargs)

        monkeypatch.setattr(generic_aggregates, "top_by_metric", _spy)

        await tools_module.get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="count",
            n=5,
        )
        await tools_module.get_top_by_metric(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            group_by="marke",
            metric="count",
            n=10,  # different n → different key
        )
        assert call_count["n"] == 2


# ---------------------------------------------------------------------------
# Registry — get_top_by_metric is registered alongside the existing 11 tools
# ---------------------------------------------------------------------------


class TestBuildToolsIncludesGetTopByMetric:
    """``build_tools()`` returns ≥ 12 tools after T04.

    (10 narrow + ``get_count`` + ``get_top_by_metric``; T05/T06 grow this
    further. The relaxed ``>= 12`` form mirrors T03's relaxed assertions on
    the existing ``test_tools.py`` snapshots.)
    """

    def test_build_tools_returns_at_least_twelve_after_t04(self) -> None:
        from app.modules.chat.tools import build_tools

        tools = build_tools()
        assert len(tools) >= 12, f"expected at least 12 tools, got {len(tools)}"

    def test_get_top_by_metric_is_registered(self) -> None:
        from app.modules.chat.tools import build_tools

        names = {tool.name for tool in build_tools()}
        assert "get_top_by_metric" in names

    def test_get_top_by_metric_docstring_at_least_twenty_chars(self) -> None:
        """LLM-load-bearing — the tool docstring is the model's only signal."""
        from app.modules.chat.tools import build_tools

        for tool in build_tools():
            if tool.name == "get_top_by_metric":
                doc = tool.function.__doc__
                assert doc is not None
                assert len(doc.strip()) >= 20
                return


# ---------------------------------------------------------------------------
# get_time_series — T05 (ai-chat-generic-tools REQ-3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_time_series(populated_session: AsyncSession) -> None:
    """REQ-3 happy-path acceptance —
    ``get_time_series(metric="count", granularity="month",
    reg_date_from="2026-01-01", reg_date_to="2026-03-31")`` returns 3
    monthly buckets summing to the seeded Q1 2026 total.

    The fixture's ``pirm_reg_data_lt`` values span 2008..2025 — none in
    Q1 2026. So the test seeds 5 Q1 2026 rows manually (Jan + Feb +
    March, mixed marke/fuel) and asserts the chart's monthly buckets
    sum to 5.

    Top-level alias of
    :meth:`TestGetTimeSeries.test_get_time_series_q1_2026_three_buckets`
    so the accept-check command in ``tasks.md`` can target this test
    directly via ``::test_get_time_series``.
    """
    import hashlib

    import sqlalchemy as sa

    from app.modules.chat import tools as tools_module
    from app.modules.chat.schemas import ChartSpec

    tools_module._reset_generic_tools_cache_for_tests()

    active_status_id = (
        await populated_session.execute(
            sa.select(DaeStatusas.id).where(DaeStatusas.code == "T")
        )
    ).scalar_one()
    # Seed 5 active rows in Q1 2026 (2 Jan + 2 Feb + 1 Mar).
    seed_dates = [
        date(2026, 1, 5),
        date(2026, 1, 20),
        date(2026, 2, 10),
        date(2026, 2, 25),
        date(2026, 3, 15),
    ]
    populated_session.add_all(
        [
            VehicleSnapshot(
                snapshot_date=_SNAPSHOT_DATE,
                marke=f"Q1SEED{i}",
                komercinis_pav=f"Q1MODEL{i}",
                gamybos_metai=2025,
                rida=10000,
                pirm_reg_data_lt=d,
                dae_statusas_id=active_status_id,
                soft_identity_hash=hashlib.sha256(f"q1-seed-{i}-soft".encode()).digest(),
                row_hash=hashlib.sha256(f"q1-seed-{i}-row".encode()).digest(),
            )
            for i, d in enumerate(seed_dates)
        ]
    )
    await populated_session.commit()

    result = await tools_module.get_time_series(
        _make_ctx(populated_session),
        snapshot_date=_SNAPSHOT_DATE,
        metric="count",
        granularity="month",
        reg_date_from=date(2026, 1, 1),
        reg_date_to=date(2026, 3, 31),
    )
    assert isinstance(result, ChartSpec)
    assert result.type == "line"
    # 3 buckets — 2026-01, 2026-02, 2026-03.
    assert len(result.data) == 3
    bucket_labels = {row[result.x_key] for row in result.data}
    assert bucket_labels == {"2026-01", "2026-02", "2026-03"}
    total = sum(int(row["value"]) for row in result.data)
    assert total == 5  # 2 Jan + 2 Feb + 1 Mar = 5 seeded rows


@pytest.mark.asyncio
class TestGetTimeSeries:
    """Per-granularity, per-metric, per-multi-series behaviour."""

    async def test_get_time_series_returns_line_chart(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_time_series

        result = await get_time_series(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            metric="count",
            granularity="year",
            reg_date_from=date(2010, 1, 1),
            reg_date_to=date(2025, 12, 31),
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "line"
        assert result.x_key == "bucket"
        assert result.y_keys == ["value"]

    async def test_get_time_series_quarter_granularity_emits_q_labels(
        self, populated_session: AsyncSession
    ) -> None:
        """Quarterly granularity ⇒ ``"YYYY-QN"`` bucket labels."""
        import re

        from app.modules.chat.tools import get_time_series

        result = await get_time_series(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            metric="count",
            granularity="quarter",
            reg_date_from=date(2020, 1, 1),
            reg_date_to=date(2025, 12, 31),
        )
        for row in result.data:
            assert re.fullmatch(r"\d{4}-Q[1-4]", row[result.x_key]), (
                f"bad quarter bucket label: {row[result.x_key]!r}"
            )

    async def test_get_time_series_year_granularity_emits_year_labels(
        self, populated_session: AsyncSession
    ) -> None:
        """Yearly granularity ⇒ ``"YYYY"`` bucket labels."""
        import re

        from app.modules.chat.tools import get_time_series

        result = await get_time_series(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            metric="count",
            granularity="year",
            reg_date_from=date(2020, 1, 1),
            reg_date_to=date(2025, 12, 31),
        )
        for row in result.data:
            assert re.fullmatch(r"\d{4}", row[result.x_key]), (
                f"bad year bucket label: {row[result.x_key]!r}"
            )

    async def test_get_time_series_month_granularity_emits_yyyy_mm_labels(
        self, populated_session: AsyncSession
    ) -> None:
        """Monthly granularity ⇒ ``"YYYY-MM"`` bucket labels."""
        import re

        from app.modules.chat.tools import get_time_series

        result = await get_time_series(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            metric="count",
            granularity="month",
            reg_date_from=date(2024, 1, 1),
            reg_date_to=date(2025, 12, 31),
        )
        for row in result.data:
            assert re.fullmatch(r"\d{4}-\d{2}", row[result.x_key]), (
                f"bad month bucket label: {row[result.x_key]!r}"
            )

    async def test_get_time_series_default_window_uses_now_helper(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """REQ-3 / Q6 — when both ``reg_date_*`` are None, the default
        window resolves to ``_now() - 36 months .. _now()``. Pin via the
        ``_now`` seam: monkeypatch to a fixed datetime + spy on
        ``_build_generic_filters`` to capture the resolved
        ``reg_date_from`` / ``reg_date_to`` values.
        """
        from datetime import datetime

        from app.modules.chat import tools as tools_module

        tools_module._reset_generic_tools_cache_for_tests()

        # Freeze the wall-clock at 2026-04-29 12:00:00 UTC.
        fixed_now = datetime(2026, 4, 29, 12, 0, 0)

        def _fake_now() -> datetime:
            return fixed_now

        monkeypatch.setattr(tools_module, "_now", _fake_now)

        captured_kwargs: list[dict] = []
        original = tools_module._build_generic_filters

        def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            captured_kwargs.append(dict(kwargs))
            return original(*args, **kwargs)

        monkeypatch.setattr(tools_module, "_build_generic_filters", _spy)

        # No reg_date_from / reg_date_to ⇒ default window must apply.
        await tools_module.get_time_series(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            metric="count",
            granularity="month",
        )
        assert captured_kwargs, "spy never invoked"
        kwargs = captured_kwargs[0]
        # 36 months back from 2026-04-29 = 2023-04-29.
        assert kwargs.get("reg_date_from") == date(2023, 4, 29), (
            f"unexpected reg_date_from: {kwargs.get('reg_date_from')!r}"
        )
        assert kwargs.get("reg_date_to") == date(2026, 4, 29), (
            f"unexpected reg_date_to: {kwargs.get('reg_date_to')!r}"
        )

    async def test_get_time_series_multi_series_caps_at_top_8_plus_other(
        self,
        async_db_session: AsyncSession,
    ) -> None:
        """REQ-3 / Q5 — when ``group_by`` produces > 8 distinct series,
        cap at top-8 by total count over the window + roll the tail into a
        single ``Other`` series.

        Seed 12 distinct fuels (via ``Degalai`` lookup); assert the
        resulting ChartSpec's ``y_keys`` length is 9 (top-8 + ``Other``).

        Uses the standard ``_ingest_fixture`` path first to seed the
        lookup tables (``Degalai``, ``DaeStatusas``, ``Apskritis``, …)
        from the brand-model CSV's data, then layers 12 extra ``Degalai``
        rows + per-fuel vehicle rows on top.
        """
        import hashlib

        import sqlalchemy as sa

        from app.modules.chat import tools as tools_module
        from app.modules.chat.tools import get_time_series

        await _ingest_fixture(async_db_session)
        tools_module._reset_generic_tools_cache_for_tests()

        active_status_id = (
            await async_db_session.execute(
                sa.select(DaeStatusas.id).where(DaeStatusas.code == "T")
            )
        ).scalar_one()

        # Seed 12 distinct ``Degalai`` rows + per-fuel vehicle counts so
        # the cap-at-8 invariant has a deterministic top-N.
        from app.modules.vehicles.models import Degalai as DegalaiModel

        fuel_codes = [f"FUEL{i:02d}" for i in range(12)]
        for code in fuel_codes:
            async_db_session.add(DegalaiModel(code=code, description_lt=code))
        await async_db_session.flush()

        fuel_id_by_code = {
            row[0]: row[1]
            for row in (
                await async_db_session.execute(
                    sa.select(DegalaiModel.code, DegalaiModel.id).where(
                        DegalaiModel.code.in_(fuel_codes)
                    )
                )
            ).all()
        }
        # Top-8 fuels each get (12 - rank) vehicles. Tail-4 each get 1.
        # Total counts: FUEL00=12, FUEL01=11, ..., FUEL07=5,
        #               FUEL08..FUEL11=1.
        for rank, code in enumerate(fuel_codes):
            count = (12 - rank) if rank < 8 else 1
            for k in range(count):
                async_db_session.add(
                    VehicleSnapshot(
                        snapshot_date=_SNAPSHOT_DATE,
                        marke=f"BRAND-{rank}-{k}",
                        komercinis_pav="X",
                        gamybos_metai=2025,
                        rida=10000,
                        pirm_reg_data_lt=date(2025, 6, 15),
                        dae_statusas_id=active_status_id,
                        degalai_id=fuel_id_by_code[code],
                        soft_identity_hash=hashlib.sha256(
                            f"t05-fuel-{code}-{k}-soft".encode()
                        ).digest(),
                        row_hash=hashlib.sha256(
                            f"t05-fuel-{code}-{k}-row".encode()
                        ).digest(),
                    )
                )
        await async_db_session.commit()

        # Restrict the date window to 2025 so only the seeded rows are in
        # scope (the existing fixture has a few 2025 rows but only 1 with
        # PIRM_REG_DATA_LT in 2025 — TESLA MODELY 2025-06-20 with NULL fuel,
        # which would land in the "" / NULL bucket; we ignore for the
        # cap-test invariant since the tail behaviour is the same).
        result = await get_time_series(
            _make_ctx(async_db_session),
            snapshot_date=_SNAPSHOT_DATE,
            metric="count",
            granularity="year",
            group_by="fuel",
            reg_date_from=date(2025, 1, 1),
            reg_date_to=date(2025, 12, 31),
        )
        # Top-8 + "Other" = 9 series total.
        assert len(result.y_keys) == 9, (
            f"expected 9 y_keys (top-8 + Other), got {len(result.y_keys)}: "
            f"{result.y_keys}"
        )
        assert "Other" in result.y_keys


@pytest.mark.asyncio
class TestGetTimeSeriesCache:
    """REQ-10 — repeat call with same args skips the SQL helper."""

    async def test_get_time_series_cache_hit_skips_sql_on_second_call(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.modules.chat import tools as tools_module
        from app.modules.vehicles import generic_aggregates

        tools_module._reset_generic_tools_cache_for_tests()

        call_count = {"n": 0}
        original = generic_aggregates.time_series

        async def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            call_count["n"] += 1
            return await original(*args, **kwargs)

        monkeypatch.setattr(generic_aggregates, "time_series", _spy)

        first = await tools_module.get_time_series(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            metric="count",
            granularity="year",
            reg_date_from=date(2020, 1, 1),
            reg_date_to=date(2025, 12, 31),
        )
        second = await tools_module.get_time_series(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            metric="count",
            granularity="year",
            reg_date_from=date(2020, 1, 1),
            reg_date_to=date(2025, 12, 31),
        )
        assert first.data == second.data
        assert call_count["n"] == 1, (
            f"expected time_series to be invoked exactly once "
            f"(cache hit on 2nd call); got {call_count['n']}"
        )


# ---------------------------------------------------------------------------
# Registry — get_time_series is registered alongside the existing 12 tools
# ---------------------------------------------------------------------------


class TestBuildToolsIncludesGetTimeSeries:
    """``build_tools()`` returns ≥ 13 tools after T05.

    (10 narrow + ``get_count`` + ``get_top_by_metric`` + ``get_time_series``;
    T06 grows this to 14.)
    """

    def test_build_tools_returns_at_least_thirteen_after_t05(self) -> None:
        from app.modules.chat.tools import build_tools

        tools = build_tools()
        assert len(tools) >= 13, f"expected at least 13 tools, got {len(tools)}"

    def test_get_time_series_is_registered(self) -> None:
        from app.modules.chat.tools import build_tools

        names = {tool.name for tool in build_tools()}
        assert "get_time_series" in names

    def test_get_time_series_docstring_at_least_twenty_chars(self) -> None:
        """LLM-load-bearing — the tool docstring is the model's only signal."""
        from app.modules.chat.tools import build_tools

        for tool in build_tools():
            if tool.name == "get_time_series":
                doc = tool.function.__doc__
                assert doc is not None
                assert len(doc.strip()) >= 20
                return
        pytest.fail("get_top_by_metric tool not in build_tools()")


# ---------------------------------------------------------------------------
# get_distribution — REQ-4 happy path + per-bucket-axis + 2-D cross-tab
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_distribution(populated_session: AsyncSession) -> None:
    """REQ-4 happy-path acceptance —
    ``get_distribution(buckets_of="mileage_range", group_by="fuel")`` returns
    6 x-buckets stacked by fuel (top-8 + Other).

    The fixture has 4 distinct fuels (Benzinas, Dyzelinas, Elektra, NULL —
    counted as Other / dropped); top-8 cap doesn't trigger here so every
    non-NULL fuel ends up as a series. Pinning the chart type + stacked
    flag is the load-bearing assertion.

    Top-level alias of
    :meth:`TestGetDistribution.test_get_distribution_mileage_range_fuel_2d`
    so the accept-check command in ``tasks.md`` can target this test
    directly via ``::test_get_distribution``.
    """
    from app.modules.chat import tools as tools_module
    from app.modules.chat.schemas import ChartSpec

    tools_module._reset_generic_tools_cache_for_tests()

    result = await tools_module.get_distribution(
        _make_ctx(populated_session),
        snapshot_date=_SNAPSHOT_DATE,
        buckets_of="mileage_range",
        group_by="fuel",
    )
    assert isinstance(result, ChartSpec)
    assert result.type == "bar"
    assert result.stacked is True
    # Six fixed mileage buckets (no include_zero_mileage prepend).
    assert len(result.data) == 6
    bucket_labels = [row[result.x_key] for row in result.data]
    assert bucket_labels == [
        "0-50k",
        "50-100k",
        "100-150k",
        "150-200k",
        "200-300k",
        "300k+",
    ]


@pytest.mark.asyncio
class TestGetDistribution:
    """Per-bucket-axis behaviour + 2-D cross-tab + include_zero_mileage."""

    @pytest.mark.parametrize(
        "buckets_of",
        [
            "mileage_range",
            "age_range",
            "year_range",
            "registration_year_range",
            "fuel",
            "body_type",
            "marke",
            "region",
            "owner_type",
        ],
    )
    async def test_get_distribution_each_buckets_of_axis_returns_chart_spec(
        self,
        populated_session: AsyncSession,
        buckets_of: str,
    ) -> None:
        """Every ``buckets_of`` enum value (9 cases) returns a well-formed
        ``ChartSpec`` against the seeded fixture."""
        from app.modules.chat import tools as tools_module
        from app.modules.chat.schemas import ChartSpec

        tools_module._reset_generic_tools_cache_for_tests()

        result = await tools_module.get_distribution(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            buckets_of=buckets_of,  # type: ignore[arg-type]
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "bar"
        # Single-series mode ⇒ stacked=False, y_keys=["count"].
        assert result.stacked is False
        assert result.y_keys == ["count"]

    async def test_get_distribution_mileage_range_excludes_zero_rida_by_default(
        self,
        populated_session: AsyncSession,
    ) -> None:
        """REQ-7 — when ``buckets_of="mileage_range"`` and
        ``include_zero_mileage=False`` (default), rows with ``RIDA = 0``
        are excluded from all buckets."""
        import hashlib

        import sqlalchemy as sa

        from app.modules.chat import tools as tools_module

        tools_module._reset_generic_tools_cache_for_tests()

        active_status_id = (
            await populated_session.execute(
                sa.select(DaeStatusas.id).where(DaeStatusas.code == "T")
            )
        ).scalar_one()
        for i in range(2):
            populated_session.add(
                VehicleSnapshot(
                    snapshot_date=_SNAPSHOT_DATE,
                    marke=f"NEW{i}",
                    komercinis_pav=f"M{i}",
                    gamybos_metai=2025,
                    rida=0,
                    dae_statusas_id=active_status_id,
                    soft_identity_hash=hashlib.sha256(f"new-{i}-soft".encode()).digest(),
                    row_hash=hashlib.sha256(f"new-{i}-row".encode()).digest(),
                )
            )
        await populated_session.commit()

        result = await tools_module.get_distribution(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            buckets_of="mileage_range",
        )
        # Six fixed buckets in the deterministic order.
        bucket_labels = [row[result.x_key] for row in result.data]
        assert bucket_labels == [
            "0-50k",
            "50-100k",
            "100-150k",
            "150-200k",
            "200-300k",
            "300k+",
        ]
        # The 2 seeded RIDA=0 rows are excluded — the total across buckets
        # equals the original 13 active fixture rows (status=active default).
        total = sum(int(row["count"]) for row in result.data)
        assert total == 13

    async def test_get_distribution_mileage_range_include_zero_prepends_bucket(
        self,
        populated_session: AsyncSession,
    ) -> None:
        """REQ-7 / REQ-4 — ``include_zero_mileage=True`` prepends the
        ``0 km (new)`` bucket and includes RIDA=0 rows in its count."""
        import hashlib

        import sqlalchemy as sa

        from app.modules.chat import tools as tools_module

        tools_module._reset_generic_tools_cache_for_tests()

        active_status_id = (
            await populated_session.execute(
                sa.select(DaeStatusas.id).where(DaeStatusas.code == "T")
            )
        ).scalar_one()
        for i in range(2):
            populated_session.add(
                VehicleSnapshot(
                    snapshot_date=_SNAPSHOT_DATE,
                    marke=f"NEW2-{i}",
                    komercinis_pav=f"M{i}",
                    gamybos_metai=2025,
                    rida=0,
                    dae_statusas_id=active_status_id,
                    soft_identity_hash=hashlib.sha256(f"new2-{i}-soft".encode()).digest(),
                    row_hash=hashlib.sha256(f"new2-{i}-row".encode()).digest(),
                )
            )
        await populated_session.commit()

        result = await tools_module.get_distribution(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            buckets_of="mileage_range",
            include_zero_mileage=True,
        )
        bucket_labels = [row[result.x_key] for row in result.data]
        assert bucket_labels == [
            "0 km (new)",
            "0-50k",
            "50-100k",
            "100-150k",
            "150-200k",
            "200-300k",
            "300k+",
        ]
        by_label = {row[result.x_key]: int(row["count"]) for row in result.data}
        assert by_label["0 km (new)"] == 2

    async def test_get_distribution_categorical_2d_fuel_by_marke(
        self,
        populated_session: AsyncSession,
    ) -> None:
        """REQ-4 / Q8 — ``buckets_of="fuel", group_by="marke"`` (the
        canonical 2-D categorical cross-tab) returns one row per distinct
        fuel, with one column per top-N marke + ``Other`` if the tail is
        non-empty."""
        from app.modules.chat import tools as tools_module
        from app.modules.chat.schemas import ChartSpec

        tools_module._reset_generic_tools_cache_for_tests()

        result = await tools_module.get_distribution(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            buckets_of="fuel",
            group_by="marke",
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "bar"
        assert result.stacked is True
        # The fixture has 10 marques. Top-8 + ``Other`` = 9 series total.
        assert len(result.y_keys) == 9
        assert "Other" in result.y_keys

    async def test_get_distribution_top_8_plus_other_cap_on_group_by(
        self,
        async_db_session: AsyncSession,
    ) -> None:
        """REQ-4 / Q5 — when ``group_by`` produces > 8 distinct series,
        cap at top-8 by total count + roll the tail into a single
        ``Other`` series.

        Seed 12 distinct marques against the active fleet; assert the
        resulting ``y_keys`` length is 9 (top-8 + ``Other``)."""
        import hashlib

        import sqlalchemy as sa

        from app.modules.chat import tools as tools_module

        await _ingest_fixture(async_db_session)
        tools_module._reset_generic_tools_cache_for_tests()

        active_status_id = (
            await async_db_session.execute(
                sa.select(DaeStatusas.id).where(DaeStatusas.code == "T")
            )
        ).scalar_one()
        # Seed 12 distinct made-up marques (rank-weighted counts so the
        # top-8 selection is deterministic).
        for rank in range(12):
            marke = f"BRAND{rank:02d}"
            count = (12 - rank) if rank < 8 else 1
            for k in range(count):
                async_db_session.add(
                    VehicleSnapshot(
                        snapshot_date=_SNAPSHOT_DATE,
                        marke=marke,
                        komercinis_pav=f"M{k}",
                        gamybos_metai=2024,
                        rida=20000,
                        dae_statusas_id=active_status_id,
                        keb_pavadinimas="Sedanas",
                        soft_identity_hash=hashlib.sha256(
                            f"top8-{rank}-{k}-soft".encode()
                        ).digest(),
                        row_hash=hashlib.sha256(f"top8-{rank}-{k}-row".encode()).digest(),
                    )
                )
        await async_db_session.commit()

        result = await tools_module.get_distribution(
            _make_ctx(async_db_session),
            snapshot_date=_SNAPSHOT_DATE,
            buckets_of="body_type",
            group_by="marke",
        )
        # Top-8 + Other = 9 series total.
        assert len(result.y_keys) == 9
        assert "Other" in result.y_keys


@pytest.mark.asyncio
class TestGetDistributionCache:
    """REQ-10 — repeat call with same args skips the SQL helper."""

    async def test_get_distribution_cache_hit_skips_sql_on_second_call(
        self,
        populated_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.modules.chat import tools as tools_module
        from app.modules.vehicles import generic_aggregates

        tools_module._reset_generic_tools_cache_for_tests()

        call_count = {"n": 0}
        original = generic_aggregates.distribution

        async def _spy(*args, **kwargs):  # type: ignore[no-untyped-def]
            call_count["n"] += 1
            return await original(*args, **kwargs)

        monkeypatch.setattr(generic_aggregates, "distribution", _spy)

        first = await tools_module.get_distribution(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            buckets_of="mileage_range",
        )
        second = await tools_module.get_distribution(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            buckets_of="mileage_range",
        )
        assert first.data == second.data
        assert call_count["n"] == 1, (
            f"expected distribution to be invoked exactly once "
            f"(cache hit on 2nd call); got {call_count['n']}"
        )


# ---------------------------------------------------------------------------
# Registry — get_distribution is registered alongside the existing 13 tools
# ---------------------------------------------------------------------------


class TestBuildToolsIncludesGetDistribution:
    """``build_tools()`` returns 14 tools after T06 (final count).

    (10 narrow + ``get_count`` + ``get_top_by_metric`` + ``get_time_series``
    + ``get_distribution``.)
    """

    def test_build_tools_returns_at_least_fourteen_after_t06(self) -> None:
        from app.modules.chat.tools import build_tools

        tools = build_tools()
        assert len(tools) >= 14, f"expected at least 14 tools, got {len(tools)}"

    def test_get_distribution_is_registered(self) -> None:
        from app.modules.chat.tools import build_tools

        names = {tool.name for tool in build_tools()}
        assert "get_distribution" in names

    def test_get_distribution_docstring_at_least_twenty_chars(self) -> None:
        """LLM-load-bearing — the tool docstring is the model's only signal."""
        from app.modules.chat.tools import build_tools

        for tool in build_tools():
            if tool.name == "get_distribution":
                doc = tool.function.__doc__
                assert doc is not None
                assert len(doc.strip()) >= 20
                return
        pytest.fail("get_distribution tool not in build_tools()")
