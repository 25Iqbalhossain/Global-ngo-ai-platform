import axios from "axios";
import { AxiosHeaders } from "axios";
import { API_BASE_URL, API_DEBUG_MODE, API_TIMEOUT_MS } from "../config/env";
import type { ApiErrorBody } from "../types/auth";

export type AccessTokenProvider = () => string | null;
export type UnauthorizedHandler = () => void;

export type HttpApiError = Error & {
  status: number | null;
  code: string | null;
  details: unknown;
  isNetworkError: boolean;
  isTimeout: boolean;
};

let accessTokenProvider: AccessTokenProvider | null = null;
let unauthorizedHandler: UnauthorizedHandler | null = null;

const getDetailMessage = (payload: ApiErrorBody | string | null | undefined): string | null => {
  if (!payload) {
    return null;
  }

  if (typeof payload === "string" && payload.trim()) {
    return payload;
  }

  if (typeof payload === "object") {
    const detail = payload.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }

    if (Array.isArray(detail)) {
      const firstString = detail.find((item) => typeof item === "string");
      if (typeof firstString === "string" && firstString.trim()) {
        return firstString;
      }

      if (detail.length > 0) {
        return "Request validation failed.";
      }
    }

    if (typeof payload.message === "string" && payload.message.trim()) {
      return payload.message;
    }
  }

  return null;
};

const normalizeApiError = (error: unknown): HttpApiError => {
  if (axios.isAxiosError<ApiErrorBody>(error)) {
    const details = error.response?.data ?? null;
    const normalized = new Error(
      getDetailMessage(details) || error.message || "Request failed.",
    ) as HttpApiError;

    normalized.name = "HttpApiError";
    normalized.status = error.response?.status ?? null;
    normalized.code = error.code ?? null;
    normalized.details = details;
    normalized.isNetworkError = !error.response;
    normalized.isTimeout = error.code === "ECONNABORTED";

    return normalized;
  }

  const fallback = new Error("Unexpected error while calling API.") as HttpApiError;
  fallback.name = "HttpApiError";
  fallback.status = null;
  fallback.code = null;
  fallback.details = error;
  fallback.isNetworkError = false;
  fallback.isTimeout = false;
  return fallback;
};

export const setAccessTokenProvider = (provider: AccessTokenProvider | null): void => {
  accessTokenProvider = provider;
};

export const setUnauthorizedHandler = (handler: UnauthorizedHandler | null): void => {
  unauthorizedHandler = handler;
};

export const isHttpApiError = (error: unknown): error is HttpApiError => {
  return (
    typeof error === "object" &&
    error !== null &&
    "status" in error &&
    "isNetworkError" in error &&
    "isTimeout" in error
  );
};

export const httpClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: API_TIMEOUT_MS,
});

httpClient.interceptors.request.use((config) => {
  const headers =
    config.headers instanceof AxiosHeaders
      ? config.headers
      : new AxiosHeaders(config.headers ?? undefined);

  const token = accessTokenProvider?.();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  config.headers = headers;

  if (API_DEBUG_MODE) {
    const method = (config.method ?? "GET").toUpperCase();
    const path = config.url ?? "";
    console.debug(`[http] ${method} ${path}`);
  }

  return config;
});

httpClient.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    const normalizedError = normalizeApiError(error);

    if (normalizedError.status === 401 && unauthorizedHandler) {
      unauthorizedHandler();
    }

    if (API_DEBUG_MODE) {
      console.debug(`[http:error] status=${normalizedError.status ?? "none"} ${normalizedError.message}`);
    }

    return Promise.reject(normalizedError);
  },
);

export const getAccessToken = (): string | null => accessTokenProvider?.() ?? null;
export const notifyUnauthorized = (): void => {
  unauthorizedHandler?.();
};
