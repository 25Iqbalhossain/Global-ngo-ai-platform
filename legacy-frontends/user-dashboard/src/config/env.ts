const DEFAULT_API_BASE = '/api/v1'
const DEFAULT_WS_BASE  = '' // empty = same host, so ws://host/ws/...

export const API_BASE: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') ??
  DEFAULT_API_BASE

export const WS_BASE: string =
  (import.meta.env.VITE_WS_BASE_URL as string | undefined)?.replace(/\/+$/, '') ??
  DEFAULT_WS_BASE

/**
 * Build a WS URL that works whether we're in dev (proxy) or prod.
 * In dev the vite proxy rewrites /ws/* → ws://localhost:8000/ws/*
 */
export const getWsUrl = (path: string): string => {
  if (WS_BASE) return `${WS_BASE}${path}`
  const proto  = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}${path}`
}
