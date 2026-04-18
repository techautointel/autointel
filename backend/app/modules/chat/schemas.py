"""Pydantic schemas + NDJSON frame contract for the AI fleet-chat module.

Realises ``docs/specs/ai-fleet-chat/design.md`` § "Data model" and the
NDJSON frame protocol of REQ-1. Three concentric layers:

1. **Wire request** — :class:`ChatMessage` mirrors Pydantic AI's expected
   ``message_history`` element shape (``role`` + ``content``);
   :class:`ChatRequest` carries the user prompt plus the client-owned
   transcript (REQ-12). The ``message_history`` cap of 200 entries is
   the v1 risk mitigation for unbounded thread growth recorded in
   design.md "Risks & rollback".
2. **Chart payload** — :class:`ChartSpec` is the typed contract the
   frontend's ``<InlineChart>`` consumes; only ``bar`` / ``line`` /
   ``pie`` / ``area`` are accepted (REQ-5 acceptance), and ``y_keys``
   must be non-empty so multi-series rendering is unambiguous.
3. **NDJSON frames** — :class:`ReasoningFrame`, :class:`TextFrame`,
   :class:`ChartFrame`, :class:`ErrorFrame`, :class:`DoneFrame` form a
   discriminated union (:data:`ChatFrame` /
   :data:`ChatFrameAdapter`) so T04's emitter and the frontend's
   parser cannot drift on the wire shape. :func:`frame_to_ndjson` is
   the byte-stable serialiser the streaming route shares with the
   integration tests in T05.

This module is intentionally **pure-Pydantic** — no DB, no FastAPI, no
Pydantic AI imports. It must remain importable in any context (OpenAPI
generation, type-only callers, frontend codec parity tests) without
booting the rest of the stack. Mirrors the import discipline of
``app.modules.vehicles.schemas``.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

# ---------------------------------------------------------------------------
# Wire request — chat messages + the threaded request envelope
# ---------------------------------------------------------------------------

ChatRole = Literal["user", "assistant"]


class ChatMessage(BaseModel):
    """One element of a client-owned chat transcript (REQ-12).

    Mirrors Pydantic AI's expected ``message_history`` element shape
    (``role`` + ``content``) byte-for-byte. The frontend stores raw
    ``ChatMessage`` instances in ``ChatContext`` and ships them back on
    every turn — no derived shape, no codec drift.

    Only ``user`` and ``assistant`` are permitted; system prompts live
    on the agent side (T04) and are never emitted by the client.
    """

    model_config = ConfigDict(extra="forbid")

    role: ChatRole
    content: str


class ChatRequest(BaseModel):
    """Body shape for ``POST /api/v1/chat`` (REQ-1, REQ-12).

    * ``message`` — the new user prompt for this turn. Non-empty
      (`min_length=1`) so the route never dispatches an empty query
      to Vertex AI; capped at 4 000 chars to match the design.md
      bound.
    * ``message_history`` — the prior transcript the client maintains
      and forwards (REQ-12 / REQ-13). Defaults to an empty list via
      ``default_factory`` so each request gets a fresh list (a
      shared-default footgun would let one turn's mutations leak into
      the next). The 200-entry cap is the v1 risk mitigation for
      unbounded token growth (design.md "Risks & rollback").
    """

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4_000)
    message_history: list[ChatMessage] = Field(
        default_factory=list,
        max_length=200,
    )


# ---------------------------------------------------------------------------
# Chart payload — the typed contract <InlineChart> consumes
# ---------------------------------------------------------------------------

ChartType = Literal["bar", "line", "pie", "area"]


class ChartSpec(BaseModel):
    """Typed chart payload streamed inside a ``chart`` frame (REQ-5).

    Tools that return chart-shaped data construct ``ChartSpec`` inside
    the tool body before emitting; the route's error ladder catches
    any validation failure as a ``tool_<name>_validation`` error frame
    rather than letting a malformed shape reach the wire.

    The four supported ``type`` literals are the v1 chart kinds
    ``<InlineChart>`` knows how to render. ``y_keys`` is non-empty
    (``min_length=1``) so multi-series rendering has at least one
    series to draw. Optional ``x_label`` / ``y_label`` and the
    ``stacked`` flag mirror the design.md model verbatim.
    """

    model_config = ConfigDict(extra="forbid")

    type: ChartType
    title: str
    data: list[dict[str, str | int | float]]
    x_key: str
    y_keys: list[str] = Field(min_length=1)
    x_label: str | None = None
    y_label: str | None = None
    stacked: bool = False


# ---------------------------------------------------------------------------
# NDJSON frames — discriminated union over (reasoning|text|chart|error|done)
# ---------------------------------------------------------------------------


class ReasoningFrame(BaseModel):
    """Agent thinking / tool-call narration (REQ-1).

    Streamed above the answer in a collapsed "Thinking…" trail in
    ``ui.text.secondary`` (REQ-9 acceptance). Always wrapped in a
    ``reasoning`` frame so the frontend can route it to the trail
    without inspecting content.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["reasoning"] = "reasoning"
    value: str


