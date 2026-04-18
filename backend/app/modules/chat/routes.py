"""``POST /api/v1/chat`` streaming handler — T01 placeholder.

This module is **scaffolding** for ai-fleet-chat T01. The real handler
that streams Pydantic AI events as NDJSON frames lands in T04. T01 ships
a minimum endpoint behind ``current_active_user`` (ADR-0007) that emits
two byte-stable NDJSON lines:

```
{"type":"text","value":"<T01 placeholder — populated in T04>"}
{"type":"done"}
```

so the failing TDD test ``test_post_chat_streams_text_frame`` exercises
the auth + streaming + content-type wiring (NOT an import error). The
test asserts a real LLM response sentinel that the placeholder cannot
produce, which is how T01 satisfies the "fails on content, not on
import" gate in ``docs/specs/ai-fleet-chat/tasks.md``.

The router is intentionally **NOT** wired into ``app.api.main`` yet —
T04 lands that wiring alongside the real handler. T01 mounts this
router only inside the test fixture so the rest of the app surface is
untouched.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.modules.auth.deps import current_active_user

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from app.modules.auth.models import User


router = APIRouter(prefix="/chat", tags=["chat"])


# T01 placeholder body. T04 replaces this with real Pydantic AI streaming
# (``agent.run_stream(...)`` events → ``ReasoningFrame`` / ``TextFrame``
# / ``ChartFrame`` / ``ErrorFrame`` / ``DoneFrame``).
_PLACEHOLDER_TEXT_LINE: bytes = (
    b'{"type":"text","value":"<T01 placeholder \xe2\x80\x94 populated in T04>"}\n'
)
_DONE_LINE: bytes = b'{"type":"done"}\n'


async def _placeholder_stream() -> AsyncIterator[bytes]:
    """Yield the two T01 placeholder NDJSON frames, in order."""
    yield _PLACEHOLDER_TEXT_LINE
    yield _DONE_LINE


@router.post("")
async def chat(
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
) -> StreamingResponse:
    """T01 placeholder: stream a single ``text`` frame + a ``done`` frame.

    Real implementation lands in T04 (Pydantic AI ``agent.run_stream``
    → NDJSON frames per design.md). The auth gate is already correct —
    callers without a session cookie get 401 from
    ``current_active_user`` BEFORE the streaming response is opened.
    """
    return StreamingResponse(
        _placeholder_stream(),
        media_type="application/x-ndjson",
    )
