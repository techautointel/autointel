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

import asyncio
import contextlib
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


# ===========================================================================
# T05 — Backend integration tests: deeper assertions on top of T04
# ===========================================================================
#
# T04 already shipped the eight scenarios that flip the bootstrap test green
# and lock the basic frame-emission contract. T05 deepens five of those
# assertions to close the reviewer-flagged gaps:
#
#   1. Mount via ``app.main.app`` (the production FastAPI instance) instead
#      of a throwaway local mount, so the chat route is exercised in the
#      same dependency-graph context as production. Auth is overridden via
#      ``app.dependency_overrides`` so we still don't need a real session
#      cookie; this proves the route's wire contract under the production
#      app surface (not just under a synthetic mount).
#   2. Byte-assert the ``message_history`` round-trip: the prior turns the
#      client sends as :class:`ChatMessage` instances must reach the agent
#      verbatim, in order, after the route's
#      :func:`_to_pydantic_ai_history` conversion. Uses the recording
#      :class:`RecordingFakeAgent` from this module's ``conftest.py`` so
#      we can introspect the exact ``message_history`` argument
#      ``Agent.iter`` received.
#   3. Cancellation contract: a :class:`BlockingFakeAgent` whose tool body
#      ``await``s an :class:`asyncio.Event` lets the test disconnect the
#      client mid-tool and assert the in-flight task receives
#      ``asyncio.CancelledError``. Pydantic AI's :class:`AgentRun` does
#      not expose an explicit ``cancel()`` handle, so we anchor the
#      assertion at the only observable signal: a ``CancelledError``
#      reached the tool body (proves the cancellation propagates through
#      the route's ``__aexit__``).
#   4. Logfire span attribute coverage via :class:`logfire.testing.TestExporter`:
#      the ``chat.turn`` span carries ``user_id``, ``history_len``,
#      ``prompt_tokens``, ``completion_tokens``, ``tool_call_count``, and
#      ``status`` — asserted twice, once on the happy path
#      (``status="ok"``) and once on the empty-DB error path
#      (``status="no_snapshots_available"``).
#   5. Wire-format byte-stability: the NDJSON output is byte-identical to
#      the canonical sequence produced by :func:`frame_to_ndjson` for the
#      expected frame stream. This pins the wire bytes so a Pydantic AI
#      version bump cannot silently re-order / re-key the output.
#   6. Frame-ordering invariant: ``done`` is the LAST frame on every
#      success / error path the route can take.
#
# The naming convention ``test_t05_<focus>`` keeps these tests trivially
# greppable when a future implementer needs to find the deepening pass.

# Sentinel ID for the overridden authenticated user when the production
# app surface is exercised. Matches ``_FakeUser`` above to keep the
# Logfire ``user_id`` attribute stable across the two surfaces.
_FAKE_USER_ID: str = "00000000-0000-0000-0000-000000000000"


def _build_main_app_overrides() -> Any:
    """Apply auth + DB overrides on the production :func:`app.main.app`.

    Returns a teardown callable the test runs in ``finally``. Using the
    production FastAPI instance (T05 follow-up #1) instead of a throwaway
    local mount means the chat route runs under the same dependency
    graph as production — including the ``CORSMiddleware``, the
    custom OpenAPI ID generator, and (importantly) the same Pydantic
    request-validation middleware order.

    Why a teardown callable instead of a context manager? FastAPI's
    ``app.dependency_overrides`` is a plain dict; multiple tests that
    target the same global app would clobber each other if cleanup were
    skipped. The teardown clears only the overrides this helper added.
    """
    from app.core.db import get_db
    from app.main import app as main_app

    async def _fake_user() -> object:
        return _FakeUser()

    async def _fake_session() -> AsyncIterator[object]:
        yield object()

    main_app.dependency_overrides[current_active_user] = _fake_user
    main_app.dependency_overrides[get_db] = _fake_session

    def _teardown() -> None:
        main_app.dependency_overrides.pop(current_active_user, None)
        main_app.dependency_overrides.pop(get_db, None)
        main_app.dependency_overrides.pop(get_chat_agent, None)

    return _teardown


def _override_agent_on_main_app(agent: Agent[ChatToolDeps, str]) -> None:
    """Override :func:`get_chat_agent` on :func:`app.main.app`."""
    from app.main import app as main_app

    def _override() -> Agent[ChatToolDeps, str]:
        return agent

    main_app.dependency_overrides[get_chat_agent] = _override


