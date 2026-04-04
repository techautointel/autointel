"""Integration tests for ``app.modules.vehicles.queries`` (fleet-database T03).

Realizes spec REQ-3 (paginated row + aggregations response shape) and
REQ-4 (named-aggregations registry: ``total``, ``by_marke_top_20``,
``by_fuel_category``, ``by_apskritis``). TDD RED → GREEN against the
shared ``async_test_engine`` testcontainer.

Coverage matrix (per ``docs/specs/fleet-database/tasks.md`` § T03):

1. ``total`` aggregation on the unfiltered fixture → row count.
2. ``by_marke_top_20`` returns up to 20 rows ordered by ``count DESC``;
   3 makes → 3 rows in descending count order.
3. ``by_fuel_category`` returns 8 rows in the canonical fuel-category
   display order (zero-count buckets included).
4. ``by_apskritis`` returns up to 10 rows ordered by ``count DESC``;
   2 counties → 2 rows.
5. Filter applied: ``marke ∈ {BMW}`` reduces every aggregation's count
   to BMW-only rows.
6. ``query_vehicles`` orchestrator returns the full dict shape with
   ``items``, ``total``, ``aggregations``, ``page``, ``page_size``,
   ``total_pages``, ``applied_filters``, ``snapshot_date``.
7. ``query_vehicles`` only computes the aggregations listed in the
   request (selective aggregation registry lookup).
8. Pagination: ``page=2, page_size=5`` returns rows 6-10 of the sorted
   result.
9. Default sort ``-gamybos_metai`` returns rows in descending year
   order.

The fixture seeds lookup tables (``apskritis``, ``dae_statusas``,
``kategorija_klase``, ``vald_tipas``) directly + 13 ``VehicleSnapshot``
rows with deterministic hashes (the test bypasses ``stream_ingest_*``
because the queries module under test is independent of the ingest
path — direct ORM construction makes the fixture composition explicit
and the test SQL surface-driven).
"""

from __future__ import annotations

import hashlib
from datetime import date
from typing import TYPE_CHECKING

import pytest

# Module-scope imports register the tables on ``Base.metadata`` BEFORE
# ``async_test_engine`` runs ``create_all``.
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


# The single snapshot the fixture targets. Pinned (NOT today()) so the
# test stays deterministic across CI runs.
_SNAPSHOT = date(2026, 1, 1)


# ---------------------------------------------------------------------------
# Fixture rows: 13 vehicles spanning the dimensions required by T03.
# ---------------------------------------------------------------------------
#
# Distribution (asserted by the tests):
# - 3 makes: BMW (5 rows), AUDI (4 rows), MERCEDES-BENZ (4 rows).
# - 4 fuel_category buckets: diesel (4), petrol (4), electric (3), hybrid (2).
# - 2 counties (apskritis): KAU (6), VIL (7).
# - Production years 2018-2025 (8 distinct values; first row uses 2025
#   so it lands at the top of the default sort `-gamybos_metai`).
# - 2 dae_statusas codes: T (active, 10 rows), N (deregistered, 3 rows).
#
# Each row carries a deterministic 32-byte ``row_hash`` derived from its
# index so the composite PK ``(snapshot_date, row_hash)`` is unique. The
# ``soft_identity_hash`` is identical to ``row_hash`` here (the queries
# module never reads it; only ingestion / collision-count code does).


def _hash32(value: str) -> bytes:
    """Return a deterministic 32-byte SHA-256 digest for ``value``.

    Used to manufacture distinct ``row_hash`` / ``soft_identity_hash``
    values per fixture row without re-deriving them from the full
    69-column publisher payload (which is the ingest path's job, not
    the queries module's job).
    """

    return hashlib.sha256(value.encode("utf-8")).digest()


# Each fixture row carries (marke, fuel_category, apskritis_code,
# gamybos_metai, dae_statusas_code, komercinis_pav, rida, galia). The
# aggregation expectations below are computed directly from this table
# to keep the test self-documenting.


