import { useCallback, useEffect, useMemo, useState, type PropsWithChildren } from "react";
import { loginRequest } from "../services/authService";
import { setAccessTokenProvider, setUnauthorizedHandler } from "../services/httpClient";
import { AuthContext, type AuthContextValue } from "./auth-context";

const AUTH_STORAGE_KEY = "ngoab.admin.accessToken";

const readStoredToken = (): string | null => {
  if (typeof window === "undefined") {
    return null;
  }

  return window.localStorage.getItem(AUTH_STORAGE_KEY);
};

export function AuthProvider({ children }: PropsWithChildren) {
  const [token, setToken] = useState<string | null>(() => readStoredToken());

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
      login,
      logout,
    }),
    [token, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
