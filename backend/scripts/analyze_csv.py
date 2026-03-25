"""Analyze the Lithuanian vehicle-fleet open data CSVs.

What it does (stdlib-only, no new deps):

1. Parses the metadata file (~70 columns, English/Lithuanian descriptions, units,
   regulatory references) into structured records.
2. Streams the primary data file (~2.4M rows, ~917 MB) once and gathers per-column
   stats: detected type, null rate, distinct-value count (capped), min/max for
   numeric/date columns, top-N values for low-cardinality columns, and sample
   values.
3. Cross-references the metadata against the actual header row.
4. Optionally compares the Jan and Apr quarterly snapshots: row-count diff,
   schema diff, and per-column distinct-value drift on a sample.
5. Emits a Markdown report under docs/data-analysis/ summarising the findings
   and proposing schema buckets (lookup tables, numeric columns, date columns,
   sparse columns).

Run from repo root:

    cd backend && uv run python scripts/analyze_csv.py

Or pass paths explicitly:

    uv run python scripts/analyze_csv.py \\
        --metadata "../src/data/Metaduomenys-v_41 - Metadata_TP_parko_duomenys.csv" \\
        --data ../src/data/Atviri_TP_parko_duomenys.csv \\
        --compare ../src/data/Atviri_TP_parko_duomenys\\ 2.csv \\
        --out ../docs/data-analysis/tp-parko-report.md

Stream-processing the full file takes 30-60 seconds on a laptop. To do a quick
sniff, pass --sample 100000 to cap the row scan.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

# --- constants ---------------------------------------------------------------

# Cardinality cap: columns with <= this many distinct values are treated as
# enum-like (good lookup-table candidates). Above the cap we stop recording
# distinct values and just count.
CARDINALITY_CAP = 500

# How many sample values to show per column in the report.
SAMPLE_VALUES_PER_COLUMN = 5

# How many top values to show per low-cardinality column.
TOP_VALUES_PER_COLUMN = 10

# Regex patterns for type inference.
INT_RE = re.compile(r"^-?\d+$")
FLOAT_RE = re.compile(r"^-?\d+(\.\d+)?$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# --- metadata parsing --------------------------------------------------------


@dataclass
class MetadataColumn:
    name: str
    description_lt: str
    description_en: str
    unit: str
    reg_certificate_ref: str
    eu_certificate_ref: str


def parse_metadata(path: Path) -> list[MetadataColumn]:
    """Parse the metadata CSV. Layout has two leading title rows + a header row;
    each data row carries an empty first cell, then six populated cells."""
    out: list[MetadataColumn] = []
    with path.open(encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        for row in reader:
            # Real rows have an empty first cell, a non-empty second cell that
            # looks like a UPPER_SNAKE_CASE identifier.
            if len(row) < 7:
                continue
            name = row[1].strip()
            if not name or not re.match(r"^[A-Z_][A-Z0-9_]*$", name):
                continue
            out.append(
                MetadataColumn(
                    name=name,
                    description_lt=row[2].strip(),
                    description_en=row[3].strip(),
                    unit=row[4].strip(),
                    reg_certificate_ref=row[5].strip(),
                    eu_certificate_ref=row[6].strip(),
                )
            )
    return out


# --- per-column stats --------------------------------------------------------


@dataclass
class ColumnStats:
    name: str
    total: int = 0
    non_empty: int = 0
    distinct: set[str] = field(default_factory=set)
    distinct_overflow: bool = False
    distinct_overflow_count: int = 0
    counter: Counter[str] = field(default_factory=Counter)
    int_count: int = 0
    float_count: int = 0
    date_count: int = 0
    other_count: int = 0
    numeric_min: float | None = None
    numeric_max: float | None = None
    date_min: str | None = None
    date_max: str | None = None
    samples: list[str] = field(default_factory=list)

    def observe(self, value: str) -> None:
        self.total += 1
        if value == "":
            return
        self.non_empty += 1

        # Track distinct values up to the cap; once over, stop tracking but keep
        # counting. The Counter still grows but we cap its size as a fallback.
        if not self.distinct_overflow:
            if value not in self.distinct:
                if len(self.distinct) >= CARDINALITY_CAP:
                    self.distinct_overflow = True
                    self.distinct.clear()  # free memory; rely on counter only
                    self.distinct_overflow_count = CARDINALITY_CAP
                else:
                    self.distinct.add(value)
            # The Counter is also bounded — only keep top-K-ish values once
            # cardinality exceeds the cap.
            if len(self.counter) < CARDINALITY_CAP * 2:
                self.counter[value] += 1
        else:
            self.distinct_overflow_count += 1

        if INT_RE.match(value):
            self.int_count += 1
            n = float(value)
            self.numeric_min = n if self.numeric_min is None else min(self.numeric_min, n)
            self.numeric_max = n if self.numeric_max is None else max(self.numeric_max, n)
        elif FLOAT_RE.match(value):
            self.float_count += 1
            n = float(value)
            self.numeric_min = n if self.numeric_min is None else min(self.numeric_min, n)
            self.numeric_max = n if self.numeric_max is None else max(self.numeric_max, n)
        elif DATE_RE.match(value):
            self.date_count += 1
            self.date_min = value if self.date_min is None else min(self.date_min, value)
            self.date_max = value if self.date_max is None else max(self.date_max, value)
        else:
            self.other_count += 1

        if len(self.samples) < SAMPLE_VALUES_PER_COLUMN and value not in self.samples:
            self.samples.append(value)

    @property
    def null_rate(self) -> float:
        return (self.total - self.non_empty) / self.total if self.total else 0.0

    @property
    def distinct_count(self) -> int | str:
        if self.distinct_overflow:
            return f">{CARDINALITY_CAP}"
        return len(self.distinct)

    @property
    def inferred_type(self) -> str:
        if self.non_empty == 0:
            return "empty"
        # Allow up to 5% noise (e.g. odd values like "--", "-").
        tol = self.non_empty * 0.05
        if self.int_count + tol >= self.non_empty:
            return "int"
        if self.int_count + self.float_count + tol >= self.non_empty:
            return "float"
        if self.date_count + tol >= self.non_empty:
            return "date"
        return "str"


# --- streaming scan ----------------------------------------------------------


def scan(
    path: Path, sample: int | None = None
) -> tuple[list[str], list[ColumnStats], int]:
    """Stream the data CSV and accumulate per-column stats. Returns
    (header, stats_list, total_rows_scanned)."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        stats = [ColumnStats(name=name) for name in header]
        rows = 0
        for row in reader:
            # Pad short rows with "" so column-index alignment holds.
            if len(row) < len(header):
                row = row + [""] * (len(header) - len(row))
            for i, value in enumerate(row[: len(header)]):
                stats[i].observe(value)
            rows += 1
            if sample is not None and rows >= sample:
                break
            if rows % 250_000 == 0:
                print(f"  ... scanned {rows:,} rows", file=sys.stderr)
    return header, stats, rows


