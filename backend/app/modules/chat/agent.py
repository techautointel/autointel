"""Pydantic AI ``Agent`` factory for the AI fleet-chat bounded context.

Populated by T04 (ai-fleet-chat). T04 will:

- Build an ``Agent`` configured with the Vertex AI Gemini 2.5 Pro adapter
  pinned to ``settings.VERTEX_AI_LOCATION`` (``europe-west4`` per
  ADR-0024).
- Register the 10 bounded tools from ``tools.py``.
- Set the system prompt that instructs the model to call tools rather
  than fabricate numbers and decline off-topic prompts politely
  (REQ-2 acceptance).

T01 leaves this module empty — the placeholder route does not call an
agent. The Vertex AI region + project id come from the new
``VERTEX_AI_LOCATION`` / ``VERTEX_AI_PROJECT_ID`` settings added in T01.
"""
