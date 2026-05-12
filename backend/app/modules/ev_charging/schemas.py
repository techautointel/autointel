"""Pydantic v2 request/response schemas for ``/api/v1/ev/*`` (T06+).

T06 ships :class:`StationsListQuery` and :class:`StationSummary` —
the query-parameter envelope and the per-row payload for
``GET /api/v1/ev/stations``.

T07 appends :class:`RecentStatusItem`, :class:`ConnectorDetail`, and
:class:`StationDetail` — the nested response payload for
``GET /api/v1/ev/stations/{id}``. The shapes match the REQ-7
acceptance JSON literal byte-exact: top-level keys are ``id`` /
``site_id`` / ``station_id`` / ``operator_name`` / ``operator_phone``
/ ``operator_url`` / ``address`` / ``municipality`` / ``county`` /
``latitude`` / ``longitude`` / ``last_updated`` / ``connectors``, with
each connector carrying ``id`` / ``connector_index`` /
``connector_type`` / ``power_kw`` / ``current_type`` / ``voltage`` /
``amperage`` / ``latest_status`` / ``latest_status_observed_at`` /
``recent_history``, and each ``recent_history`` row carrying
``status`` / ``observed_at``. ``recent_history`` is capped at the 20
most-recent snapshots per connector at the service layer (REQ-7).

Later T08 extends this module further with the stats schemas.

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


class RecentStatusItem(BaseModel):
    """REQ-7: one row inside a connector's ``recent_history`` array.

    Only the two fields the spec acceptance lists — ``status`` (verbatim
    from ``ev_status_snapshot.status``, the publisher's free-form text
    column per Pre-resolved decision §7) and ``observed_at`` (ISO-8601
    timestamp from ``ev_status_snapshot.observed_at``).
    """

    model_config = ConfigDict(from_attributes=True)

    status: str
    observed_at: datetime


class ConnectorDetail(BaseModel):
    """REQ-7: one connector inside a :class:`StationDetail` response.

    Ten fields per the spec acceptance literal:

    - ``id`` / ``connector_index`` / ``connector_type`` / ``power_kw`` /
      ``current_type`` / ``voltage`` / ``amperage`` — copied verbatim
      from the ``ev_connector`` row.
    - ``latest_status`` / ``latest_status_observed_at`` — the most recent
      ``ev_status_snapshot`` row for this connector (null when no
      snapshots exist for the connector).
    - ``recent_history`` — the 20 most recent snapshots in
      ``observed_at DESC`` order. Empty list when no snapshots exist.

    ``power_kw`` is :class:`float` on the wire even though the column
    is ``NUMERIC(6,2)`` — JSON has no decimal type and the dashboard
    consumers do not need byte-exact decimal arithmetic. Pydantic v2
    coerces ``Decimal -> float`` for serialisation.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    connector_index: int
    connector_type: str | None
    power_kw: float | None
    current_type: str | None
    voltage: int | None
    amperage: int | None
    latest_status: str | None
    latest_status_observed_at: datetime | None
    recent_history: list[RecentStatusItem] = Field(default_factory=list)


class StationDetail(BaseModel):
    """REQ-7: the ``GET /api/v1/ev/stations/{id}`` response envelope.

    Thirteen top-level fields per the spec acceptance literal:

    - Station identity: ``id`` / ``site_id`` / ``station_id``.
    - Operator: ``operator_name`` / ``operator_phone`` / ``operator_url``.
    - Location: ``address`` / ``municipality`` / ``county`` /
      ``latitude`` / ``longitude``.
    - Provenance: ``last_updated`` (the publisher's last-updated
      timestamp on the station row).
    - Connectors: ``connectors`` — list of :class:`ConnectorDetail`,
      ordered by ``connector_index`` ascending so the frontend renders
      them deterministically.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: str
    station_id: str
    operator_name: str | None
    operator_phone: str | None
    operator_url: str | None
    address: str | None
    municipality: str | None
    county: str | None
    latitude: float | None
    longitude: float | None
    last_updated: datetime | None
    connectors: list[ConnectorDetail] = Field(default_factory=list)


__all__ = [
    "EV_CURRENT_TYPES",
    "ConnectorDetail",
    "RecentStatusItem",
    "StationDetail",
    "StationSummary",
    "StationsListQuery",
]
