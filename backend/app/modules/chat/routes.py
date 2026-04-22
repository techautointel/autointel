"""``POST /api/v1/chat`` — streaming chat handler for the AI fleet-chat bounded context.

Realises ``docs/specs/ai-fleet-chat/design.md`` § "API contract" and the
streaming half of T04. The handler:

1. Auth-gates via :data:`current_active_user` (ADR-0007 session
   cookies; 401 on missing/invalid). REQ-1.
2. Validates the request body as :class:`ChatRequest` (Pydantic enforces
   ``message`` non-empty + ``message_history`` <= 200 entries; 422 on
   violation BEFORE the streaming response opens).
3. Drives the Pydantic AI :class:`Agent` from
   :mod:`app.modules.chat.agent` via ``agent.iter(...)`` so we can hook
   into per-node events:

     * :class:`ModelRequestNode` — stream text deltas via ``node.stream(...)``
       → emit :class:`TextFrame` per ``PartDeltaEvent`` /
       initial ``PartStartEvent`` of a text part.
     * :class:`CallToolsNode` — stream tool-call + tool-result events:
        - :class:`FunctionToolCallEvent` → emit :class:`ReasoningFrame`
          ("Calling get_top_brands(marke=...)").
        - :class:`FunctionToolResultEvent` whose ``content`` is a
          :class:`ChartSpec` → emit :class:`ChartFrame` *immediately*
          so the user sees the chart before the prose summary streams in.
4. Maps Vertex AI / tool errors to typed :class:`ErrorFrame`s via the
   exception ladder documented in the implementation. Status code is
   always 200 — errors flow in-band as frames (REQ-3).
5. Always emits a final :class:`DoneFrame` (try/finally) — even on
   client disconnect (asyncio.CancelledError lets the agent run cancel
   then we still write ``done`` if the connection is alive).
6. Wraps the per-turn body in a Logfire span ``chat.turn`` with
   ``user_id`` + ``history_len`` + token-count attributes (ADR-0011).
7. Uses the byte-stable :func:`frame_to_ndjson` helper so the wire
   format cannot drift from the schema contract that T05 asserts on.

Why a module-level :func:`get_chat_agent` dependency? It's the
seam tests use to inject a :class:`pydantic_ai.models.function.FunctionModel`-
backed agent without ever calling Vertex AI. Production resolves to
the lazy singleton in :mod:`app.modules.chat.agent`; tests override
the dependency via FastAPI's ``app.dependency_overrides`` mechanism.
"""

from __future__ import annotations

import contextlib
import json
import logging
from datetime import UTC
from typing import TYPE_CHECKING, Annotated, Any

import logfire
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from google.api_core import exceptions as google_exceptions
from pydantic import ValidationError
from pydantic_ai import (
    Agent,  # noqa: TC002 — runtime-resolved by FastAPI Annotated[Depends]
)
from pydantic_ai._agent_graph import CallToolsNode, ModelRequestNode
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior, UserError
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ToolCallPart,
)
from pydantic_ai.usage import UsageLimits
from sqlalchemy.ext.asyncio import (
    AsyncSession,  # noqa: TC002 — runtime-resolved by FastAPI Annotated[Depends]
)

from app.core.db import get_db
from app.modules.auth.deps import current_active_user
from app.modules.auth.models import (
    User,  # noqa: TC001 — runtime-resolved by FastAPI Annotated[Depends]
)
from app.modules.chat.schemas import (
    ChartFrame,
    ChartSpec,
    ChatRequest,
    DoneFrame,
    ErrorFrame,
    ErrorPayload,
    ReasoningFrame,
    TextFrame,
    frame_to_ndjson,
)
from app.modules.chat.tools import ChatToolDeps

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


# ---------------------------------------------------------------------------
# Agent dependency — production resolves to the lazy singleton; tests override
# ---------------------------------------------------------------------------


def get_chat_agent() -> Agent[ChatToolDeps, str]:
    """FastAPI dependency that returns the chat :class:`Agent`.

    Production: resolves to :func:`app.modules.chat.agent.build_agent`
    (lazy module-level singleton). Tests override this dependency via
    ``app.dependency_overrides[get_chat_agent]`` to inject a
    :class:`pydantic_ai.models.function.FunctionModel`-backed agent so
    no real Vertex AI call happens in CI.
    """
    from app.modules.chat.agent import build_agent

    return build_agent()


