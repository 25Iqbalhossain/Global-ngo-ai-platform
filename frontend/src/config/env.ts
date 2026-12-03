const DEFAULT_API_BASE_URL = "/api/v1";
const DEFAULT_API_TIMEOUT_MS = 3600000; // 60 minutes
const MIN_API_TIMEOUT_MS = 10000;
const MAX_API_TIMEOUT_MS = 3600000; // 60 minutes

const normalizeBaseUrl = (value: string | undefined): string => {
  const fallbackValue = value?.trim() || DEFAULT_API_BASE_URL;

  if (fallbackValue.startsWith("/")) {
    const normalizedPath = fallbackValue.replace(/\/+$/, "");
    if (!normalizedPath || normalizedPath === "/") {
      return "/api/v1";
    }
    return normalizedPath;
  }

  let parsed: URL;
  try {
    parsed = new URL(fallbackValue);
  } catch {
    throw new Error(
      "Invalid VITE_API_BASE_URL. Use an absolute URL (http/https) or a root-relative path like /api/v1.",
    );
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("Invalid VITE_API_BASE_URL. Only http and https protocols are supported.");
  }

  const normalized = parsed.toString().replace(/\/+$/, "");
  const normalizedPath = parsed.pathname.replace(/\/+$/, "");
  if (!normalizedPath || normalizedPath === "/") {
    return `${normalized}/api/v1`;
  }

  return normalized;
};

const parseTimeoutMs = (value: string | undefined): number => {
  if (!value || !value.trim()) {
    return DEFAULT_API_TIMEOUT_MS;
  }

  const parsed = Number.parseInt(value.trim(), 10);
  if (!Number.isFinite(parsed) || parsed < MIN_API_TIMEOUT_MS || parsed > MAX_API_TIMEOUT_MS) {
    throw new Error(
      `Invalid VITE_HTTP_TIMEOUT_MS. Expected integer between ${MIN_API_TIMEOUT_MS} and ${MAX_API_TIMEOUT_MS}.`,
    );
  }

  return parsed;
};

const parseBoolean = (value: string | undefined, fallbackValue: boolean): boolean => {
  if (!value || !value.trim()) {
    return fallbackValue;
  }

  const normalized = value.trim().toLowerCase();
  if (normalized === "1" || normalized === "true" || normalized === "yes" || normalized === "on") {
    return true;
  }

  if (normalized === "0" || normalized === "false" || normalized === "no" || normalized === "off") {
    return false;
  }

  throw new Error("Invalid VITE_ENABLE_API_DEBUG. Use true/false.");
};

export const appEnv = Object.freeze({
  apiBaseUrl: normalizeBaseUrl(import.meta.env.VITE_API_BASE || import.meta.env.VITE_API_BASE_URL),
  apiTimeoutMs: parseTimeoutMs(import.meta.env.VITE_HTTP_TIMEOUT_MS),
  apiDebugMode: parseBoolean(import.meta.env.VITE_ENABLE_API_DEBUG, false),
});

export const API_BASE_URL = appEnv.apiBaseUrl;
export const API_TIMEOUT_MS = appEnv.apiTimeoutMs;
export const API_DEBUG_MODE = appEnv.apiDebugMode;
