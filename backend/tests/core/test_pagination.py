"""Unit tests for ``app.core.pagination`` (REQ-1, REQ-2, REQ-3).

Covers the canonical list-endpoint primitives shipped by the
table-foundation spec:

* ``Page[T]`` — Pydantic v2 generic response envelope (REQ-2).
* ``TableQuery`` — parsed query-parameter contract (REQ-1).
* ``table_query(*, allowed_sort_columns, allowed_filter_columns)`` —
  FastAPI dependency factory enforcing per-endpoint column whitelists
  with HTTP 422 on violations (REQ-3).
* ``paginate_query(stmt, query, *, sortable, filterable)`` — pure
  ``select(...)`` decorator that composes ``WHERE`` / ``ORDER BY`` /
  ``LIMIT`` / ``OFFSET`` from a ``TableQuery``.

The tests construct an ad-hoc FastAPI app via ``TestClient`` for the
422 / parsing cases (so the ``Request``-driven dependency is exercised
end-to-end), and a literal ``select(literal_column(...))`` for the
``paginate_query`` SQL-generation case.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError
from sqlalchemy import literal_column, select

from app.core.pagination import (
    Page,
    TableQuery,
    paginate_query,
    table_query,
)

# ---------------------------------------------------------------------------
# REQ-2: Page[T] envelope
# ---------------------------------------------------------------------------


def test_page_envelope_round_trip_through_json() -> None:
    """REQ-2: ``Page[dict[str, Any]]`` round-trips JSON to the four-key shape.

    Asserts that the parameterised generic accepts concrete data and that
    serializing then deserializing preserves the canonical envelope.
    """
    page: Page[dict[str, Any]] = Page[dict[str, Any]](
        items=[{"a": 1}], total=1, page=1, page_size=25
    )
    dumped = page.model_dump()
    assert set(dumped.keys()) == {"items", "total", "page", "page_size"}
    assert dumped == {"items": [{"a": 1}], "total": 1, "page": 1, "page_size": 25}

    # JSON round-trip — proves Pydantic v2 generic syntax (NOT v1 GenericModel).
    payload = json.loads(page.model_dump_json())
    rehydrated = Page[dict[str, Any]].model_validate(payload)
    assert rehydrated.items == [{"a": 1}]
    assert rehydrated.total == 1


def test_page_envelope_with_concrete_row_type() -> None:
    """REQ-2: parameterising ``Page`` with a concrete BaseModel works.

    Demonstrates the v2 generic path — if an implementer regressed to v1
    ``GenericModel``, ``Page[ConcreteRow]`` would fail at parameterise-time.
    """

    class ConcreteRow(BaseModel):
        id: int
        name: str

    page = Page[ConcreteRow](
        items=[ConcreteRow(id=1, name="first")],
        total=1,
        page=1,
        page_size=25,
    )
    dumped = page.model_dump()
    assert dumped["items"] == [{"id": 1, "name": "first"}]
    assert dumped["total"] == 1


def test_page_envelope_empty_serializes_to_empty_list() -> None:
    """REQ-2: an empty page is ``{"items": [], "total": 0, ...}`` — never null/204."""
    page: Page[Any] = Page[Any](items=[], total=0, page=1, page_size=25)
    dumped = page.model_dump()
    assert dumped == {"items": [], "total": 0, "page": 1, "page_size": 25}
    assert dumped["items"] == []  # explicit: never None


# ---------------------------------------------------------------------------
# REQ-1: TableQuery defaults + bounds + single-column-sort invariant
# ---------------------------------------------------------------------------


def test_table_query_defaults() -> None:
    """REQ-1: bare ``TableQuery()`` matches the documented defaults."""
    q = TableQuery()
    assert q.page == 1
    assert q.page_size == 25
    assert q.sort is None
    assert q.search is None
    assert q.filters == {}


@pytest.mark.parametrize("bad_page", [0, -1])
def test_table_query_rejects_page_below_one(bad_page: int) -> None:
    """REQ-1: ``page < 1`` raises ``ValidationError``."""
    with pytest.raises(ValidationError):
        TableQuery(page=bad_page)


@pytest.mark.parametrize("bad_page_size", [0, 101])
def test_table_query_rejects_page_size_out_of_bounds(bad_page_size: int) -> None:
    """REQ-1: ``page_size < 1`` or ``> 100`` raises ``ValidationError``."""
    with pytest.raises(ValidationError):
        TableQuery(page_size=bad_page_size)


def test_table_query_rejects_multi_column_sort() -> None:
    """REQ-1: ``sort`` containing a comma raises (single-column only in v1)."""
    with pytest.raises(ValidationError):
        TableQuery(sort="a,b")


def test_table_query_accepts_descending_sort() -> None:
    """REQ-1: ``sort="-name"`` is the descending wire form, accepted as-is."""
    q = TableQuery(sort="-name")
    assert q.sort == "-name"


# ---------------------------------------------------------------------------
# REQ-3: dependency factory + whitelist 422s
# ---------------------------------------------------------------------------


def _make_probe_app(allowed_sort: set[str], allowed_filter: set[str]) -> TestClient:
    """Build a one-route FastAPI app exposing the dependency for testing."""
    app = FastAPI()
    dep = table_query(
        allowed_sort_columns=allowed_sort,
        allowed_filter_columns=allowed_filter,
    )

    @app.get("/probe")
    def probe(q: TableQuery = Depends(dep)) -> dict[str, Any]:
        return q.model_dump()

    return TestClient(app)


def test_dependency_rejects_unknown_sort_column_with_422() -> None:
    """REQ-3: ``?sort=brand`` against a whitelist of ``{"name"}`` → 422."""
    client = _make_probe_app(allowed_sort={"name"}, allowed_filter={"region"})
    r = client.get("/probe", params={"sort": "brand"})
    assert r.status_code == 422
    body = r.json()
    # The offending column name must appear in the detail payload.
    assert "brand" in json.dumps(body)


def test_dependency_rejects_unknown_filter_column_with_422() -> None:
    """REQ-3: ``?filter[country]=lt`` against a whitelist of ``{"region"}`` → 422."""
    client = _make_probe_app(allowed_sort={"name"}, allowed_filter={"region"})
    # httpx encodes brackets in the path — use a raw string to be explicit.
    r = client.get("/probe?filter[country]=lt")
    assert r.status_code == 422
    body = r.json()
    assert "country" in json.dumps(body)


def test_dependency_accepts_descending_sort_with_whitelisted_column() -> None:
    """REQ-3: ``?sort=-name`` against ``{"name"}`` → 200 + parsed sort=-name."""
    client = _make_probe_app(allowed_sort={"name"}, allowed_filter={"region"})
    r = client.get("/probe", params={"sort": "-name"})
    assert r.status_code == 200
    body = r.json()
    assert body["sort"] == "-name"


def test_dependency_parses_multiple_filter_params() -> None:
    """REQ-1: ``?filter[region]=Vilnius&filter[brand]=BMW`` parses to dict."""
    client = _make_probe_app(
        allowed_sort={"name"},
        allowed_filter={"region", "brand"},
    )
    r = client.get("/probe?filter[region]=Vilnius&filter[brand]=BMW")
    assert r.status_code == 200
    body = r.json()
    assert body["filters"] == {"region": "Vilnius", "brand": "BMW"}


def test_dependency_surfaces_multi_column_sort_as_422() -> None:
    """REQ-1: a comma-separated sort surfaces as 422 (not a 500)."""
    client = _make_probe_app(
        allowed_sort={"a", "b"},
        allowed_filter=set(),
    )
    r = client.get("/probe", params={"sort": "a,b"})
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# paginate_query helper — SQL composition
# ---------------------------------------------------------------------------


def test_paginate_query_emits_limit_offset_order_by_and_where() -> None:
    """``paginate_query`` decorates a ``select(...)`` with the four clauses.

    Compiles via ``literal_binds=True`` and asserts the rendered SQL string
    contains the expected fragments. Pure stmt transformation — no DB.
    """
    stmt = select(
        literal_column("id"),
        literal_column("name"),
        literal_column("region"),
    )
    out = paginate_query(
        stmt,
        TableQuery(
            page=2,
            page_size=10,
            sort="-name",
            filters={"region": "Vilnius"},
        ),
        sortable={"name"},
        filterable={"region"},
    )
    compiled = str(out.compile(compile_kwargs={"literal_binds": True}))
    assert "LIMIT 10" in compiled
    assert "OFFSET 10" in compiled
    assert "ORDER BY name DESC" in compiled
    # WHERE clause references the region column with the literal value.
    assert "region" in compiled
    assert "Vilnius" in compiled


def test_paginate_query_default_no_sort_no_filter() -> None:
    """A bare ``TableQuery()`` adds only LIMIT + OFFSET (no ORDER BY / WHERE)."""
    stmt = select(literal_column("id"))
    out = paginate_query(
        stmt,
        TableQuery(),
        sortable={"id"},
        filterable=set(),
    )
    compiled = str(out.compile(compile_kwargs={"literal_binds": True}))
    assert "LIMIT 25" in compiled
    assert "OFFSET 0" in compiled
    assert "ORDER BY" not in compiled
    assert "WHERE" not in compiled


def test_paginate_query_skips_non_whitelisted_filter() -> None:
    """Filters not in the ``filterable`` set are silently dropped (defense-in-depth).

    The dependency factory already 422s on unknown filter columns; this is
    a second-line guard for callers that build a ``TableQuery`` directly.
    """
    stmt = select(literal_column("id"))
    out = paginate_query(
        stmt,
        TableQuery(filters={"unauthorized": "x"}),
        sortable=set(),
        filterable=set(),  # nothing whitelisted → filter is dropped
    )
    compiled = str(out.compile(compile_kwargs={"literal_binds": True}))
    assert "WHERE" not in compiled


def test_paginate_query_ascending_sort() -> None:
    """``sort="name"`` (no leading dash) renders ``ORDER BY name ASC``."""
    stmt = select(literal_column("id"), literal_column("name"))
    out = paginate_query(
        stmt,
        TableQuery(sort="name"),
        sortable={"name"},
        filterable=set(),
    )
    compiled = str(out.compile(compile_kwargs={"literal_binds": True}))
    assert "ORDER BY name ASC" in compiled
