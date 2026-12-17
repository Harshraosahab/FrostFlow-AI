import { apiRequest, buildQueryString } from "./apiClient";

export function fetchDemandHistory(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/analytics/demand-history${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchDemandForecast(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/analytics/forecast${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchForecastSummary(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/analytics/forecast/summary${qs}`, {
    method: "GET",
    ...options,
  });
}
