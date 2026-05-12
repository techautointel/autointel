"""Pydantic v2 request/response schemas for ``/api/v1/ev/*`` (T06+).

T06 ships :class:`StationsListQuery` and :class:`StationSummary` —
the query-parameter envelope and the per-row payload for
``GET /api/v1/ev/stations``. Later tasks (T07, T08) extend this
module with the station-detail / stats schemas.

Wire format is snake_case verbatim — same convention the
``vehicles`` / ``parts`` modules already established so the frontend
snake_case wire types map byte-identically.
"""

from __future__ import annotations

from datetime import (  # noqa: TC003 — runtime-resolved by Pydantic for ISO-8601 coercion
    datetime,
)
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Allowed values for the latest-status filter (REQ-6 acceptance — the
# 5-value enum the publisher uses; unseen values are stored verbatim
# but cannot be filtered against unless the caller supplies them as
# strings, which the route accepts by typing ``status`` as ``list[str]``).
EV_CURRENT_TYPES: tuple[Literal["AC", "DC"], ...] = ("AC", "DC")


class StationSummary(BaseModel):
    """REQ-6: one row in the ``Page[StationSummary]`` envelope.

    Eleven fields per the spec acceptance — ``id`` / ``site_id`` /
    ``operator_name`` / ``address`` / ``municipality`` / ``county`` /
    ``latitude`` / ``longitude`` / ``connector_count`` /
    ``available_count`` / ``latest_status_observed_at``.

    ``connector_count`` is the live count of catalog connectors per
    station (the ``ev_connector`` JOIN); ``available_count`` is the
    count of those connectors whose latest ``ev_status_snapshot.status``
    equals ``AVAILABLE``. ``latest_status_observed_at`` is the most
    recent ``observed_at`` across all the station's connectors — null
    when no status snapshots have landed.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: str
    operator_name: str | None
    address: str | None
    municipality: str | None
    county: str | None
    latitude: float | None
    longitude: float | None
    connector_count: int
    available_count: int
    latest_status_observed_at: datetime | None


class StationsListQuery(BaseModel):
    """REQ-6: parsed ``GET /api/v1/ev/stations`` query parameters.

    Routes consume this as a non-FastAPI helper (FastAPI binds the
    individual ``Query(...)`` parameters in the handler signature and
    constructs this model). The model lives here so the service signature
    can take a single typed envelope and the cache wrapper can hash a
    stable serialisation.

    Multi-value filters (``operator``, ``municipality``, ``county``,
    ``connector_type``, ``current_type``, ``status``) are normalised
    to ``list[str]``. An empty list means "no filter" — the service
    treats ``None`` and ``[]`` identically.

    ``bbox`` is a 4-tuple ``(min_lng, min_lat, max_lng, max_lat)``
    when provided. The route parser splits the comma-separated string
    into floats; this model just carries the parsed tuple.

    ``page`` / ``page_size`` mirror ``app.core.pagination.Page[T]``
    bounds (``page >= 1``, ``page_size`` in ``[1, 100]``). The route
    surfaces 422 on out-of-bounds input by binding the Query params
    to the same constraints.
    """

    model_config = ConfigDict(frozen=True)

    operator: list[str] = Field(default_factory=list)
    municipality: list[str] = Field(default_factory=list)
    county: list[str] = Field(default_factory=list)
    connector_type: list[str] = Field(default_factory=list)
    current_type: list[str] = Field(default_factory=list)
    status: list[str] = Field(default_factory=list)
    bbox: tuple[float, float, float, float] | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=100)


__all__ = [
    "EV_CURRENT_TYPES",
    "StationSummary",
    "StationsListQuery",
]
