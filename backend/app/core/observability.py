"""Observability wiring — Sentry + Logfire bootstrap.

T02 scope: REQ-1 skeleton — env-gated Sentry init.
T03 scope: REQ-3 Sentry kwargs (send_default_pii=False, traces_sample_rate=0.1,
profiles_sample_rate=0.1, environment, release) + integration registration
(FastAPI, SQLAlchemy, Celery, Redis). Integrations that cannot load (e.g. no
Celery installed in an API-only process) are skipped defensively so a missing
optional dep never blocks the other integrations.
T04 scope: REQ-2 + REQ-4 — env-gated ``logfire.configure(...)`` with
environment, head sampling, and PII scrubbing (``ScrubbingOptions(extra_patterns=...)``).
API drift: the pre-0.30 ``traces_sample_rate`` kwarg was removed in the
``logfire>=3`` line; head sampling is now configured via
``sampling=SamplingOptions(head=<float>)``. See
``docs/specs/observability-wiring/notes.md`` "Logfire API drift findings"
section for the recorded deviation and the adjusted call site.
T05 scope: REQ-6 graceful failure — each SDK init is wrapped in
``try/except Exception`` and a stdlib ``logger.warning`` is emitted with the
SDK name and exception class. Neither SDK can take down application boot:
malformed DSN, network outage during ``logfire.configure``, or any other
init-time exception is swallowed and surfaced through the stdlib logger.
T06 scope: REQ-5 status helper — ``get_observability_status()`` exposes a
secret-free snapshot of the init state. Env lookups are now sourced through
``core.config.Settings`` (``SENTRY_DSN``, ``LOGFIRE_TOKEN``,
``LOGFIRE_TRACES_SAMPLE_RATE``, ``GIT_SHA``, ``ENVIRONMENT``) so settings is
the single source of truth for observability config. ``_state`` is populated
during init and reflects ``initialized=False`` whenever an SDK init fails.

T07 scope: REQ-7 worker hook contract — ``init_observability`` is the stable,
zero-arg entry point the Celery worker (owned by ``celery-setup``) calls
during bootstrap. The symbol name, signature (no required args), and
``None`` return value are part of the public contract; ``celery-setup``
pastes the snippet from ``docs/specs/observability-wiring/notes.md``
("Celery worker hook" section) into the worker entrypoint module.

Idempotency semantics (finalised by T07): calling ``init_observability``
multiple times is safe and **re-invokes** the underlying SDKs each time.
Each call re-reads ``settings`` (so env changes between calls are picked
up) and re-invokes ``sentry_sdk.init`` / ``logfire.configure`` whenever
their respective credentials are set. No ``_once`` guard is used — repeat
calls are cheap (the SDKs internally short-circuit re-init) and letting
them run keeps test ergonomics simple. Neither SDK raises on repeat init
in practice; the REQ-6 try/except still guards against a surprise failure.

T08 — Cross-REQ coverage map (spec REQ-N → pytest test name):

===== ==============================================================================
REQ-N Test name(s)
===== ==============================================================================
REQ-1 ``test_init_observability_noop_when_sentry_dsn_absent``
      ``test_init_observability_calls_sentry_init_when_dsn_set``
      ``test_full_req_matrix_local_dev_noop``
      ``test_full_req_matrix_fully_configured``
REQ-2 ``test_logfire_noop_when_token_absent``
      ``test_logfire_configure_called_when_token_set``
      ``test_full_req_matrix_local_dev_noop``
      ``test_full_req_matrix_fully_configured``
REQ-3 ``test_sentry_init_kwargs_match_spec``
      ``test_sentry_release_from_git_sha_env_var``
      ``test_sentry_release_falls_back_to_unknown``
      ``test_observability_source_never_enables_default_pii``
      ``test_full_req_matrix_fully_configured``
REQ-4 ``test_logfire_configure_called_when_token_set``
      ``test_logfire_traces_sample_rate_defaults_to_0_1``
      ``test_logfire_traces_sample_rate_overridable``
      ``test_pii_scrub_patterns_logfire_module_constant_single_source``
      ``test_full_req_matrix_fully_configured``
REQ-5 ``test_observability_status_shape_and_no_secret_leak`` (tests/api/)
      ``test_observability_status_unconfigured_branch`` (tests/api/)
      ``test_full_req_matrix_local_dev_noop``
      ``test_full_req_matrix_fully_configured``
REQ-6 ``test_sentry_init_failure_logs_warning_and_continues``
      ``test_logfire_configure_failure_logs_warning_and_continues``
      ``test_full_req_matrix_local_dev_noop`` (no-raise under no-op path)
REQ-7 ``test_worker_hook_init_observability_importable_and_callable``
      ``test_worker_hook_idempotent``
===== ==============================================================================

Additional non-REQ regression guard:
- ``test_cold_start_noop_under_50ms`` — cold-start budget regression guard for
  the local-dev no-op path; protects the Cloud Run cold-start SLO promised in
  spec Constraints (<500ms init) by asserting the no-op path completes in <50ms.
"""