# ---------------------------------------------------------------------------
# Route — POST /chat
# ---------------------------------------------------------------------------


@router.post("")
async def chat(
    request: ChatRequest,
    user: Annotated[User, Depends(current_active_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    agent: Annotated[Agent[ChatToolDeps, str], Depends(get_chat_agent)],
) -> StreamingResponse:
    """Stream a chat response as NDJSON frames (REQ-1).

    Auth-gated by :data:`current_active_user` — callers without a valid
    session cookie get 401 BEFORE the streaming response opens
    (fastapi-users emits the 401 itself via the ``CookieTransport``
    contract).

    Request validation runs BEFORE streaming opens; an empty
    ``message`` or oversized ``message_history`` returns 422 with a
    standard validation-error body.

    The streaming body is ``application/x-ndjson`` per REQ-1 — one JSON
    object per line, terminated by ``\\n``. Every line is constructed
    through :func:`frame_to_ndjson` so the wire shape cannot drift from
    the schema contract.
    """
    deps = ChatToolDeps(session=session)
    return StreamingResponse(
        _run_chat_stream(
            agent=agent,
            request=request,
            deps=deps,
            user_id=str(user.id),
        ),
        media_type="application/x-ndjson",
    )


# ---------------------------------------------------------------------------
# Streaming body — per-turn NDJSON generator
# ---------------------------------------------------------------------------


async def _run_chat_stream(
    *,
    agent: Agent[ChatToolDeps, str],
    request: ChatRequest,
    deps: ChatToolDeps,
    user_id: str,
) -> AsyncIterator[bytes]:
    """Drive ``agent.iter(...)`` and yield NDJSON frames per event.

    Three frame families are emitted in this order:

    * :class:`ReasoningFrame` per :class:`FunctionToolCallEvent` — the
      LLM's tool-call decisions are the user-visible "thinking" trail.
      Format: ``"Calling <tool>(<arg=value, ...>)"``.
    * :class:`ChartFrame` per :class:`FunctionToolResultEvent` whose
      content is a :class:`ChartSpec` — emitted *before* the LLM's
      prose summary streams in so the user sees the chart while the
      explanation arrives.
    * :class:`TextFrame` per :class:`PartStartEvent` /
      :class:`PartDeltaEvent` of a text part — answer tokens, deltas
      not full strings.

    A :class:`DoneFrame` always trails the stream (try/finally), even
    on error or cancellation. Errors land as :class:`ErrorFrame`
    in-band first, then ``done`` (REQ-3).
    """
    # The Logfire span captures the per-turn telemetry the spec requires
    # (ADR-0011 + ADR-0024): user id, history length, prompt + completion
    # tokens, tool-call count, terminal status. Token counts come from
    # the ``AgentRun.usage()`` after the run finishes; tool-call count
    # is incremented as we observe ``FunctionToolCallEvent``s.
    with logfire.span(
        "chat.turn",
        user_id=user_id,
        history_len=len(request.message_history),
    ) as span:
        tool_call_count = 0
        status = "ok"
        try:
            # Pydantic AI's ``message_history`` parameter expects its own
            # ``ModelMessage`` shape, NOT our wire-level ``ChatMessage``.
            # Convert via a lightweight adapter so the agent reuses prior
            # turns. ``ChatMessage`` is intentionally minimal (role +
            # content) — anything beyond that is reconstructed by the
            # agent itself on the next turn.
            history = _to_pydantic_ai_history(request.message_history)

            async with agent.iter(
                request.message,
                deps=deps,
                message_history=history,
                usage_limits=UsageLimits(request_limit=10),
            ) as run:
                async for node in run:
                    if isinstance(node, ModelRequestNode):
                        async for frame in _stream_model_request_events(node, run):
                            yield frame
                    elif isinstance(node, CallToolsNode):
                        async for frame, was_tool_call in _stream_call_tools_events(
                            node, run
                        ):
                            if was_tool_call:
                                tool_call_count += 1
                            yield frame

                # Run finished — collect usage metadata for the span.
                # Best-effort: usage stats are observability gravy, not a
                # contract; if Pydantic AI's usage API drifts we want the
                # turn to still terminate cleanly with the done frame.
                with contextlib.suppress(Exception):
                    usage = run.usage()
                    span.set_attribute("prompt_tokens", usage.input_tokens or 0)
                    span.set_attribute("completion_tokens", usage.output_tokens or 0)

        except google_exceptions.Unauthenticated as exc:
            status = "vertex_unauthenticated"
            logger.warning("chat.turn vertex_unauthenticated: %s", exc)
            yield frame_to_ndjson(_error_frame("vertex_unauthenticated", exc))
        except google_exceptions.ResourceExhausted as exc:
            status = "vertex_quota"
            logger.warning("chat.turn vertex_quota: %s", exc)
            yield frame_to_ndjson(_error_frame("vertex_quota", exc))
        except google_exceptions.DeadlineExceeded as exc:
            status = "vertex_deadline"
            logger.warning("chat.turn vertex_deadline: %s", exc)
            yield frame_to_ndjson(_error_frame("vertex_deadline", exc))
        except google_exceptions.GoogleAPIError as exc:
            status = "vertex_internal"
            logger.warning("chat.turn vertex_internal: %s", exc)
            yield frame_to_ndjson(_error_frame("vertex_internal", exc))
        except RuntimeError as exc:
            # T03 carry-forward: ``_resolve_or_today`` raises
            # RuntimeError("no snapshots ingested yet …") on an empty DB.
            # Map to a friendly typed error code.
            message = str(exc)
            if message.startswith("no snapshots ingested yet"):
                status = "no_snapshots_available"
                yield frame_to_ndjson(
                    _error_frame("no_snapshots_available", exc),
                )
            else:
                status = "vertex_internal"
                logger.exception("chat.turn unexpected RuntimeError")
                yield frame_to_ndjson(_error_frame("vertex_internal", exc))
        except ValidationError as exc:
            # Tool result didn't match its declared shape (e.g. ChartSpec).
            status = "tool_error"
            logger.warning("chat.turn tool_error: %s", exc)
            yield frame_to_ndjson(_error_frame("tool_error", exc))
        except (ModelHTTPError, UnexpectedModelBehavior, UserError) as exc:
            status = "vertex_internal"
            logger.warning("chat.turn pydantic_ai error: %s", exc)
            yield frame_to_ndjson(_error_frame("vertex_internal", exc))
        except Exception as exc:
            status = "vertex_internal"
            logger.exception("chat.turn unexpected error")
            yield frame_to_ndjson(_error_frame("vertex_internal", exc))
        finally:
            span.set_attribute("tool_call_count", tool_call_count)
            span.set_attribute("status", status)
            # ``done`` is ALWAYS the final frame (REQ-1) — the only frame
            # that's guaranteed regardless of error path.
            yield frame_to_ndjson(DoneFrame())


# ---------------------------------------------------------------------------
# Per-node event streaming helpers
# ---------------------------------------------------------------------------


async def _stream_model_request_events(
    node: ModelRequestNode[ChatToolDeps, Any],
    run: Any,  # AgentRun — typing.Any to avoid leaking the private type
) -> AsyncIterator[bytes]:
    """Translate text-streaming events into :class:`TextFrame` NDJSON lines.

    Pydantic AI's :class:`ModelRequestNode.stream(ctx)` yields
    :class:`PartStartEvent` (initial chunk of a part) and
    :class:`PartDeltaEvent` (subsequent chunks). For text parts we emit
    a :class:`TextFrame` carrying the *delta* — the frontend appends to
    the active assistant bubble per REQ-9. Tool-call parts surface as
    ``ToolCallPart`` start/end inside the same node; the tool-call
    *event* emission happens in the downstream :class:`CallToolsNode`
    (which Pydantic AI guarantees runs after this node), so we ignore
    tool-call parts here to avoid double-emitting.
    """
    async with node.stream(run.ctx) as agent_stream:
        async for event in agent_stream:
            if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                content = event.part.content
                if content:
                    yield frame_to_ndjson(TextFrame(value=content))
            elif isinstance(event, PartDeltaEvent) and isinstance(
                event.delta, TextPartDelta
            ):
                delta = event.delta.content_delta
                if delta:
                    yield frame_to_ndjson(TextFrame(value=delta))


async def _stream_call_tools_events(
    node: CallToolsNode[ChatToolDeps, Any],
    run: Any,
) -> AsyncIterator[tuple[bytes, bool]]:
    """Translate tool-call + tool-result events into NDJSON lines.

    Yields ``(ndjson_line, was_tool_call)`` so the caller can increment
    the tool-call counter for the Logfire span. ``was_tool_call`` is
    ``True`` only for :class:`FunctionToolCallEvent` lines (one per
    LLM-issued tool call); ``False`` for chart frames + any other line
    so the count matches the agent's tool-dispatch count, not the
    chart-emission count.
    """
    async with node.stream(run.ctx) as event_stream:
        async for event in event_stream:
            if isinstance(event, FunctionToolCallEvent):
                yield (
                    frame_to_ndjson(
                        ReasoningFrame(value=_format_tool_call(event.part)),
                    ),
                    True,
                )
            elif isinstance(event, FunctionToolResultEvent):
                # Tool returned successfully — if the content is a
                # ``ChartSpec`` (or a dict that round-trips to one),
                # emit a ``ChartFrame`` immediately so the user sees the
                # chart before the LLM's prose summary streams in.
                content = event.result.content
                chart = _extract_chart_spec(content)
                if chart is not None:
                    yield (frame_to_ndjson(ChartFrame(value=chart)), False)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _format_tool_call(part: ToolCallPart) -> str:
    """Render a tool-call ``ReasoningFrame`` value as a one-line string.

    Format: ``"Calling <tool>(<key>=<value>, ...)"`` with non-default
    args only. Empty / no-arg calls become ``"Calling <tool>()"``.
    Values are truncated at 60 chars to keep frame size sane on noisy
    arg payloads.
    """
    args = part.args
    if isinstance(args, str):
        try:
            args = json.loads(args) if args else {}
        except json.JSONDecodeError:
            args = {"_raw": args}
    if not isinstance(args, dict):
        args = {}

    parts: list[str] = []
    for key, value in args.items():
        if value is None or value == [] or value == "":
            continue
        rendered = str(value)
        if len(rendered) > 60:
            rendered = rendered[:57] + "..."
        parts.append(f"{key}={rendered}")

    body = ", ".join(parts)
    return f"Calling {part.tool_name}({body})"


def _extract_chart_spec(content: object) -> ChartSpec | None:
    """Return ``content`` as a :class:`ChartSpec` if it shape-matches.

    Pydantic AI serialises tool returns through its own JSON pipeline
    (the model sees tool results as JSON). By the time the
    :class:`FunctionToolResultEvent` lands, ``content`` may be the
    original :class:`ChartSpec`, a ``dict``, or some other JSON-y type.
    We try ``ChartSpec.model_validate`` and return ``None`` on
    mismatch so non-chart tool results (e.g. ``StatsTotal``,
    ``AgeMileageMatrix``) do not trigger a chart frame.
    """
    if isinstance(content, ChartSpec):
        return content
    if isinstance(content, dict):
        try:
            return ChartSpec.model_validate(content)
        except ValidationError:
            return None
    return None


def _error_frame(code: str, exc: BaseException) -> ErrorFrame:
    """Build an :class:`ErrorFrame` with ``code`` + ``str(exc)`` message."""
    return ErrorFrame(value=ErrorPayload(code=code, message=str(exc) or repr(exc)))


def _to_pydantic_ai_history(history: list[Any]) -> list[Any] | None:
    """Convert wire-level :class:`ChatMessage` instances to Pydantic AI's
    ``ModelMessage`` shape.

    Pydantic AI's ``message_history`` parameter expects a sequence of
    ``ModelRequest`` / ``ModelResponse`` dataclasses (with
    ``UserPromptPart`` / ``TextPart`` payloads). Our wire-level
    :class:`ChatMessage` is intentionally minimal (``role`` +
    ``content``). Empty history returns ``None`` so Pydantic AI takes
    its no-history fast path.
    """
    if not history:
        return None
    from datetime import datetime

    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        UserPromptPart,
    )
    from pydantic_ai.messages import (
        TextPart as AiTextPart,
    )

    messages: list[Any] = []
    for entry in history:
        ts = datetime.now(tz=UTC)
        if entry.role == "user":
            messages.append(
                ModelRequest(parts=[UserPromptPart(content=entry.content, timestamp=ts)])
            )
        else:  # assistant
            messages.append(ModelResponse(parts=[AiTextPart(content=entry.content)]))
    return messages
