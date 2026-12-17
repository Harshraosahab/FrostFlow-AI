import { apiRequest } from "./apiClient";

export function classifyRequestMessage(message, options = {}) {
  return apiRequest("/api/ai/classify", {
    method: "POST",
    body: { message },
    ...options,
  });
}

export function classifyAndCreateRequest(
  payload,
  idempotencyKey = null,
  options = {}
) {
  const headers = idempotencyKey
    ? { "Idempotency-Key": idempotencyKey }
    : {};

  return apiRequest("/api/ai/classify-and-create", {
    method: "POST",
    body: {
      ...payload,
      ...(idempotencyKey ? { idempotency_key: idempotencyKey } : {}),
    },
    headers,
    ...options,
  });
}
