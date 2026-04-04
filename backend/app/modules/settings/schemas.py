"""Settings bounded-context Pydantic schemas (REQ-3 + REQ-4).

Public read/update schemas for the per-user settings blob:

- ``SettingsRead`` is the GET / PATCH response shape — ``{ settings, updated_at }``.
  ``user_id`` is deliberately omitted (REQ-3): it is implicit from the session
  cookie, so leaking it on every response would be redundant.
- ``SettingsUpdate`` is the PATCH request body — ``{ settings: {...} }``. A
  ``field_validator("settings")`` enforces the contract that the blob always
  carries a top-level ``version: int`` field (REQ-4); a missing or non-int
  ``version`` raises ``ValueError`` so FastAPI surfaces HTTP 422.

Import discipline: this module MUST NOT import ``app.core.db`` or touch DB /
network — it stays pure-Pydantic so it remains importable in any context
(e.g. OpenAPI generation, type-only callers). Mirrors the discipline applied
in ``app.modules.auth.schemas``.
"""

from __future__ import annotations

from datetime import (
    datetime,  # noqa: TC003 — runtime-resolved via pydantic field annotation
)
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


def _validate_version_field(value: dict[str, Any]) -> dict[str, Any]:
    """Enforce REQ-4: the ``settings`` blob must carry ``version: int``.

    Raises ``ValueError`` (which Pydantic surfaces as a ``ValidationError``,
    and FastAPI surfaces as HTTP 422) when ``version`` is missing or is not
    an ``int``. Booleans are explicitly rejected even though ``bool`` is a
    subclass of ``int`` in Python — settings versions are integer-typed by
    spec, not truthy flags.
    """
    if "version" not in value:
        raise ValueError("settings.version is required")
    version = value["version"]
    if isinstance(version, bool) or not isinstance(version, int):
        raise ValueError("settings.version must be an int")
    return value


class SettingsRead(BaseModel):
    """Response payload for ``GET`` / ``PATCH`` ``/api/v1/settings/me`` (REQ-3).

    ``user_id`` is omitted by design — the session cookie identifies the
    caller, and echoing the id would be redundant. ``updated_at`` is
    serialized as ISO-8601 by Pydantic's default ``datetime`` encoder.
    """

    model_config = ConfigDict(from_attributes=True)

    settings: dict[str, Any]
    updated_at: datetime


class SettingsUpdate(BaseModel):
    """Request payload for ``PATCH /api/v1/settings/me`` (REQ-4).

    The ``settings`` field is required (omitting it raises ``ValidationError``)
    and is full-replace at v1 (no deep-merge). The ``version: int`` invariant
    is enforced by ``_validate_version_field``.
    """

    settings: dict[str, Any]

    @field_validator("settings")
    @classmethod
    def _settings_must_carry_version(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_version_field(value)


__all__ = ["SettingsRead", "SettingsUpdate"]