# --- comparison --------------------------------------------------------------


def compare_files(a: Path, b: Path, sample: int) -> dict[str, object]:
    """Compare two CSV snapshots: row counts, header diff, distinct-value drift
    on a sample. Used for the quarterly Jan/Apr comparison."""
    print("== Comparing snapshots ==", file=sys.stderr)
    print(f"  a: {a.name}", file=sys.stderr)
    print(f"  b: {b.name}", file=sys.stderr)

    header_a, stats_a, rows_a = scan(a, sample=sample)
    header_b, stats_b, rows_b = scan(b, sample=sample)

    only_in_a = [c for c in header_a if c not in header_b]
    only_in_b = [c for c in header_b if c not in header_a]

    common = [c for c in header_a if c in header_b]
    drift: list[tuple[str, int, int]] = []
    for col in common:
        sa = next(s for s in stats_a if s.name == col)
        sb = next(s for s in stats_b if s.name == col)
        da = (
            sa.distinct_count
            if isinstance(sa.distinct_count, int)
            else CARDINALITY_CAP + 1
        )
        db = (
            sb.distinct_count
            if isinstance(sb.distinct_count, int)
            else CARDINALITY_CAP + 1
        )
        if abs(da - db) >= 5:  # threshold to flag meaningful drift
            drift.append((col, da, db))

    return {
        "rows_a": rows_a,
        "rows_b": rows_b,
        "header_only_in_a": only_in_a,
        "header_only_in_b": only_in_b,
        "drift": drift,
    }