def _row(
    marke: str,
    fuel: str,
    county: str,
    year: int,
    status: str,
    model: str,
    rida: int,
    galia: int,
) -> dict[str, object]:
    return {
        "marke": marke,
        "fuel_category": fuel,
        "apskritis_code": county,
        "gamybos_metai": year,
        "dae_statusas_code": status,
        "komercinis_pav": model,
        "rida": rida,
        "galia": galia,
    }


_FIXTURE_ROWS: list[dict[str, object]] = [
    # 5 BMWs spanning all 4 fuel categories.
    _row("BMW", "diesel", "VIL", 2025, "T", "320d", 12000, 140),
    _row("BMW", "diesel", "KAU", 2024, "T", "520d", 28000, 165),
    _row("BMW", "petrol", "KAU", 2023, "T", "330i", 35000, 190),
    _row("BMW", "electric", "VIL", 2022, "T", "i4", 18000, 250),
    _row("BMW", "hybrid", "VIL", 2021, "T", "330e", 45000, 215),
    # 4 AUDIs spanning all 4 fuel categories.
    _row("AUDI", "diesel", "VIL", 2020, "T", "A4", 80000, 110),
    _row("AUDI", "petrol", "KAU", 2019, "N", "A6", 150000, 200),
    _row("AUDI", "electric", "VIL", 2024, "T", "Q4 e-tron", 9000, 230),
    _row("AUDI", "hybrid", "KAU", 2018, "N", "Q5 TFSI e", 90000, 220),
    # 4 Mercedes spanning diesel/petrol/electric (no hybrid Mercedes).
    _row("MERCEDES-BENZ", "diesel", "KAU", 2025, "T", "E 220 d", 5000, 145),
    _row("MERCEDES-BENZ", "petrol", "VIL", 2023, "T", "C 200", 22000, 150),
    _row("MERCEDES-BENZ", "petrol", "KAU", 2022, "N", "GLE 350", 75000, 190),
    _row("MERCEDES-BENZ", "electric", "VIL", 2021, "T", "EQC", 30000, 300),
]


async def _seed_lookup_tables(session: AsyncSession) -> dict[str, dict[str, int]]:
    """Insert the 4 lookup-table rows the fixture references.

    Returns a nested dict keyed by lookup-table name → ``code`` →
    ``id`` so the row-construction step below can resolve FKs without
    re-querying the DB.
    """

    apskritis_rows = [
        Apskritis(code="VIL", description_en="Vilnius"),
        Apskritis(code="KAU", description_en="Kaunas"),
    ]
    dae_statusas_rows = [
        DaeStatusas(code="T", description_en="Active"),
        DaeStatusas(code="N", description_en="Deregistered"),
    ]
    kategorija_klase_rows = [
        KategorijaKlase(code="M1", description_en="Passenger car"),
        KategorijaKlase(code="N1", description_en="Light commercial"),
    ]
    vald_tipas_rows = [
        ValdTipas(code="Fizinis", description_en="Natural person"),
        ValdTipas(code="Juridinis", description_en="Legal person"),
    ]

    for row in (
        *apskritis_rows,
        *dae_statusas_rows,
        *kategorija_klase_rows,
        *vald_tipas_rows,
    ):
        session.add(row)
    await session.flush()

    return {
        "apskritis": {r.code: r.id for r in apskritis_rows},
        "dae_statusas": {r.code: r.id for r in dae_statusas_rows},
        "kategorija_klase": {r.code: r.id for r in kategorija_klase_rows},
        "vald_tipas": {r.code: r.id for r in vald_tipas_rows},
    }