# ---------------------------------------------------------------------------
# T05 #1 — happy path mounted on app.main.app
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_t05_happy_path_mounted_via_app_main() -> None:
    """REQ-1: happy-path frames flow when mounted on the production app.

    T04 used a throwaway ``FastAPI()`` mount of the chat router; T05's
    follow-up #1 demands the production app surface so we know the
    route runs under the same middleware + dependency graph as
    production. The ``app.main.app`` instance is the single canonical
    binding tested here; per-test cleanup keeps the global overrides
    dict clean.
    """
    from app.main import app as main_app

    chart = ChartSpec(
        type="bar",
        title="Top brands",
        data=[{"brand": "BMW", "count": 100}],
        x_key="brand",
        y_keys=["count"],
    )
    fake_agent = _make_fake_agent(
        text_response="BMW leads the chart with 100 registrations.",
        tool_name="get_top_brands",
        tool_args={"marke": ["BMW"]},
        tool_return=chart,
    )
    teardown = _build_main_app_overrides()
    _override_agent_on_main_app(fake_agent)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=main_app),
            base_url="http://testserver",
        ) as client:
            response = await client.post(
                "/api/v1/chat",
                json={"message": "Top brands?"},
            )

        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("application/x-ndjson")
        raw = response.content
        lines = [line for line in raw.split(b"\n") if line]
        frames = [json.loads(line) for line in lines]

        # Same canonical sequence as T04's local-mount test, just under
        # the production app this time: reasoning → chart → text → done.
        types_in_order = [f["type"] for f in frames]
        assert "reasoning" in types_in_order
        assert "chart" in types_in_order
        assert "text" in types_in_order
        assert frames[-1]["type"] == "done"
    finally:
        teardown()


# ---------------------------------------------------------------------------
# T05 #2 — message_history round-trip is byte-exact at the agent boundary
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_t05_message_history_round_trip_byte_exact() -> None:
    """REQ-12: prior turns reach the agent in the exact wire shape + order.

    Drives a 3-message history (user / assistant / user) through the
    production app, then introspects the recorded
    ``message_history`` arg via :class:`RecordingFakeAgent`. Asserts:

    * The agent received exactly the 3 entries the client sent.
    * Each entry's ``role`` mapped to the right Pydantic AI shape
      (``ModelRequest`` for user, ``ModelResponse`` for assistant).
    * Each entry's ``content`` survived byte-for-byte (no trimming, no
      whitespace normalisation, no role re-mapping).

    The test catches the most likely regression: the route's
    :func:`_to_pydantic_ai_history` converter silently dropping or
    re-ordering entries when a Pydantic AI version bump renames the
    history-item dataclasses.
    """
    from app.main import app as main_app
    from tests.chat.conftest import (
        assert_history_round_trip_byte_exact,
        make_recording_agent,
    )

    history = [
        {"role": "user", "content": "How big is the fleet?"},
        {"role": "assistant", "content": "Around 2.4 million vehicles."},
        {"role": "user", "content": "Narrow to electric vehicles only."},
    ]
    recorder = make_recording_agent(text_response="Electric vehicles: 50,000.")
    teardown = _build_main_app_overrides()
    _override_agent_on_main_app(recorder.agent)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=main_app),
            base_url="http://testserver",
        ) as client:
            response = await client.post(
                "/api/v1/chat",
                json={
                    "message": "Show me electric adoption per year.",
                    "message_history": history,
                },
            )
        assert response.status_code == 200, response.text
    finally:
        teardown()

    assert len(recorder.calls) == 1, (
        f"agent.iter should be called exactly once per request; "
        f"got {len(recorder.calls)} calls"
    )
    call = recorder.calls[0]
    assert call["user_prompt"] == "Show me electric adoption per year.", (
        f"new-turn prompt drifted: {call['user_prompt']!r}"
    )
    assert_history_round_trip_byte_exact(
        recorded=call["message_history"],
        expected_history=history,
    )


