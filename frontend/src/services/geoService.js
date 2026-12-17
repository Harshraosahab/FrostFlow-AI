import { apiRequest, buildQueryString } from "./apiClient";

export function fetchGeoOverview(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/geo/overview${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchGeoLocations(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/geo/locations${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchGeoHotspots(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/geo/hotspots${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchGeoShortages(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/geo/shortages${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchGeoMapData(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/geo/map-data${qs}`, {
    method: "GET",
    ...options,
  });
}

export function geocodeLocation(locationQuery, options = {}) {
  return apiRequest("/api/geo/geocode", {
    method: "POST",
    timeoutMs: 12000,
    body: { location_query: locationQuery },
    ...options,
  });
}

export function verifyRequestLocation(requestId, payload, options = {}) {
  return apiRequest(`/api/geo/requests/${encodeURIComponent(requestId)}/location`, {
    method: "PATCH",
    body: payload,
    ...options,
  });
}
