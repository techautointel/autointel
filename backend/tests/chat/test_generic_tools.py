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
    """``build_tools()`` returns 11 tools after T03 (10 narrow + get_count)."""

    def test_build_tools_returns_eleven_after_t03(self) -> None:
        from app.modules.chat.tools import build_tools

        tools = build_tools()
        assert len(tools) == 11, f"expected 11 tools, got {len(tools)}"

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