class TextFrame(BaseModel):
    """Answer-token frame (REQ-1).

    Concatenated in order into the active assistant bubble. Each frame
    carries a delta, not the full running answer — the frontend
    appends.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["text"] = "text"
    value: str


class ChartFrame(BaseModel):
    """Inline chart frame (REQ-5 + REQ-10).

    The ``value`` is a fully validated :class:`ChartSpec`. T04 wraps
    every tool-emitted ``ChartSpec`` in a ``ChartFrame`` so Pydantic
    re-validates on serialisation (defensive: any drift between the
    tool's construction and the wire shape fails *here* and is mapped
    to an ``error`` frame by the route's exception ladder).
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["chart"] = "chart"
    value: ChartSpec


class ErrorPayload(BaseModel):
    """Structured error body inside an ``error`` frame (REQ-3)."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class ErrorFrame(BaseModel):
    """In-stream error frame (REQ-3, REQ-11).

    Errors are delivered in-band as ``error`` frames (status code stays
    200) so the frontend renders them as inline error bubbles rather
    than as fatal HTTP failures. A ``done`` frame always follows.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["error"] = "error"
    value: ErrorPayload


class DoneFrame(BaseModel):
    """Terminator frame (REQ-1).

    Always the last frame on a stream — including after an
    ``error`` frame. Carries no payload; presence alone signals
    the server has finished writing.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["done"] = "done"


#: Discriminated union over every frame variant.
#:
#: Used for parsing inbound frames (T05's tests + the frontend's NDJSON
#: parser); production code that *emits* frames constructs the concrete
#: subclass directly. Pydantic resolves the variant by inspecting the
#: ``type`` field — see :data:`ChatFrameAdapter` for the validator
#: handle.
ChatFrame = Annotated[
    ReasoningFrame | TextFrame | ChartFrame | ErrorFrame | DoneFrame,
    Field(discriminator="type"),
]

#: ``TypeAdapter`` for the :data:`ChatFrame` union.
#:
#: Pydantic does not expose ``model_validate_json`` on a bare
#: ``Annotated[Union[...]]`` alias, so callers go through the adapter:
#: ``ChatFrameAdapter.validate_json(line)`` returns the concrete frame
#: subclass keyed by the ``type`` discriminator.
ChatFrameAdapter: TypeAdapter[
    ReasoningFrame | TextFrame | ChartFrame | ErrorFrame | DoneFrame
] = TypeAdapter(ChatFrame)


# ---------------------------------------------------------------------------
# NDJSON byte-stable helper
# ---------------------------------------------------------------------------


def frame_to_ndjson(
    frame: ReasoningFrame | TextFrame | ChartFrame | ErrorFrame | DoneFrame,
) -> bytes:
    """Serialise ``frame`` as a single NDJSON line (one JSON object + ``\\n``).

    The contract is byte-stable: the output is exactly
    ``frame.model_dump_json().encode() + b"\\n"`` — no pretty printing,
    no extra whitespace, no double terminator. Pydantic's
    ``model_dump_json`` produces compact JSON without embedded
    newlines, so the trailing ``b"\\n"`` is the only line break in the
    emitted bytes.

    T04's streaming route and T05's integration tests both call this
    helper so the wire format cannot drift between producer and
    consumer.
    """
    return frame.model_dump_json().encode() + b"\n"


__all__ = [
    "ChartFrame",
    "ChartSpec",
    "ChartType",
    "ChatFrame",
    "ChatFrameAdapter",
    "ChatMessage",
    "ChatRequest",
    "ChatRole",
    "DoneFrame",
    "ErrorFrame",
    "ErrorPayload",
    "ReasoningFrame",
    "TextFrame",
    "frame_to_ndjson",
]
