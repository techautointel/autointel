"""Unit tests for `app.core.observability`.

T02 scope: REQ-1 skeleton — env-gated Sentry init only.
T03 scope: REQ-3 kwargs (send_default_pii=False, sampling, environment,
release from GIT_SHA) + source-grep PII guard.
T04 scope: REQ-2 + REQ-4 Logfire init + PII scrubbing.
T05 scope: REQ-6 graceful failure + stdlib WARNING.
T07 scope: REQ-7 worker hook contract (importability + idempotency).
T08 scope: cross-REQ matrix + cold-start budget regression guard. See the
``app.core.observability`` module docstring for the REQ-N → test name mapping
table (updated in T08).
"""

from __future__ import annotations

import importlib
import logging
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest


def _import_observability():
    """Fresh import helper — relies on the `reset_observability_module` fixture."""
    return importlib.import_module("app.core.observability")


@pytest.mark.usefixtures("reset_observability_module")
def test_init_observability_noop_when_sentry_dsn_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-1: with SENTRY_DSN unset, sentry_sdk.init must NOT be called."""
    monkeypatch.delenv("SENTRY_DSN", raising=False)

    observability = _import_observability()
    init_mock = MagicMock()
    monkeypatch.setattr(observability.sentry_sdk, "init", init_mock)

    observability.init_observability()

    assert init_mock.call_count == 0


@pytest.mark.usefixtures("reset_observability_module")
def test_init_observability_calls_sentry_init_when_dsn_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-1: with SENTRY_DSN set, sentry_sdk.init must be called exactly once."""
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.sentry.io/0")

    observability = _import_observability()
    init_mock = MagicMock()
    monkeypatch.setattr(observability.sentry_sdk, "init", init_mock)

    observability.init_observability()

    assert init_mock.call_count == 1