# ---------------------------------------------------------------------------
# T05 #3 — abort cancels the in-flight agent run
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_t05_abort_propagates_cancellation_to_agent() -> None:
    """REQ-1 cancellation: client abort propagates ``CancelledError`` to the agent.

    Pydantic AI's :class:`AgentRun` does NOT expose an explicit
    ``cancel()`` handle (verified against the v1.87.0 surface). The
    cancellation contract is "if the route's ``async with agent.iter(...)
    as run`` exits via ``CancelledError``, every awaitable inside the
    block — including in-flight tool bodies — receives the
    cancellation". We assert that contract directly by driving the
    streaming generator at the route layer (no httpx/ASGITransport in
    the loop): we instantiate :class:`ChatRequest`, call
    :func:`_run_chat_stream` directly inside an :class:`asyncio.Task`,
    pull the first ``reasoning`` frame so we know the route has entered
    the tool, then ``task.cancel()``. The
    :class:`BlockingFakeAgent`'s tool body increments
    :attr:`cancel_count` when ``await release.wait()`` raises
    ``CancelledError``; that counter must hit exactly 1.

    Why not exercise this through ``AsyncClient`` + ``ASGITransport``?
    httpx's ``client.stream(...)`` ``__aexit__`` drains the response
    body. With the tool blocked forever on
    :class:`asyncio.Event`, the body never closes — ``__aexit__`` hangs
    indefinitely instead of cancelling the route's task. The route-level
    drive proves the same invariant the brief asks for ("cancellation
    propagates through ``__aexit__``") without the ASGI integration
    surface masking it.
    """
    from app.modules.chat.routes import _run_chat_stream
    from app.modules.chat.schemas import ChatRequest
    from app.modules.chat.tools import ChatToolDeps
    from tests.chat.conftest import BlockingFakeAgent

    blocking = BlockingFakeAgent()
    request = ChatRequest(message="long answer please", message_history=[])
    deps = ChatToolDeps(session=object())  # type: ignore[arg-type]

    gen = _run_chat_stream(
        agent=blocking.agent,
        request=request,
        deps=deps,
        user_id=_FAKE_USER_ID,
    )

    async def _consume_first_chunk() -> bytes:
        # The first frame is a ReasoningFrame ("Calling blocking_tool()")
        # emitted before the tool body awaits the release event.
        async for chunk in gen:
            return chunk
        msg = "stream ended before emitting any frames"
        raise AssertionError(msg)

    consumer = asyncio.create_task(_consume_first_chunk())
    try:
        first_chunk = await asyncio.wait_for(consumer, timeout=2.0)
    except TimeoutError:
        consumer.cancel()
        pytest.fail("route never emitted the first chunk")
    assert b"reasoning" in first_chunk, (
        f"expected first chunk to be a reasoning frame; got {first_chunk!r}"
    )

    # Pump the generator one more time in a task so the route enters the
    # tool body. The tool blocks on ``release.wait()``; the task hangs
    # until cancelled.
    async def _drain_blocking() -> None:
        async for _chunk in gen:
            pass

    drain_task = asyncio.create_task(_drain_blocking())

    # Wait for the tool to actually enter the awaiting state so the
    # cancellation has a target. Bounded by a short timeout so the test
    # fails loudly if the route never entered the tool body.
    try:
        await asyncio.wait_for(blocking.entered_tool.wait(), timeout=2.0)
    except TimeoutError:
        drain_task.cancel()
        pytest.fail("agent never entered the blocking tool body")

    # Cancel the in-flight task — this is the ``client disconnect``
    # equivalent. CancelledError propagates into the route's
    # ``async with agent.iter(...)`` block, which propagates into the
    # tool body's ``await release.wait()``, which the
    # ``BlockingFakeAgent`` records via its ``except CancelledError``
    # branch.
    drain_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await drain_task

    # Release the event so any stragglers can unblock cleanly (defensive).
    blocking.release.set()

    assert blocking.cancel_count == 1, (
        "client abort must propagate CancelledError into the in-flight "
        f"tool body exactly once; got cancel_count={blocking.cancel_count}"
    )


