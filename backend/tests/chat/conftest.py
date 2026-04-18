"""Shared fake-agent harnesses for the chat-endpoint integration tests (T05).

T04's :file:`test_chat_endpoint.py` introduced inline ``_make_fake_agent`` /
``_make_failing_tool_agent`` helpers that drive a deterministic Pydantic
AI :class:`Agent` via :class:`pydantic_ai.models.function.FunctionModel`.
T05 keeps those for backwards compatibility but adds three richer fakes
that the new integration scenarios need:

* :class:`RecordingFakeAgent` — wraps an :class:`Agent` and records the
  ``message_history`` argument every ``agent.iter(...)`` call receives,
  so :func:`test_post_chat_message_history_round_trip_byte_exact` can
  assert the wire-level :class:`ChatMessage` payload reaches the agent
  in the exact order the client sent it (T05 follow-up #2).
* :class:`BlockingFakeAgent` — wraps an :class:`Agent` whose tool body
  blocks on an :class:`asyncio.Event` until the test releases it, plus a
  ``cancel_count`` counter incremented in the ``__aexit__`` /
  ``CancelledError`` branch. Lets
  :func:`test_post_chat_abort_cancels_agent_run` assert the
  cancellation contract (T05 follow-up #3).
* ``capfire_chat`` fixture — module-scoped Logfire :class:`TestExporter`
  wired via :func:`logfire.configure` so the route's ``chat.turn`` span
  can be inspected attribute-by-attribute (T05 follow-up #4). Shared
  across the two Logfire span tests so each test does not need to
  re-bootstrap the SDK.

Why a module-local ``conftest.py`` (not the repo-wide one)? The fakes
import :mod:`pydantic_ai`, which other test modules do not. Keeping the
import surface scoped to the chat tests prevents accidental coupling
across modules and means a Pydantic AI version bump only blasts the
chat suite, not the entire backend.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

import pytest
import pytest_asyncio
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models.function import (
    AgentInfo,
    DeltaToolCall,
    FunctionModel,
)

from app.modules.chat.tools import ChatToolDeps

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


# ---------------------------------------------------------------------------
# Recording fake agent — captures message_history byte-for-byte
# ---------------------------------------------------------------------------


class RecordingFakeAgent:
    """Wraps an :class:`Agent` and records every ``iter(...)`` invocation.

    ``calls`` is a list of dicts with keys ``user_prompt`` (the new turn's
    string) and ``message_history`` (the raw list passed to
    :meth:`Agent.iter`). The wrapped agent is exposed via :attr:`agent`
    and is the value that should be returned from the FastAPI dependency
    override; the route calls ``agent.iter(...)`` directly so we
    intercept by replacing ``iter`` with a small recording shim that
    delegates to the real implementation afterwards.

    The recording shim is a method-shaped wrapper rather than a
    ``functools.wraps`` because ``Agent.iter`` is an
    ``@asynccontextmanager`` factory: calling it returns an async-cm,
    not a coroutine. We forward the entire ``__aenter__`` / ``__aexit__``
    pair to the original.
    """

    def __init__(self, agent: Agent[ChatToolDeps, str]) -> None:
        self.agent = agent
        self.calls: list[dict[str, Any]] = []

        original_iter = agent.iter

        def _recording_iter(  # type: ignore[no-untyped-def]
            user_prompt: Any,
            *args: Any,
            **kwargs: Any,
        ):
            self.calls.append(
                {
                    "user_prompt": user_prompt,
                    "message_history": kwargs.get("message_history"),
                },
            )
            return original_iter(user_prompt, *args, **kwargs)

        # Pydantic AI's ``Agent.iter`` is bound by ``functools`` /
        # ``contextlib`` decorators; substituting on the *instance* keeps
        # other Agent instances untouched.
        agent.iter = _recording_iter  # type: ignore[method-assign,assignment]


def make_recording_agent(
    *,
    text_response: str = "Recorded.",
) -> RecordingFakeAgent:
    """Build a :class:`RecordingFakeAgent` whose model emits ``text_response``."""

    async def fn(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(content=text_response)])

    async def stream_fn(
        _messages: list[ModelMessage],
        _info: AgentInfo,
    ) -> AsyncIterator[Any]:
        yield text_response

    model = FunctionModel(fn, stream_function=stream_fn)
    agent: Agent[ChatToolDeps, str] = Agent(
        model,
        deps_type=ChatToolDeps,
        output_type=str,
    )
    return RecordingFakeAgent(agent)


# ---------------------------------------------------------------------------
# Blocking fake agent — exercises cancellation propagation
# ---------------------------------------------------------------------------


class BlockingFakeAgent:
    """Agent whose tool body blocks on an :class:`asyncio.Event` until released.

    Lets the cancellation test assert that:

    1. The route entered the tool (so ``agent.iter`` actually started).
    2. After the client disconnects, ``CancelledError`` propagates into
       the in-flight task — recorded via :attr:`cancel_count`.

    Pydantic AI does not expose an explicit ``cancel()`` handle on
    ``AgentRun``; cancellation is purely cooperative through Python's
    ``asyncio.CancelledError`` propagation chain. We assert at minimum
    that the in-flight task receives ``CancelledError`` (proves the
    cancellation propagates through the route's ``__aexit__`` of the
    async context manager wrapping ``agent.iter``).
    """

    def __init__(self) -> None:
        self.entered_tool = asyncio.Event()
        self.release = asyncio.Event()
        self.cancel_count = 0

        tool_name = "blocking_tool"

        async def fn(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name=tool_name,
                        args={},
                        tool_call_id="tcall-1",
                    ),
                ],
            )

        async def stream_fn(
            _messages: list[ModelMessage],
            _info: AgentInfo,
        ) -> AsyncIterator[Any]:
            yield {
                0: DeltaToolCall(
                    name=tool_name,
                    json_args="{}",
                    tool_call_id="tcall-1",
                ),
            }

        model = FunctionModel(fn, stream_function=stream_fn)
        agent: Agent[ChatToolDeps, str] = Agent(
            model,
            deps_type=ChatToolDeps,
            output_type=str,
        )

        async def _blocking_tool() -> str:
            self.entered_tool.set()
            try:
                # Block forever (or until released) so the route stays
                # inside the tool body and the test can disconnect the
                # client mid-stream.
                await self.release.wait()
            except asyncio.CancelledError:
                self.cancel_count += 1
                raise
            return "released"

        _blocking_tool.__name__ = tool_name
        agent.tool_plain(name=tool_name)(_blocking_tool)
        self.agent = agent


# ---------------------------------------------------------------------------
# Logfire TestExporter fixture — pinned per-module so spans isolate cleanly
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def capfire_chat() -> Any:
    """Yield a :class:`logfire.testing.TestExporter` capturing chat-turn spans.

    Logfire's :func:`logfire.configure` is global — multiple calls in a
    test session would stack span processors. Per-test fixture-scope
    keeps the captured-spans surface clean: one fixture instance per
    test, one fresh exporter, one ``configure`` call. The ``send_to_logfire=False``
    flag stops the SDK from trying to dial the Logfire backend (which
    would emit warnings during CI).
    """
    import logfire
    from logfire import AdvancedOptions
    from logfire.testing import IncrementalIdGenerator, TestExporter
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    exporter = TestExporter()
    logfire.configure(
        send_to_logfire=False,
        additional_span_processors=[SimpleSpanProcessor(exporter)],
        advanced=AdvancedOptions(id_generator=IncrementalIdGenerator()),
        inspect_arguments=False,
        console=False,
    )
    yield exporter
    exporter.clear()


# ---------------------------------------------------------------------------
# Pydantic AI history conversion — used by the byte-exact round-trip assertion
# ---------------------------------------------------------------------------


def expected_pydantic_ai_history(
    history: list[dict[str, str]],
) -> list[ModelMessage]:
    """Mirror :func:`app.modules.chat.routes._to_pydantic_ai_history` shape.

    The route converts wire-level :class:`ChatMessage` instances into
    Pydantic AI's ``ModelRequest`` / ``ModelResponse`` dataclasses. The
    test needs to assert the *content* survives the round-trip, but the
    timestamp on ``UserPromptPart`` is ``datetime.now(...)`` — non-
    deterministic. We compare role + content fields only, ignoring the
    timestamp.

    Returns the same shape the route should pass into ``Agent.iter``,
    minus the timestamp; the test uses
    :func:`assert_history_round_trip_byte_exact` to compare against the
    actual recorded calls.
    """
    out: list[ModelMessage] = []
    for entry in history:
        if entry["role"] == "user":
            out.append(
                ModelRequest(
                    parts=[
                        UserPromptPart(
                            content=entry["content"],
                            timestamp=None,  # type: ignore[arg-type]
                        ),
                    ],
                ),
            )
        else:
            out.append(ModelResponse(parts=[TextPart(content=entry["content"])]))
    return out


def assert_history_round_trip_byte_exact(
    *,
    recorded: list[ModelMessage] | None,
    expected_history: list[dict[str, str]],
) -> None:
    """Assert ``recorded`` carries ``expected_history`` byte-for-byte.

    Compares role + content per entry, in order. The route's history
    converter produces a ``UserPromptPart`` (with a non-deterministic
    timestamp) for ``role=user`` and a plain ``TextPart`` for
    ``role=assistant``; we assert only the content fields the wire
    contract owns.

    Raises :class:`AssertionError` with a fielded diff if the recorded
    history disagrees with the expected sequence.
    """
    assert recorded is not None, "agent did not receive a message_history"
    assert len(recorded) == len(expected_history), (
        f"history length mismatch: agent saw {len(recorded)} entries, "
        f"client sent {len(expected_history)}"
    )
    for idx, (got, want) in enumerate(zip(recorded, expected_history, strict=True)):
        if want["role"] == "user":
            assert isinstance(got, ModelRequest), (
                f"history[{idx}] expected ModelRequest (user); got {type(got).__name__}"
            )
            parts = list(got.parts)
            assert len(parts) == 1
            part = parts[0]
            assert isinstance(part, UserPromptPart), (
                f"history[{idx}] user role must serialise via UserPromptPart; "
                f"got {type(part).__name__}"
            )
            assert part.content == want["content"], (
                f"history[{idx}] user content drifted: "
                f"agent saw {part.content!r}, client sent {want['content']!r}"
            )
        else:
            assert isinstance(got, ModelResponse), (
                f"history[{idx}] expected ModelResponse (assistant); "
                f"got {type(got).__name__}"
            )
            parts = list(got.parts)  # type: ignore[arg-type]
            assert len(parts) == 1
            part = parts[0]
            assert isinstance(part, TextPart), (
                f"history[{idx}] assistant role must serialise via TextPart; "
                f"got {type(part).__name__}"
            )
            assert part.content == want["content"], (
                f"history[{idx}] assistant content drifted: "
                f"agent saw {part.content!r}, client sent {want['content']!r}"
            )


# ---------------------------------------------------------------------------
# NDJSON parsing helper used by the byte-stability test
# ---------------------------------------------------------------------------


def split_ndjson_lines(payload: bytes) -> list[bytes]:
    """Split a raw NDJSON payload on ``b"\\n"`` and drop empty trailing line.

    The route emits one JSON object per line + a single ``\\n``
    terminator per frame, so the final byte is ``\\n`` (no trailing
    empty line beyond that). We strip the empty trailing element so
    callers can iterate without guarding against ``b""``.
    """
    return [line for line in payload.split(b"\n") if line]


def parse_ndjson(payload: bytes) -> list[dict[str, Any]]:
    """Parse an NDJSON payload into a list of decoded JSON dicts."""
    return [json.loads(line) for line in split_ndjson_lines(payload)]


# Pytest doesn't auto-register the fakes for tests by default — they're
# imported directly from this module by the integration tests.
# Re-exporting via ``__all__`` keeps the public surface obvious.
__all__ = [
    "BlockingFakeAgent",
    "RecordingFakeAgent",
    "assert_history_round_trip_byte_exact",
    "capfire_chat",
    "expected_pydantic_ai_history",
    "make_recording_agent",
    "parse_ndjson",
    "split_ndjson_lines",
]


# Suppress unused-import warnings — these fixtures are autouse-discovered
# by pytest from this conftest.
_ = pytest
