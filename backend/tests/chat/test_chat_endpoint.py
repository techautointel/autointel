"""Backend integration tests for ``POST /api/v1/chat`` (ai-fleet-chat).

T01 shipped a single failing TDD test
(``test_post_chat_streams_text_frame``) that asserts the streaming
endpoint emits a real assistant ``text`` frame followed by a ``done``
terminator. T01's placeholder route only emitted a literal "T01
placeholder" string, so the test failed on content (NOT on import / 404
/ wrong content type).

T04 wires the real Pydantic AI ``agent.iter`` handler and this test
flips green. To keep CI hermetic, T04 swaps the production Vertex AI
``Agent`` for a :class:`pydantic_ai.models.function.FunctionModel`-
backed agent via FastAPI's ``app.dependency_overrides`` mechanism on
:func:`app.modules.chat.routes.get_chat_agent`.

T04 also adds:

* ``test_post_chat_unauthenticated_returns_401`` — REQ-1 auth gate.
* ``test_post_chat_emits_chart_frame_before_text`` — REQ-5 + REQ-1
  ordering: chart frames land before the LLM's prose summary.
* ``test_post_chat_no_snapshots_emits_error_frame`` — T03 carry-forward
  exception ladder maps ``RuntimeError("no snapshots ingested yet …")``
  to ``code="no_snapshots_available"`` (REQ-3).
* ``test_post_chat_tool_validation_failure_emits_error_frame`` — when a
  tool returns a malformed dict that fails ``ChartSpec.model_validate``,
  the route emits ``code="tool_error"`` (REQ-3).
* ``test_post_chat_done_is_always_last_even_on_error`` — try/finally
  contract from REQ-1.
* ``test_post_chat_aborted_midstream_terminates_cleanly`` — REQ-1
  cancellation: client disconnect cancels the agent run cleanly.
* ``test_post_chat_message_history_passed_to_agent`` — REQ-12 carry-
  forward (smoke; T05 expands this).

Why FunctionModel? Pydantic AI's documented testing harness:
``FunctionModel(function=..., stream_function=...)`` lets us drive a
deterministic event sequence into ``agent.iter(...)`` without a live
Vertex AI call. The two callables share a tiny per-test state dict so
the first turn returns a tool call and the second turn returns the
final text.

Why a local FastAPI app + router mount instead of ``app.main.app``?
T01's pattern keeps the test surface minimal — the chat router is
mounted on a throwaway FastAPI instance at ``/api/v1`` so the auth +
agent dependency overrides cannot leak into other test modules. T05
will add a parallel suite that mounts via ``app.main.app`` once the
end-to-end fixture story is settled.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
)
from pydantic_ai.models.function import (
    AgentInfo,
    DeltaToolCall,
    FunctionModel,
)

from app.modules.auth.deps import current_active_user
from app.modules.chat.routes import get_chat_agent
from app.modules.chat.routes import router as chat_router
from app.modules.chat.schemas import ChartSpec
from app.modules.chat.tools import ChatToolDeps

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

# ---------------------------------------------------------------------------
# Helper — build a fake agent driven by a deterministic FunctionModel
# ---------------------------------------------------------------------------


def _make_fake_agent(
    *,
    text_response: str = "The Lithuanian fleet is large.",
    tool_name: str | None = None,
    tool_args: dict[str, Any] | None = None,
    tool_return: Any = None,
) -> Agent[ChatToolDeps, str]:
    """Build a Pydantic AI :class:`Agent` backed by a :class:`FunctionModel`.

    Drives a deterministic two-turn sequence:

    * Turn 1 (if ``tool_name`` is set): return a ``ToolCallPart`` so
      Pydantic AI dispatches to the registered tool. The tool function
      returns ``tool_return``.
    * Turn 2 (or 1 if no tool): return a ``TextPart(content=text_response)``.

    Streaming version (``stream_function``) yields the same shape: a
    ``DeltaToolCall`` chunk on turn 1, then text chunks on turn 2.
    """
    state = {"turn": 0}

    async def fn(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        state["turn"] += 1
        if state["turn"] == 1 and tool_name is not None:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name=tool_name,
                        args=tool_args or {},
                        tool_call_id="tcall-1",
                    )
                ]
            )
        return ModelResponse(parts=[TextPart(content=text_response)])

    async def stream_fn(
        _messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[Any]:
        state["turn"] += 1
        if state["turn"] == 1 and tool_name is not None:
            yield {
                0: DeltaToolCall(
                    name=tool_name,
                    json_args=json.dumps(tool_args or {}),
                    tool_call_id="tcall-1",
                )
            }
        else:
            # Stream as multiple chunks so the route emits multiple TextFrames.
            chunk_size = max(1, len(text_response) // 3)
            for i in range(0, len(text_response), chunk_size):
                yield text_response[i : i + chunk_size]

    model = FunctionModel(fn, stream_function=stream_fn)
    agent: Agent[ChatToolDeps, str] = Agent(
        model,
        deps_type=ChatToolDeps,
        output_type=str,
    )
    if tool_name is not None:

        async def _registered_tool(**_kwargs: Any) -> Any:
            return tool_return

        # Pydantic AI auto-derives the schema from the function name + sig.
        # Register under the requested ``tool_name`` so the LLM can call it.
        _registered_tool.__name__ = tool_name
        agent.tool_plain(name=tool_name)(_registered_tool)
    return agent


def _make_failing_tool_agent(exc: Exception) -> Agent[ChatToolDeps, str]:
    """Build a fake agent whose tool body raises ``exc`` on call.

    Used to exercise the route's error ladder for tool-side failures
    (empty-DB ``RuntimeError``, validation errors, etc.). Both the
    streaming + non-streaming model functions emit the same single
    tool-call so the route's ``agent.iter`` path always lands inside
    the tool body where ``exc`` is raised.
    """
    tool_name = "failing_tool"

    async def fn(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=tool_name,
                    args={},
                    tool_call_id="tcall-1",
                )
            ]
        )

    async def stream_fn(
        _messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[Any]:
        yield {
            0: DeltaToolCall(
                name=tool_name,
                json_args="{}",
                tool_call_id="tcall-1",
            )
        }

    model = FunctionModel(fn, stream_function=stream_fn)
    agent: Agent[ChatToolDeps, str] = Agent(
        model,
        deps_type=ChatToolDeps,
        output_type=str,
    )

    async def _failing_tool() -> str:  # pragma: no cover — body raises before return
        raise exc

    _failing_tool.__name__ = tool_name
    agent.tool_plain(name=tool_name)(_failing_tool)
    return agent


def _build_test_app(*, agent: Agent[ChatToolDeps, str] | None = None) -> FastAPI:
    """Mount ``chat_router`` on a throwaway FastAPI app at ``/api/v1``.

    Mirrors the prefix ``app.main`` applies via ``settings.API_V1_STR``
    so the path lines up with the real endpoint contract
    (``POST /api/v1/chat``). Bypasses the fastapi-users session-cookie
    dependency so the test can drive the streaming body without a full
    login fixture; T05 will replace that with a real-cookie path. The
    ``agent`` override swaps in a deterministic FunctionModel-backed
    agent so no real Vertex AI call happens.

    Also overrides ``app.core.db.get_db`` because the chat route asks
    FastAPI for an :class:`AsyncSession`; the placeholder tool bodies
    in the FunctionModel-backed agent never touch it, but FastAPI must
    still be able to resolve the dependency.
    """
    from app.core.db import get_db

    app = FastAPI()
    app.include_router(chat_router, prefix="/api/v1")

    async def _fake_user() -> object:
        return _FakeUser()

    async def _fake_session() -> AsyncIterator[object]:
        yield object()

    app.dependency_overrides[current_active_user] = _fake_user
    app.dependency_overrides[get_db] = _fake_session

    if agent is not None:

        def _override_agent() -> Agent[ChatToolDeps, str]:
            return agent

        app.dependency_overrides[get_chat_agent] = _override_agent

    return app


class _FakeUser:
    """Stand-in user object the route injects into the Logfire span ``user_id``.

    Carries an ``id`` attribute so ``str(user.id)`` does not blow up.
    Real :class:`User` is a SQLAlchemy model with a ``UUID`` ``id``;
    the placeholder is just enough for ``str(...)`` to render.
    """

    id = "00000000-0000-0000-0000-000000000000"


# ---------------------------------------------------------------------------
# REQ-1 happy path — flips RED → GREEN at T04
# ---------------------------------------------------------------------------


# Sentinel words that a real LLM response can plausibly emit but that
# the T01 placeholder text frame deliberately does NOT contain.
_REAL_RESPONSE_MARKERS: tuple[str, ...] = (
    " the ",
    " a ",
    " is ",
    " are ",
    " fleet ",
    " vehicle",
    " registered",
)


@pytest.mark.asyncio
async def test_post_chat_streams_text_frame() -> None:
    """REQ-1: ``POST /api/v1/chat`` streams ``text`` frames followed by ``done``.

    T01 RED: placeholder body contained none of the real-response markers.
    T04 GREEN: a FunctionModel-backed agent emits "The Lithuanian fleet
    is large." (a short, English, fleet-relevant sentence) which contains
    " the ", " is ", and " fleet ".
    """
    fake_agent = _make_fake_agent(
        text_response="The Lithuanian fleet is large and growing every year."
    )
    app = _build_test_app(agent=fake_agent)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post(
            "/api/v1/chat",
            json={"message": "How big is the Lithuanian fleet?"},
        )

    assert response.status_code == 200, (
        f"chat endpoint must return 200; got {response.status_code}: {response.text!r}"
    )
    assert response.headers["content-type"].startswith("application/x-ndjson"), (
        f"expected NDJSON; got content-type {response.headers['content-type']!r}"
    )

    raw = response.content.decode("utf-8")
    lines = [line for line in raw.split("\n") if line]
    assert lines, "stream must emit at least one frame, got empty body"
    frames = [json.loads(line) for line in lines]

    text_frames = [f for f in frames if f.get("type") == "text"]
    done_frames = [f for f in frames if f.get("type") == "done"]
    assert text_frames, f"stream must contain at least one text frame; got {frames!r}"
    assert done_frames, f"stream must contain a done terminator; got {frames!r}"
    assert frames[-1].get("type") == "done", f"done frame must be last; got {frames!r}"

    full_text = "".join(f.get("value", "") for f in text_frames).lower()
    assert any(marker in full_text for marker in _REAL_RESPONSE_MARKERS), (
        f"text frame body must look like a real LLM answer (contain at "
        f"least one of {_REAL_RESPONSE_MARKERS!r}); got {full_text!r}"
    )


# ---------------------------------------------------------------------------
# REQ-1 auth gate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_chat_unauthenticated_returns_401() -> None:
    """REQ-1: unauthenticated requests return HTTP 401.

    The full app (without the ``current_active_user`` override) emits 401
    via fastapi-users' ``CookieTransport`` when no session cookie is sent.
    """
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(chat_router, prefix="/api/v1")
    # NOTE: no ``current_active_user`` override; fastapi-users emits 401.
    # No DB / agent overrides either — the auth dependency runs first
    # and aborts before either is touched.

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post(
            "/api/v1/chat",
            json={"message": "irrelevant — auth fails first"},
        )
    assert response.status_code == 401, (
        f"unauthenticated POST must return 401; got {response.status_code}: "
        f"{response.text!r}"
    )


# ---------------------------------------------------------------------------
# REQ-5 + REQ-1 — chart frame appears before the prose summary
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_chat_emits_chart_frame_before_text() -> None:
    """REQ-5 + REQ-1: a tool returning ``ChartSpec`` emits a ``chart`` frame.

    Frame ordering is also verified: the ``chart`` frame must appear
    before the LLM's prose ``text`` frames so the frontend can render
    the chart while the explanation streams in.
    """
    chart = ChartSpec(
        type="bar",
        title="Top brands",
        data=[{"brand": "BMW", "count": 100}, {"brand": "AUDI", "count": 80}],
        x_key="brand",
        y_keys=["count"],
    )
    fake_agent = _make_fake_agent(
        text_response="BMW leads the chart with 100 registrations.",
        tool_name="get_top_brands",
        tool_args={"marke": ["BMW", "AUDI"]},
        tool_return=chart,
    )
    app = _build_test_app(agent=fake_agent)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post(
            "/api/v1/chat",
            json={"message": "Top brands?"},
        )

    assert response.status_code == 200
    raw = response.content.decode("utf-8")
    lines = [line for line in raw.split("\n") if line]
    frames = [json.loads(line) for line in lines]

    types_in_order = [f["type"] for f in frames]
    # Must contain reasoning (tool call) → chart → at least one text → done
    assert "reasoning" in types_in_order, f"missing reasoning frame; got {frames!r}"
    assert "chart" in types_in_order, f"missing chart frame; got {frames!r}"
    assert "text" in types_in_order, f"missing text frame; got {frames!r}"
    assert frames[-1]["type"] == "done", f"done must be last; got {frames!r}"

    chart_idx = types_in_order.index("chart")
    text_idx = types_in_order.index("text")
    assert chart_idx < text_idx, (
        f"chart frame must precede text frames; got {types_in_order!r}"
    )

    # The chart payload round-trips through ChartSpec validation.
    chart_frame = frames[chart_idx]
    parsed = ChartSpec.model_validate(chart_frame["value"])
    assert parsed.type == "bar"
    assert parsed.title == "Top brands"
    assert parsed.data[0]["brand"] == "BMW"

    # The reasoning frame value mentions the tool name.
    reasoning_frames = [f for f in frames if f["type"] == "reasoning"]
    assert any("get_top_brands" in rf["value"] for rf in reasoning_frames), (
        f"reasoning frame must mention tool name; got {reasoning_frames!r}"
    )


# ---------------------------------------------------------------------------
# REQ-3 — exception ladder
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_chat_no_snapshots_emits_error_frame() -> None:
    """REQ-3 + T03 carry-forward: empty-DB RuntimeError → ``no_snapshots_available``.

    The tool body raises ``RuntimeError("no snapshots ingested yet — …")``
    (the literal sentinel ``_resolve_or_today`` emits in T03). The
    route's exception ladder maps it to a typed ``error`` frame with
    ``code="no_snapshots_available"`` followed by a ``done`` frame.
    Status code is 200 — errors flow in-band.
    """
    fake_agent = _make_failing_tool_agent(
        RuntimeError("no snapshots ingested yet — cannot answer aggregate questions"),
    )
    app = _build_test_app(agent=fake_agent)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post(
            "/api/v1/chat",
            json={"message": "fleet?"},
        )

    assert response.status_code == 200, "errors are in-band; HTTP stays 200"
    raw = response.content.decode("utf-8")
    lines = [line for line in raw.split("\n") if line]
    frames = [json.loads(line) for line in lines]

    error_frames = [f for f in frames if f["type"] == "error"]
    assert error_frames, f"expected an error frame; got {frames!r}"
    assert error_frames[0]["value"]["code"] == "no_snapshots_available", (
        f"unexpected error code: {error_frames[0]!r}"
    )
    assert frames[-1]["type"] == "done", f"done must always be last; got {frames!r}"


@pytest.mark.asyncio
async def test_post_chat_tool_validation_failure_emits_error_frame() -> None:
    """REQ-3: a Pydantic ``ValidationError`` raised by a tool maps to ``tool_error``.

    Simulates a tool that constructs a malformed ``ChartSpec`` (e.g. an
    invalid ``type`` value) and the validation error bubbles up to the
    route's exception ladder.
    """
    from pydantic import BaseModel as _BaseModel
    from pydantic_core import ValidationError as _PydanticValidationError

    # Build a ValidationError by deliberately validating against a model.
    class _Probe(_BaseModel):
        x: int

    try:
        _Probe.model_validate({"x": "not an int"})
        msg = "validation should have failed"
        raise AssertionError(msg)
    except _PydanticValidationError as exc:
        validation_error = exc

    fake_agent = _make_failing_tool_agent(validation_error)
    app = _build_test_app(agent=fake_agent)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post(
            "/api/v1/chat",
            json={"message": "trigger validation"},
        )

    assert response.status_code == 200
    raw = response.content.decode("utf-8")
    lines = [line for line in raw.split("\n") if line]
    frames = [json.loads(line) for line in lines]

    error_frames = [f for f in frames if f["type"] == "error"]
    assert error_frames, f"expected an error frame; got {frames!r}"
    assert error_frames[0]["value"]["code"] == "tool_error", (
        f"unexpected error code: {error_frames[0]!r}"
    )
    assert frames[-1]["type"] == "done", "done must always be last"


# ---------------------------------------------------------------------------
# REQ-1 — done is always the last frame, even on error
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_chat_done_is_always_last_even_on_error() -> None:
    """REQ-1 try/finally: ``done`` is the last frame, even when the agent errors."""
    # Use a generic exception that hits the catch-all branch.
    fake_agent = _make_failing_tool_agent(Exception("boom"))
    app = _build_test_app(agent=fake_agent)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post(
            "/api/v1/chat",
            json={"message": "anything"},
        )

    assert response.status_code == 200
    raw = response.content.decode("utf-8")
    lines = [line for line in raw.split("\n") if line]
    frames = [json.loads(line) for line in lines]
    assert frames, "stream must not be empty"
    assert frames[-1]["type"] == "done", (
        f"done must always be the last frame; got {[f['type'] for f in frames]!r}"
    )


# ---------------------------------------------------------------------------
# REQ-1 cancellation — abort-mid-stream terminates cleanly
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_chat_aborted_midstream_terminates_cleanly() -> None:
    """REQ-1 cancellation: aborting mid-stream does not crash the server.

    Uses the AsyncClient streaming-context API to start the response then
    close it before reading the body. The server-side generator hits
    ``GeneratorExit`` / ``CancelledError``; our ``try/finally`` does not
    attempt to write a final ``done`` frame in that case (the connection
    is closed). The assertion is simply: the server does not raise an
    unhandled exception that propagates back to the client (which would
    surface as a different status / connection error).
    """
    fake_agent = _make_fake_agent(
        text_response="A long response we will abort partway through reading."
    )
    app = _build_test_app(agent=fake_agent)

    async with (
        AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client,
        client.stream(
            "POST",
            "/api/v1/chat",
            json={"message": "long answer please"},
        ) as response,
    ):
        assert response.status_code == 200
        # Read one chunk and then close the stream — this simulates
        # client abort. ``aclose`` propagates a cancellation to the
        # server-side generator.
        saw_chunk = False
        async for _chunk in response.aiter_bytes():
            saw_chunk = True
            break  # abort after the first chunk
        assert saw_chunk, "expected at least one chunk before abort"
        # If we reach here without raising, the server cleaned up cleanly.


# ---------------------------------------------------------------------------
# REQ-12 — message_history is forwarded into the agent run
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_chat_message_history_passed_to_agent() -> None:
    """REQ-12: prior turns in ``message_history`` reach the agent.

    Smoke test — drives a request with a 2-message history and asserts
    the response succeeds (the FunctionModel ignores the history but
    Pydantic AI must accept the documented shape without raising). T05
    will deepen this to assert the agent actually sees the prior turns.
    """
    fake_agent = _make_fake_agent(text_response="Got the context. The fleet is large.")
    app = _build_test_app(agent=fake_agent)

    body = {
        "message": "follow-up",
        "message_history": [
            {"role": "user", "content": "How big is the fleet?"},
            {"role": "assistant", "content": "Around 2.4 million vehicles."},
        ],
    }

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post("/api/v1/chat", json=body)

    assert response.status_code == 200, (
        f"history-bearing request must succeed; got {response.status_code}: "
        f"{response.text!r}"
    )
    raw = response.content.decode("utf-8")
    frames = [json.loads(line) for line in raw.split("\n") if line]
    assert frames[-1]["type"] == "done"
    assert any(f["type"] == "text" for f in frames)