# --- report rendering --------------------------------------------------------


def render_markdown(
    metadata: list[MetadataColumn],
    header: list[str],
    stats: list[ColumnStats],
    rows: int,
    data_path: Path,
    metadata_path: Path,
    comparison: dict[str, object] | None,
) -> str:
    meta_by_name = {m.name: m for m in metadata}
    out: list[str] = []

    out.append(f"# CSV data analysis — `{data_path.name}`\n")
    out.append(f"- Data file: `{data_path}`\n")
    out.append(f"- Metadata file: `{metadata_path}`\n")
    out.append(f"- Rows scanned: **{rows:,}**\n")
    out.append(f"- Columns in header: **{len(header)}**\n")
    out.append(f"- Metadata column entries: **{len(metadata)}**\n")

    # Metadata vs header diff
    only_in_header = [c for c in header if c not in meta_by_name]
    only_in_meta = [m.name for m in metadata if m.name not in header]
    if only_in_header or only_in_meta:
        out.append("\n## Metadata ↔ data header mismatch\n")
        if only_in_header:
            out.append(
                f"- In data file but not in metadata: `{', '.join(only_in_header)}`\n"
            )
        if only_in_meta:
            out.append(
                f"- In metadata but not in data file: `{', '.join(only_in_meta)}`\n"
            )
    else:
        out.append("\n_Metadata and data header agree column-for-column._\n")

    # Bucket columns by inferred type + cardinality
    buckets: dict[str, list[ColumnStats]] = {
        "lookup": [],  # low-cardinality string → enum / lookup table
        "int": [],
        "float": [],
        "date": [],
        "str_high_cardinality": [],  # free-text, identifiers, names
        "empty": [],
    }
    for s in stats:
        t = s.inferred_type
        if t == "empty":
            buckets["empty"].append(s)
        elif t == "int":
            buckets["int"].append(s)
        elif t == "float":
            buckets["float"].append(s)
        elif t == "date":
            buckets["date"].append(s)
        else:  # str
            if isinstance(s.distinct_count, int) and s.distinct_count <= 50:
                buckets["lookup"].append(s)
            else:
                buckets["str_high_cardinality"].append(s)

    out.append("\n## Schema bucketing\n")
    out.append(
        f"- Lookup-table candidates (string ≤ 50 distinct): "
        f"**{len(buckets['lookup'])}**\n"
    )
    out.append(f"- Integer columns: **{len(buckets['int'])}**\n")
    out.append(f"- Float columns: **{len(buckets['float'])}**\n")
    out.append(f"- Date columns: **{len(buckets['date'])}**\n")
    out.append(
        f"- High-cardinality string columns: **{len(buckets['str_high_cardinality'])}**\n"
    )
    out.append(f"- Always-empty columns: **{len(buckets['empty'])}**\n")

    # Per-column detail table
    out.append("\n## Per-column detail\n")
    out.append("| Column | Type | Null % | Distinct | Min | Max | EN description |\n")
    out.append("|---|---|---:|---:|---:|---:|---|\n")
    for s in stats:
        m = meta_by_name.get(s.name)
        en = (m.description_en if m else "—").replace("|", "\\|")[:80]
        unit = f" {m.unit}" if m and m.unit else ""
        if s.inferred_type in ("int", "float"):
            mn = f"{s.numeric_min:g}{unit}" if s.numeric_min is not None else "—"
            mx = f"{s.numeric_max:g}{unit}" if s.numeric_max is not None else "—"
        elif s.inferred_type == "date":
            mn = s.date_min or "—"
            mx = s.date_max or "—"
        else:
            mn = mx = "—"
        out.append(
            f"| `{s.name}` | {s.inferred_type} | {s.null_rate:.1%} "
            f"| {s.distinct_count} | {mn} | {mx} | {en} |\n"
        )

    # Lookup-table candidates (full top-N)
    if buckets["lookup"]:
        out.append("\n## Lookup-table candidates (top values)\n")
        for s in sorted(buckets["lookup"], key=lambda x: x.name):
            top = s.counter.most_common(TOP_VALUES_PER_COLUMN)
            top_str = ", ".join(f"`{v}` ({c:,})" for v, c in top)
            out.append(f"- **`{s.name}`** ({s.distinct_count} distinct) — {top_str}\n")

    # Sample values per column
    out.append("\n## Sample values\n")
    for s in stats:
        if s.samples:
            samples = ", ".join(f"`{v[:60]}`" for v in s.samples)
            out.append(f"- `{s.name}`: {samples}\n")

    # Comparison report
    if comparison:
        out.append("\n## Quarterly snapshot comparison\n")
        out.append(f"- Rows scanned (a): {comparison['rows_a']:,}\n")
        out.append(f"- Rows scanned (b): {comparison['rows_b']:,}\n")
        rows_a = comparison["rows_a"]
        rows_b = comparison["rows_b"]
        if isinstance(rows_a, int) and isinstance(rows_b, int):
            delta = rows_b - rows_a
            sign = "+" if delta >= 0 else ""
            out.append(f"- Row delta: **{sign}{delta:,}**\n")
        only_a = cast("list[str]", comparison["header_only_in_a"])
        only_b = cast("list[str]", comparison["header_only_in_b"])
        if only_a:
            out.append(f"- Columns dropped in newer snapshot: `{', '.join(only_a)}`\n")
        if only_b:
            out.append(f"- Columns added in newer snapshot: `{', '.join(only_b)}`\n")
        if not only_a and not only_b:
            out.append("- Schema unchanged between snapshots.\n")
        drift = cast("list[tuple[str, int, int]]", comparison["drift"])
        if drift:
            out.append("\n### Cardinality drift (≥ 5 distinct values changed)\n")
            out.append("| Column | Distinct (a) | Distinct (b) |\n|---|---:|---:|\n")
            for col, da, db in drift:
                out.append(f"| `{col}` | {da} | {db} |\n")

    return "".join(out)


