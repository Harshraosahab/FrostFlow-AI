import { apiRequest, buildQueryString } from "./apiClient";

export function fetchAllocations(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/allocations${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchAllocationById(allocationId, options = {}) {
  return apiRequest(`/api/allocations/${encodeURIComponent(allocationId)}`, {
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

export function recommendAllocations(payload = {}, options = {}) {
  return apiRequest("/api/allocations/recommend", {
    method: "POST",
    body: payload,
    ...options,
  });
}

export function commitAllocation(payload, idempotencyKey, options = {}) {
  const headers = idempotencyKey
    ? { "Idempotency-Key": idempotencyKey }
    : {};
  return apiRequest("/api/allocations/commit", {
    method: "POST",
    body: {
      ...payload,
      ...(idempotencyKey ? { idempotency_key: idempotencyKey } : {}),
    },
    headers,
    ...options,
  });
}

export function releaseAllocation(allocationId, options = {}) {
  return apiRequest(
    `/api/allocations/${encodeURIComponent(allocationId)}/release`,
    {
      method: "POST",
      ...options,
    }
  );
}