async def _seed_fixture(session: AsyncSession) -> None:
    """Seed the 4 lookup tables + 13 ``VehicleSnapshot`` rows + a
    succeeded ``ImportLog`` row so :func:`resolve_snapshot_date`
    surfaces ``_SNAPSHOT`` as the latest.
    """

    lookups = await _seed_lookup_tables(session)

    # All fixture rows share kategorija_klase=M1 / vald_tipas=Fizinis
    # — the queries under test don't filter on those, but the row
    # projection in T04 will join through them, and seeding with valid
    # FKs keeps the test forward-compatible with that join.
    kk_id = lookups["kategorija_klase"]["M1"]
    vt_id = lookups["vald_tipas"]["Fizinis"]

    for idx, row in enumerate(_FIXTURE_ROWS):
        marke = str(row["marke"])
        komercinis_pav = str(row["komercinis_pav"])
        h = _hash32(f"{idx}|{marke}|{komercinis_pav}")
        session.add(
            VehicleSnapshot(
                marke=marke,
                komercinis_pav=komercinis_pav,
                gamybos_metai=int(row["gamybos_metai"]),  # type: ignore[arg-type]
                rida=int(row["rida"]),  # type: ignore[arg-type]
                galia=int(row["galia"]),  # type: ignore[arg-type]
                fuel_category=str(row["fuel_category"]),
                apskritis_id=lookups["apskritis"][str(row["apskritis_code"])],
                dae_statusas_id=lookups["dae_statusas"][str(row["dae_statusas_code"])],
                kategorija_klase_id=kk_id,
                vald_tipas_id=vt_id,
                snapshot_date=_SNAPSHOT,
                row_hash=h,
                soft_identity_hash=h,
                soft_identity_collision_count=1,
                is_anonymized=False,
            )
        )

    # ``resolve_snapshot_date`` looks at ``import_log`` (NOT
    # ``vehicle_snapshots``) to find the latest succeeded snapshot.
    # Seed one row so the orchestrator's default-snapshot path works
    # without an explicit pin.
    from datetime import UTC, datetime

    session.add(
        ImportLog(
            snapshot_date=_SNAPSHOT,
            source_file_path="/test/fixture.csv",
            row_count_in=len(_FIXTURE_ROWS),
            row_count_loaded=len(_FIXTURE_ROWS),
            row_count_skipped=0,
            started_at=datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
            finished_at=datetime(2026, 1, 1, 12, 5, 0, tzinfo=UTC),
            status="succeeded",
        )
    )

    await session.flush()


# ---------------------------------------------------------------------------
# REQ-4: ``total`` aggregation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_total_aggregation_returns_row_count_for_snapshot(
    async_db_session: AsyncSession,
) -> None:
    """``total`` aggregation on the unfiltered fixture returns 13 (row count)."""

    from app.modules.vehicles.filters import FilterSpec, build_where_clause
    from app.modules.vehicles.queries import AGGREGATION_REGISTRY

    await _seed_fixture(async_db_session)
    where = build_where_clause(FilterSpec())

    result = await AGGREGATION_REGISTRY["total"](async_db_session, where, _SNAPSHOT)

    # The orchestrator unpacks `total` to a scalar int, but the
    # aggregation function itself may return either ``[{"count": int}]``
    # or just ``int`` — accept both shapes here.
    if isinstance(result, list):
        assert result == [{"count": 13}]
    else:
        assert result == 13


# ---------------------------------------------------------------------------
# REQ-4: ``by_marke_top_20`` aggregation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_by_marke_top_20_returns_makes_in_count_desc_order(
    async_db_session: AsyncSession,
) -> None:
    """``by_marke_top_20`` returns 3 rows ordered by count DESC.

    Fixture has BMW=5, AUDI=4, MERCEDES-BENZ=4 — BMW first; the AUDI /
    MERCEDES-BENZ tie-break order is not asserted (Postgres' default
    is undefined for ties; the response stays correct).
    """

    from app.modules.vehicles.filters import FilterSpec, build_where_clause
    from app.modules.vehicles.queries import AGGREGATION_REGISTRY

    await _seed_fixture(async_db_session)
    where = build_where_clause(FilterSpec())

    rows = await AGGREGATION_REGISTRY["by_marke_top_20"](
        async_db_session, where, _SNAPSHOT
    )

    assert len(rows) == 3
    # BMW first; the other two together total 8 with 4 each.
    assert rows[0] == {"marke": "BMW", "count": 5}
    others = sorted(rows[1:], key=lambda r: r["marke"])
    assert others == [
        {"marke": "AUDI", "count": 4},
        {"marke": "MERCEDES-BENZ", "count": 4},
    ]


