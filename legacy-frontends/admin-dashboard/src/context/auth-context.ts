import { createContext } from "react";
import type { LoginRequest, LoginResponse } from "../types/auth";

export type AuthContextValue = {
  token: string | null;
  isAuthenticated: boolean;
  login: (credentials: LoginRequest) => Promise<LoginResponse>;
  logout: () => void;
};

export const AuthContext = createContext<AuthContextValue | undefined>(undefined);
