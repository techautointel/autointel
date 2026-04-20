"""Pydantic AI tool registry tests (ai-fleet-chat T03).

T03 wraps 10 of the highest-value ``app.modules.vehicles.{services,stats,
regional}`` helpers as Pydantic AI :class:`pydantic_ai.Tool` callables so
the chat agent (T04) can answer fleet questions WITHOUT a SQL escape
hatch (Q2 Option A locked, ADR-0024). This test file is the RED side of
that TDD pair.

Coverage matrix (per ``docs/specs/ai-fleet-chat/design.md`` § "Tool
catalog"):

* Per-tool registration shape — every tool exposes a callable
  ``function`` attribute (the underlying async wrapper) and a
  non-empty docstring (≥20 chars) which is the LLM's only signal for
  *when* to call (LLM-load-bearing per the task brief).
* Per-tool happy path — call the tool against a populated
  ``async_db_session`` fixture (15-row ``sample-brand-model.csv`` at
  ``2026-01-01``) and assert the return shape matches either the
  documented Pydantic data model OR a :class:`ChartSpec`.
* Filter narrowing — ``get_top_brands`` with ``marke=["BMW"]`` returns
  exactly the BMW row; downstream behaviour is the helper's
  responsibility (already covered by the brand-model dashboard tests).
* ``snapshot_date=None`` resolves to the latest snapshot via
  :func:`services.resolve_snapshot_date`.
* Aggregate-only contract (Q9 spec resolution) — no row-level data
  surfaces in any tool return; tests assert by checking the chart-spec
  ``data`` rows carry only aggregate keys (``count`` / ``brand`` /
  ``year_bucket`` / etc.) and never raw vehicle identity columns
  (``MARKE`` + ``KOMERCINIS_PAV`` co-occurring with anything other
  than a count, ``KILMES_SALIS`` plus ``GAMYBOS_METAI``, etc.).

The tests deliberately do NOT boot Pydantic AI's Vertex adapter or
the streaming route. Tools are exercised by constructing a minimal
:class:`pydantic_ai.RunContext` with the test ``AsyncSession`` baked
into ``deps``; the agent integration belongs to T04 / T05.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from pydantic_ai import RunContext, Tool
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage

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

    from app.modules.vehicles.filters import BrandModelFilters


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
    # The snapshot-resolver helper reads ImportLog rows; commit so
    # subsequent helper calls in the same session see the row.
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
# Tool registry shape
# ---------------------------------------------------------------------------


class TestBuildTools:
    """Registry-level invariants — count, names, shape, docstrings."""

    def test_build_tools_returns_exactly_ten_tool_instances(self) -> None:
        """The 10 narrow ``ai-fleet-chat`` tools must remain registered (REQ-11
        of ``ai-chat-generic-tools`` — coexistence, no deprecation).

        ``ai-chat-generic-tools`` T03+ register additional generic tools
        (``get_count`` then T04-T06's three more) alongside these 10.
        This assertion was originally an exact ``== 10`` snapshot; we
        relax it to ``>= 10`` so the 10 narrow tools' presence stays
        load-bearing without coupling the test to the running
        generic-tool count. The narrow-tool name set is pinned
        separately by ``test_build_tools_names_match_design_catalog``.
        """
        from app.modules.chat.tools import build_tools

        tools = build_tools()
        assert len(tools) >= 10, f"expected at least 10 tools, got {len(tools)}"
        for tool in tools:
            assert isinstance(tool, Tool), (
                f"every entry must be a pydantic_ai.Tool; got {type(tool).__name__}"
            )

    def test_build_tools_names_match_design_catalog(self) -> None:
        """All 10 narrow catalog names from ``ai-fleet-chat`` design.md
        must be present (REQ-11 — coexistence). ``ai-chat-generic-tools``
        T03+ add additional generic-tool names alongside these; we
        assert *superset*, not equality, so the narrow-tool catalog
        stays pinned without coupling the test to the running
        generic-tool count.
        """
        from app.modules.chat.tools import build_tools

        narrow_catalog = {
            "get_total",
            "get_top_brands",
            "get_top_models",
            "get_by_year",
            "get_by_region",
            "get_by_fuel_detail",
            "get_ev_adoption_by_year",
            "get_age_mileage_matrix",
            "get_origin_bloc_breakdown",
            "get_by_origin",
        }
        names = {tool.name for tool in build_tools()}
        missing = narrow_catalog - names
        assert not missing, (
            f"narrow-tool catalog drift: {missing!r} no longer registered; got {names!r}"
        )

    def test_every_tool_has_callable_function(self) -> None:
        from app.modules.chat.tools import build_tools

        for tool in build_tools():
            assert callable(tool.function), (
                f"tool {tool.name!r}.function must be callable"
            )

    def test_every_tool_docstring_at_least_twenty_chars(self) -> None:
        """Docstrings are the LLM's only signal for when to call — REQUIRED."""
        from app.modules.chat.tools import build_tools

        for tool in build_tools():
            doc = tool.function.__doc__
            assert doc is not None, f"tool {tool.name!r} must have a docstring"
            assert len(doc.strip()) >= 20, (
                f"tool {tool.name!r} docstring too short ({len(doc.strip())} chars); "
                "LLM needs ≥20 chars of when-to-call signal"
            )


class TestChatToolDeps:
    """Deps dataclass / TypedDict carries the request session."""

    def test_chat_tool_deps_holds_session(self) -> None:
        from app.modules.chat.tools import ChatToolDeps

        # Sentinel — only the .session attribute matters for the tool body.
        deps = ChatToolDeps(session="sentinel")  # type: ignore[arg-type]
        assert deps.session == "sentinel"


# ---------------------------------------------------------------------------
# Per-tool happy-path tests against the populated fixture
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestGetTotal:
    """``get_total`` wraps :func:`stats.stats_total` → ``StatsTotal``."""

    async def test_returns_stats_total_with_three_counts(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.tools import get_total
        from app.modules.vehicles.schemas import StatsTotal

        result = await get_total(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        assert isinstance(result, StatsTotal)
        assert result.snapshot_date == _SNAPSHOT_DATE
        # Fixture has 15 rows — at least the three integer counts must
        # be present and ``total`` must equal the row count.
        assert result.total == 15
        assert result.total_active >= 0
        assert result.total_deregistered >= 0

    async def test_snapshot_date_none_resolves_to_latest(
        self, populated_session: AsyncSession
    ) -> None:
        """``snapshot_date=None`` → resolve to the latest successful snapshot."""
        from app.modules.chat.tools import get_total

        result = await get_total(_make_ctx(populated_session), snapshot_date=None)
        # The fixture's latest snapshot is 2026-01-01.
        assert result.snapshot_date == _SNAPSHOT_DATE
        assert result.total == 15


@pytest.mark.asyncio
class TestGetTopBrands:
    """``get_top_brands`` → bar :class:`ChartSpec`."""

    async def test_returns_chart_spec_bar(self, populated_session: AsyncSession) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_top_brands

        result = await get_top_brands(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "bar"
        # Fixture has 10 distinct brands — no Other roll-up triggers.
        assert len(result.data) == 10
        # Every row carries the documented aggregate keys (no row-level
        # vehicle identity surface).
        for row in result.data:
            assert set(row.keys()) <= {"brand", "count"}
            assert "brand" in row
            assert "count" in row

    async def test_marke_filter_narrows_to_single_brand(
        self, populated_session: AsyncSession
    ) -> None:
        """Filter arg ``marke=['BMW']`` → only the BMW row in the chart data."""
        from app.modules.chat.tools import get_top_brands

        result = await get_top_brands(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            marke=["BMW"],
        )
        assert len(result.data) == 1
        assert result.data[0]["brand"] == "BMW"
        assert result.data[0]["count"] == 2  # Fixture has 2 BMW rows.

    async def test_snapshot_date_none_resolves_to_latest(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.tools import get_top_brands

        result = await get_top_brands(_make_ctx(populated_session), snapshot_date=None)
        assert len(result.data) == 10  # Fixture's 10 distinct brands.


class TestFilterValueNormalisation:
    """T11 follow-up: normaliser maps natural-language filter values
    (e.g. ``region="Kauno apskritis"``, ``fuel="electric"``,
    ``owner_type="corporate"``) to the canonical 3-letter codes /
    Lithuanian labels the SQL filters expect. The T11 smoke surfaced
    silent zero-result queries when the LLM passed un-normalised values.

    These tests exercise ``_build_brand_model_filters`` directly (the
    only entry point that builds a ``BrandModelFilters`` from
    LLM-supplied args) so we don't need a populated session.
    """

    @staticmethod
    def _build(
        *,
        marke: list[str] | None = None,
        modelis: list[str] | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        region: list[str] | None = None,
        fuel: list[str] | None = None,
        owner_type: list[str] | None = None,
    ) -> BrandModelFilters | None:
        from app.modules.chat.tools import _build_brand_model_filters

        result = _build_brand_model_filters(
            snapshot_date=_SNAPSHOT_DATE,
            marke=marke,
            modelis=modelis,
            year_from=year_from,
            year_to=year_to,
            region=region,
            fuel=fuel,
            owner_type=owner_type,
        )
        # `_build_brand_model_filters` is typed `Any` to dodge a circular
        # import in the production path; cast back here so callers get
        # full attribute typing on `.region` / `.fuel` / `.owner_type`.
        from typing import cast

        return cast("BrandModelFilters | None", result)

    def test_region_lithuanian_phrase_maps_to_three_letter_code(self) -> None:
        f = self._build(region=["Kauno apskritis"])
        assert f is not None
        assert f.region == ["KAU"]

    def test_region_english_city_name_maps_to_three_letter_code(self) -> None:
        f = self._build(region=["Vilnius"])
        assert f is not None
        assert f.region == ["VIL"]

    def test_region_already_canonical_passes_through(self) -> None:
        f = self._build(region=["KAU", "VIL"])
        assert f is not None
        assert f.region == ["KAU", "VIL"]

    def test_region_diacritic_maps_to_canonical(self) -> None:
        # Šiauliai (Lithuanian) → ŠIA (canonical with diacritic)
        f = self._build(region=["Šiauliai"])
        assert f is not None
        assert f.region == ["ŠIA"]

    def test_region_unknown_value_passes_through_verbatim(self) -> None:
        # Better to surface zero rows than silently coerce to a wrong
        # county; the LLM gets a chance to retry with a better value.
        f = self._build(region=["Atlantis"])
        assert f is not None
        assert f.region == ["Atlantis"]

    def test_fuel_english_keyword_maps_to_lithuanian_label(self) -> None:
        f = self._build(fuel=["electric"])
        assert f is not None
        assert f.fuel == ["Elektra"]

    def test_fuel_diesel_maps_to_dyzelinas(self) -> None:
        f = self._build(fuel=["diesel"])
        assert f is not None
        assert f.fuel == ["Dyzelinas"]

    def test_owner_type_corporate_maps_to_juridinis(self) -> None:
        f = self._build(owner_type=["corporate"])
        assert f is not None
        assert f.owner_type == ["Juridinis"]

    def test_owner_type_private_maps_to_fizinis(self) -> None:
        f = self._build(owner_type=["private"])
        assert f is not None
        assert f.owner_type == ["Fizinis"]

    def test_no_filter_axis_returns_none(self) -> None:
        # No-filter fast path preserved end-to-end.
        assert self._build() is None


@pytest.mark.asyncio
class TestGetTopModels:
    """``get_top_models`` → bar :class:`ChartSpec`."""

    async def test_returns_chart_spec_bar(self, populated_session: AsyncSession) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_top_models

        result = await get_top_models(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "bar"
        assert len(result.data) > 0
        # Aggregate-only — each row is a (brand, model, count) tuple.
        for row in result.data:
            assert "brand" in row
            assert "model" in row
            assert "count" in row


@pytest.mark.asyncio
class TestGetByYear:
    """``get_by_year`` → bar :class:`ChartSpec` (31 stable buckets)."""

    async def test_returns_chart_spec_with_31_buckets(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_by_year

        result = await get_by_year(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "bar"
        # Per-design: 30 individual years + ">30 yrs" catch-all = 31 buckets.
        assert len(result.data) == 31
        for row in result.data:
            assert "year_bucket" in row
            assert "count" in row


@pytest.mark.asyncio
class TestGetByRegion:
    """``get_by_region`` → bar :class:`ChartSpec` with granularity."""

    async def test_county_granularity_returns_chart_spec(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_by_region

        result = await get_by_region(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            granularity="county",
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "bar"
        for row in result.data:
            assert "region_code" in row
            assert "count" in row

    async def test_municipality_granularity_returns_chart_spec(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.tools import get_by_region

        result = await get_by_region(
            _make_ctx(populated_session),
            snapshot_date=_SNAPSHOT_DATE,
            granularity="municipality",
        )
        # Municipality may have no rows in the fixture (savivaldybe is
        # blank in sample-brand-model.csv) → at least the chart envelope
        # is well-formed.
        assert result.type == "bar"
        assert isinstance(result.data, list)


@pytest.mark.asyncio
class TestGetByFuelDetail:
    """``get_by_fuel_detail`` → bar :class:`ChartSpec`."""

    async def test_returns_chart_spec_bar(self, populated_session: AsyncSession) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_by_fuel_detail

        result = await get_by_fuel_detail(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "bar"
        assert len(result.data) > 0
        for row in result.data:
            assert "degalai_code" in row
            assert "count" in row


@pytest.mark.asyncio
class TestGetEvAdoptionByYear:
    """``get_ev_adoption_by_year`` → multi-series line :class:`ChartSpec`."""

    async def test_returns_multi_series_line(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_ev_adoption_by_year

        result = await get_ev_adoption_by_year(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "line"
        # Per-design: multi-series (BEV + Hybrid).
        assert set(result.y_keys) == {"bev_count", "hybrid_count"}
        for row in result.data:
            assert "year" in row
            assert "bev_count" in row
            assert "hybrid_count" in row


@pytest.mark.asyncio
class TestGetAgeMileageMatrix:
    """``get_age_mileage_matrix`` → structured Pydantic model (NOT ChartSpec)."""

    async def test_returns_42_cell_matrix_pydantic_model(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import AgeMileageMatrix, get_age_mileage_matrix

        result = await get_age_mileage_matrix(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        # Brief: matrix has no clean Recharts mapping → return a structured
        # Pydantic model, NOT a ChartSpec.
        assert not isinstance(result, ChartSpec)
        assert isinstance(result, AgeMileageMatrix)
        # Per-design: 7 age buckets x 6 mileage buckets = 42 cells.
        assert len(result.cells) == 42
        for cell in result.cells:
            assert cell.age_bucket
            assert cell.mileage_bucket
            assert cell.count >= 0


@pytest.mark.asyncio
class TestGetOriginBlocBreakdown:
    """``get_origin_bloc_breakdown`` → pie :class:`ChartSpec`."""

    async def test_returns_chart_spec_pie_with_four_buckets(
        self, populated_session: AsyncSession
    ) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_origin_bloc_breakdown

        result = await get_origin_bloc_breakdown(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "pie"
        # Per-design: always 4 buckets in fixed order (Domestic / EU /
        # Non-EU / Unknown).
        assert len(result.data) == 4
        bloc_names = [row["bloc"] for row in result.data]
        assert bloc_names == ["Domestic", "EU", "Non-EU", "Unknown"]


@pytest.mark.asyncio
class TestGetByOrigin:
    """``get_by_origin`` → bar :class:`ChartSpec`."""

    async def test_returns_chart_spec_bar(self, populated_session: AsyncSession) -> None:
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import get_by_origin

        result = await get_by_origin(
            _make_ctx(populated_session), snapshot_date=_SNAPSHOT_DATE
        )
        assert isinstance(result, ChartSpec)
        assert result.type == "bar"
        assert len(result.data) > 0
        for row in result.data:
            assert "kilmes_salis_code" in row
            assert "count" in row


# ---------------------------------------------------------------------------
# Aggregate-only contract — every chart-shaped tool's data is aggregate
# rows ONLY (no per-vehicle identity columns surface). Q9 spec resolution.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestAggregateOnlyContract:
    """No tool surfaces per-vehicle identity columns in its return."""

    async def test_no_chart_data_carries_raw_vehicle_identity_columns(
        self, populated_session: AsyncSession
    ) -> None:
        """Q9: aggregates-only — no row-level surface.

        For every chart-shaped tool, scan the ChartSpec.data rows and
        confirm none of them carry the suspect identity columns
        (``pirm_reg_data_lt`` / ``rida`` / ``vald_gim_dat_int`` /
        ``komercinis_pav`` paired with anything other than a count
        aggregate).
        """
        from app.modules.chat.schemas import ChartSpec
        from app.modules.chat.tools import (
            get_by_fuel_detail,
            get_by_origin,
            get_by_region,
            get_by_year,
            get_ev_adoption_by_year,
            get_origin_bloc_breakdown,
            get_top_brands,
            get_top_models,
        )

        ctx = _make_ctx(populated_session)
        forbidden_keys = {
            "pirm_reg_data_lt",
            "rida",
            "vald_gim_dat_int",
            "registration_date",
            "vehicle_id",
            "row_hash",
        }
        for tool_callable in (
            get_top_brands,
            get_top_models,
            get_by_year,
            get_by_fuel_detail,
            get_ev_adoption_by_year,
            get_origin_bloc_breakdown,
            get_by_origin,
        ):
            result = await tool_callable(ctx, snapshot_date=_SNAPSHOT_DATE)
            assert isinstance(result, ChartSpec), (
                f"{tool_callable.__name__} must return a ChartSpec"
            )
            for row in result.data:
                leaked = forbidden_keys & row.keys()
                assert not leaked, (
                    f"{tool_callable.__name__} leaked identity keys "
                    f"{leaked!r} in row {row!r} — aggregate-only contract violated"
                )

        # by-region tool (separate granularity arg).
        region_result = await get_by_region(
            ctx, snapshot_date=_SNAPSHOT_DATE, granularity="county"
        )
        for row in region_result.data:
            leaked = forbidden_keys & row.keys()
            assert not leaked, (
                f"get_by_region leaked identity keys {leaked!r} in row {row!r}"
            )
