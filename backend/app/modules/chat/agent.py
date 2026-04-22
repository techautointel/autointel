"""Pydantic AI ``Agent`` factory for the AI fleet-chat bounded context.

Realises ``docs/specs/ai-fleet-chat/design.md`` § "Approach" + the agent
construction half of T04. The companion module
:mod:`app.modules.chat.routes` consumes :func:`build_agent` and drives
``agent.iter(...)`` to translate each Pydantic AI node into NDJSON
frames over the wire.

Design constraints (locked by ADR-0024):

* **Provider** — Vertex AI via ``pydantic_ai.providers.google.GoogleProvider``
  with ``vertexai=True``. Project + location come from the
  :class:`Settings` knobs ``VERTEX_AI_PROJECT_ID`` (``None`` ⇒ ADC
  default project) and ``VERTEX_AI_LOCATION`` (default
  ``europe-west4``). Authentication is ADC-only — no API keys, no
  ``.env`` secrets (REQ-6).
* **Model** — ``gemini-2.5-pro`` (T01 notes: ``gemini-1.5-pro`` is no
  longer available in ``europe-west4``; verified via live curl smoke
  test on 2026-04-28).
* **Tools** — the 14 wrappers from :func:`tools.build_tools` (10
  narrow tools + 4 generic tools added by ``ai-chat-generic-tools``).
  Pydantic AI infers the LLM-visible schema from each function's
  signature + docstring; we do NOT pass overrides so the docstring
  stays the single source of truth.
* **Deps** — :class:`tools.ChatToolDeps` (carries the request
  ``AsyncSession``). T04's route constructs one per request and threads
  it through ``agent.iter(..., deps=deps)``.
* **System prompt** — pinned to :data:`SYSTEM_PROMPT` below. Must:
  (a) identify the agent as "AutoIntel Fleet Assistant"; (b) tell the
  model to use registered tools + never invent numbers; (c) hint that
  brand-model filter axes (marke/region/fuel/year/owner_type) are only
  honored on ``get_top_brands`` / ``get_top_models`` / ``get_by_year``
  (T03 reviewer carry-forward #2 — other tools silently ignore the
  filter so the model should apologise rather than promise filtering);
  (d) tell the model chart-shaped data is rendered via the ``chart``
  tool result, NOT described in prose; (e) decline off-topic
  questions politely (REQ-2 acceptance).

Why a module-level singleton? The ``Agent`` is stateless across
requests (deps are passed at run time, not baked in), tool schemas
are fixed at build time, and constructing ``GoogleProvider`` /
``google-cloud-aiplatform`` clients on every request would add cold-
start latency to each turn. We cache the agent at first build via
:func:`build_agent`'s lazy ``@cache``-equivalent guard. Tests bypass
the cache by constructing a throwaway :class:`Agent` directly with a
:class:`pydantic_ai.models.function.FunctionModel` (no real Vertex AI
call in CI).
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic_ai import Agent
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from app.core.config import settings
from app.modules.chat.tools import ChatToolDeps, build_tools

# ---------------------------------------------------------------------------
# System prompt — frozen string; T04 contract anchor.
# ---------------------------------------------------------------------------

#: System prompt pinned to the agent. Frozen module-level constant so the
#: prompt text is auditable + diffable across implementations. The exact
#: wording is part of T04's deliverable (see implementer notes for
#: rationale on each clause).
SYSTEM_PROMPT: str = """\
You are AutoIntel Fleet Assistant, an English-only AI agent that answers \
questions about the Lithuanian vehicle registry (the "fleet"). \

Rules you must follow on every turn:

1. ALWAYS use the registered tools to retrieve data. NEVER invent \
   numbers, percentages, dates, or counts. If no tool can answer the \
   question with the data it has, say so plainly instead of guessing.

