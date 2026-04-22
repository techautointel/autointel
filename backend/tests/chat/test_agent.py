"""System-prompt rubric pin tests for ``ai-chat-generic-tools`` T07.

These tests do NOT exercise Pydantic AI's run loop or Vertex AI — they
purely pin load-bearing phrases inside :data:`app.modules.chat.agent.SYSTEM_PROMPT`
so a future edit cannot silently drop the rubric the LLM relies on to
pick the four new generic tools (REQ-11, T07).

The rubric covers (per :file:`docs/specs/ai-chat-generic-tools/tasks.md`
T07 description):

1. Tool selection rubric — the four new tools must be named as the
   **preferred** entry points for filter-rich questions.
2. Wall-clock semantic — "last N months / years" resolves at tool-call
   time on the wall-clock; the LLM must compute the ISO date itself.
3. Lithuanian ``KEB_PAVADINIMAS`` body-type values — the prompt must
   surface the canonical strings (a representative subset, plus a
   pointer to the full constant for the long tail) so the LLM uses the
   exact DB-resident casing.
4. ``Nuasmeninta`` exclusion mention — the LLM must know rows are
   excluded and is expected to mention this in the answer when the
   exclusion is material to the question.
5. 2-3 few-shot examples mapping NL -> tool calls (Q1 ``get_count``,
   Q5 ``get_top_by_metric``, Q11 ``get_time_series`` -- picked from
   the spec.md Question Coverage table).

The assertions are intentionally **substring-level** (not exact-string
matches) so cosmetic line-wrapping or whitespace edits do not break the
contract. What is pinned is the *presence* of each phrase, not its
position; T08's question-coverage tests pin behaviour against a real
``FunctionModel`` stub.
"""

from __future__ import annotations

from app.modules.chat.agent import SYSTEM_PROMPT
from app.modules.chat.tools import _KEB_PAVADINIMAS_VALUES

# ---------------------------------------------------------------------------
# 1. Tool selection rubric — the four new tools are NAMED as preferred.
# ---------------------------------------------------------------------------


class TestToolSelectionRubric:
    """Rubric must name the four new generic tools as preferred."""

    def test_prompt_names_get_count(self) -> None:
        assert "get_count" in SYSTEM_PROMPT

    def test_prompt_names_get_top_by_metric(self) -> None:
        assert "get_top_by_metric" in SYSTEM_PROMPT

    def test_prompt_names_get_time_series(self) -> None:
        assert "get_time_series" in SYSTEM_PROMPT

    def test_prompt_names_get_distribution(self) -> None:
        assert "get_distribution" in SYSTEM_PROMPT

    def test_prompt_marks_them_as_preferred(self) -> None:
        """The rubric must signal these are *preferred* — not just listed."""

        lowered = SYSTEM_PROMPT.lower()
        assert "preferred" in lowered or "prefer" in lowered

    def test_prompt_mentions_filter_rich_questions(self) -> None:
        """The rubric should call out filter-rich / multi-axis questions."""

        lowered = SYSTEM_PROMPT.lower()
        assert "filter" in lowered  # rubric talks about filter-rich Qs
        # "axis" / "axes" framing — multi-axis questions route to the
        # generic tools per design.md.
        assert "axis" in lowered or "axes" in lowered

    def test_prompt_summarises_distribution_buckets_axes(self) -> None:
        """Per T06 follow-up: summarise as range vs categorical axes."""

        lowered = SYSTEM_PROMPT.lower()
        # Range-axis examples by name (mileage_range / age_range pinned
        # because they are the most-asked-about ones in the spec).
        assert "mileage_range" in SYSTEM_PROMPT
        assert "age_range" in SYSTEM_PROMPT
        # Either explicit "range" + "categorical" framing or both axis
        # names co-occurring is acceptable.
        assert "range" in lowered and "categorical" in lowered


# ---------------------------------------------------------------------------
# 2. Wall-clock semantic — "last N months / years" resolves at tool-call time.
# ---------------------------------------------------------------------------