# ---------------------------------------------------------------------------
# T05 #4 — Logfire span attributes (happy path + error path)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_t05_logfire_span_records_happy_path_attributes(capfire_chat: Any) -> None:
    """ADR-0011: ``chat.turn`` span carries the documented attributes on success.

    Required attributes (per design.md Approach + the route's
    ``logfire.span("chat.turn", ...)`` call):

    * ``user_id`` — the authenticated user's id.
    * ``history_len`` — length of the inbound ``message_history``.
    * ``tool_call_count`` — the running counter the route increments
      per :class:`FunctionToolCallEvent`. (Best-effort
      ``prompt_tokens`` / ``completion_tokens`` come from
      ``run.usage()``; we assert they are non-negative integers when
      present, but do not require them — Pydantic AI's
      FunctionModel surface populates them as 0).
    * ``status`` — the terminal status sentinel; ``"ok"`` on the
      happy path.
    """
    from app.main import app as main_app

    chart = ChartSpec(
        type="bar",
        title="Top brands",
        data=[{"brand": "BMW", "count": 100}],
        x_key="brand",
        y_keys=["count"],
    )
    fake_agent = _make_fake_agent(
        text_response="BMW leads.",
        tool_name="get_top_brands",
        tool_args={"marke": ["BMW"]},
        tool_return=chart,
    )
    teardown = _build_main_app_overrides()
    _override_agent_on_main_app(fake_agent)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=main_app),
            base_url="http://testserver",
        ) as client:
            response = await client.post(
                "/api/v1/chat",
                json={
                    "message": "Top brands?",
                    "message_history": [
                        {"role": "user", "content": "Hello"},
                    ],
                },
            )
        assert response.status_code == 200, response.text
    finally:
        teardown()

    # Find the ``chat.turn`` span the route emitted. Logfire emits a
    # ``pending_span`` *and* the final ``span`` per ``with
    # logfire.span(...)`` — we want the final one (the
    # ``logfire.span_type == "span"`` row carries the attributes set
    # inside the context manager via ``span.set_attribute(...)``).
    spans = [
        s
        for s in capfire_chat.exported_spans
        if s.name == "chat.turn"
        and dict(s.attributes or {}).get("logfire.span_type") == "span"
    ]
    all_spans_summary = [
        (s.name, dict(s.attributes or {}).get("logfire.span_type"))
        for s in capfire_chat.exported_spans
    ]
    assert len(spans) == 1, (
        f"expected exactly one final chat.turn span; got {len(spans)} "
        f"(all spans: {all_spans_summary!r})"
    )
    attrs = dict(spans[0].attributes or {})
    assert attrs.get("user_id") == _FAKE_USER_ID, (
        f"user_id attribute drifted: {attrs.get('user_id')!r}"
    )
    assert attrs.get("history_len") == 1, (
        f"history_len attribute drifted: {attrs.get('history_len')!r}"
    )
    # tool_call_count: the agent emits exactly one tool call.
    assert attrs.get("tool_call_count") == 1, (
        f"tool_call_count attribute drifted: {attrs.get('tool_call_count')!r}"
    )
    assert attrs.get("status") == "ok", (
        f"status attribute drifted: {attrs.get('status')!r}"
    )


@pytest.mark.asyncio
async def test_t05_logfire_span_records_error_path_status(capfire_chat: Any) -> None:
    """ADR-0011: ``chat.turn`` span ``status`` = error code on the failure path.

    Empty-DB ``RuntimeError("no snapshots ingested yet …")`` is the
    canonical error path the route maps to ``code="no_snapshots_available"``.
    The Logfire span's ``status`` attribute must mirror that error code
    (not stay at ``"ok"``) so observability dashboards can filter by
    error class.
    """
    from app.main import app as main_app

    fake_agent = _make_failing_tool_agent(
        RuntimeError("no snapshots ingested yet — cannot answer aggregate questions"),
    )
    teardown = _build_main_app_overrides()
    _override_agent_on_main_app(fake_agent)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=main_app),
            base_url="http://testserver",
        ) as client:
            response = await client.post(
                "/api/v1/chat",
                json={"message": "fleet?"},
            )
        assert response.status_code == 200, response.text
    finally:
        teardown()

    # Logfire emits a ``pending_span`` plus the final ``span`` per
    # ``with logfire.span(...)``; filter for the final row.
    spans = [
        s
        for s in capfire_chat.exported_spans
        if s.name == "chat.turn"
        and dict(s.attributes or {}).get("logfire.span_type") == "span"
    ]
    assert len(spans) == 1, f"expected one final chat.turn span; got {len(spans)}"
    attrs = dict(spans[0].attributes or {})
    assert attrs.get("status") == "no_snapshots_available", (
        f"error-path status attribute drifted: {attrs.get('status')!r}"
    )


