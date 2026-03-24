"""Cross-cutting pagination primitives for FastAPI list endpoints.

Ships the canonical wire contract used by every list endpoint adopting
the table-foundation contract (REQ-1 / REQ-2 / REQ-3):

* :class:`Page` — Pydantic v2 generic response envelope
  (``{ items, total, page, page_size }``). Reused as the response model
  by every adopting list endpoint.
* :class:`TableQuery` — parsed canonical query parameters
  (``page``, ``page_size``, ``sort``, ``search``, ``filters``). Built by
  the :func:`table_query` dependency factory; route handlers consume it.
* :func:`table_query` — FastAPI dependency factory that takes per-route
  whitelists for sort + filter columns and returns a callable suitable
  for ``Depends(...)``. Rejects non-whitelisted columns with HTTP 422
  whose ``detail`` names the offending column.
* :func:`paginate_query` — pure ``select(...)`` decorator that composes
  ``WHERE`` (per whitelisted filter), ``ORDER BY`` (per whitelisted
  sort), ``LIMIT`` and ``OFFSET`` onto a SQLAlchemy ``Select``.

This module lives under ``app.core`` (cross-cutting per ADR-0003) — NOT
under ``app.modules.<feature>``. It has no DB / network side effects at
import time; mirrors the import-discipline pattern in
``app.modules.settings.routes``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Generic, TypeVar

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Select, asc, desc, literal_column

if TYPE_CHECKING:
    from collections.abc import Callable

T = TypeVar("T")


class Page(BaseModel, Generic[T]):  # noqa: UP046 — Pydantic v2 generics use Generic[T], NOT PEP 695 syntax
    """Canonical list-endpoint response envelope (REQ-2).

    Pydantic v2 generic — parameterise as ``Page[ConcreteRow]`` at the
    consumer site. Field bounds match the spec: ``total`` is a count
    and is always non-negative; ``page`` is 1-indexed; ``page_size`` is
    bounded ``[1, 100]`` so the cap is enforced at the type level.
    """

    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)


class TableQuery(BaseModel):
    """Parsed canonical query parameters (REQ-1, REQ-3).

    Consumed by adopting list endpoints — fields mirror the
    ``frontend/src/lib/table.ts`` ``TableQuery`` type so the
    URL ↔ wire contract is symmetric.

    Single-column sort invariant (REQ-1): ``sort`` containing a comma
    raises a Pydantic ``ValidationError`` (FastAPI surfaces 422). The
    column-name itself is whitelisted by :func:`table_query`, not here,
    so this model is reusable in non-FastAPI contexts.
    """

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)
    sort: str | None = None
    search: str | None = None
    filters: dict[str, str] = Field(default_factory=dict)

    @field_validator("sort")
    @classmethod
    def _single_column_sort(cls, value: str | None) -> str | None:
        """REQ-1: reject comma-separated sort values (single-column only in v1)."""
        if value is not None and "," in value:
            raise ValueError("multi-column sort is not supported in v1")
        return value


def table_query(
    *,
    allowed_sort_columns: set[str],
    allowed_filter_columns: set[str],
) -> Callable[[Request], TableQuery]:
    """Build a FastAPI dependency that parses + whitelists a :class:`TableQuery`.

    The returned callable accepts FastAPI's :class:`Request` and:

    1. Iterates ``request.query_params.multi_items()`` to find
       ``filter[<col>]=<v>`` keys (FastAPI's native ``Query(...)`` does
       not support bracket-keyed names ergonomically).
    2. Validates every filter column appears in ``allowed_filter_columns``
       — a non-whitelisted column raises ``HTTPException(422)`` with the
       offending column name in ``detail`` (REQ-3).
    3. Validates the sort column (after stripping a leading ``-``) is in
       ``allowed_sort_columns`` — same 422 treatment.
    4. Constructs a :class:`TableQuery`; the model's own validators
       enforce the page / page-size bounds and the single-column-sort
       invariant. ``ValueError`` from the validator surfaces as 422.

    Adopting routes wire it as::

        from app.core.pagination import table_query, TableQuery

        deps = table_query(
            allowed_sort_columns={"name"},
            allowed_filter_columns={"region"},
        )

        @router.get("/things", response_model=Page[ThingRow])
        def list_things(query: TableQuery = Depends(deps)) -> Page[ThingRow]:
            ...
    """

    def _dependency(request: Request) -> TableQuery:
        params = request.query_params

        # --- Parse filter[<col>]=<v> via multi_items() so duplicate brackets
        # do NOT collapse and we can validate each column against the whitelist.
        filters: dict[str, str] = {}
        for key, value in params.multi_items():
            if key.startswith("filter[") and key.endswith("]"):
                column = key[len("filter[") : -1]
                if column not in allowed_filter_columns:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Unknown filter column: {column!r}",
                    )
                filters[column] = value

        # --- Validate the sort column (sans leading '-') against the whitelist.
        sort = params.get("sort")
        if sort is not None and "," not in sort:
            naked = sort.removeprefix("-")
            if naked and naked not in allowed_sort_columns:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unknown sort column: {naked!r}",
                )

        # --- Build the TableQuery; let Pydantic validators raise on bounds /
        # comma-in-sort. We translate ValueError → 422 so the dependency
        # surfaces the constraint failure consistently with the whitelist 422s.
        try:
            page_raw = params.get("page")
            page_size_raw = params.get("page_size")
            return TableQuery(
                page=int(page_raw) if page_raw is not None else 1,
                page_size=int(page_size_raw) if page_size_raw is not None else 25,
                sort=sort,
                search=params.get("search"),
                filters=filters,
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return _dependency


def paginate_query(
    stmt: Select[Any],
    query: TableQuery,
    *,
    sortable: set[str],
    filterable: set[str],
) -> Select[Any]:
    """Decorate a ``select(...)`` with WHERE / ORDER BY / LIMIT / OFFSET.

    Pure stmt transformation — no DB execution. Consumers pass the
    resulting :class:`Select` to their async session as usual.

    Whitelist semantics mirror :func:`table_query`: filters / sort
    columns NOT in ``filterable`` / ``sortable`` are silently dropped
    (defense in depth — the dependency factory is the primary 422
    boundary, but a caller building a :class:`TableQuery` directly
    should never produce SQL referencing a non-whitelisted column).
    """
    out = stmt

    # --- WHERE clauses, one per whitelisted filter (equality only in v1).
    for column, value in query.filters.items():
        if column in filterable:
            out = out.where(literal_column(column) == value)

    # --- ORDER BY for the whitelisted sort column (asc/desc).
    if query.sort:
        descending = query.sort.startswith("-")
        column_name = query.sort.removeprefix("-")
        if column_name in sortable:
            direction = desc if descending else asc
            out = out.order_by(direction(literal_column(column_name)))

    # --- LIMIT + OFFSET — page is 1-indexed.
    out = out.limit(query.page_size).offset((query.page - 1) * query.page_size)
    return out


__all__ = ["Page", "TableQuery", "paginate_query", "table_query"]
