import type { UploadResult, UploadErrorResponse } from "../types/upload";
import { httpClient, isHttpApiError } from "./httpClient";

const resolveUploadErrorMessage = (details: unknown): string | null => {
  const payload = details as UploadErrorResponse | null;
  if (!payload || typeof payload !== "object") {
    return null;
  }

  if (typeof payload.detail === "string" && payload.detail.trim()) {
    return payload.detail;
  }

  if (Array.isArray(payload.detail)) {
    const firstString = payload.detail.find((item) => typeof item === "string");
    if (typeof firstString === "string" && firstString.trim()) {
      return firstString;
    }
  }

  if (typeof payload.message === "string" && payload.message.trim()) {
    return payload.message;
  }

  return null;
};

export const uploadDocument = async (
  file: File,
  forceUpdate: boolean,
): Promise<UploadResult> => {
  // Build multipart form-data with selected file
  const formData = new FormData();
  formData.append("file", file, file.name);

  try {
    // Call POST /upload?force_update={true|false}
    const response = await httpClient.post<{ message: string }>(
      `/upload?force_update=${forceUpdate}`,
      formData,
    );

    // Successful upload
    return {
      status: "success",
      message: response.data.message || `File "${file.name}" uploaded successfully`,
      filename: file.name,
    };
  } catch (error) {
    // Handle 409 update conflicts - file already exists
    if (isHttpApiError(error) && error.status === 409) {
      const conflictMessage =
        resolveUploadErrorMessage(error.details) ||
        `File "${file.name}" already exists. Enable "Force Update" to replace it.`;

      return {
        status: "conflict",
        message: conflictMessage,
        filename: file.name,
      };
    }

    // Handle other HTTP errors
    if (isHttpApiError(error)) {
      return {
        status: "error",
        message: error.message || "Upload failed. Please try again.",
      };
    }

    // Handle unexpected errors
    return {
      status: "error",
      message: "An unexpected error occurred during upload.",
    };
  }
};
