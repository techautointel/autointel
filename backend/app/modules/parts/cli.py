"""Parts bounded-context CLI — Phase 2 Gemini warm loop.

Realises ``docs/specs/ai-1-parts-demand-gemini-lookup/`` T06 / REQ-5.
Operator-only command:

* ``python -m app.modules.parts.cli schedule-warm --top-brands N --year-band Y1-Y2``
  — populate ``service_schedule`` for the top-N
  ``(marke, komercinis_pav)`` pairs in the latest snapshot via
  Vertex AI Gemini structured-output lookups.

DB writes go through :func:`app.modules.parts.gemini_lookup.run_warm_loop`
which honours the ``manual_override > manual > gemini`` priority
ladder pinned by REQ-4 — manual rows are never overwritten.

Mirrors the :mod:`app.modules.auth.cli` pattern: ``app.callback()``
root + ``@app.command()`` body + module-level ``_SESSION_FACTORY``
test seam pointing at :data:`app.core.db.async_session` by default
(tests override to the testcontainers session) + ``_run_async``
helper for the nested-loop case (asyncio.run vs thread fallback).
"""

from __future__ import annotations

import asyncio
import re
import sys
from typing import TYPE_CHECKING

import typer
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import async_session as _default_session_factory
from app.modules.parts.gemini_lookup import run_warm_loop
from app.modules.vehicles.models import VehicleSnapshot
from app.modules.vehicles.services import resolve_snapshot_date

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


app = typer.Typer(help="Parts bounded-context CLI.", no_args_is_help=True)


@app.callback()
def _root() -> None:
    """Root callback — required so ``schedule-warm`` is addressable as
    a real subcommand rather than collapsing to a single-command CLI."""


# Test seam — tests override this to the testcontainers ``async_session``
# without touching the production wiring. Mirrors ``auth/cli.py``.
_SESSION_FACTORY = _default_session_factory


_YEAR_BAND_PATTERN = re.compile(r"^(\d{4})-(\d{4})$")


def _parse_year_band(value: str) -> tuple[int, int]:
    """Parse ``"YYYY-YYYY"`` into ``(start, end)`` or raise ``typer.Exit``."""
    match = _YEAR_BAND_PATTERN.match(value)
    if match is None:
        typer.echo(
            f"--year-band must look like 'YYYY-YYYY'; got {value!r}",
            err=True,
        )
        raise typer.Exit(code=2)
    start = int(match.group(1))
    end = int(match.group(2))
    if end < start:
        typer.echo(
            f"--year-band end ({end}) must be >= start ({start})",
            err=True,
        )
        raise typer.Exit(code=2)
    return start, end


async def _resolve_top_candidates(
    session: AsyncSession, top_brands: int, year_start: int, year_end: int
) -> list[tuple[str, str, int, int]]:
    """Build the candidate list from the latest snapshot.

    Strategy: SQL ``GROUP BY marke, komercinis_pav`` over the latest
    snapshot's ``vehicle_snapshots`` rows; pick the top-N by row
    count; pair each with the operator-supplied year band.

    When no snapshot has been ingested yet, return an empty list so
    the caller can echo "0 candidates" and exit cleanly without
    raising.
    """
    latest = await resolve_snapshot_date(session, None)
    if latest is None:
        return []
    stmt = (
        select(
            VehicleSnapshot.marke,
            VehicleSnapshot.komercinis_pav,
            func.count().label("n"),
        )
        .where(VehicleSnapshot.snapshot_date == latest)
        .group_by(VehicleSnapshot.marke, VehicleSnapshot.komercinis_pav)
        .order_by(func.count().desc())
        .limit(top_brands)
    )
    rows = (await session.execute(stmt)).all()
    return [
        (row[0], row[1], year_start, year_end)
        for row in rows
        if row[0] is not None and row[1] is not None
    ]


async def _schedule_warm_async(top_brands: int, year_start: int, year_end: int) -> None:
    """Open a session, build candidates, run the warm loop, commit."""
    async with _SESSION_FACTORY() as session:
        candidates = await _resolve_top_candidates(
            session, top_brands, year_start, year_end
        )
        if not candidates:
            typer.echo("warm complete: no candidates resolved (no snapshot ingested?)")
            return
        stats = await run_warm_loop(
            session,
            candidates,
            ceiling=settings.PARTS_GEMINI_LOOKUP_CEILING,
        )
        await session.commit()
        typer.echo(
            "warm complete: "
            f"{stats.rows_inserted} new rows, "
            f"{stats.calls_made} gemini calls, "
            f"{stats.cache_hits} cache hits, "
            f"{stats.failures} failures"
        )


@app.command("schedule-warm")
def schedule_warm(
    top_brands: int = typer.Option(
        ...,
        "--top-brands",
        help="Pick the top-N (marke, komercinis_pav) pairs from the latest snapshot.",
        min=1,
    ),
    year_band: str = typer.Option(
        ...,
        "--year-band",
        help="Inclusive 5-year band, encoded as 'YYYY-YYYY' (e.g. '2015-2019').",
    ),
) -> None:
    """Populate ``service_schedule`` for the top-N candidates via Gemini.

    REQ-5: for each ``(marke, komercinis_pav, year_band) x parts_catalog``
    candidate, calls :func:`gemini_lookup.run_warm_loop` which issues
    the Gemini pair (temp 0.0 + 0.4), classifies convergence into
    ``source_confidence``, and INSERTs new ``source='gemini'`` rows
    only at composite-key gaps.

    REQ-6: budget cap honoured via
    ``settings.PARTS_GEMINI_LOOKUP_CEILING`` (default 500). The warm
    loop stops before exceeding the cap.

    REQ-7: per-call failures are isolated — a Gemini exception on one
    candidate does not abort the next.
    """
    year_start, year_end = _parse_year_band(year_band)
    coro = _schedule_warm_async(top_brands, year_start, year_end)
    _run_async(coro)


def _run_async(coro: object) -> None:
    """Execute ``coro`` whether or not an event loop is already running.

    Production path: no loop running → ``asyncio.run``. Test path
    (CliRunner inside ``pytest.mark.asyncio``): loop already running
    → offload to a fresh thread with its own loop. Mirrors
    :func:`app.modules.auth.cli._run_async`.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)  # type: ignore[arg-type]
        return

    import threading

    error_box: list[BaseException] = []

    def _runner() -> None:
        try:
            asyncio.run(coro)  # type: ignore[arg-type]
        except BaseException as exc:
            error_box.append(exc)

    thread = threading.Thread(target=_runner)
    thread.start()
    thread.join()
    if error_box:
        raise error_box[0]


def main() -> None:  # pragma: no cover — entry-point shim
    """Console-script entrypoint for ``python -m app.modules.parts.cli``."""
    sys.exit(app(prog_name="autointel-parts") or 0)


__all__ = ["app", "main", "schedule_warm"]


if __name__ == "__main__":  # pragma: no cover — script-mode entry
    main()
