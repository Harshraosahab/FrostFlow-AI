import { apiRequest, buildQueryString } from "./apiClient";

export function fetchInventory(params = {}, options = {}) {
  const qs = buildQueryString(params);
  return apiRequest(`/api/inventory${qs}`, {
    method: "GET",
    ...options,
  });
}

export function fetchInventoryById(inventoryId, options = {}) {
  return apiRequest(`/api/inventory/${encodeURIComponent(inventoryId)}`, {
    method: "GET",
    ...options,
  });
}

export function createInventoryItem(payload, options = {}) {
  return apiRequest("/api/inventory", {
    method: "POST",
    body: payload,
    ...options,
  });
}

export function updateInventoryItem(inventoryId, payload, options = {}) {
  return apiRequest(`/api/inventory/${encodeURIComponent(inventoryId)}`, {
    method: "PATCH",
    body: payload,
    ...options,
  });
}

export function deleteInventoryItem(inventoryId, options = {}) {
  return apiRequest(`/api/inventory/${encodeURIComponent(inventoryId)}`, {
    method: "DELETE",
    ...options,
  });
}
