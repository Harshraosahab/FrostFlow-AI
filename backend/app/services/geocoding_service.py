"""OpenStreetMap Nominatim geocoding service with rate limiting and caching."""

import asyncio
import math
import time
from typing import Any, Optional

import httpx

from app.core.config import get_settings
from app.schemas.geo import GeocodeCandidate, GeocodeResponse
from app.schemas.relief_request import (
    LocationPrecision,
    LocationSource,
    normalize_location_text,
)

_SUCCESS_CACHE_TTL_SECONDS = 3600.0
_FAILURE_CACHE_TTL_SECONDS = 60.0
_MIN_NOMINATIM_INTERVAL_SECONDS = 1.05

_geocode_cache: dict[str, tuple[float, float, GeocodeResponse]] = {}
_rate_limit_lock = asyncio.Lock()
_last_request_monotonic: float = 0.0


def clear_geocode_cache() -> None:
    """Clear the in-memory geocoding lookup cache (used in tests and admin resets)."""
    _geocode_cache.clear()


def reset_rate_limiter_for_tests() -> None:
    """Reset the last Nominatim call timestamp for deterministic unit tests."""
    global _last_request_monotonic
    _last_request_monotonic = 0.0


def _infer_precision(raw_item: dict[str, Any]) -> LocationPrecision:
    """Map Nominatim object classification metadata to a conservative precision tier."""
    addresstype = str(raw_item.get("addresstype") or "").strip().lower()
    osm_type_label = str(raw_item.get("type") or "").strip().lower()
    osm_class = str(raw_item.get("class") or "").strip().lower()
    hint = addresstype or osm_type_label

    if hint in {"house", "building", "amenity", "hospital", "clinic", "school", "shelter"}:
        return LocationPrecision.EXACT
    if osm_class in {"amenity", "building", "healthcare"}:
        return LocationPrecision.EXACT
    if hint in {
        "road",
        "street",
        "residential",
        "suburb",
        "neighbourhood",
        "quarter",
        "village",
        "town",
        "hamlet",
        "locality",
    }:
        return LocationPrecision.LOCALITY
    if hint in {"city", "municipality", "borough"}:
        return LocationPrecision.CITY
    if hint in {"county", "district", "state_district", "state", "province", "region"}:
        return LocationPrecision.DISTRICT
    return LocationPrecision.UNKNOWN


def _parse_candidate(raw_item: Any) -> Optional[GeocodeCandidate]:
    """Validate and normalize a single external Nominatim result object."""
    if not isinstance(raw_item, dict):
        return None

    display_name = str(raw_item.get("display_name") or "").strip()
    if not display_name:
        return None

    try:
        latitude = float(raw_item["lat"])
        longitude = float(raw_item["lon"])
    except (KeyError, TypeError, ValueError):
        return None

    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None

    importance_val: Optional[float] = None
    raw_importance = raw_item.get("importance")
    if raw_importance is not None:
        try:
            parsed_importance = float(raw_importance)
            if math.isfinite(parsed_importance):
                importance_val = round(parsed_importance, 4)
        except (TypeError, ValueError):
            importance_val = None

    osm_type = raw_item.get("osm_type")
    return GeocodeCandidate(
        display_name=display_name,
        latitude=round(latitude, 6),
        longitude=round(longitude, 6),
        precision=_infer_precision(raw_item),
        source=LocationSource.GEOCODING_PROVIDER,
        osm_type=str(osm_type) if osm_type else None,
        importance=importance_val,
    )


async def _respect_nominatim_rate_limit() -> None:
    """Ensure at least 1.05 seconds between outbound Nominatim HTTP requests."""
    global _last_request_monotonic
    async with _rate_limit_lock:
        now = time.monotonic()
        elapsed = now - _last_request_monotonic
        if _last_request_monotonic > 0.0 and elapsed < _MIN_NOMINATIM_INTERVAL_SECONDS:
            await asyncio.sleep(_MIN_NOMINATIM_INTERVAL_SECONDS - elapsed)
        _last_request_monotonic = time.monotonic()


async def geocode_location(location_query: str) -> GeocodeResponse:
    """Look up candidate coordinates for an explicit location string via Nominatim.

    Successful, empty, ambiguous, and transient failure outcomes are cached in memory
    to comply with Nominatim usage policies and keep the dashboard responsive.
    """
    cleaned_query = " ".join(location_query.strip().split())
    cache_key = normalize_location_text(cleaned_query)
    now = time.monotonic()

    cached_entry = _geocode_cache.get(cache_key)
    if cached_entry is not None:
        cached_at, ttl, cached_response = cached_entry
        if (now - cached_at) < ttl:
            return cached_response.model_copy(update={"cached": True})
        _geocode_cache.pop(cache_key, None)

    settings = get_settings()
    url = f"{settings.nominatim_base_url.rstrip('/')}/search"
    headers = {
        "User-Agent": settings.nominatim_user_agent,
        "Accept": "application/json",
    }
    params = {
        "q": cleaned_query,
        "format": "jsonv2",
        "addressdetails": 1,
        "limit": 5,
    }

    await _respect_nominatim_rate_limit()

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(url, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError):
        failure_result = GeocodeResponse(
            query=cleaned_query,
            status="provider_unavailable",
            ambiguous=False,
            cached=False,
            provider_available=False,
            candidates=[],
            message=(
                "Geocoding provider could not be reached or returned an error. "
                "The location text has been preserved; retry later or verify coordinates manually."
            ),
        )
        _geocode_cache[cache_key] = (
            time.monotonic(),
            _FAILURE_CACHE_TTL_SECONDS,
            failure_result,
        )
        return failure_result

    if not isinstance(payload, list):
        invalid_result = GeocodeResponse(
            query=cleaned_query,
            status="provider_unavailable",
            ambiguous=False,
            cached=False,
            provider_available=False,
            candidates=[],
            message=(
                "Geocoding provider returned an unexpected payload format. "
                "Coordinates were not assigned."
            ),
        )
        _geocode_cache[cache_key] = (
            time.monotonic(),
            _FAILURE_CACHE_TTL_SECONDS,
            invalid_result,
        )
        return invalid_result

    candidates: list[GeocodeCandidate] = []
    for item in payload:
        parsed = _parse_candidate(item)
        if parsed is not None:
            candidates.append(parsed)

    if not candidates:
        not_found = GeocodeResponse(
            query=cleaned_query,
            status="not_found",
            ambiguous=False,
            cached=False,
            provider_available=True,
            candidates=[],
            message=(
                f"No coordinate matches found for '{cleaned_query}'. "
                "Retain as text or enter verified coordinates manually."
            ),
        )
        _geocode_cache[cache_key] = (
            time.monotonic(),
            _SUCCESS_CACHE_TTL_SECONDS,
            not_found,
        )
        return not_found

    is_ambiguous = len(candidates) > 1
    status_label = "ambiguous" if is_ambiguous else "resolved"
    summary_message = (
        f"Found {len(candidates)} candidate matches for '{cleaned_query}'. "
        "Review and select the exact location before saving coordinates."
        if is_ambiguous
        else f"Found 1 match for '{cleaned_query}'. Review and confirm to save coordinates."
    )

    result = GeocodeResponse(
        query=cleaned_query,
        status=status_label,
        ambiguous=is_ambiguous,
        cached=False,
        provider_available=True,
        candidates=candidates,
        message=summary_message,
    )
    _geocode_cache[cache_key] = (time.monotonic(), _SUCCESS_CACHE_TTL_SECONDS, result)
    return result
