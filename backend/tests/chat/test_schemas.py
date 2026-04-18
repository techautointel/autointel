"""Pydantic schema + NDJSON frame contract tests (ai-fleet-chat T02).

This file is the RED side of T02's TDD pair. It exercises the four
public surfaces the rest of ai-fleet-chat depends on:

1. ``ChatMessage`` / ``ChatRequest`` — wire shape for the client-owned
   message-history protocol (REQ-12).
2. ``ChartSpec`` — typed chart payload (REQ-5); validates the four
   ``type`` literals and the multi-series ``y_keys`` shape.
3. ``ChatFrame`` discriminated union — ``reasoning`` / ``text`` /
   ``chart`` / ``error`` / ``done`` frames round-trip via
   ``model_dump_json`` ↔ ``model_validate_json`` so T04's emitter and
   T05's parser agree on the wire format byte-for-byte (REQ-1).
4. ``frame_to_ndjson`` — the byte-stable NDJSON helper T04 + T05 share
   so every frame ends with exactly one ``b"\\n"`` and contains no
   embedded newlines (NDJSON contract per REQ-1 + design.md "API
   contract").

These tests deliberately do NOT hit the streaming HTTP route
(``test_chat_endpoint.py`` covers that separately). They are pure
unit tests against ``app.modules.chat.schemas``; running them does not
boot FastAPI, the auth stack, or any DB session — the file is fast and
isolation-safe.
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.modules.chat.schemas import (
    ChartFrame,
    ChartSpec,
    ChatFrameAdapter,
    ChatMessage,
    ChatRequest,
    DoneFrame,
    ErrorFrame,
    ErrorPayload,
    ReasoningFrame,
    TextFrame,
    frame_to_ndjson,
)

# ---------------------------------------------------------------------------
# ChatMessage / ChatRequest
# ---------------------------------------------------------------------------


class TestChatMessage:
    def test_user_role_with_content_round_trips(self) -> None:
        msg = ChatMessage(role="user", content="hello")
        dumped = msg.model_dump()
        assert dumped == {"role": "user", "content": "hello"}
        assert ChatMessage.model_validate(dumped) == msg

    def test_assistant_role_accepted(self) -> None:
        msg = ChatMessage(role="assistant", content="hi there")
        assert msg.role == "assistant"

    def test_invalid_role_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ChatMessage(role="system", content="...")  # type: ignore[arg-type]


class TestChatRequest:
    def test_minimum_request_has_empty_history(self) -> None:
        req = ChatRequest(message="How big is the fleet?")
        assert req.message == "How big is the fleet?"
        assert req.message_history == []

    def test_history_carries_threaded_messages(self) -> None:
        req = ChatRequest(
            message="narrow it down to EVs only",
            message_history=[
                ChatMessage(role="user", content="how many BMWs in Kaunas?"),
                ChatMessage(role="assistant", content="2,341 BMWs."),
            ],
        )
        assert len(req.message_history) == 2
        assert req.message_history[0].role == "user"
        assert req.message_history[1].role == "assistant"

    def test_empty_message_rejected(self) -> None:
        # REQ-1 acceptance: "non-empty user message"; design.md pins
        # ``min_length=1`` on ``message``.
        with pytest.raises(ValidationError):
            ChatRequest(message="")

    def test_message_history_max_length_enforced(self) -> None:
        # design.md "Risks & rollback" — schema caps the history at 200
        # entries to bound token growth across long client-owned
        # threads. 201 must reject; 200 must accept.
        ok_history = [ChatMessage(role="user", content=f"q{i}") for i in range(200)]
        ChatRequest(message="next", message_history=ok_history)

        too_long = [ChatMessage(role="user", content=f"q{i}") for i in range(201)]
        with pytest.raises(ValidationError):
            ChatRequest(message="next", message_history=too_long)

    def test_message_history_default_factory_is_isolated(self) -> None:
        # Defensive: ``Field(default_factory=list)`` must not share a
        # list across instances. If the schema accidentally used
        # ``default=[]`` instead, mutating one request's history would
        # leak into the next.
        a = ChatRequest(message="first")
        b = ChatRequest(message="second")
        a.message_history.append(ChatMessage(role="user", content="leak"))
        assert b.message_history == []


# ---------------------------------------------------------------------------
# ChartSpec
# ---------------------------------------------------------------------------


class TestChartSpec:
    def test_minimum_bar_spec_round_trips(self) -> None:
        spec = ChartSpec(
            type="bar",
            title="Top brands",
            data=[{"brand": "BMW", "count": 2341}, {"brand": "Audi", "count": 1987}],
            x_key="brand",
            y_keys=["count"],
        )
        dumped = spec.model_dump_json()
        restored = ChartSpec.model_validate_json(dumped)
        assert restored == spec
        # default values
        assert restored.x_label is None
        assert restored.y_label is None
        assert restored.stacked is False

    @pytest.mark.parametrize("type_", ["bar", "line", "pie", "area"])
    def test_all_four_chart_types_accepted(self, type_: str) -> None:
        spec = ChartSpec(
            type=type_,  # type: ignore[arg-type]
            title=f"{type_} chart",
            data=[{"x": "a", "y": 1}],
            x_key="x",
            y_keys=["y"],
        )
        assert spec.type == type_

    def test_invalid_chart_type_rejected(self) -> None:
        # REQ-5 acceptance: validator rejects ``type`` outside
        # ``{bar, line, pie, area}``.
        with pytest.raises(ValidationError):
            ChartSpec(
                type="scatter",  # type: ignore[arg-type]
                title="bad type",
                data=[{"x": "a", "y": 1}],
                x_key="x",
                y_keys=["y"],
            )

    def test_multi_series_y_keys_accepted(self) -> None:
        # REQ-5 + REQ-10 acceptance: ``y_keys`` is a list and supports
        # multi-series (e.g. EV vs hybrid lines).
        spec = ChartSpec(
            type="line",
            title="EV adoption per year",
            data=[
                {"year": 2024, "ev": 100, "hybrid": 250},
                {"year": 2025, "ev": 180, "hybrid": 320},
            ],
            x_key="year",
            y_keys=["ev", "hybrid"],
        )
        assert spec.y_keys == ["ev", "hybrid"]

    def test_empty_y_keys_rejected(self) -> None:
        # design.md "Data model" implicitly requires at least one
        # series; an empty ``y_keys`` would render an unusable chart.
        with pytest.raises(ValidationError):
            ChartSpec(
                type="bar",
                title="no series",
                data=[{"x": "a"}],
                x_key="x",
                y_keys=[],
            )

    def test_optional_axis_labels_accepted(self) -> None:
        spec = ChartSpec(
            type="area",
            title="Stacked",
            data=[{"x": 1, "a": 2, "b": 3}],
            x_key="x",
            y_keys=["a", "b"],
            x_label="Year",
            y_label="Vehicles",
            stacked=True,
        )
        assert spec.x_label == "Year"
        assert spec.y_label == "Vehicles"
        assert spec.stacked is True


# ---------------------------------------------------------------------------
# Frame discriminated union
# ---------------------------------------------------------------------------


class TestFrameRoundTrip:
    """Each ChatFrame variant must round-trip via the discriminated union.

    The contract: serialising a frame with ``model_dump_json()`` and
    feeding the resulting JSON back through the union ``ChatFrameAdapter``
    yields the exact same model class + payload. This is what guarantees
    T04's emitter and T05's parser cannot drift.
    """

    def test_reasoning_frame_round_trips(self) -> None:
        original = ReasoningFrame(value="Calling stats_top_brands…")
        restored = ChatFrameAdapter.validate_json(original.model_dump_json())
        assert isinstance(restored, ReasoningFrame)
        assert restored == original

    def test_text_frame_round_trips(self) -> None:
        original = TextFrame(value="In Kaunas, ")
        restored = ChatFrameAdapter.validate_json(original.model_dump_json())
        assert isinstance(restored, TextFrame)
        assert restored == original

    def test_chart_frame_round_trips(self) -> None:
        spec = ChartSpec(
            type="bar",
            title="Top brands",
            data=[{"brand": "BMW", "count": 2341}],
            x_key="brand",
            y_keys=["count"],
        )
        original = ChartFrame(value=spec)
        restored = ChatFrameAdapter.validate_json(original.model_dump_json())
        assert isinstance(restored, ChartFrame)
        assert restored == original
        assert restored.value.title == "Top brands"

    def test_error_frame_round_trips(self) -> None:
        original = ErrorFrame(
            value=ErrorPayload(
                code="vertex_unauthenticated",
                message="ADC not configured",
            ),
        )
        restored = ChatFrameAdapter.validate_json(original.model_dump_json())
        assert isinstance(restored, ErrorFrame)
        assert restored == original
        assert restored.value.code == "vertex_unauthenticated"

    def test_done_frame_round_trips(self) -> None:
        original = DoneFrame()
        restored = ChatFrameAdapter.validate_json(original.model_dump_json())
        assert isinstance(restored, DoneFrame)
        assert restored == original

    def test_unknown_discriminator_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ChatFrameAdapter.validate_json('{"type":"mystery","value":"?"}')

    def test_frame_default_type_value(self) -> None:
        # Each frame's ``type`` field should default to its literal so
        # callers don't need to repeat it. Confirms T04's emitter can
        # construct ``TextFrame(value=...)`` without ``type=``.
        assert TextFrame(value="x").type == "text"
        assert ReasoningFrame(value="x").type == "reasoning"
        assert ErrorFrame(value=ErrorPayload(code="c", message="m")).type == "error"
        assert DoneFrame().type == "done"


# ---------------------------------------------------------------------------
# frame_to_ndjson byte-stable helper
# ---------------------------------------------------------------------------


class TestFrameToNdjson:
    """The NDJSON wire helper T04 + T05 share.

    Contract (per design.md "Test strategy"):

    - Output is **bytes**, not str (the route writes directly into the
      ``StreamingResponse`` byte channel).
    - Output is exactly ``frame.model_dump_json().encode() + b"\\n"`` —
      no extra whitespace, no trailing CR, no double newline.
    - The encoded JSON does NOT contain a literal ``\\n`` byte (the only
      newline in the output is the trailing terminator).
    """

    def test_text_frame_byte_exact(self) -> None:
        frame = TextFrame(value="hello")
        emitted = frame_to_ndjson(frame)
        expected = frame.model_dump_json().encode() + b"\n"
        assert emitted == expected
        assert isinstance(emitted, bytes)

    def test_terminator_is_single_newline(self) -> None:
        frame = DoneFrame()
        emitted = frame_to_ndjson(frame)
        assert emitted.endswith(b"\n")
        # Exactly one newline (the terminator); no embedded newlines in
        # the JSON payload itself.
        assert emitted.count(b"\n") == 1

    def test_multi_byte_unicode_value_round_trips(self) -> None:
        # Vertex AI completions can contain non-ASCII (em-dashes, etc.)
        # — the helper must serialise them without breaking the
        # one-frame-per-line invariant.
        frame = TextFrame(value="In 2026 — registered.")
        emitted = frame_to_ndjson(frame)
        # Single line, parses back to the same model.
        assert emitted.count(b"\n") == 1
        line = emitted[:-1]  # strip terminator
        restored = TextFrame.model_validate_json(line)
        assert restored == frame

    def test_chart_frame_serialisation_is_one_line(self) -> None:
        # ChartSpec contains a list of dicts — the JSON serializer must
        # not pretty-print or insert any newlines that would break the
        # NDJSON line-per-frame contract.
        frame = ChartFrame(
            value=ChartSpec(
                type="line",
                title="EV adoption",
                data=[
                    {"year": 2024, "ev": 100, "hybrid": 250},
                    {"year": 2025, "ev": 180, "hybrid": 320},
                ],
                x_key="year",
                y_keys=["ev", "hybrid"],
            ),
        )
        emitted = frame_to_ndjson(frame)
        assert emitted.count(b"\n") == 1
        # JSON is valid and round-trips through the union.
        line = emitted[:-1]
        restored = ChatFrameAdapter.validate_json(line)
        assert restored == frame
        # Sanity-check the discriminator survives the JSON round-trip.
        decoded = json.loads(line)
        assert decoded["type"] == "chart"
        assert decoded["value"]["type"] == "line"
        assert decoded["value"]["y_keys"] == ["ev", "hybrid"]