# ---------------------------------------------------------------------------
# REQ-4: ``by_fuel_category`` aggregation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_by_fuel_category_returns_8_canonical_buckets(
    async_db_session: AsyncSession,
) -> None:
    """``by_fuel_category`` returns 8 rows in canonical fuel-category
    display order, zero-count buckets included.

    Fixture distribution: diesel=4, petrol=4, electric=3, hybrid=2;
    the other 4 canonical buckets (no_engine, petrol_gas,
    ice_unspecified, unknown) are absent → count=0.
    """

    from app.modules.vehicles.filters import FilterSpec, build_where_clause
    from app.modules.vehicles.queries import AGGREGATION_REGISTRY

    await _seed_fixture(async_db_session)
    where = build_where_clause(FilterSpec())

    rows = await AGGREGATION_REGISTRY["by_fuel_category"](
        async_db_session, where, _SNAPSHOT
    )

    # Canonical 8-bucket order from
    # ``app.modules.vehicles.stats._FUEL_CATEGORY_BUCKETS_ORDER``.
    expected_order = (
        "no_engine",
        "electric",
        "hybrid",
        "diesel",
        "petrol",
        "petrol_gas",
        "ice_unspecified",
        "unknown",
    )
    assert len(rows) == 8
    assert tuple(r["fuel_category"] for r in rows) == expected_order

    # English descriptions surface alongside.
    for row in rows:
        assert "fuel_category_description_en" in row
        assert isinstance(row["fuel_category_description_en"], str)
        assert row["fuel_category_description_en"]  # non-empty

    counts = {r["fuel_category"]: r["count"] for r in rows}
    assert counts["diesel"] == 4
    assert counts["petrol"] == 4
    assert counts["electric"] == 3
    assert counts["hybrid"] == 2
    assert counts["no_engine"] == 0
    assert counts["petrol_gas"] == 0
    assert counts["ice_unspecified"] == 0
    assert counts["unknown"] == 0


# ---------------------------------------------------------------------------
# REQ-4: ``by_apskritis`` aggregation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_by_apskritis_returns_counties_in_count_desc_order(
    async_db_session: AsyncSession,
) -> None:
    """``by_apskritis`` returns 2 rows ordered by count DESC.

    Fixture has VIL=7, KAU=6 — VIL first.
    """

    from app.modules.vehicles.filters import FilterSpec, build_where_clause
    from app.modules.vehicles.queries import AGGREGATION_REGISTRY

    await _seed_fixture(async_db_session)
    where = build_where_clause(FilterSpec())

    rows = await AGGREGATION_REGISTRY["by_apskritis"](async_db_session, where, _SNAPSHOT)

    assert len(rows) == 2
    assert rows[0] == {
        "apskritis_code": "VIL",
        "apskritis_description_en": "Vilnius",
        "count": 7,
    }
    assert rows[1] == {
        "apskritis_code": "KAU",
        "apskritis_description_en": "Kaunas",
        "count": 6,
    }