from __future__ import annotations

import contextlib
import logging
from typing import Any

import logfire
import sentry_sdk

from app.core import config as _config_module

logger = logging.getLogger(__name__)


def _current_settings() -> _config_module.Settings:
    """Return a fresh ``Settings`` snapshot reflecting the live environment.

    ``app.core.config.settings`` is a process-lifetime singleton created at
    import time; once built, it never re-reads env vars. ``init_observability``
    is called both at import time (where the singleton is the right answer)
    and from test code that flips ``SENTRY_DSN`` / ``LOGFIRE_TOKEN`` via
    ``monkeypatch.setenv`` between cases. Building a fresh ``Settings()``
    (with the secret-resolution cache cleared) ensures the live env is the
    single source of truth on every call, so settings — not ``os.environ`` —
    remains the only read site while preserving test ergonomics.
    """
    _config_module._resolve_all_secrets.cache_clear()
    return _config_module.Settings()  # type: ignore[call-arg]


#: Single source of truth for the attribute-key patterns Logfire scrubs from
#: span + log payloads. Ordering matches spec REQ-4 acceptance ordering; tests
#: rely on this exact sequence (and the uniqueness of each entry).
PII_SCRUB_PATTERNS: tuple[str, ...] = (
    "password",
    "token",
    "cookie",
    "authorization",
    "email",
    "session",
)

#: In-memory snapshot of the most recent ``init_observability`` outcome.
#: Secret-bearing fields are reduced to the literal tokens ``"configured"`` /
#: ``"unconfigured"`` so ``get_observability_status`` can never echo the raw
#: DSN or token value (REQ-5).
_state: dict[str, dict[str, Any]] = {
    "sentry": {
        "initialized": False,
        "environment": "",
        "release": None,
        "dsn": "unconfigured",
    },
    "logfire": {
        "initialized": False,
        "environment": "",
        "token": "unconfigured",
    },
}


def _load_sentry_integrations() -> list[Any]:
    """Import the four spec-mandated Sentry integrations defensively.

    REQ-1 mandates FastAPI, SQLAlchemy, Celery, Redis integrations. Missing
    optional deps (e.g. Celery is not installed in an API-only Cloud Run
    image) must not raise — sentry-sdk raises ``DidNotEnable`` at import time
    in that case, and we skip the integration silently. T05 will promote this
    to a stdlib ``logger.warning`` once the logger scaffold lands.
    """
    integrations: list[Any] = []
    # Each import is isolated so one missing dep doesn't skip the rest.
    # ``contextlib.suppress`` communicates the intentional swallow clearly
    # to ruff (vs. bare ``try/except: pass`` which trips S110).
    with contextlib.suppress(Exception):  # pragma: no cover - trivial import branch
        from sentry_sdk.integrations.fastapi import FastApiIntegration

        integrations.append(FastApiIntegration())
    with contextlib.suppress(Exception):  # pragma: no cover - trivial import branch
        from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration

        integrations.append(SqlalchemyIntegration())
    with contextlib.suppress(Exception):  # pragma: no cover - trivial import branch
        from sentry_sdk.integrations.celery import CeleryIntegration

        integrations.append(CeleryIntegration())
    with contextlib.suppress(Exception):  # pragma: no cover - trivial import branch
        from sentry_sdk.integrations.redis import RedisIntegration

        integrations.append(RedisIntegration())
    return integrations


