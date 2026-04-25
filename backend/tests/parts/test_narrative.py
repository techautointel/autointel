"""Phase 4 (ai-1-parts-demand-narrative) tests.

Covers — lean overnight scope:

* Agent FunctionModel test: structured 3-paragraph response.
* Cache hit path: prepopulated Redis blob returns ``cache_hit=True`` and
  does NOT invoke the agent.
* Route 404: empty DB returns the byte-exact ``"no snapshots ingested yet"``.
* Route 503: a raised :class:`google.api_core.exceptions.GoogleAPIError`
  is mapped to the byte-exact 503 narrative-unavailable body.

All tests use Pydantic AI's :class:`pydantic_ai.models.function.FunctionModel`
per ADR-0024 — no live Vertex AI traffic in CI.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

import pytest
import pytest_asyncio
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from httpx import ASGITransport, AsyncClient
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.modules.auth.models import User
from app.modules.parts import narrative as parts_narrative
from app.modules.parts.models import (  # noqa: F401 — registers tables
    PartsCatalog,
    PartsDemandEstimate,
    ServiceSchedule,
)
from app.modules.parts.schemas import (
    PartsNarrativeAgentOutput,
    PartsNarrativeResponse,
)
from app.modules.parts.services import compute_parts_demand_estimate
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


_LOGIN = "/api/v1/auth/login"
_TEST_EMAIL = "parts-narrative-user@example.com"
_TEST_PASSWORD = "Parts-Narrative-T01-Secret"
_SNAPSHOT_DATE = date(2026, 4, 1)


# ---------------------------------------------------------------------------
# Helpers — fake agent + DB seed + http client
# ---------------------------------------------------------------------------


def _make_fake_narrative_agent(
    output: PartsNarrativeAgentOutput,
) -> Agent[None, PartsNarrativeAgentOutput]:
    """Build a Pydantic AI :class:`Agent` whose model returns ``output``.

    The narrative agent uses ``output_type=PartsNarrativeAgentOutput`` so
    the FunctionModel must emit the structured-output payload as a
    ToolCallPart against the implicit ``final_result`` tool that
    Pydantic AI registers for output-type extraction. We sidestep that
    by using a plain :class:`TextPart` whose content is a valid JSON
    payload — Pydantic AI's PromptedOutputSchema (used when no
    ToolCallPart is emitted) accepts that.
    """

    payload = json.dumps(output.model_dump())

    async def fn(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(content=payload)])

    model = FunctionModel(fn)
    return Agent(
        model,
        output_type=PartsNarrativeAgentOutput,
        system_prompt=parts_narrative.PARTS_NARRATIVE_SYSTEM_PROMPT,
    )


async def _seed_user(session: AsyncSession) -> User:
    from app.modules.auth.manager import UserManager
    from app.modules.auth.schemas import UserCreate

    user_db = SQLAlchemyUserDatabase(session, User)
    manager = UserManager(user_db)
    user = await manager.create(UserCreate(email=_TEST_EMAIL, password=_TEST_PASSWORD))
    await session.commit()
    return user


def _build_client(session: AsyncSession) -> AsyncClient:
    from app.core.db import get_db
    from app.main import app
    from app.modules.auth.rate_limit import login_rate_limiter

    async def _override_get_db():
        yield session

    async def _noop_rate_limit() -> None:
        return None

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[login_rate_limiter] = _noop_rate_limit
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")


@pytest_asyncio.fixture
async def http_client(async_db_session: AsyncSession):
    from app.main import app

    client = _build_client(async_db_session)
    try:
        yield client
    finally:
        await client.aclose()
        app.dependency_overrides.clear()
        parts_narrative.reset_narrative_agent_for_tests()


async def _login(client: AsyncClient) -> None:
    response = await client.post(
        _LOGIN, data={"username": _TEST_EMAIL, "password": _TEST_PASSWORD}
    )
    assert 200 <= response.status_code < 300, response.text


async def _seed_full_fixture(session: AsyncSession) -> None:
    """Seed apskritis x parts_catalog x service_schedule x vehicles + import_log."""
    apskritis_vil = Apskritis(code="VIL", description_en="Vilnius")
    apskritis_kau = Apskritis(code="KAU", description_en="Kaunas")
    session.add_all([apskritis_vil, apskritis_kau])
    await session.flush()

    oil_filter = PartsCatalog(
        id=1,
        code="oil_filter",
        name_en="Oil filter",
        category="consumable",
        display_order=1,
    )
    session.add(oil_filter)
    await session.flush()

    schedules = [
        ServiceSchedule(
            marke="TOYOTA",
            komercinis_pav="COROLLA",
            year_band_start=2010,
            year_band_end=2014,
            part_id=1,
            interval_km=15_000,
            interval_years=None,
            source_confidence="high",
            source="manual",
        ),
    ]
    session.add_all(schedules)
    await session.flush()

    # 4 eligible vehicles.
    vehicles = []
    for i in range(4):
        seed = f"v{i}".encode()
        region_id = apskritis_vil.id if i % 2 == 0 else apskritis_kau.id
        vehicles.append(
            VehicleSnapshot(
                snapshot_date=_SNAPSHOT_DATE,
                marke="TOYOTA",
                komercinis_pav="COROLLA",
                gamybos_metai=2012,
                rida=20_000,
                apskritis_id=region_id,
                vehicle_age_years=10,
                soft_identity_hash=hashlib.sha256(seed + b"-soft").digest(),
                row_hash=hashlib.sha256(seed + b"-row").digest(),
            )
        )
    session.add_all(vehicles)

    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="test://fixture",
            row_count_in=4,
            row_count_loaded=4,
            row_count_skipped=0,
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
            status="succeeded",
        )
    )
    await session.commit()

    await compute_parts_demand_estimate(session, _SNAPSHOT_DATE)
    await session.commit()


# ---------------------------------------------------------------------------
# T02 / T03 — agent + service helper unit tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_parts_narrative_returns_three_paragraphs(
    async_db_session: AsyncSession,
) -> None:
    """REQ-2 / REQ-3: FunctionModel-mocked agent returns the 3 paragraphs.

    The service helper threads the agent output into a typed response
    with ``cache_hit=False`` and a populated ``generated_at`` timestamp.
    """
    await _seed_full_fixture(async_db_session)

    fake_output = PartsNarrativeAgentOutput(
        top_demand_paragraph=("Brake wear leads demand again, concentrated in Vilnius."),
        anomalies_paragraph="No notable anomalies this snapshot.",
        recommendations_paragraph=(
            "Prioritise stocking brake pads in the southern counties."
        ),
    )
    fake_agent = _make_fake_narrative_agent(fake_output)

    response = await parts_narrative.generate_parts_narrative(
        async_db_session,
        _SNAPSHOT_DATE,
        redis_client=None,
        agent_override=fake_agent,
    )

    assert isinstance(response, PartsNarrativeResponse)
    assert response.snapshot_date == _SNAPSHOT_DATE
    assert response.top_demand_paragraph == fake_output.top_demand_paragraph
    assert response.anomalies_paragraph == fake_output.anomalies_paragraph
    assert response.recommendations_paragraph == fake_output.recommendations_paragraph
    assert response.model_id == parts_narrative.NARRATIVE_MODEL_ID
    assert response.cache_hit is False
    assert isinstance(response.generated_at, datetime)


@pytest.mark.asyncio
async def test_generate_parts_narrative_cache_hit_returns_cached_payload(
    async_db_session: AsyncSession,
) -> None:
    """REQ-5: prepopulated cache returns ``cache_hit=True`` without invoking the agent."""
    await _seed_full_fixture(async_db_session)

    cached = PartsNarrativeResponse(
        snapshot_date=_SNAPSHOT_DATE,
        generated_at=datetime(2026, 4, 1, 12, 0, tzinfo=UTC),
        top_demand_paragraph="Cached top demand text.",
        anomalies_paragraph="Cached anomalies text.",
        recommendations_paragraph="Cached recommendations text.",
        model_id=parts_narrative.NARRATIVE_MODEL_ID,
        cache_hit=False,  # persisted with False; route flips to True on read
    )
    cache_key = f"parts:narrative:v1:{_SNAPSHOT_DATE.isoformat()}"

    class FakeRedis:
        def __init__(self, blob: bytes) -> None:
            self._blob = blob
            self.get_calls: list[str] = []
            self.set_calls: list[tuple[str, bytes, int | None]] = []

        async def get(self, key: str) -> bytes | None:
            self.get_calls.append(key)
            return self._blob if key == cache_key else None

        async def set(self, key: str, value: bytes, ex: int | None = None) -> None:
            self.set_calls.append((key, value, ex))

    fake_redis = FakeRedis(cached.model_dump_json().encode("utf-8"))

    # Use an agent that would EXPLODE if invoked — ensures cache short-circuit.
    async def explode(*_args: Any, **_kwargs: Any) -> ModelResponse:
        msg = "agent must NOT be invoked on cache hit"
        raise AssertionError(msg)

    explode_agent: Agent[None, PartsNarrativeAgentOutput] = Agent(
        FunctionModel(explode),
        output_type=PartsNarrativeAgentOutput,
    )

    response = await parts_narrative.generate_parts_narrative(
        async_db_session,
        _SNAPSHOT_DATE,
        redis_client=fake_redis,  # type: ignore[arg-type]
        agent_override=explode_agent,
    )

    assert response.cache_hit is True
    assert response.top_demand_paragraph == cached.top_demand_paragraph
    assert response.anomalies_paragraph == cached.anomalies_paragraph
    assert response.recommendations_paragraph == cached.recommendations_paragraph
    assert fake_redis.get_calls == [cache_key]
    # No SET on cache hit.
    assert fake_redis.set_calls == []


# ---------------------------------------------------------------------------
# T04 — route integration tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_narrative_route_404_on_empty_db(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    """REQ-6: empty / unknown snapshot returns the byte-exact 404 body."""
    await _seed_user(async_db_session)
    await _login(http_client)

    response = await http_client.get("/api/v1/parts/narrative")
    assert response.status_code == 404
    assert response.json() == {"detail": "no snapshots ingested yet"}


@pytest.mark.asyncio
async def test_narrative_route_503_on_gemini_failure(
    async_db_session: AsyncSession, http_client: AsyncClient
) -> None:
    """REQ-7: a Gemini failure surfaces as the byte-exact 503 friendly-fallback body."""
    from google.api_core import exceptions as google_exceptions

    from app.core.redis import get_redis_cache
    from app.main import app

    await _seed_user(async_db_session)
    await _seed_full_fixture(async_db_session)
    await _login(http_client)

    # Build an agent that raises Vertex AI's typed unavailability error.
    async def boom(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise google_exceptions.ServiceUnavailable("vertex offline")

    failing_agent: Agent[None, PartsNarrativeAgentOutput] = Agent(
        FunctionModel(boom),
        output_type=PartsNarrativeAgentOutput,
    )

    # Force the build_narrative_agent factory to return our failing agent.
    parts_narrative.reset_narrative_agent_for_tests()
    parts_narrative._agent = failing_agent  # test-only seam (module-private)

    # No-op redis dependency so we never reach a real Redis pool.
    class NullRedis:
        async def get(self, _key: str) -> bytes | None:
            return None

        async def set(self, *_args: Any, **_kwargs: Any) -> None:
            return None

    async def _fake_cache():
        yield NullRedis()

    app.dependency_overrides[get_redis_cache] = _fake_cache

    try:
        response = await http_client.get("/api/v1/parts/narrative")
    finally:
        app.dependency_overrides.pop(get_redis_cache, None)
        parts_narrative.reset_narrative_agent_for_tests()

    assert response.status_code == 503
    assert response.json() == {
        "detail": "AI narrative temporarily unavailable, dashboard data is still accurate"
    }
