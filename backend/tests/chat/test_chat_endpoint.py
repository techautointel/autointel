"""Backend integration tests for ``POST /api/v1/chat`` (ai-fleet-chat).

T01 ships a single failing TDD test
(``test_post_chat_streams_text_frame``) that asserts the streaming
endpoint emits a real assistant ``text`` frame followed by a ``done``
terminator. T01's placeholder route only emits a literal "T01
placeholder" string, so this test **must fail on content** (NOT on
import error / 404) — that is the explicit T01 Accept criterion.

T04 wires the real Pydantic AI ``agent.run_stream`` handler and this
test flips green. T05 expands the suite to cover auth, errors,
cancellation, ChartSpec validation, etc.

Why a local FastAPI app + router mount instead of ``app.main.app``?
T01 deliberately does not include the chat router in
``app/api/main.py`` (T04 lands that wiring). Mounting the chat router
on a throwaway FastAPI instance for this test isolates the failing
content assertion from the rest of the app surface.
"""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.modules.auth.deps import current_active_user
from app.modules.chat.routes import router as chat_router

# Sentinel string a real LLM response can plausibly emit but that the
# T01 placeholder text frame deliberately does NOT contain. The
# placeholder uses the ASCII string "T01 placeholder" — none of these
# substrings appear in it. T04's real handler streams Vertex AI Gemini
# completions (which contain natural-language English), so the
# assertion below flips from RED → GREEN at T04 without the test
# changing.
#
# Picked specifically so the assertion does not collide with the
# placeholder body: the placeholder is "<T01 placeholder — populated
# in T04>" which contains zero alphabetic words shared with a typical
# fleet answer.
_REAL_RESPONSE_MARKERS: tuple[str, ...] = (
    " the ",
    " a ",
    " is ",
    " are ",
    " fleet ",
    " vehicle",
    " registered",
)


def _build_test_app() -> FastAPI:
    """Mount ``chat_router`` on a throwaway FastAPI app at ``/api/v1``.

    Mirrors the prefix ``app.main`` applies via ``settings.API_V1_STR``
    so the path lines up with the real endpoint contract
    (``POST /api/v1/chat``). T04 flips this to mount via the real
    ``app.main.app`` once the router is included there.
    """
    app = FastAPI()
    app.include_router(chat_router, prefix="/api/v1")

    # Bypass the fastapi-users session-cookie dependency so the test
    # can drive the streaming body without a full login fixture (T05
    # replaces this with a real-cookie path). The override returns a
    # placeholder "user" object — the placeholder route only uses the
    # dependency as an auth gate (``noqa: ARG001``), so any non-None
    # value satisfies the contract.
    async def _fake_user() -> object:
        return object()

    app.dependency_overrides[current_active_user] = _fake_user
    return app


@pytest.mark.asyncio
async def test_post_chat_streams_text_frame() -> None:
    """REQ-1: ``POST /api/v1/chat`` streams ``text`` frames followed by ``done``.

    T01 contract: this test MUST fail on content (placeholder body
    cannot satisfy the real-LLM-response assertion below) but MUST NOT
    fail on import error / route not found / wrong content type. T04
    flips this test green.
    """
    app = _build_test_app()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post(
            "/api/v1/chat",
            json={"message": "How big is the Lithuanian fleet?"},
        )

    # Wiring assertions — these MUST hold even at T01 (failing on
    # content, not on import / 404 / wrong content type).
    assert response.status_code == 200, (
        f"chat endpoint must return 200 (auth-bypassed in test); "
        f"got {response.status_code}: {response.text!r}"
    )
    assert response.headers["content-type"].startswith("application/x-ndjson"), (
        f"chat endpoint must stream NDJSON; "
        f"got content-type {response.headers['content-type']!r}"
    )

    # Parse NDJSON frames.
    raw = response.content.decode("utf-8")
    lines = [line for line in raw.split("\n") if line]
    assert lines, "stream must emit at least one frame, got empty body"
    frames = [json.loads(line) for line in lines]

    # Wiring: a ``text`` frame and a ``done`` frame must both appear.
    text_frames = [f for f in frames if f.get("type") == "text"]
    done_frames = [f for f in frames if f.get("type") == "done"]
    assert text_frames, f"stream must contain at least one text frame; got {frames!r}"
    assert done_frames, f"stream must contain a done terminator; got {frames!r}"
    # Done is the last frame.
    assert frames[-1].get("type") == "done", f"done frame must be last; got {frames!r}"

    # CONTENT assertion — this is what fails at T01 (placeholder text
    # has none of these markers) and passes at T04 (real Gemini answer
    # contains at least one). The ``in`` check is intentionally loose
    # so it does not break on prompt or model-version variation in
    # T04+; the only goal is "the body looks like English prose, not a
    # placeholder marker".
    full_text = "".join(f.get("value", "") for f in text_frames).lower()
    assert any(marker in full_text for marker in _REAL_RESPONSE_MARKERS), (
        f"text frame body must look like a real LLM answer (contain at "
        f"least one of {_REAL_RESPONSE_MARKERS!r}); got {full_text!r}"
    )
