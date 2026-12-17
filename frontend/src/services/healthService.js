import { apiRequest } from "./apiClient";

export function fetchHealthStatus(options = {}) {
  return apiRequest("/api/health", {
    method: "GET",
    ...options,
  });
}