def init_observability() -> None:
    """Initialize Sentry + Logfire based on ``settings``.

    Sentry is initialized iff ``settings.SENTRY_DSN`` is non-empty; Logfire
    iff ``settings.LOGFIRE_TOKEN`` is non-empty. Both SDKs share the same
    ``settings.ENVIRONMENT`` value. ``settings.GIT_SHA`` becomes Sentry's
    ``release`` (falls back to ``"unknown"`` when unset);
    ``settings.LOGFIRE_TRACES_SAMPLE_RATE`` overrides the 0.1 default head
    sampling rate for Logfire.

    REQ-3 kwargs are always applied when the DSN is present:

    - ``send_default_pii=False`` — load-bearing; the vehicle registry contains
      anonymized owner attributes that must not be forwarded to Sentry.
    - ``traces_sample_rate=0.1`` / ``profiles_sample_rate=0.1`` — 10 % sampling
      per the ADR-0011 cost ceiling.
    - ``environment`` — sourced from ``settings.ENVIRONMENT``.
    - ``release`` — sourced from ``settings.GIT_SHA`` (the Cloud Run deploy
      sets this from the image label); falls back to ``"unknown"`` when unset.

    No-ops silently when the respective credential is absent — the default
    local-dev posture. REQ-6: each SDK init is wrapped in
    ``try/except Exception`` so a misbehaving SDK cannot take down app boot;
    the failure path emits a stdlib WARNING and flips the ``_state`` entry
    back to ``initialized=False``.
    """
    settings = _current_settings()
    environment = settings.ENVIRONMENT or "local"
    release = (settings.GIT_SHA or "").strip() or "unknown"

    dsn_raw = settings.SENTRY_DSN
    dsn = str(dsn_raw).strip() if dsn_raw else ""

    if dsn:
        _state["sentry"]["environment"] = environment
        _state["sentry"]["release"] = release
        _state["sentry"]["dsn"] = "configured"
        # REQ-6: a misbehaving sentry_sdk.init (malformed DSN, broken
        # integration auto-patch, etc.) must never abort app boot. Swallow any
        # exception and log a stdlib WARNING naming the SDK and exception class.
        try:
            sentry_sdk.init(
                dsn=dsn,
                send_default_pii=False,
                traces_sample_rate=0.1,
                profiles_sample_rate=0.1,
                environment=environment,
                release=release,
                integrations=_load_sentry_integrations(),
            )
            _state["sentry"]["initialized"] = True
        except Exception as exc:
            _state["sentry"]["initialized"] = False
            logger.warning(
                "sentry init failed: %s: %s",
                exc.__class__.__name__,
                exc,
            )
    else:
        _state["sentry"]["environment"] = environment
        _state["sentry"]["release"] = release
        _state["sentry"]["dsn"] = "unconfigured"
        _state["sentry"]["initialized"] = False

    _init_logfire(environment=environment, settings=settings)


def _init_logfire(*, environment: str, settings: _config_module.Settings) -> None:
    """Initialize Logfire if and only if ``settings.LOGFIRE_TOKEN`` is set.

    Applies the REQ-4 configuration:

    - ``environment`` — forwarded from ``init_observability`` (the same env
      lookup used for Sentry).
    - Head sampling rate — default ``0.1``; overridable via
      ``settings.LOGFIRE_TRACES_SAMPLE_RATE``. Configured through
      ``sampling=SamplingOptions(head=<rate>)`` because the legacy
      ``traces_sample_rate`` top-level kwarg was removed in logfire>=3 — see
      the module docstring and the notes.md API drift section.
    - PII scrubbing — ``scrubbing=ScrubbingOptions(extra_patterns=PII_SCRUB_PATTERNS)``
      so attribute keys matching any of the six spec-mandated patterns are
      redacted before shipping to the Logfire SaaS.
    """
    token = (settings.LOGFIRE_TOKEN or "").strip()
    if not token:
        _state["logfire"]["environment"] = environment
        _state["logfire"]["token"] = "unconfigured"  # noqa: S105 — status literal, not a secret
        _state["logfire"]["initialized"] = False
        return

    head_rate = settings.LOGFIRE_TRACES_SAMPLE_RATE

    _state["logfire"]["environment"] = environment
    _state["logfire"]["token"] = "configured"  # noqa: S105 — status literal, not a secret
    # REQ-6: a misbehaving logfire.configure (network outage, SaaS 5xx,
    # misconfigured ScrubbingOptions, etc.) must never abort app boot. Swallow
    # any exception and log a stdlib WARNING naming the SDK and exception class.
    try:
        logfire.configure(
            token=token,
            environment=environment,
            sampling=logfire.SamplingOptions(head=head_rate),
            scrubbing=logfire.ScrubbingOptions(extra_patterns=list(PII_SCRUB_PATTERNS)),
        )
        _state["logfire"]["initialized"] = True
    except Exception as exc:
        _state["logfire"]["initialized"] = False
        logger.warning(
            "logfire init failed: %s: %s",
            exc.__class__.__name__,
            exc,
        )


def get_observability_status() -> dict[str, dict[str, Any]]:
    """Return a secret-free snapshot of the most recent init state.

    The returned dict matches the ``ObservabilityStatus`` Pydantic model in
    ``app.api.routes.observability``. Secret-bearing fields (``dsn`` /
    ``token``) are reduced to the literal tokens ``"configured"`` /
    ``"unconfigured"``; the raw DSN / token value is never stored on
    ``_state`` and therefore cannot leak through this helper. REQ-5.
    """
    return {
        "sentry": {
            "initialized": bool(_state["sentry"]["initialized"]),
            "environment": str(_state["sentry"]["environment"]),
            "release": _state["sentry"]["release"],
            "dsn": str(_state["sentry"]["dsn"]),
        },
        "logfire": {
            "initialized": bool(_state["logfire"]["initialized"]),
            "environment": str(_state["logfire"]["environment"]),
            "token": str(_state["logfire"]["token"]),
        },
    }