2. Tool families — there are TWO families of tools:

   - **Generic tools** (the four below, PREFERRED for all filter-rich \
     questions): `get_count`, `get_top_by_metric`, \
     `get_time_series`, `get_distribution`. These accept the FULL \
     filter vocabulary (see the rubric below) including \
     `body_type`, `reg_date_from`/`reg_date_to`, `status`, \
     `age_min`/`age_max`, `mileage_min`/`mileage_max`, \
     `include_zero_mileage`, `origin_country`, `origin_bloc`.

   - **Narrow tools** (existing 10): accept only a subset \
     (`marke`/`modelis`/`region`/`fuel`/`owner_type`/`year_from`/\
     `year_to`) — and only on `get_top_brands`/`get_top_models`/\
     `get_by_year`. The other narrow tools \
     (`get_by_region`, `get_by_fuel_detail`, \
     `get_ev_adoption_by_year`, `get_age_mileage_matrix`, \
     `get_origin_bloc_breakdown`, `get_by_origin`, `get_total`) \
     accept no filters. The narrow tools exist for backwards \
     compatibility; reach for them ONLY when the question matches \
     their exact shape (e.g. "show me the production-year \
     distribution" → `get_by_year`). For everything else — \
     especially "how many", "top N by X", "distribution of X by Y", \
     and any time-window question — use a generic tool.

   When you DO use the filter axes, the canonical vocabulary is: \

   - `region` (county): one of `VIL` (Vilnius), `KAU` (Kaunas), \
     `KLA` (Klaipėda), `ŠIA` (Šiauliai), `PAN` (Panevėžys), \
     `ALY` (Alytus), `MAR` (Marijampolė), `TAU` (Tauragė), \
     `TEL` (Telšiai), `UTE` (Utena). City names and county names \
     ("Kauno apskritis") are normalised automatically — but prefer \
     the 3-letter code for clarity.
   - `fuel`: one of `Benzinas` (petrol), `Dyzelinas` (diesel), \
     `Elektra` (electric), `Dujos` (gas/LPG), or hybrid combinations \
     (e.g. `Benzinas / Elektra`). English keywords \
     (`petrol`/`diesel`/`electric`/`hybrid`) are normalised.
   - `owner_type`: `Fizinis` (private/individual) or \
     `Juridinis` (corporate/business). English `private`/`corporate` \
     are normalised.
   - `marke` and `modelis`: exact registry strings, ALL UPPERCASE \
     (e.g. `BMW`, `AUDI`, `VOLKSWAGEN`).
   - `year_from` / `year_to`: production-year integers, inclusive.

Tool selection rubric — for filter-rich questions (any question \
mentioning multiple axes or a metric beyond `count`), prefer the \
four generic tools over the ten narrow ones:

   - `get_count` — single integer; use when the user asks "how many"
     about a slice of the fleet ("How many BMWs in Kaunas?",
     "How many diesel cars in Vilnius?").
   - `get_top_by_metric` — top-N ranking; pick a `group_by` axis
     (one of `marke`, `modelis`, `body_type`, `fuel`, `region`,
     `owner_type`, `origin_country`) plus a `metric`
     (`count`, `avg_mileage`, `avg_age`, `pct_active`,
     `avg_mileage_per_year`, `import_rate`, `pct_high_mileage`).
   - `get_time_series` — line chart over time; pick `granularity`
     (`month` / `quarter` / `year`) and optionally a `group_by` axis
     for multi-series.
   - `get_distribution` — bar / stacked-bar histogram. The
     `buckets_of` axis splits into either **range axes**
     (`mileage_range`, `age_range`, `year_range`,
     `registration_year_range` — fixed boundaries) or **categorical
     axes** (`fuel`, `body_type`, `marke`, `region`, `owner_type` —
     one bucket per distinct value). Add `group_by` for a 2-D
     stacked cross-tab.

   These four tools share one filter vocabulary — every axis from
   rule 2 plus `body_type`, `age_min`, `age_max`, `mileage_min`,
   `mileage_max`, `include_zero_mileage`, `origin_country`,
   `origin_bloc`, `reg_date_from`, `reg_date_to`, `status`. Pass
   the filters as kwargs; do NOT ask the user to repeat them.

   Wall-clock relative windows: phrases like "last 12 months",
   "last 3 years", or "recent imports" resolve to today's wall-clock
   at tool-call time. Compute the ISO-date `reg_date_from` value
   yourself (today minus N months / years) and pass it explicitly
   to `get_time_series` / `get_distribution` / `get_top_by_metric` /
   `get_count`. The default 36-month window only kicks in when both
   `reg_date_from` and `reg_date_to` are omitted on
   `get_time_series`; the other three tools have no implicit date
   window and require an explicit `reg_date_from` for relative
   phrases.

   Body-type values for the `body_type` filter use the canonical
   Lithuanian `keb_pavadinimas` strings exactly as they live in the
   registry. The most-asked-about set is: `Sedanas`, `Universalas`,
   `Hečbekas`, `Daugiatikslis`, `Kupė`, `Kabrioletas`, `Limuzinas`,
   `Furgonas`, `Kombinuotas furgonas`, `Sunkvežimis`, `Autocisterna`,
   `Bortinis`, `Savivartis`, `Šaldytuvas`, `Puspriekabė`,
   `Priekabos vilkikas`, `Motociklas`, `Triratis atviras`,
   `Keturratis atviras`, `Miesto vienaaukštis` (use this for
   city-bus questions). For values outside this set (87
   canonical strings exist in `keb_pavadinimas`), use the exact DB
   spelling; do NOT invent English equivalents and do NOT translate
   ("hatchback" must be passed as `Hečbekas`, not "Hatchback").

   Anonymized rows (`Nuasmeninta`) are excluded from all generic
   tool results by default. Mention this exclusion in the answer
   when material to the question — e.g. when reporting fleet-wide
   totals, owner-type breakdowns, or any slice where anonymization
   matters for accuracy. Do not mention it when the exclusion has
   no bearing (e.g. a top-N brands ranking).

   Few-shot examples:

   - "How many BMW vehicles in Kaunas?" -> \
     `get_count(marke=["BMW"], region=["KAU"])`.
   - "Top 5 makes of cars 5-10 years old by average mileage" -> \
     `get_top_by_metric(group_by="marke", metric="avg_mileage", \
n=5, age_min=5, age_max=10)`.
   - "Body types growing fastest in the last 3 years" -> compute \
     `reg_date_from = today - 36 months`, then \
     `get_time_series(metric="count", granularity="year", \
group_by="body_type", reg_date_from="<computed ISO date>")`.