class TestWallClockSemantic:
    """Relative-window phrasing must spell out tool-call-time wall-clock."""

    def test_prompt_documents_wall_clock_semantic(self) -> None:
        """A "last N months / years" idiom must appear with a wall-clock cue."""

        lowered = SYSTEM_PROMPT.lower()
        # Accept any "last … months" / "last … years" idiom (the example
        # phrasings in the prompt may use concrete N values such as
        # "last 12 months" / "last 3 years" or the abstract "last N").
        has_relative_idiom = ("months" in lowered) and ("last" in lowered)
        has_year_idiom = ("years" in lowered) and ("last" in lowered)
        assert has_relative_idiom or has_year_idiom
        # The wall-clock framing — accept either "wall-clock" or "today"
        # since both pin the LLM to today's date at tool-call time.
        assert "wall-clock" in lowered or "today" in lowered

    def test_prompt_tells_llm_to_compute_iso_date(self) -> None:
        """LLM is expected to compute the ISO date and pass it explicitly."""

        # ``reg_date_from`` is the explicit kwarg the LLM must populate.
        assert "reg_date_from" in SYSTEM_PROMPT
        lowered = SYSTEM_PROMPT.lower()
        # Look for the directive: "compute" / "subtract" / "iso".
        assert "compute" in lowered or "iso" in lowered

    def test_prompt_documents_default_window_fallback(self) -> None:
        """The 36-month default window is documented as a fallback."""

        # Either "36-month" / "36 months" / "default window".
        lowered = SYSTEM_PROMPT.lower()
        assert "36" in lowered or "default" in lowered


# ---------------------------------------------------------------------------
# 3. Lithuanian ``KEB_PAVADINIMAS`` body-type values.
# ---------------------------------------------------------------------------


class TestBodyTypeValues:
    """The most-asked-about Lithuanian body-type strings must appear verbatim."""

    # The 10 most-asked-about values per T07's brief — verified against
    # ``_KEB_PAVADINIMAS_VALUES`` so we cannot drift.
    _CORE_VALUES = (
        "Sedanas",
        "Universalas",
        "Hečbekas",
        "Daugiatikslis",
        "Kupė",
        "Kabrioletas",
        "Limuzinas",
        "Furgonas",
        "Sunkvežimis",
        "Motociklas",
    )

    def test_core_body_type_values_are_in_constant(self) -> None:
        """Sanity guard — every value we pin in the prompt must exist in
        the canonical constant. If the registry data shifts, T01 + T07
        break together, not silently.
        """

        for v in self._CORE_VALUES:
            assert v in _KEB_PAVADINIMAS_VALUES, (
                f"{v!r} no longer in _KEB_PAVADINIMAS_VALUES — "
                f"prompt + constant have drifted"
            )

    def test_prompt_lists_core_body_type_values_verbatim(self) -> None:
        """The prompt must surface the most-asked-about Lithuanian strings."""

        for v in self._CORE_VALUES:
            assert v in SYSTEM_PROMPT, f"body-type value {v!r} missing from SYSTEM_PROMPT"

    def test_prompt_points_at_long_tail_constant(self) -> None:
        """Long tail (the 87-value canonical set) must be referenced.

        Per T07 brief: "tell the LLM the canonical pull is the constant
        for any not listed". We pin a hint that the prompt mentions
        ``keb_pavadinimas`` / ``KEB_PAVADINIMAS`` (the SQL column /
        constant name) so the rubric points the model at the source of
        truth for body types beyond the core set.
        """

        # Either the column name or a direct mention of the 87-value
        # full set is acceptable.
        assert "keb_pavadinimas" in SYSTEM_PROMPT.lower() or "87" in SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# 4. ``Nuasmeninta`` exclusion mention.
# ---------------------------------------------------------------------------


