const DEFAULT_TIMEOUT_MS = 5000;

export function getApiBaseUrl() {
  const configuredUrl = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
  return configuredUrl.replace(/\/+$/, "");
}

export class ApiError extends Error {
  constructor(message, { status = null, code = "network_error" } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export async function apiRequest(path, options = {}) {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, headers = {}, signal, ...rest } = options;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const forwardAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      controller.abort();
    } else {
      signal.addEventListener("abort", forwardAbort, { once: true });
    }
  }

  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${getApiBaseUrl()}${normalizedPath}`;

  try {
    const response = await fetch(url, {
      ...rest,
      signal: controller.signal,
      headers: {
        Accept: "application/json",
        ...headers,
      },
    });

    const contentType = response.headers.get("content-type") || "";
    const isJson = contentType.includes("application/json");
    const payload = isJson ? await response.json().catch(() => null) : null;

    if (!response.ok) {
      const detail =
        payload && typeof payload.detail === "string"
          ? payload.detail
          : `Request failed with status ${response.status}`;
      const code =
        payload && typeof payload.error_code === "string"
          ? payload.error_code
          : `http_${response.status}`;
      throw new ApiError(detail, { status: response.status, code });
    }

    if (!payload) {
      throw new ApiError("Expected JSON response from API.", {
        status: response.status,
        code: "invalid_response",
      });
    }

    return payload;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }

    if (error.name === "AbortError") {
      if (signal?.aborted) {
        throw new ApiError("Request was cancelled.", { code: "request_aborted" });
      }
      throw new ApiError("Backend health check timed out.", { code: "timeout" });
    }

    throw new ApiError(
      "Unable to reach the backend service. Ensure FastAPI is running and CORS is configured.",
      { code: "network_unreachable" }
    );
  } finally {
    clearTimeout(timeoutId);
    if (signal) {
      signal.removeEventListener("abort", forwardAbort);
    }
  }
}
