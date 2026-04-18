"""Bounded Pydantic AI tool surface (ai-fleet-chat T03).

Populated by T03 with 10 ``@agent.tool`` callables wrapping the existing
``app.modules.vehicles.{services,stats,regional}`` helpers per the
catalog in ``docs/specs/ai-fleet-chat/design.md``. T01 leaves this
module empty — the placeholder route does not call any tool.
"""
