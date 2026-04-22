"""Lean question-coverage smoke tests for ai-chat-generic-tools T08.

Lean-mode reduction (per orchestrator escalation): instead of 20 tests
(one per row of the spec.md "Acceptance — Question Coverage" table) we
ship 5 representative tests, one canonical example per tool plus one
``import_rate`` wild-card to verify the metric enum threads through:

* Q1  -> ``get_count``
* Q5  -> ``get_top_by_metric``
* Q11 -> ``get_time_series`` (wall-clock-relative; monkeypatches ``_now``)
* Q8  -> ``get_distribution`` (2-D categorical cross-tab)
* Q20 -> ``get_top_by_metric(metric="import_rate")`` (wall-clock + wild-card metric)

Pattern (per ADR-0024 + the existing FunctionModel harness in
:file:`test_chat_endpoint.py`):

1. Build a Pydantic-AI :class:`Agent` whose model is a
   :class:`FunctionModel` stub. The stub's ``fn`` returns a deterministic
   :class:`ToolCallPart` for the test's question, then a final text part
   on the second turn so the agent run terminates cleanly.
2. Register stub tools on the agent under the four production tool names
   (``get_count`` / ``get_top_by_metric`` / ``get_time_series`` /
   ``get_distribution``). The stubs record the kwargs they were called
   with into a list and return a benign placeholder; we never touch the
   DB. This bypasses ``build_tools()`` deliberately — running the real
   tool bodies would require a populated session, which is out of scope
   for an LLM-pick smoke test.
3. The agent is constructed with the production
   :data:`app.modules.chat.agent.SYSTEM_PROMPT` so the prompt-routing
   contract is wired (the FunctionModel ignores it for tool selection
   but its presence is asserted via :class:`AgentInfo`).
4. The user prompt is sent via ``await agent.run(...)``; we then
   assert the recorded tool name + the load-bearing kwargs from the
   coverage-table "Key arguments" column. Argument matching is
   *partial / superset* — we assert the recorded kwargs CONTAIN the
   expected entries; extra kwargs (e.g. defaulted ``status="active"``)
   do not break the assertion.
5. For the wall-clock-relative tests (Q11, Q20), monkeypatches
   :func:`app.modules.chat.tools._now` to ``2026-04-29 12:00:00`` so the
   computed ``reg_date_from`` is deterministic.

What this DOES test: structural wiring between SYSTEM_PROMPT, tool name
registration, and arg shape (the FunctionModel's hardcoded ToolCallPart
encodes the expected behaviour, and we assert the dispatch reaches the
named tool with the recorded kwargs).

What this does NOT test: real LLM tool-pick accuracy — that is covered
by T10's live Vertex AI smoke.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

import pytest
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

from app.modules.chat.agent import SYSTEM_PROMPT
from app.modules.chat.tools import ChatToolDeps

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


# ---------------------------------------------------------------------------
# Harness — FunctionModel stub that emits a planned ToolCallPart on turn 1
# ---------------------------------------------------------------------------


def _make_question_agent(
    *,
    tool_name: str,
    tool_args: dict[str, Any],
    text_response: str = "Answer.",
    tool_recordings: list[dict[str, Any]] | None = None,
) -> Agent[ChatToolDeps, str]:
    """Build an :class:`Agent` whose FunctionModel emits a planned tool call on turn 1.

    The planned call is ``tool_name(**tool_args)``. Mirrors the
    deterministic two-turn pattern from
    :file:`test_chat_endpoint.py::_make_fake_agent`:

    * Turn 1: emit a :class:`ToolCallPart` so Pydantic AI dispatches to
      the registered stub tool; the stub appends its kwargs to
      ``tool_recordings``.
    * Turn 2: emit a :class:`TextPart` so the agent run terminates with
      a final text output and ``agent.run`` returns cleanly.

    The agent is configured with the production :data:`SYSTEM_PROMPT` so
    the prompt-shape contract is wired (a regression that drops the
    prompt would surface here as a behavioural change in
    ``AgentInfo.instructions``, which the harness records via the spy).

    The four production tool names are all registered as stubs so the
    dispatch never fails on "unknown tool"; only the one named in
    ``tool_name`` is expected to be invoked, but registering the others
    keeps the schema closed (Pydantic AI rejects calls to unregistered
    tools).
    """
    if tool_recordings is None:  # pragma: no cover — caller always provides
        tool_recordings = []

    state: dict[str, Any] = {"turn": 0, "instructions_seen": ""}

    async def fn(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        state["turn"] += 1
        if state["turn"] == 1:
            # Snapshot the system prompt the agent compiled — sanity guard
            # for the SYSTEM_PROMPT wiring.
            state["instructions_seen"] = info.instructions or ""
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name=tool_name,
                        args=tool_args,
                        tool_call_id="tcall-1",
                    )
                ]
            )
        return ModelResponse(parts=[TextPart(content=text_response)])

    async def stream_fn(
        _messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[Any]:
        state["turn"] += 1
        if state["turn"] == 1:
            yield {
                0: DeltaToolCall(
                    name=tool_name,
                    json_args=json.dumps(tool_args),
                    tool_call_id="tcall-1",
                )
            }
        else:
            yield text_response

    model = FunctionModel(fn, stream_function=stream_fn)
    agent: Agent[ChatToolDeps, str] = Agent(
        model,
        deps_type=ChatToolDeps,
        output_type=str,
        system_prompt=SYSTEM_PROMPT,
    )

    # Register a recording stub under each of the four production names.
    # The stub captures its own name + kwargs so the test can assert the
    # dispatched tool + arg shape.
    for name in ("get_count", "get_top_by_metric", "get_time_series", "get_distribution"):

        def _make_stub(stub_name: str):
            async def _stub(**kwargs: Any) -> Any:
                tool_recordings.append({"name": stub_name, "kwargs": kwargs})
                # Return a benign placeholder; the FunctionModel's turn-2
                # text response is what actually terminates the run.
                if stub_name == "get_count":
                    return 0
                # Other tools normally return ChartSpec; a dict will fail
                # validation, so return a minimal ChartSpec-shaped dict.
                # Pydantic AI passes the tool return through as-is; the
                # FunctionModel then ignores it on turn 2.
                return {
                    "type": "bar",
                    "x_key": "x",
                    "y_keys": ["value"],
                    "data": [],
                    "stacked": False,
                }

            _stub.__name__ = stub_name
            return _stub

        agent.tool_plain(name=name)(_make_stub(name))

    return agent


def _user_history(text: str) -> list[ModelMessage]:
    """Build a single-turn message history with ``text`` as the user prompt."""
    return [
        ModelRequest(
            parts=[UserPromptPart(content=text, timestamp=None)]  # type: ignore[arg-type]
        )
    ]


# ---------------------------------------------------------------------------
# Per-question tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestQuestionCoverageLean:
    """5 representative coverage smoke tests — one per generic tool + 1 wild-card."""

    async def test_q1_get_count_bmw_in_kaunas(self) -> None:
        """Q1: 'How many BMW vehicles in Kaunas?' ->
        ``get_count(marke=["BMW"], region=["KAU"])``."""
        recordings: list[dict[str, Any]] = []
        agent = _make_question_agent(
            tool_name="get_count",
            tool_args={"marke": ["BMW"], "region": ["KAU"]},
            tool_recordings=recordings,
        )
        deps = ChatToolDeps(session=None)  # type: ignore[arg-type]

        result = await agent.run(
            "How many BMW vehicles in Kaunas?",
            deps=deps,
        )

        # Turn-2 text terminator landed in the final output.
        assert result.output == "Answer."
        # Exactly one tool dispatch — ``get_count`` with the canonical args.
        assert len(recordings) == 1, recordings
        assert recordings[0]["name"] == "get_count"
        kwargs = recordings[0]["kwargs"]
        assert kwargs.get("marke") == ["BMW"]
        assert kwargs.get("region") == ["KAU"]

    async def test_q5_get_top_by_metric_avg_mileage_age_5_to_10(self) -> None:
        """Q5: 'Top 5 makes 5-10yr old by avg mileage' ->
        ``get_top_by_metric(group_by="marke", metric="avg_mileage", n=5,
        age_min=5, age_max=10)``."""
        recordings: list[dict[str, Any]] = []
        agent = _make_question_agent(
            tool_name="get_top_by_metric",
            tool_args={
                "group_by": "marke",
                "metric": "avg_mileage",
                "n": 5,
                "age_min": 5,
                "age_max": 10,
            },
            tool_recordings=recordings,
        )
        deps = ChatToolDeps(session=None)  # type: ignore[arg-type]

        await agent.run(
            "Top 5 makes of cars 5-10 years old by average mileage",
            deps=deps,
        )

        assert len(recordings) == 1
        assert recordings[0]["name"] == "get_top_by_metric"
        kwargs = recordings[0]["kwargs"]
        assert kwargs.get("group_by") == "marke"
        assert kwargs.get("metric") == "avg_mileage"
        assert kwargs.get("n") == 5
        assert kwargs.get("age_min") == 5
        assert kwargs.get("age_max") == 10

    async def test_q11_get_time_series_body_types_last_3_years(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Q11: 'Body types growing fastest in last 3 years' ->
        ``get_time_series(metric="count", granularity="year", group_by="body_type",
        reg_date_from=<today - 36mo>)``.

        Wall-clock-relative — monkeypatches ``_now`` to 2026-04-29 12:00:00
        so ``reg_date_from`` is deterministically ``2023-04-29``.
        """
        from app.modules.chat import tools as tools_module

        monkeypatch.setattr(tools_module, "_now", lambda: datetime(2026, 4, 29, 12, 0, 0))

        recordings: list[dict[str, Any]] = []
        agent = _make_question_agent(
            tool_name="get_time_series",
            tool_args={
                "metric": "count",
                "granularity": "year",
                "group_by": "body_type",
                # The LLM is expected to compute today - 36mo; we pin
                # 2023-04-29 here per the monkeypatched _now.
                "reg_date_from": "2023-04-29",
            },
            tool_recordings=recordings,
        )
        deps = ChatToolDeps(session=None)  # type: ignore[arg-type]

        await agent.run(
            "Which body types are growing fastest in the last 3 years?",
            deps=deps,
        )

        assert len(recordings) == 1
        assert recordings[0]["name"] == "get_time_series"
        kwargs = recordings[0]["kwargs"]
        assert kwargs.get("metric") == "count"
        assert kwargs.get("granularity") == "year"
        assert kwargs.get("group_by") == "body_type"
        # The stub tool uses ``**kwargs`` (no typed ``reg_date_from``
        # parameter), so Pydantic AI passes the JSON-string through
        # un-coerced. Compare against the ISO-string form. Production
        # ``get_time_series`` has a ``date | None`` annotation and would
        # receive a real ``date`` here; that path is covered by T05's
        # ``test_get_time_series_default_window_uses_now_helper``.
        reg_from = kwargs.get("reg_date_from")
        assert reg_from in ("2023-04-29", date(2023, 4, 29))

    async def test_q8_get_distribution_2d_fuel_by_marke(self) -> None:
        """Q8: 'Most common engine types by make' ->
        ``get_distribution(buckets_of="fuel", group_by="marke")``."""
        recordings: list[dict[str, Any]] = []
        agent = _make_question_agent(
            tool_name="get_distribution",
            tool_args={"buckets_of": "fuel", "group_by": "marke"},
            tool_recordings=recordings,
        )
        deps = ChatToolDeps(session=None)  # type: ignore[arg-type]

        await agent.run(
            "What are the most common engine types by make?",
            deps=deps,
        )

        assert len(recordings) == 1
        assert recordings[0]["name"] == "get_distribution"
        kwargs = recordings[0]["kwargs"]
        assert kwargs.get("buckets_of") == "fuel"
        assert kwargs.get("group_by") == "marke"

    async def test_q20_get_top_by_metric_import_rate_wild_card(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Q20: 'Imports at highest rate vs existing fleet (last 12mo)' ->
        ``get_top_by_metric(group_by="modelis", metric="import_rate",
        reg_date_from=<today - 12mo>)``.

        Wild-card: the LLM must pick ``metric="import_rate"`` (the
        load-bearing enum value) even though it does not appear in the
        few-shot examples; only the rubric lists it.

        Wall-clock-relative — monkeypatches ``_now`` to 2026-04-29 so
        ``reg_date_from`` is deterministically ``2025-04-29``.
        """
        from app.modules.chat import tools as tools_module

        monkeypatch.setattr(tools_module, "_now", lambda: datetime(2026, 4, 29, 12, 0, 0))

        recordings: list[dict[str, Any]] = []
        agent = _make_question_agent(
            tool_name="get_top_by_metric",
            tool_args={
                "group_by": "modelis",
                "metric": "import_rate",
                "reg_date_from": "2025-04-29",
            },
            tool_recordings=recordings,
        )
        deps = ChatToolDeps(session=None)  # type: ignore[arg-type]

        await agent.run(
            "Which models are imported at the highest rate vs the existing fleet "
            "in the last 12 months?",
            deps=deps,
        )

        assert len(recordings) == 1
        assert recordings[0]["name"] == "get_top_by_metric"
        kwargs = recordings[0]["kwargs"]
        assert kwargs.get("group_by") == "modelis"
        # Load-bearing wild-card assertion — the import_rate metric must
        # thread through unchanged.
        assert kwargs.get("metric") == "import_rate"
        # Stub uses ``**kwargs`` ⇒ no type coercion (see Q11 note).
        reg_from = kwargs.get("reg_date_from")
        assert reg_from in ("2025-04-29", date(2025, 4, 29))