# ---------------------------------------------------------------------------
# T03 — REQ-3 Sentry kwargs + PII source-grep guard
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("reset_observability_module")
def test_sentry_init_kwargs_match_spec(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-3: captured sentry_sdk.init kwargs match the spec-mandated values."""
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.sentry.io/0")
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.delenv("GIT_SHA", raising=False)

    observability = _import_observability()
    init_mock = MagicMock()
    monkeypatch.setattr(observability.sentry_sdk, "init", init_mock)

    observability.init_observability()

    assert init_mock.call_count == 1
    kwargs = init_mock.call_args.kwargs
    assert kwargs["send_default_pii"] is False
    assert kwargs["traces_sample_rate"] == 0.1
    assert kwargs["profiles_sample_rate"] == 0.1
    assert kwargs["environment"] == "local"


@pytest.mark.usefixtures("reset_observability_module")
def test_sentry_release_from_git_sha_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-3: release kwarg is sourced from the GIT_SHA env var when present."""
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.sentry.io/0")
    monkeypatch.setenv("GIT_SHA", "abc1234")

    observability = _import_observability()
    init_mock = MagicMock()
    monkeypatch.setattr(observability.sentry_sdk, "init", init_mock)

    observability.init_observability()

    assert init_mock.call_args.kwargs["release"] == "abc1234"


@pytest.mark.usefixtures("reset_observability_module")
def test_sentry_release_falls_back_to_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-3: release kwarg falls back to the literal "unknown" when GIT_SHA unset."""
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.sentry.io/0")
    monkeypatch.delenv("GIT_SHA", raising=False)

    observability = _import_observability()
    init_mock = MagicMock()
    monkeypatch.setattr(observability.sentry_sdk, "init", init_mock)

    observability.init_observability()

    assert init_mock.call_args.kwargs["release"] == "unknown"


def test_observability_source_never_enables_default_pii() -> None:
    """REQ-3 guard: the observability source must never contain send_default_pii=True.

    This is a load-bearing regression guard: the vehicle registry dataset
    contains anonymized owner attributes that must never be forwarded to Sentry.
    If a future maintainer flips the flag, this test fails CI immediately.
    """
    source = (
        Path(__file__).resolve().parents[2] / "app" / "core" / "observability.py"
    ).read_text()
    assert "send_default_pii=True" not in source


# ---------------------------------------------------------------------------
# T04 — REQ-2 + REQ-4 Logfire init + PII scrubbing
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("reset_observability_module")
def test_logfire_noop_when_token_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-2: with LOGFIRE_TOKEN unset, logfire.configure must NOT be called."""
    monkeypatch.delenv("LOGFIRE_TOKEN", raising=False)
    monkeypatch.delenv("SENTRY_DSN", raising=False)

    observability = _import_observability()
    configure_mock = MagicMock()
    monkeypatch.setattr(observability.logfire, "configure", configure_mock)

    observability.init_observability()

    assert configure_mock.call_count == 0


@pytest.mark.usefixtures("reset_observability_module")
def test_logfire_configure_called_when_token_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-2 + REQ-4: token set → configure called once with environment + scrubbing."""
    monkeypatch.setenv("LOGFIRE_TOKEN", "lf_abc123")
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.delenv("SENTRY_DSN", raising=False)

    observability = _import_observability()
    configure_mock = MagicMock()
    monkeypatch.setattr(observability.logfire, "configure", configure_mock)

    observability.init_observability()

    assert configure_mock.call_count == 1
    kwargs = configure_mock.call_args.kwargs
    assert kwargs["environment"] == "local"
    scrubbing = kwargs["scrubbing"]
    patterns = list(scrubbing.extra_patterns or [])
    for expected in ("password", "token", "cookie", "authorization", "email", "session"):
        assert expected in patterns, f"missing PII scrub pattern: {expected}"


@pytest.mark.usefixtures("reset_observability_module")
def test_logfire_traces_sample_rate_defaults_to_0_1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-4: default Logfire head sampling rate is 0.1.

    API drift: logfire>=3 replaced the deprecated `traces_sample_rate` kwarg
    with `sampling=SamplingOptions(head=...)`. See notes.md Logfire API drift
    findings section. The assertion inspects the captured SamplingOptions.
    """
    monkeypatch.setenv("LOGFIRE_TOKEN", "lf_abc123")
    monkeypatch.delenv("LOGFIRE_TRACES_SAMPLE_RATE", raising=False)
    monkeypatch.delenv("SENTRY_DSN", raising=False)

    observability = _import_observability()
    configure_mock = MagicMock()
    monkeypatch.setattr(observability.logfire, "configure", configure_mock)

    observability.init_observability()

    kwargs = configure_mock.call_args.kwargs
    assert kwargs["sampling"].head == 0.1


@pytest.mark.usefixtures("reset_observability_module")
def test_logfire_traces_sample_rate_overridable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-4: LOGFIRE_TRACES_SAMPLE_RATE env var overrides the default rate."""
    monkeypatch.setenv("LOGFIRE_TOKEN", "lf_abc123")
    monkeypatch.setenv("LOGFIRE_TRACES_SAMPLE_RATE", "0.25")
    monkeypatch.delenv("SENTRY_DSN", raising=False)

    observability = _import_observability()
    configure_mock = MagicMock()
    monkeypatch.setattr(observability.logfire, "configure", configure_mock)

    observability.init_observability()

    kwargs = configure_mock.call_args.kwargs
    assert kwargs["sampling"].head == 0.25


@pytest.mark.usefixtures("reset_observability_module")
def test_pii_scrub_patterns_logfire_module_constant_single_source() -> None:
    """REQ-4: PII_SCRUB_PATTERNS is the single source of truth for Logfire scrubbing."""
    observability = _import_observability()

    patterns = list(observability.PII_SCRUB_PATTERNS)
    expected = ["password", "token", "cookie", "authorization", "email", "session"]
    assert patterns == expected
    # Each pattern appears exactly once.
    for p in expected:
        assert patterns.count(p) == 1


# ---------------------------------------------------------------------------
# T05 — REQ-6 Graceful failure + stdlib warning
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("reset_observability_module")
def test_sentry_init_failure_logs_warning_and_continues(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-6: sentry_sdk.init raising must be swallowed with a stdlib WARNING record.

    The app must still boot when Sentry misbehaves (malformed DSN, network
    hiccup during integration init, etc.). The warning record must mention
    the SDK name and the exception class so operators can triage.
    """
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.sentry.io/0")
    monkeypatch.delenv("LOGFIRE_TOKEN", raising=False)

    observability = _import_observability()
    monkeypatch.setattr(
        observability.sentry_sdk,
        "init",
        MagicMock(side_effect=RuntimeError("boom")),
    )

    with caplog.at_level(logging.WARNING, logger="app.core.observability"):
        observability.init_observability()  # must NOT raise

    matching = [
        r
        for r in caplog.records
        if "sentry" in r.getMessage().lower() and "RuntimeError" in r.getMessage()
    ]
    assert len(matching) == 1, (
        f"expected exactly one WARNING mentioning 'sentry' and 'RuntimeError', "
        f"got {[r.getMessage() for r in caplog.records]}"
    )


@pytest.mark.usefixtures("reset_observability_module")
def test_logfire_configure_failure_logs_warning_and_continues(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """REQ-6: logfire.configure raising must be swallowed with a stdlib WARNING record."""
    monkeypatch.setenv("LOGFIRE_TOKEN", "lf_abc123")
    monkeypatch.delenv("SENTRY_DSN", raising=False)

    observability = _import_observability()
    monkeypatch.setattr(
        observability.logfire,
        "configure",
        MagicMock(side_effect=RuntimeError("boom")),
    )

    with caplog.at_level(logging.WARNING, logger="app.core.observability"):
        observability.init_observability()  # must NOT raise

    matching = [
        r
        for r in caplog.records
        if "logfire" in r.getMessage().lower() and "RuntimeError" in r.getMessage()
    ]
    assert len(matching) == 1, (
        f"expected exactly one WARNING mentioning 'logfire' and 'RuntimeError', "
        f"got {[r.getMessage() for r in caplog.records]}"
    )


# ---------------------------------------------------------------------------
# T07 — REQ-7 Worker hook contract + importability assertion
# ---------------------------------------------------------------------------


def test_worker_hook_init_observability_importable_and_callable() -> None:
    """REQ-7: `init_observability` must be importable and callable with no args.

    The Celery worker entry point (owned by `celery-setup`) imports this symbol
    from `app.core.observability` and invokes it with no arguments during
    worker bootstrap. This test freezes the contract:

    - the symbol resolves by its public name
    - it is `callable()`
    - its signature has zero required positional / keyword parameters
    - it returns `None` (no worker-specific return value to thread)
    """
    import inspect

    from app.core.observability import init_observability

    assert callable(init_observability)

    sig = inspect.signature(init_observability)
    required = [
        p
        for p in sig.parameters.values()
        if p.default is inspect.Parameter.empty
        and p.kind
        not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
    ]
    assert required == [], (
        f"init_observability must take zero required args; got {required}"
    )

    # Calling with no env vars set is the local-dev no-op path; must return None.
    # We don't monkeypatch env here — the function must be safe to call unguarded.
    result = init_observability()
    assert result is None


@pytest.mark.usefixtures("reset_observability_module")
def test_worker_hook_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-7: calling `init_observability` twice must not raise and must leave
    state consistent.

    Idempotency semantics chosen: each call re-reads settings and re-invokes
    the underlying SDK inits (documented in the module docstring). That means
    `sentry_sdk.init` is expected to be called exactly twice across two
    `init_observability()` invocations when the DSN is set. The assertion is
    deliberately tolerant — "no raise AND state consistent" — so a future
    implementation that adds a `_once` guard (call_count == 1) is also
    accepted, per the task description.
    """
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.sentry.io/0")
    monkeypatch.delenv("LOGFIRE_TOKEN", raising=False)

    observability = _import_observability()
    init_mock = MagicMock()
    monkeypatch.setattr(observability.sentry_sdk, "init", init_mock)

    # Two back-to-back calls — neither must raise.
    observability.init_observability()
    observability.init_observability()

    # Idempotency allowed either way: exactly once OR exactly twice.
    assert init_mock.call_count in (1, 2), (
        f"expected sentry_sdk.init to be called 1 or 2 times across two "
        f"init_observability() calls; got {init_mock.call_count}"
    )

    # State must be consistent with the last call: DSN set → configured.
    status = observability.get_observability_status()
    assert status["sentry"]["dsn"] == "configured"
    assert status["sentry"]["initialized"] is True
    assert status["logfire"]["token"] == "unconfigured"
    assert status["logfire"]["initialized"] is False


# ---------------------------------------------------------------------------
# T08 — cold-start budget regression guard
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("reset_observability_module")
def test_cold_start_noop_under_50ms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T08: the local-dev no-op path must complete in <50ms.

    Cold-start guard for the Cloud Run SLO promised in spec Constraints
    (<500ms init overhead). The no-op path — no ``SENTRY_DSN``, no
    ``LOGFIRE_TOKEN`` — should complete in microseconds in practice; 50ms is
    a generous local-dev budget with plenty of headroom for CI jitter. Not
    a tight SLA, just a regression guard that fires if some future change
    accidentally introduces heavy work (e.g. network probes, disk reads)
    onto the no-op branch.
    """
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.delenv("LOGFIRE_TOKEN", raising=False)

    observability = _import_observability()
    # Patch both SDK entry points so an accidental call is visible in the
    # timing (and so the test stays network-free in CI).
    monkeypatch.setattr(observability.sentry_sdk, "init", MagicMock())
    monkeypatch.setattr(observability.logfire, "configure", MagicMock())

    start = time.perf_counter()
    observability.init_observability()
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    assert elapsed_ms < 50.0, (
        f"init_observability() no-op path took {elapsed_ms:.2f}ms; "
        f"expected <50ms (cold-start regression guard for Cloud Run SLO)"
    )