class TestNuasmenintaExclusion:
    """The Nuasmeninta exclusion must be surfaced in the prompt."""

    def test_prompt_mentions_nuasmeninta(self) -> None:
        assert "Nuasmeninta" in SYSTEM_PROMPT

    def test_prompt_documents_exclusion_behaviour(self) -> None:
        """The prompt must say the rows are excluded (LLM-load-bearing)."""

        lowered = SYSTEM_PROMPT.lower()
        assert "excluded" in lowered or "exclude" in lowered
        # The LLM should also know to mention this when material —
        # accept either "anonymized" or "anonymised" spelling.
        assert "anonymi" in lowered  # matches anonymized / anonymised


# ---------------------------------------------------------------------------
# 5. Few-shot examples — Q1 / Q5 / Q11 from the coverage table.
# ---------------------------------------------------------------------------


class TestFewShotExamples:
    """The prompt must carry 2-3 NL -> tool-call exemplars."""

    def test_prompt_has_q1_get_count_example(self) -> None:
        """Q1: 'How many BMW vehicles in Kaunas' → ``get_count(...)``."""

        # The NL prompt phrasing is allowed to vary slightly; what we
        # pin is the canonical kwargs shape that demonstrates the
        # intended call.
        assert 'marke=["BMW"]' in SYSTEM_PROMPT
        assert 'region=["KAU"]' in SYSTEM_PROMPT

    def test_prompt_has_q5_get_top_by_metric_example(self) -> None:
        """Q5: 'Top 5 makes 5-10yr by avg mileage' -> ``get_top_by_metric(...)``."""

        # Pin the load-bearing kwargs from the coverage table.
        assert 'group_by="marke"' in SYSTEM_PROMPT
        assert 'metric="avg_mileage"' in SYSTEM_PROMPT
        assert "age_min=5" in SYSTEM_PROMPT
        assert "age_max=10" in SYSTEM_PROMPT

    def test_prompt_has_q11_get_time_series_example(self) -> None:
        """Q11: 'Body types growing fastest in last 3 years' -> ``get_time_series``."""

        # Pin the wall-clock-relative shape: granularity=year +
        # group_by=body_type + a computed reg_date_from.
        assert 'metric="count"' in SYSTEM_PROMPT
        assert 'granularity="year"' in SYSTEM_PROMPT
        assert 'group_by="body_type"' in SYSTEM_PROMPT
        # The example must demonstrate computing reg_date_from from
        # today's wall clock.
        assert "reg_date_from" in SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# Stability guard — the existing rules survive verbatim.
# ---------------------------------------------------------------------------


class TestExistingRulesUnchanged:
    """T07 is additive only — the existing rules must stay intact.

    Per the task brief: "Do NOT change rule numbering or the existing
    rules' wording — additive only, to keep prior behaviour stable."
    Pin a sample of phrases from each existing rule so a regression in
    the original prompt is caught immediately.
    """

    def test_agent_identity_unchanged(self) -> None:
        assert "AutoIntel Fleet Assistant" in SYSTEM_PROMPT

    def test_rule_1_no_invent_unchanged(self) -> None:
        assert "ALWAYS use the registered tools" in SYSTEM_PROMPT
        assert "NEVER invent" in SYSTEM_PROMPT

    def test_rule_2_filter_axes_unchanged(self) -> None:
        # The original rule 2 text mentions the 7-axis list + the 3
        # narrow-tool whitelist verbatim.
        assert "get_top_brands" in SYSTEM_PROMPT
        assert "get_top_models" in SYSTEM_PROMPT
        assert "get_by_year" in SYSTEM_PROMPT
        assert "Fizinis" in SYSTEM_PROMPT
        assert "Juridinis" in SYSTEM_PROMPT

    def test_rule_3_chartspec_inline_render_unchanged(self) -> None:
        assert "ChartSpec" in SYSTEM_PROMPT
        assert "rendered automatically inline" in SYSTEM_PROMPT

    def test_rule_5_off_topic_decline_unchanged(self) -> None:
        assert "decline politely" in SYSTEM_PROMPT

    def test_rule_6_snapshot_date_default_unchanged(self) -> None:
        assert "snapshot_date" in SYSTEM_PROMPT
        assert "most recent snapshot" in SYSTEM_PROMPT
