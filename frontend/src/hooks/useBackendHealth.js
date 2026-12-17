import { useCallback, useEffect, useRef, useState } from "react";
import { getApiBaseUrl } from "../services/apiClient";
import { fetchHealthStatus } from "../services/healthService";

export const CONNECTION_STATES = {
  CHECKING: "checking",
  CONNECTED: "connected",
  UNAVAILABLE: "unavailable",
};

export function useBackendHealth() {
  const [status, setStatus] = useState(CONNECTION_STATES.CHECKING);
  const [healthData, setHealthData] = useState(null);
  const [errorMessage, setErrorMessage] = useState(null);
  const [lastCheckedAt, setLastCheckedAt] = useState(null);
  const abortRef = useRef(null);

  const checkHealth = useCallback(async () => {
    if (abortRef.current) {
      abortRef.current.abort();
    }

    const controller = new AbortController();
    abortRef.current = controller;

    setStatus(CONNECTION_STATES.CHECKING);
    setErrorMessage(null);

    try {
      const payload = await fetchHealthStatus({ signal: controller.signal });
      setHealthData(payload);
      setStatus(CONNECTION_STATES.CONNECTED);
      setLastCheckedAt(new Date());
    } catch (error) {
      if (error.code === "request_aborted") {
        return;
      }
      setHealthData(null);
      setStatus(CONNECTION_STATES.UNAVAILABLE);
      setErrorMessage(error.message || "Backend service is unavailable.");
      setLastCheckedAt(new Date());
    }
  }, []);

  useEffect(() => {
    checkHealth();
    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, [checkHealth]);

  return {
    status,
    healthData,
    errorMessage,
    lastCheckedAt,
    apiBaseUrl: getApiBaseUrl(),
    checkHealth,
  };
}
