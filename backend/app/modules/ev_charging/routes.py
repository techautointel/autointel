"""EV charging bounded-context router (T06, T07).

T06 ships ``GET /api/v1/ev/stations`` — paginated list of stations
with the REQ-6 filter / bbox / pagination matrix and a 60 s Redis
cache wrapper.

T07 appends ``GET /api/v1/ev/stations/{id}`` — station detail with
connectors + ``recent_history`` (capped at 20 most-recent per
connector) per REQ-7, 60 s Redis cache, 404 with byte-exact
``{"detail": "station not found"}`` on unknown id.

T08 will append the stats endpoints to this same router.

Contract per spec REQ-6 + design.md + tasks.md T06:

- Auth: ``Depends(current_active_user)`` per ADR-0007. Anonymous → 401.
- Filters: ``operator`` / ``municipality`` / ``county`` /
  ``connector_type`` / ``current_type`` / ``status`` are multi-value
  via repeated query keys (FastAPI's ``Query(default_factory=list)``
  binds repeated keys to a ``list[str]``).
- ``bbox`` is a comma-separated 4-tuple ``minLng,minLat,maxLng,maxLat``
  parsed by the route.
- ``page`` / ``page_size`` use ``Page[T]`` bounds (``page >= 1``,
  ``page_size`` in ``[1, 100]``) — out-of-bounds input → 422.
- Cache: wraps the service call with a 60 s Redis entry keyed by
  ``ev:stations:<sorted-querystring>``. On hit the cached JSON blob is
  returned without consulting the DB; on miss the service computes the
  page, the JSON envelope is ``SETEX`` into Redis, then returned. Cache
  failures (Redis down) degrade to a fresh DB call — never fatal.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.db import get_db
from app.core.pagination import Page
from app.core.redis import get_redis_cache
from app.modules.auth.deps import current_active_user
from app.modules.ev_charging import services as ev_services
from app.modules.ev_charging.schemas import (
    EvConnectorTypeBucketResponse,
    EvMunicipalityBucketResponse,
    EvOperatorBucketResponse,
    EvStatsSummary,
    StationDetail,
    StationsListQuery,
    StationSummary,
)

if TYPE_CHECKING:
    import redis.asyncio
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.auth.models import User


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/ev", tags=["ev-charging"])


# Redis TTL for the ``/stations`` cache entry (REQ-6: 60 s, status-derived).
_STATIONS_CACHE_TTL = 60

# Redis TTL for the ``/stations/{id}`` cache entry (REQ-7: 60 s,
# status-derived because ``recent_history`` + ``latest_status`` come
# from ``ev_status_snapshot``).
_STATION_DETAIL_CACHE_TTL = 60

# Redis TTL for the ``/stats/summary`` cache entry (REQ-8: 60 s,
# status-derived — payload includes ``pct_available`` computed against
# the latest-per-connector status row).
_STATS_SUMMARY_CACHE_TTL = 60

# Redis TTL for the three ``/stats/by-*`` cache entries (REQ-9: 600 s,
# catalog-only — buckets are pure ``GROUP BY`` over ``ev_station`` /
# ``ev_connector``, no status join).
_STATS_BUCKET_CACHE_TTL = 600


def _station_detail_cache_key(station_id: int) -> str:
    """Build the deterministic Redis cache key for the detail route.

    Single-field key (the path id) — no query params on this route.
    """
    return f"ev:stations:{station_id}"


def _parse_bbox(raw: str | None) -> tuple[float, float, float, float] | None:
    """Parse the ``bbox=minLng,minLat,maxLng,maxLat`` query parameter.

    Returns ``None`` when ``raw`` is ``None`` (filter unset). On a
    malformed value (not 4 comma-separated floats, or ``min >= max``
    on either axis) raises ``HTTPException(422)``.
    """
    if raw is None:
        return None
    parts = raw.split(",")
    if len(parts) != 4:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "bbox must be 'minLng,minLat,maxLng,maxLat' (4 comma-separated floats)"
            ),
        )
    try:
        min_lng, min_lat, max_lng, max_lat = (float(p) for p in parts)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="bbox values must be numeric",
        ) from exc
    if min_lng > max_lng or min_lat > max_lat:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="bbox min coordinate must not exceed max",
        )
    return (min_lng, min_lat, max_lng, max_lat)


def _stations_cache_key(query: StationsListQuery) -> str:
    """Build the deterministic Redis cache key for a ``StationsListQuery``.

    The key encodes a sorted, deterministic form of the query so two
    requests with the same filters in different multi-value orderings
    still hit the same cache entry.
    """
    params: list[tuple[str, str]] = []
    for key, values in (
        ("operator", query.operator),
        ("municipality", query.municipality),
        ("county", query.county),
        ("connector_type", query.connector_type),
        ("current_type", query.current_type),
        ("status", query.status),
    ):
        for value in sorted(values):
            params.append((key, value))
    if query.bbox is not None:
        params.append(("bbox", ",".join(f"{coord:g}" for coord in query.bbox)))
    params.append(("page", str(query.page)))
    params.append(("page_size", str(query.page_size)))
    params.sort()
    return f"ev:stations:{urlencode(params)}"


async def _redis_get(redis_client: redis.asyncio.Redis | None, key: str) -> bytes | None:
    """Best-effort Redis GET — degrade to ``None`` on any error."""
    if redis_client is None:
        return None
    try:
        return await redis_client.get(key)
    except Exception as exc:
        logger.warning("ev stations cache GET failed for %s: %s", key, exc)
        return None


async def _redis_setex(
    redis_client: redis.asyncio.Redis | None,
    key: str,
    value: bytes,
    *,
    ttl: int,
) -> None:
    """Best-effort Redis SETEX — log + swallow errors."""
    if redis_client is None:
        return
    try:
        await redis_client.set(key, value, ex=ttl)
    except Exception as exc:
        logger.warning("ev stations cache SETEX failed for %s: %s", key, exc)


@router.get("/stations", response_model=Page[StationSummary])
async def list_stations(
    operator: Annotated[list[str], Query()] = [],  # noqa: B006 — FastAPI requires the literal default
    municipality: Annotated[list[str], Query()] = [],  # noqa: B006
    county: Annotated[list[str], Query()] = [],  # noqa: B006
    connector_type: Annotated[list[str], Query()] = [],  # noqa: B006
    current_type: Annotated[list[str], Query()] = [],  # noqa: B006
    status_: Annotated[list[str], Query(alias="status")] = [],  # noqa: B006 — ``status`` is the spec name
    bbox: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
    redis_client: redis.asyncio.Redis = Depends(get_redis_cache),
) -> Page[StationSummary]:
    """REQ-6: paginated stations list with filters / bbox / pagination.

    Returns a :class:`Page[StationSummary]` envelope. Multi-value
    filters accept repeated query keys (``?operator=A&operator=B``).
    ``bbox`` is a comma-separated ``minLng,minLat,maxLng,maxLat``
    string. Response is cached in Redis for 60 s under
    ``ev:stations:<sorted-querystring>``.
    """
    parsed_bbox = _parse_bbox(bbox)
    query = StationsListQuery(
        operator=operator,
        municipality=municipality,
        county=county,
        connector_type=connector_type,
        current_type=current_type,
        status=status_,
        bbox=parsed_bbox,
        page=page,
        page_size=page_size,
    )

    cache_key = _stations_cache_key(query)

    # Cache-hit fast path: short-circuit BEFORE the service is invoked
    # (REQ-6 acceptance — spy on ``ev_services.list_stations`` must
    # observe at most one call per unique key per TTL window).
    cached_blob = await _redis_get(redis_client, cache_key)
    if cached_blob is not None:
        try:
            return Page[StationSummary].model_validate_json(cached_blob)
        except Exception as exc:
            # Corrupt cache entry — log + refresh; never propagate.
            logger.warning(
                "ev stations cache payload at %s is malformed: %s; refreshing",
                cache_key,
                exc,
            )

    page_payload = await ev_services.list_stations(session, query)
    await _redis_setex(
        redis_client,
        cache_key,
        page_payload.model_dump_json().encode("utf-8"),
        ttl=_STATIONS_CACHE_TTL,
    )
    return page_payload


@router.get(
    "/stations/{station_id}",
    response_model=StationDetail,
    responses={404: {"description": "station not found"}},
)
async def get_station(
    station_id: int,
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
    redis_client: redis.asyncio.Redis = Depends(get_redis_cache),
) -> StationDetail:
    """REQ-7: one station with connectors + recent_history (≤20).

    Returns :class:`StationDetail` on success. Unknown id raises
    ``HTTPException(404, "station not found")`` so the body matches
    the spec acceptance literal ``{"detail": "station not found"}``
    byte-exact. Response is cached in Redis for 60 s under
    ``ev:stations:<id>``; cache failures (Redis down) degrade to a
    fresh DB call — never fatal, same contract as the list route.
    """
    cache_key = _station_detail_cache_key(station_id)

    cached_blob = await _redis_get(redis_client, cache_key)
    if cached_blob is not None:
        try:
            return StationDetail.model_validate_json(cached_blob)
        except Exception as exc:
            # Corrupt cache entry — log + refresh; never propagate.
            logger.warning(
                "ev station detail cache payload at %s is malformed: %s; refreshing",
                cache_key,
                exc,
            )

    detail = await ev_services.get_station(session, station_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="station not found",
        )

    await _redis_setex(
        redis_client,
        cache_key,
        detail.model_dump_json().encode("utf-8"),
        ttl=_STATION_DETAIL_CACHE_TTL,
    )
    return detail


# ---------------------------------------------------------------------------
# T08 — REQ-8 + REQ-9 stats endpoints
# ---------------------------------------------------------------------------


@router.get("/stats/summary", response_model=EvStatsSummary)
async def stats_summary(
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
    redis_client: redis.asyncio.Redis = Depends(get_redis_cache),
) -> EvStatsSummary:
    """REQ-8: KPI summary payload.

    Status-derived endpoint (``pct_available`` joins on the latest
    per-connector status snapshot), so the response is cached for 60 s.
    """
    cache_key = "ev:stats:summary"
    cached_blob = await _redis_get(redis_client, cache_key)
    if cached_blob is not None:
        try:
            return EvStatsSummary.model_validate_json(cached_blob)
        except Exception as exc:
            logger.warning(
                "ev stats summary cache payload at %s is malformed: %s; refreshing",
                cache_key,
                exc,
            )

    payload = await ev_services.stats_summary(session)
    await _redis_setex(
        redis_client,
        cache_key,
        payload.model_dump_json().encode("utf-8"),
        ttl=_STATS_SUMMARY_CACHE_TTL,
    )
    return payload


@router.get("/stats/by-operator", response_model=EvOperatorBucketResponse)
async def stats_by_operator(
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
    redis_client: redis.asyncio.Redis = Depends(get_redis_cache),
) -> EvOperatorBucketResponse:
    """REQ-9: stations + connectors grouped by ``operator_name``.

    Catalog-only endpoint (no status join), so the response is cached
    for 600 s (10 min). NULL bucket collapses to ``"Unknown"`` per
    spec acceptance.
    """
    cache_key = "ev:stats:by-operator"
    cached_blob = await _redis_get(redis_client, cache_key)
    if cached_blob is not None:
        try:
            return EvOperatorBucketResponse.model_validate_json(cached_blob)
        except Exception as exc:
            logger.warning(
                "ev stats by-operator cache payload at %s is malformed: %s; refreshing",
                cache_key,
                exc,
            )

    payload = await ev_services.stats_by_operator(session)
    await _redis_setex(
        redis_client,
        cache_key,
        payload.model_dump_json().encode("utf-8"),
        ttl=_STATS_BUCKET_CACHE_TTL,
    )
    return payload


@router.get("/stats/by-municipality", response_model=EvMunicipalityBucketResponse)
async def stats_by_municipality(
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
    redis_client: redis.asyncio.Redis = Depends(get_redis_cache),
) -> EvMunicipalityBucketResponse:
    """REQ-9: stations + connectors grouped by ``municipality``.

    Catalog-only endpoint — cache TTL = 600 s.
    """
    cache_key = "ev:stats:by-municipality"
    cached_blob = await _redis_get(redis_client, cache_key)
    if cached_blob is not None:
        try:
            return EvMunicipalityBucketResponse.model_validate_json(cached_blob)
        except Exception as exc:
            logger.warning(
                "ev stats by-municipality cache payload at %s is malformed: %s;"
                " refreshing",
                cache_key,
                exc,
            )

    payload = await ev_services.stats_by_municipality(session)
    await _redis_setex(
        redis_client,
        cache_key,
        payload.model_dump_json().encode("utf-8"),
        ttl=_STATS_BUCKET_CACHE_TTL,
    )
    return payload


@router.get(
    "/stats/by-connector-type",
    response_model=EvConnectorTypeBucketResponse,
)
async def stats_by_connector_type(
    user: User = Depends(current_active_user),  # noqa: ARG001 — auth gate
    session: AsyncSession = Depends(get_db),
    redis_client: redis.asyncio.Redis = Depends(get_redis_cache),
) -> EvConnectorTypeBucketResponse:
    """REQ-9: stations + connectors grouped by ``connector_type``.

    Catalog-only endpoint — cache TTL = 600 s.
    """
    cache_key = "ev:stats:by-connector-type"
    cached_blob = await _redis_get(redis_client, cache_key)
    if cached_blob is not None:
        try:
            return EvConnectorTypeBucketResponse.model_validate_json(cached_blob)
        except Exception as exc:
            logger.warning(
                "ev stats by-connector-type cache payload at %s is malformed: %s;"
                " refreshing",
                cache_key,
                exc,
            )

    payload = await ev_services.stats_by_connector_type(session)
    await _redis_setex(
        redis_client,
        cache_key,
        payload.model_dump_json().encode("utf-8"),
        ttl=_STATS_BUCKET_CACHE_TTL,
    )
    return payload


__all__ = ["router"]
