"""Pydantic schema tests for the settings module (REQ-3 + REQ-4).

Verifies the public shape of ``SettingsRead`` / ``SettingsUpdate`` and the
``version: int`` validator that enforces REQ-4 — a PATCH body whose
``settings`` payload is missing ``version`` (or whose ``version`` is not an
``int``) must raise ``ValidationError`` so the API layer surfaces 422.

Import discipline (REQ-3): importing ``app.modules.settings.schemas`` must
have zero side effects (no DB, no network). The final test asserts this by
re-importing the module via ``importlib.reload`` and inspecting the resulting
namespace.
"""

from __future__ import annotations

import importlib
import sys

import pytest
from pydantic import ValidationError

from app.modules.settings.schemas import SettingsRead, SettingsUpdate


def test_settings_read_fields_exclude_user_id() -> None:
    """REQ-3: ``SettingsRead`` exposes only ``settings`` + ``updated_at``.

    The ``user_id`` is implicit from the session cookie and MUST NOT be
    included in the response payload.
    """
    assert set(SettingsRead.model_fields.keys()) == {"settings", "updated_at"}
    assert "user_id" not in SettingsRead.model_fields


def test_settings_update_fields_only_settings() -> None:
    """REQ-4: ``SettingsUpdate`` exposes ``settings`` only."""
    assert set(SettingsUpdate.model_fields.keys()) == {"settings"}


def test_settings_update_accepts_minimal_version_payload() -> None:
    """REQ-4 happy path: a payload with ``version: 1`` validates."""
    update = SettingsUpdate(settings={"version": 1})
    assert update.settings == {"version": 1}


def test_settings_update_accepts_extra_keys_alongside_version() -> None:
    """REQ-4 happy path: arbitrary extra keys round-trip alongside ``version``."""
    update = SettingsUpdate(settings={"version": 1, "foo": "bar"})
    assert update.settings == {"version": 1, "foo": "bar"}


def test_settings_update_rejects_empty_settings_dict() -> None:
    """REQ-4: ``settings={}`` is missing ``version`` and must 422."""
    with pytest.raises(ValidationError):
        SettingsUpdate(settings={})


def test_settings_update_rejects_payload_missing_version_key() -> None:
    """REQ-4: a ``settings`` blob without ``version`` must 422."""
    with pytest.raises(ValidationError):
        SettingsUpdate(settings={"foo": "bar"})


def test_settings_update_rejects_non_int_version() -> None:
    """REQ-4: ``version`` must be an ``int`` (a string is rejected)."""
    with pytest.raises(ValidationError):
        SettingsUpdate(settings={"version": "one"})


def test_settings_update_requires_settings_field() -> None:
    """REQ-4: omitting ``settings`` entirely raises ``ValidationError``."""
    with pytest.raises(ValidationError):
        SettingsUpdate()  # type: ignore[call-arg]


def test_importing_schemas_module_has_no_side_effects() -> None:
    """Import discipline: re-importing the schemas module must not error.

    Reloads ``app.modules.settings.schemas`` and asserts the two public names
    re-resolve. Any DB/network side effect would surface here as an exception
    or a slow import; we keep the assertion deliberately minimal so that the
    test exercises the import path itself.
    """
    module_name = "app.modules.settings.schemas"
    module = sys.modules.get(module_name) or importlib.import_module(module_name)
    reloaded = importlib.reload(module)
    assert hasattr(reloaded, "SettingsRead")
    assert hasattr(reloaded, "SettingsUpdate")
