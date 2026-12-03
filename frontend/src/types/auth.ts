export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
}

export interface AuthSession {
  accessToken: string;
  tokenType: string;
}

export interface ApiErrorBody {
  detail?: string | string[] | Record<string, unknown> | Array<Record<string, unknown>>;
  message?: string;
  [key: string]: unknown;
}
