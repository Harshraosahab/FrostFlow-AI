import { apiRequest, buildQueryString } from "./apiClient";

export function fetchRequests(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/requests${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchRequestById(requestId, options = {}) {
  return apiRequest(`/api/requests/${encodeURIComponent(requestId)}`, {
    method: "GET",
    ...options,
  });
}

export function createRequest(payload, options = {}) {
  return apiRequest("/api/requests", {
    method: "POST",
    body: payload,
    ...options,
  });
}

export function updateRequest(requestId, payload, options = {}) {
  return apiRequest(`/api/requests/${encodeURIComponent(requestId)}`, {
    method: "PATCH",
    body: payload,
    ...options,
  });
}

export function deleteRequest(requestId, options = {}) {
  return apiRequest(`/api/requests/${encodeURIComponent(requestId)}`, {
    method: "DELETE",
    ...options,
  });
}