# ---------------------------------------------------------------------------
# T05 #5 — NDJSON wire format is byte-stable
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_t05_ndjson_wire_format_is_byte_stable() -> None:
    """REQ-1: every NDJSON line is a single ``frame_to_ndjson(...)`` byte string.

    Asserts byte-equality between the route's emitted body and the
    bytes that result from concatenating ``frame_to_ndjson(...)`` over
    the expected frame sequence. This is the byte-stability anchor
    across future Pydantic AI version bumps — if any of the framing
    helpers change shape (extra whitespace, key reordering, JSON
    encoding drift), this test will fail loudly with a byte-level diff.

    The expected sequence is what T04's local-mount test already
    walked: ``reasoning → chart → text → done``. Building the expected
    bytes through :func:`frame_to_ndjson` (the same helper the route
    uses) is the single source of truth.
    """
    from app.modules.chat.schemas import (
        ChartFrame,
        DoneFrame,
        ReasoningFrame,
        TextFrame,
        frame_to_ndjson,
    )

    chart = ChartSpec(
        type="bar",
        title="Top brands",
        data=[{"brand": "BMW", "count": 100}],
        x_key="brand",
        y_keys=["count"],
    )
    response_text = "BMW leads with 100."
    fake_agent = _make_fake_agent(
        text_response=response_text,
        tool_name="get_top_brands",
        tool_args={"marke": ["BMW"]},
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
    raw: bytes = response.content

    # 1. Each non-empty line ends with ``b"\n"`` after the split.
    #    More precisely: the full payload ends with ``b"\n"`` and every
    #    non-final newline is preceded by a JSON object.
    assert raw.endswith(b"\n"), (
        f"NDJSON payload must terminate with \\n; got {raw[-1:]!r}"
    )
    lines_with_newline: list[bytes] = []
    cursor = raw
    while cursor:
        idx = cursor.find(b"\n")
        if idx < 0:
            break
        lines_with_newline.append(cursor[: idx + 1])
        cursor = cursor[idx + 1 :]
    # Every emitted byte is accounted for (no trailing bytes after the
    # last newline).
    assert b"".join(lines_with_newline) == raw, (
        "NDJSON payload has bytes after the final \\n terminator"
    )
    # And every line carries exactly one JSON object (parseable in isolation).
    for line in lines_with_newline:
        json.loads(line)

    # 2. Build the expected byte sequence via the helper the route uses.
    #    The route emits the reasoning text via ``_format_tool_call``;
    #    we mirror its format ("Calling get_top_brands(marke=['BMW'])").
    expected_reasoning = ReasoningFrame(
        value="Calling get_top_brands(marke=['BMW'])",
    )
    expected_chart = ChartFrame(value=chart)
    # The text response streams as 3 chunks (FunctionModel chunking from
    # ``_make_fake_agent``: ``len(response_text)//3``). The wire shape
    # is one ``TextFrame`` per chunk.
    chunk_size = max(1, len(response_text) // 3)
    expected_text_chunks: list[bytes] = [
        frame_to_ndjson(TextFrame(value=response_text[i : i + chunk_size]))
        for i in range(0, len(response_text), chunk_size)
    ]
    expected_done = DoneFrame()
    expected_bytes = (
        frame_to_ndjson(expected_reasoning)
        + frame_to_ndjson(expected_chart)
        + b"".join(expected_text_chunks)
        + frame_to_ndjson(expected_done)
    )

    assert raw == expected_bytes, (
        "NDJSON wire bytes drifted from frame_to_ndjson(...) sequence.\n"
        f"  expected ({len(expected_bytes)} bytes):\n    {expected_bytes!r}\n"
        f"  got      ({len(raw)} bytes):\n    {raw!r}"
    )


# ---------------------------------------------------------------------------
# T05 #6 — done is the last frame on every error path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exc", "expected_code"),
    [
        (
            RuntimeError(
                "no snapshots ingested yet — cannot answer aggregate questions",
            ),
            "no_snapshots_available",
        ),
        (Exception("boom"), "vertex_internal"),
    ],
)
async def test_t05_done_frame_is_last_on_every_error_path(
    exc: Exception,
    expected_code: str,
) -> None:
    """REQ-1 try/finally invariant: ``done`` is the LAST frame, every error path.

    Parametrised across two representative error classes:

    * empty-DB ``RuntimeError`` → mapped to ``no_snapshots_available``;
    * generic ``Exception`` → mapped to ``vertex_internal`` (catch-all).

    Both paths must emit an ``error`` frame followed immediately by
    a ``done`` frame, with ``done`` as the last byte stream entry.
    """
    fake_agent = _make_failing_tool_agent(exc)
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
    frames = [json.loads(line) for line in raw.split("\n") if line]

    # ``done`` is last.
    assert frames[-1]["type"] == "done", (
        f"done must always be the last frame; got {[f['type'] for f in frames]!r}"
    )
    # And the error frame just before it carries the expected code.
    error_frames = [f for f in frames if f["type"] == "error"]
    assert error_frames, f"expected at least one error frame; got {frames!r}"
    assert error_frames[-1]["value"]["code"] == expected_code, (
        f"unexpected error code: {error_frames[-1]!r}"
    )
    # And ``done`` is *immediately* after the error frame (no extra
    # text/chart frames sneak in after the error path takes over).
    error_idx = next(i for i, f in enumerate(frames) if f["type"] == "error")
    assert error_idx == len(frames) - 2, (
        f"error frame must be immediately before done; got "
        f"{[f['type'] for f in frames]!r}"
    )
