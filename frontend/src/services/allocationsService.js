import { apiRequest, buildQueryString } from "./apiClient";

export function fetchAllocations(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/allocations${qs}`, {
    method: "GET",
    ...options,
  });
}

export function createAllocation(payload, options = {}) {
  return apiRequest("/api/allocations", {
    method: "POST",
    body: payload,
    ...options,
  });
}

export function fetchAllocationById(allocationId, options = {}) {
  return apiRequest(`/api/allocations/${encodeURIComponent(allocationId)}`, {
    method: "GET",
    ...options,
  });
}