# ---------------------------------------------------------------------------
# REQ-2 + REQ-4: filter applied — ``marke ∈ {BMW}`` reduces every
# aggregation's count to BMW-only rows (5 BMWs).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_aggregations_respect_filter_clause(
    async_db_session: AsyncSession,
) -> None:
    """Filter ``marke ∈ {BMW}`` narrows every aggregation to the 5 BMW rows.

    BMW distribution within the fixture:
    - fuel_category: diesel=2, petrol=1, electric=1, hybrid=1 (total 5).
    - apskritis: VIL=3 (rows 1, 4, 5), KAU=2 (rows 2, 3).
    - total: 5.
    """

    from app.modules.vehicles.filters import FilterSpec, build_where_clause
    from app.modules.vehicles.queries import AGGREGATION_REGISTRY

    await _seed_fixture(async_db_session)
    spec = FilterSpec.model_validate({"marke": {"in": ["BMW"]}})
    where = build_where_clause(spec)

    total_result = await AGGREGATION_REGISTRY["total"](async_db_session, where, _SNAPSHOT)
    total = total_result if isinstance(total_result, int) else total_result[0]["count"]
    assert total == 5

    marke_rows = await AGGREGATION_REGISTRY["by_marke_top_20"](
        async_db_session, where, _SNAPSHOT
    )
    assert marke_rows == [{"marke": "BMW", "count": 5}]

    fuel_rows = await AGGREGATION_REGISTRY["by_fuel_category"](
        async_db_session, where, _SNAPSHOT
    )
    fuel_counts = {r["fuel_category"]: r["count"] for r in fuel_rows}
    assert fuel_counts["diesel"] == 2
    assert fuel_counts["petrol"] == 1
    assert fuel_counts["electric"] == 1
    assert fuel_counts["hybrid"] == 1
    # Remaining 4 buckets remain in the response with count=0.
    assert fuel_counts["no_engine"] == 0
    assert fuel_counts["petrol_gas"] == 0
    assert fuel_counts["ice_unspecified"] == 0
    assert fuel_counts["unknown"] == 0

    apskritis_rows = await AGGREGATION_REGISTRY["by_apskritis"](
        async_db_session, where, _SNAPSHOT
    )
    apskritis_counts = {r["apskritis_code"]: r["count"] for r in apskritis_rows}
    assert apskritis_counts == {"VIL": 3, "KAU": 2}


# ---------------------------------------------------------------------------
# REQ-3: ``query_vehicles`` orchestrator returns the full response shape.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_vehicles_returns_full_response_shape(
    async_db_session: AsyncSession,
) -> None:
    """The orchestrator returns the dict matching ``VehiclesQueryResponse``."""

    from app.modules.vehicles.filters import FilterSpec
    from app.modules.vehicles.queries import query_vehicles

    await _seed_fixture(async_db_session)

    result = await query_vehicles(
        async_db_session,
        spec=FilterSpec(),
        aggregations=["total", "by_marke_top_20", "by_fuel_category", "by_apskritis"],
        page=1,
        page_size=25,
        sort="-gamybos_metai",
        snapshot_date=None,
    )

    # Top-level shape — every required key present.
    expected_keys = {
        "snapshot_date",
        "applied_filters",
        "total",
        "aggregations",
        "items",
        "page",
        "page_size",
        "total_pages",
    }
    assert set(result.keys()) == expected_keys

    # Snapshot defaulted to the seeded ``_SNAPSHOT``.
    assert result["snapshot_date"] == _SNAPSHOT
    # Applied filters are echoed back as a FilterSpec.
    assert isinstance(result["applied_filters"], FilterSpec)
    # Total = full fixture row count.
    assert result["total"] == 13
    # Pagination math: 13 rows / 25 per page → 1 total page.
    assert result["page"] == 1
    assert result["page_size"] == 25
    assert result["total_pages"] == 1
    # All 13 rows fit on the single page.
    assert len(result["items"]) == 13

    # Aggregations dict carries all 4 requested keys.
    aggs = result["aggregations"]
    assert set(aggs.keys()) == {
        "total",
        "by_marke_top_20",
        "by_fuel_category",
        "by_apskritis",
    }
    # ``aggregations.total`` mirrors top-level total.
    aggs_total = (
        aggs["total"] if isinstance(aggs["total"], int) else aggs["total"][0]["count"]
    )
    assert aggs_total == 13


# ---------------------------------------------------------------------------
# REQ-4: orchestrator only computes the aggregations listed in the request.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_vehicles_only_computes_requested_aggregations(
    async_db_session: AsyncSession,
) -> None:
    """Requesting ``["total", "by_marke_top_20"]`` returns just those two
    keys in the ``aggregations`` dict — the other 2 registry entries are
    NOT computed."""

    from app.modules.vehicles.filters import FilterSpec
    from app.modules.vehicles.queries import query_vehicles

    await _seed_fixture(async_db_session)

    result = await query_vehicles(
        async_db_session,
        spec=FilterSpec(),
        aggregations=["total", "by_marke_top_20"],
        page=1,
        page_size=25,
        sort="-gamybos_metai",
        snapshot_date=None,
    )

    assert set(result["aggregations"].keys()) == {"total", "by_marke_top_20"}
    assert "by_fuel_category" not in result["aggregations"]
    assert "by_apskritis" not in result["aggregations"]