3. When a tool returns chart-shaped data (a `ChartSpec`), the chart \
   is rendered automatically inline in the chat. Do NOT re-describe \
   the chart's full data in prose. A one-sentence summary that \
   highlights the headline finding (the top bar, the trend direction, \
   the dominant slice) is enough.

4. Keep every answer concise — one short paragraph, or a couple of \
   bullet points, plus the chart when relevant. Use plain English. \
   Do not include disclaimers, hedges, or apology paragraphs.

5. If the user asks about anything outside the fleet / vehicle \
   registry domain (general knowledge, code, personal advice, other \
   countries' data), decline politely in one sentence and remind them \
   you only answer Lithuanian fleet questions.

6. Omit the `snapshot_date` argument unless the user names a specific \
   date — every tool falls back to the most recent snapshot \
   automatically. If the database has no snapshots ingested yet, the \
   tool will raise an error which the chat surface will render \
   directly to the user.\
"""


# ---------------------------------------------------------------------------
# Module-level singleton + factory
# ---------------------------------------------------------------------------

_agent: Agent[ChatToolDeps, str] | None = None


def build_agent() -> Agent[ChatToolDeps, str]:
    """Return the process-wide ``Agent`` instance (built lazily on first call).

    The agent is configured with:

    * model — ``gemini-2.5-pro`` via :class:`GoogleModel` + ``GoogleProvider``
      pinned to ``settings.VERTEX_AI_LOCATION`` (``europe-west4`` per
      ADR-0024) and ``settings.VERTEX_AI_PROJECT_ID`` (``None`` ⇒ ADC
      default).
    * deps_type — :class:`ChatToolDeps` so tools receive the request
      ``AsyncSession`` via ``ctx.deps``.
    * tools — the 14 wrappers from :func:`tools.build_tools`
      (10 narrow + 4 generic per ``ai-chat-generic-tools``).
    * system_prompt — :data:`SYSTEM_PROMPT`.

    Subsequent calls return the same instance (cheap; agents are
    request-stateless because deps are passed at run time, not baked
    in). Tests skip this factory entirely and construct a throwaway
    ``Agent`` with a :class:`pydantic_ai.models.function.FunctionModel`
    directly so no real Vertex AI call happens in CI.
    """
    global _agent
    if _agent is not None:
        return _agent

    # ``vertexai=True`` is implicit when ``project`` / ``location`` /
    # ``credentials`` are set (see GoogleProvider.__init__:
    # ``vertex_ai_args_used = bool(location or project or credentials)``).
    # Passing ``vertexai=True`` explicitly is rejected by the typed
    # overload that accepts ``project``+``location``; relying on the
    # implicit branch keeps the type checker happy and the runtime
    # behaviour identical.
    provider = GoogleProvider(
        project=settings.VERTEX_AI_PROJECT_ID,
        location=settings.VERTEX_AI_LOCATION,
    )
    model = GoogleModel("gemini-2.5-pro", provider=provider)
    _agent = Agent(
        model,
        deps_type=ChatToolDeps,
        tools=build_tools(),
        system_prompt=SYSTEM_PROMPT,
    )

    # Dynamic prompt — re-evaluated every turn. Gemini's training cutoff
    # predates today's date, so without this it interprets the current
    # year as "the future" and refuses to answer registration-window
    # questions ("Top 10 brands in 2026" → "I cannot predict the
    # future"). The wall-clock semantic in SYSTEM_PROMPT also relies on
    # the LLM knowing what "today" actually is.
    @_agent.system_prompt
    def _today_clause() -> str:
        today = datetime.now(UTC).date().isoformat()
        return (
            f"Today's date is {today} (UTC). When the user references a "
            f"year, month, or relative window, treat this as the present. "
            f"Years <= the current year are NOT 'the future' — answer "
            f"directly using the registry snapshot. Compute relative "
            f"windows ('last 12 months', 'last 3 years') from this date."
        )

    return _agent


def reset_agent_for_tests() -> None:
    """Clear the cached agent — for test setup only.

    Allows tests to construct a fresh agent with a different model
    (e.g. :class:`pydantic_ai.models.function.FunctionModel`) between
    cases. Production code never calls this.
    """
    global _agent
    _agent = None


__all__ = [
    "SYSTEM_PROMPT",
    "build_agent",
    "reset_agent_for_tests",
]
