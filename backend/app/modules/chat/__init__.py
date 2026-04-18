"""AI fleet-chat bounded context (ai-fleet-chat T01).

Houses the ``POST /api/v1/chat`` endpoint, the Pydantic AI agent factory,
the bounded tool surface that wraps ``app.modules.vehicles.{services,
stats,regional}`` helpers, and the NDJSON frame schemas.

ADR-0024 locks the stack: Pydantic AI + Vertex AI Gemini Pro
(``europe-west4``), bounded tools (no SQL escape hatch), NDJSON over
``POST``, ADC-only auth, client-owned ``message_history``.
"""
