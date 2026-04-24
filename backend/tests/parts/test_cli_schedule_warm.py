"""T06 integration test for the ``parts schedule-warm`` CLI (REQ-5).

Drives the Typer ``schedule-warm`` command end-to-end against the
testcontainer DB:

* Seed ``parts_catalog`` (3 parts), ``apskritis``, ``vehicle_snapshots``
  (3 BMW 320d rows), and an ``import_log`` row marking the snapshot as
  ``succeeded`` so :func:`resolve_snapshot_date` returns it.
* Patch :func:`gemini_lookup._gemini_pair` via ``FunctionModel``-style
  monkey patch so no live Vertex AI traffic happens — the patch returns
  3 entries (one per catalog row).
* Invoke the CLI via :class:`typer.testing.CliRunner` with
  ``["schedule-warm", "--top-brands", "1", "--year-band", "2015-2019"]``.
* Assert: ``service_schedule`` ends with 3 new ``source='gemini'`` rows
  for ``(BMW, 320d, 2015, 2019)``; CLI exit code 0.

Also pins:

* ``--year-band`` shape validation — ``"foo-bar"`` exits with code 2.
* ``--help`` prints a banner mentioning the command name.
"""

from __future__ import annotations

import contextlib
import hashlib
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from app.modules.parts import cli as parts_cli
from app.modules.parts import gemini_lookup
from app.modules.parts.gemini_lookup import ServiceScheduleEntry
from app.modules.parts.models import PartsCatalog, ServiceSchedule
from app.modules.vehicles.models import (  # noqa: F401 — registers tables
    Apskritis,
    DaeStatusas,
    Degalai,
    DeguluRezimas,
    ElektrineTp,
    HibridinesTpKategorija,
    ImportLog,
    KategorijaKlase,
    PavaruDezesTipas,
    SpecKodas,
    UzbaigtumoPakopa,
    VairasDesineje,
    ValdGimDatInt,
    ValdTipas,
    VehicleSnapshot,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_SNAPSHOT_DATE = date(2026, 4, 1)


async def _seed_fixture(session: AsyncSession) -> None:
    """Seed the minimal pipeline: catalog + apskritis + 3 BMW 320d rows."""
    apskritis = Apskritis(code="VIL", description_en="Vilnius")
    session.add(apskritis)
    await session.flush()

    parts = [
        PartsCatalog(
            id=1,
            code="oil_filter",
            name_en="Oil filter",
            category="consumable",
            display_order=1,
        ),
        PartsCatalog(
            id=2,
            code="brake_pads_front",
            name_en="Brake pads front",
            category="wear",
            display_order=2,
        ),
        PartsCatalog(
            id=3,
            code="timing_belt",
            name_en="Timing belt",
            category="wear",
            display_order=3,
        ),
    ]
    session.add_all(parts)
    await session.flush()

    for i in range(3):
        seed = f"v{i}".encode()
        session.add(
            VehicleSnapshot(
                snapshot_date=_SNAPSHOT_DATE,
                marke="BMW",
                komercinis_pav="320d",
                gamybos_metai=2017,
                rida=20_000,
                apskritis_id=apskritis.id,
                vehicle_age_years=8,
                soft_identity_hash=hashlib.sha256(seed + b"-soft").digest(),
                row_hash=hashlib.sha256(seed + b"-row").digest(),
            )
        )

    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT_DATE,
            source_file_path="test://schedule-warm-fixture",
            row_count_in=3,
            row_count_loaded=3,
            row_count_skipped=0,
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
            status="succeeded",
        )
    )
    await session.commit()


@pytest.mark.asyncio
async def test_schedule_warm_inserts_gemini_rows(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-5 happy path: CLI exits 0 and inserts 3 Gemini rows for BMW 320d."""
    await _seed_fixture(async_db_session)

    async def fake_pair(
        marke: str,  # noqa: ARG001 — patch signature must match production
        komercinis_pav: str,  # noqa: ARG001
        year_band: str,  # noqa: ARG001
    ) -> tuple[list[ServiceScheduleEntry], list[ServiceScheduleEntry]]:
        a = [
            ServiceScheduleEntry(
                part_code="oil_filter",
                interval_km=15000,
                interval_years=1,
                source_confidence="high",
            ),
            ServiceScheduleEntry(
                part_code="brake_pads_front",
                interval_km=50000,
                interval_years=None,
                source_confidence="high",
            ),
            ServiceScheduleEntry(
                part_code="timing_belt",
                interval_km=120000,
                interval_years=10,
                source_confidence="high",
            ),
        ]
        b = [
            ServiceScheduleEntry(
                part_code="oil_filter",
                interval_km=15000,
                interval_years=1,
                source_confidence="high",
            ),
            ServiceScheduleEntry(
                part_code="brake_pads_front",
                interval_km=50000,
                interval_years=None,
                source_confidence="high",
            ),
            ServiceScheduleEntry(
                part_code="timing_belt",
                interval_km=120000,
                interval_years=10,
                source_confidence="high",
            ),
        ]
        return a, b

    monkeypatch.setattr(gemini_lookup, "_gemini_pair", fake_pair)

    # Override the CLI's session factory to yield the test session — the
    # CLI commits at the end so the rows MUST land in the same session
    # ``async_db_session`` is reading.
    @contextlib.asynccontextmanager
    async def _session_factory():
        # Yield the existing session WITHOUT closing it — the test
        # fixture owns the lifetime. We override the CLI's
        # ``async with`` exit so commit() inside the CLI actually
        # persists into our outer connection.
        yield async_db_session

    monkeypatch.setattr(parts_cli, "_SESSION_FACTORY", _session_factory)

    runner = CliRunner()
    result = runner.invoke(
        parts_cli.app,
        ["schedule-warm", "--top-brands", "1", "--year-band", "2015-2019"],
    )
    assert result.exit_code == 0, result.output
    assert "warm complete" in result.output

    rows = (
        await async_db_session.execute(
            select(
                ServiceSchedule.part_id,
                ServiceSchedule.source,
                ServiceSchedule.source_confidence,
            ).where(
                ServiceSchedule.marke == "BMW",
                ServiceSchedule.komercinis_pav == "320d",
                ServiceSchedule.year_band_start == 2015,
                ServiceSchedule.year_band_end == 2019,
            )
        )
    ).all()
    assert len(rows) == 3
    assert all(row[1] == "gemini" for row in rows)
    assert all(row[2] == "high" for row in rows)


def test_schedule_warm_rejects_malformed_year_band() -> None:
    """``--year-band foo-bar`` exits with code 2 and a clear error message."""
    runner = CliRunner()
    result = runner.invoke(
        parts_cli.app,
        ["schedule-warm", "--top-brands", "1", "--year-band", "not-a-band"],
    )
    assert result.exit_code == 2
    assert "year-band" in result.output.lower()


def test_schedule_warm_help_prints_banner() -> None:
    """``--help`` prints a banner mentioning the command name."""
    runner = CliRunner()
    result = runner.invoke(parts_cli.app, ["schedule-warm", "--help"])
    assert result.exit_code == 0
    assert "schedule-warm" in result.output or "top-brands" in result.output
