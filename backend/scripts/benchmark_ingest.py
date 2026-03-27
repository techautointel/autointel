"""One-shot helper for the T12 performance benchmark.

Wraps ``python -m app.modules.vehicles.cli ingest`` with ``time`` + Python
``resource`` accounting so the wall-time, peak RSS, and rows-per-second can
be captured without depending on platform-specific ``/usr/bin/time`` flags.

The script is **not** part of the test suite and **not** wired into
``make check-backend`` — it's a manual one-shot for the benchmark mandated
by spec REQ-3 / tasks.md T12. Results are pasted into
``docs/specs/data-ingestion-tp/notes.md`` under the "Benchmark — full Jan
2026 snapshot" section.

Usage:

.. code-block:: sh

    cd backend && uv run python scripts/benchmark_ingest.py \\
        --csv ../src/data/Atviri_TP_parko_duomenys.csv \\
        --snapshot-date 2026-01-01

The script invokes the real CLI as a subprocess (so it exercises the same
argv-parsing path production uses) and reports:

- wall-time (seconds) — ``time.monotonic()`` deltas around the subprocess
- peak RSS (bytes) — ``resource.getrusage(RUSAGE_CHILDREN).ru_maxrss``
  (note: macOS reports bytes; Linux reports kilobytes — handled via the
  platform check below)
- rows loaded — read back from ``import_log`` post-ingest
- rows-per-second — derived

Surface area is intentionally tiny; the heavy lifting lives in
``app.modules.vehicles.cli`` + ``services.stream_ingest``.
"""

from __future__ import annotations

import argparse
import os
import resource
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path


def _format_bytes(num_bytes: int) -> str:
    """Render a byte count as a human-readable MB / GB string."""
    mb = num_bytes / (1024 * 1024)
    if mb < 1024:
        return f"{mb:.1f} MB"
    return f"{mb / 1024:.2f} GB"


def _peak_rss_bytes(rusage_ru_maxrss: int) -> int:
    """Normalise ``rusage.ru_maxrss`` to bytes across platforms.

    Per ``man getrusage(2)``: macOS reports bytes; Linux reports
    kilobytes. The ``sys.platform`` check picks the right multiplier so
    the printed value is consistent.
    """
    if sys.platform == "darwin":
        return rusage_ru_maxrss
    return rusage_ru_maxrss * 1024


def _parse_snapshot_date(raw: str) -> date:
    return datetime.strptime(raw, "%Y-%m-%d").date()


def _read_row_count(snapshot_date: date) -> tuple[int, int | None]:
    """Read the ``vehicle_snapshots`` row count + ``import_log`` rows-loaded
    for the just-ingested snapshot.

    Done out-of-process so the CLI's transaction is fully committed
    before we query. Uses the same ``DATABASE_URL`` env var the CLI saw,
    re-imports ``settings`` to derive the sync DSN.
    """
    # Local import so the dependency chain is only paid when the script
    # is actually run (the CLI doesn't import this module).
    from sqlalchemy import create_engine, text

    from app.core.config import settings

    sync_url = (settings.DATABASE_URL or str(settings.SQLALCHEMY_DATABASE_URI)).replace(
        "+asyncpg",
        "+psycopg",
    )
    engine = create_engine(sync_url)
    with engine.connect() as conn:
        snapshot_count = conn.execute(
            text("SELECT count(*) FROM vehicle_snapshots WHERE snapshot_date = :d"),
            {"d": snapshot_date},
        ).scalar_one()
        log_loaded = conn.execute(
            text(
                "SELECT row_count_loaded FROM import_log "
                "WHERE snapshot_date = :d AND status = 'succeeded' "
                "ORDER BY finished_at DESC LIMIT 1"
            ),
            {"d": snapshot_date},
        ).scalar()
    return int(snapshot_count), int(log_loaded) if log_loaded is not None else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        required=True,
        help="Path to the publisher's TP CSV file.",
    )
    parser.add_argument(
        "--snapshot-date",
        type=_parse_snapshot_date,
        required=True,
        help="Snapshot date in YYYY-MM-DD format.",
    )
    args = parser.parse_args()

    csv_path: Path = args.csv.resolve()
    snapshot_date: date = args.snapshot_date

    if not csv_path.is_file():
        print(f"benchmark_ingest: CSV not found at {csv_path}", file=sys.stderr)
        return 2

    csv_size = csv_path.stat().st_size
    print(
        f"benchmark_ingest: CSV {_format_bytes(csv_size)} → "
        f"snapshot_date={snapshot_date.isoformat()}",
    )

    cmd = [
        sys.executable,
        "-m",
        "app.modules.vehicles.cli",
        "ingest",
        "--csv",
        str(csv_path),
        "--snapshot-date",
        snapshot_date.isoformat(),
    ]

    rusage_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    started = time.monotonic()
    completed = subprocess.run(cmd, env=os.environ, check=False)  # noqa: S603
    elapsed = time.monotonic() - started
    rusage_after = resource.getrusage(resource.RUSAGE_CHILDREN)

    peak_rss = _peak_rss_bytes(rusage_after.ru_maxrss - rusage_before.ru_maxrss)
    if peak_rss <= 0:
        # Fallback when ru_maxrss is reported as a watermark not a delta.
        peak_rss = _peak_rss_bytes(rusage_after.ru_maxrss)

    if completed.returncode != 0:
        print(
            f"benchmark_ingest: CLI exited non-zero ({completed.returncode}) "
            f"after {elapsed:.1f}s",
            file=sys.stderr,
        )
        return completed.returncode

    snapshot_count, log_loaded = _read_row_count(snapshot_date)
    rps = snapshot_count / elapsed if elapsed > 0 else 0.0

    print()
    print("=" * 60)
    print("T12 benchmark — TP CSV ingest")
    print("=" * 60)
    print(f"  CSV size      : {_format_bytes(csv_size)}")
    print(f"  snapshot_date : {snapshot_date.isoformat()}")
    print(f"  wall-time     : {elapsed:.1f} s ({elapsed / 60:.2f} min)")
    print(f"  peak RSS      : {_format_bytes(peak_rss)}")
    print(f"  rows loaded   : {snapshot_count:,}")
    if log_loaded is not None and log_loaded != snapshot_count:
        print(f"  import_log    : row_count_loaded={log_loaded:,}")
    print(f"  rows / second : {rps:,.0f}")
    print(f"  budget        : 600 s (10 min) → {'MET' if elapsed <= 600 else 'EXCEEDED'}")
    print("=" * 60)
    return 0


if __name__ == "__main__":  # pragma: no cover — manual one-shot
    sys.exit(main())
