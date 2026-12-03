import { createContext } from "react";
import type { LoginRequest, LoginResponse } from "../types/auth";
import type { Me } from "../types/api";

export type AuthContextValue = {
  token: string | null;
  isAuthenticated: boolean;
  me: Me | null;
  /** true while the profile of a stored token is still loading */
  loadingMe: boolean;
  can: (permission: string) => boolean;
  login: (credentials: LoginRequest) => Promise<LoginResponse>;
  logout: () => void;
};

export const AuthContext = createContext<AuthContextValue | undefined>(undefined);