# --- main --------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--metadata",
        type=Path,
        default=Path("../src/data/Metaduomenys-v_41 - Metadata_TP_parko_duomenys.csv"),
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("../src/data/Atviri_TP_parko_duomenys.csv"),
    )
    parser.add_argument(
        "--compare",
        type=Path,
        default=None,
        help="Optional: a second snapshot to diff against the primary --data file.",
    )
    parser.add_argument(
        "--sample",
        type=int,
        default=None,
        help="Cap row scan at N (default: scan all).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("../docs/data-analysis/tp-parko-report.md"),
    )
    args = parser.parse_args(argv)

    if not args.metadata.is_file():
        print(f"ERROR: metadata file not found: {args.metadata}", file=sys.stderr)
        return 2
    if not args.data.is_file():
        print(f"ERROR: data file not found: {args.data}", file=sys.stderr)
        return 2

    print(f"== Parsing metadata: {args.metadata.name} ==", file=sys.stderr)
    metadata = parse_metadata(args.metadata)
    print(f"  parsed {len(metadata)} column entries", file=sys.stderr)

    print(f"== Scanning data: {args.data.name} ==", file=sys.stderr)
    header, stats, rows = scan(args.data, sample=args.sample)
    print(f"  scanned {rows:,} rows x {len(header)} columns", file=sys.stderr)

    comparison = None
    if args.compare:
        if not args.compare.is_file():
            print(
                f"ERROR: --compare file not found: {args.compare}",
                file=sys.stderr,
            )
            return 2
        # Use a smaller sample for the comparison pass to keep wall-time sane.
        cmp_sample = args.sample if args.sample else 200_000
        comparison = compare_files(args.data, args.compare, sample=cmp_sample)

    report = render_markdown(
        metadata=metadata,
        header=header,
        stats=stats,
        rows=rows,
        data_path=args.data,
        metadata_path=args.metadata,
        comparison=comparison,
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    print(f"== Report written: {args.out} ==", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
