export interface UploadResult {
  status: "success" | "conflict" | "error";
  message: string;
  filename?: string;
}

export interface UploadFormState {
  file: File | null;
  forceUpdate: boolean;
}

export interface UploadConflictError {
  status: 409;
  message: string;
  conflictingFilename: string;
}

export interface UploadErrorResponse {
  detail?: string | string[] | Record<string, unknown>;
  message?: string;
  [key: string]: unknown;
}
