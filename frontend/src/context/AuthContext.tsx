import { useCallback, useEffect, useMemo, useState, type PropsWithChildren } from "react";
import { loginRequest } from "../services/authService";
import { getMe } from "../services/api";
import type { Me } from "../types/api";
import { setAccessTokenProvider, setUnauthorizedHandler } from "../services/httpClient";
import { AuthContext, type AuthContextValue } from "./auth-context";

const AUTH_STORAGE_KEY = "ngoab.admin.accessToken";   // unchanged: existing sessions stay signed in

const readStoredToken = (): string | null => {
  if (typeof window === "undefined") {
    return null;
  }

  return window.localStorage.getItem(AUTH_STORAGE_KEY);
};

export function AuthProvider({ children }: PropsWithChildren) {
  const [token, setToken] = useState<string | null>(() => readStoredToken());
  const [me, setMe] = useState<Me | null>(null);
  const [loadingMe, setLoadingMe] = useState<boolean>(() => Boolean(readStoredToken()));

  useEffect(() => {
    setAccessTokenProvider(() => token);

    return () => {
      setAccessTokenProvider(null);
    };
  }, [token]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setToken(null);
    });

    return () => {
      setUnauthorizedHandler(null);
    };
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    if (token) {
      window.localStorage.setItem(AUTH_STORAGE_KEY, token);
      return;
    }

    window.localStorage.removeItem(AUTH_STORAGE_KEY);
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    if (!token) {
      setMe(null);
      setLoadingMe(false);
      return;
    }
    setLoadingMe(true);
    getMe()
      .then((m) => { if (!cancelled) setMe(m); })
      .catch(() => { if (!cancelled) setMe(null); })
      .finally(() => { if (!cancelled) setLoadingMe(false); });
    return () => { cancelled = true; };
  }, [token]);

  const can = useCallback((permission: string) => Boolean(me?.permissions.includes(permission)), [me]);

  const login = useCallback(async (credentials: Parameters<typeof loginRequest>[0]) => {
    const response = await loginRequest(credentials);
    setToken(response.access_token);
    return response;
  }, []);

  const logout = useCallback(() => {
    setToken(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      isAuthenticated: Boolean(token),
      me,
      loadingMe,
      can,
      login,
      logout,
    }),
    [token, me, loadingMe, can, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
