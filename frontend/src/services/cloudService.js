import { apiRequest, buildQueryString } from "./apiClient";

export function fetchCloudStatus(options = {}) {
  return apiRequest("/api/cloud/status", {
    method: "GET",
    ...options,
  });
}

export function fetchNotificationStatus(options = {}) {
  return apiRequest("/api/cloud/notifications/status", {
    method: "GET",
    ...options,
  });
}

export function listCloudSnapshots(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/cloud/snapshots${qs}`, {
    method: "GET",
    ...options,
  });
}

export function createCloudSnapshot(payload = {}, options = {}) {
  return apiRequest("/api/cloud/snapshots", {
    method: "POST",
    body: payload,
    timeoutMs: 20000,
    ...options,
  });
}

export function fetchCloudSnapshot(snapshotId, options = {}) {
  const encodedId = encodeURIComponent(snapshotId);
  return apiRequest(`/api/cloud/snapshots/${encodedId}`, {
    method: "GET",
    timeoutMs: 15000,
    ...options,
  });
}

export function fetchProcessedSnapshot(snapshotId, options = {}) {
  const encodedId = encodeURIComponent(snapshotId);
  return apiRequest(`/api/cloud/snapshots/${encodedId}/processed`, {
    method: "GET",
    timeoutMs: 15000,
    ...options,
  });
}

export function fetchSnapshotProcessingStatus(snapshotId, options = {}) {
  const encodedId = encodeURIComponent(snapshotId);
  return apiRequest(`/api/cloud/snapshots/${encodedId}/processing-status`, {
    method: "GET",
    timeoutMs: 15000,
    ...options,
  });
}