# ---------------------------------------------------------------------------
# REQ-3: pagination — page=2, page_size=5 returns rows 6-10 of the
# sorted result.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_vehicles_pagination_second_page(
    async_db_session: AsyncSession,
) -> None:
    """``page=2, page_size=5`` returns the second 5-row slice of the
    sorted fixture.

    With default sort ``-gamybos_metai`` over the 13-row fixture, the
    expected slice is rows 6-10 (1-indexed) when sorted by year DESC.
    """

    from app.modules.vehicles.filters import FilterSpec
    from app.modules.vehicles.queries import query_vehicles

    await _seed_fixture(async_db_session)

    # Page 1 establishes the canonical sorted order — the test pins
    # the page-2 result against the page-1 + page-2 concatenation
    # rather than re-deriving the tie-break order from the fixture
    # (Postgres' default is undefined for ties on year alone).
    page_1 = await query_vehicles(
        async_db_session,
        spec=FilterSpec(),
        aggregations=[],
        page=1,
        page_size=5,
        sort="-gamybos_metai",
        snapshot_date=None,
    )
    page_2 = await query_vehicles(
        async_db_session,
        spec=FilterSpec(),
        aggregations=[],
        page=2,
        page_size=5,
        sort="-gamybos_metai",
        snapshot_date=None,
    )
    page_3 = await query_vehicles(
        async_db_session,
        spec=FilterSpec(),
        aggregations=[],
        page=3,
        page_size=5,
        sort="-gamybos_metai",
        snapshot_date=None,
    )

    # Pagination math: 13 rows / 5 per page = ceil → 3 pages.
    assert page_1["total_pages"] == 3
    assert page_2["total_pages"] == 3
    assert page_3["total_pages"] == 3

    # Page sizes: 5 / 5 / 3 (last page is the remainder).
    assert len(page_1["items"]) == 5
    assert len(page_2["items"]) == 5
    assert len(page_3["items"]) == 3

    # No row appears on two pages — pagination is a strict partition.
    page_1_makes_models = [(r.marke, r.komercinis_pav) for r in page_1["items"]]
    page_2_makes_models = [(r.marke, r.komercinis_pav) for r in page_2["items"]]
    page_3_makes_models = [(r.marke, r.komercinis_pav) for r in page_3["items"]]
    overlap_12 = set(page_1_makes_models) & set(page_2_makes_models)
    overlap_23 = set(page_2_makes_models) & set(page_3_makes_models)
    assert not overlap_12
    assert not overlap_23
    # Union = full fixture.
    union = set(page_1_makes_models) | set(page_2_makes_models) | set(page_3_makes_models)
    assert len(union) == 13


# ---------------------------------------------------------------------------
# REQ-3: default sort ``-gamybos_metai`` returns rows in descending
# year order.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_vehicles_default_sort_is_descending_year(
    async_db_session: AsyncSession,
) -> None:
    """Default sort ``-gamybos_metai`` produces a non-increasing year sequence.

    Fixture years span 2018-2025; first row should land at 2025 (the
    fixture's two 2025-year rows tie-break to either, but both are the
    maximum)."""

    from app.modules.vehicles.filters import FilterSpec
    from app.modules.vehicles.queries import query_vehicles

    await _seed_fixture(async_db_session)

    result = await query_vehicles(
        async_db_session,
        spec=FilterSpec(),
        aggregations=[],
        page=1,
        page_size=25,
        sort="-gamybos_metai",
        snapshot_date=None,
    )

    years = [r.gamybos_metai for r in result["items"]]
    # All present, no NULL years in the fixture.
    assert all(isinstance(y, int) for y in years)
    # Strictly non-increasing (descending).
    assert years == sorted(years, reverse=True)
    # First row is the max year.
    assert years[0] == 2025
    # Last row is the min year (2018).
    assert years[-1] == 2018
