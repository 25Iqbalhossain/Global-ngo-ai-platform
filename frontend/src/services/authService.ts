import type { LoginRequest, LoginResponse } from "../types/auth";
import { httpClient, isHttpApiError } from "./httpClient";

const INVALID_CREDENTIALS_MESSAGE = "Invalid username or password.";

export const loginRequest = async (_payload: LoginRequest): Promise<LoginResponse> => {
  try {
    const response = await httpClient.post<LoginResponse>("/auth/login", _payload);
    return response.data;
  } catch (error) {
    if (isHttpApiError(error) && error.status === 401) {
      throw new Error(INVALID_CREDENTIALS_MESSAGE);
    }

    throw error;
  }
};
