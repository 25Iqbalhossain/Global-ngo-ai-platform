import { httpClient } from "./httpClient";
import type { UploadedFile } from "../types/dashboard";

export const fetchUploadedFiles = async (): Promise<UploadedFile[]> => {
  const response = await httpClient.get<{
    status: string;
    documents: Array<{
      fileName: string;
      size: number;
      extension: string;
      uploadedAt: string;
      chunks: number;
      sourceType: string;
    }>;
    total: number;
  }>("/documents");

  return response.data.documents.map((doc) => ({
    ...doc,
    status: "indexed" as const,
  }));
};

export const deleteDocument = async (fileName: string): Promise<void> => {
  // fileName can contain spaces, '#', '%', '&', '+', etc. — these MUST be
  // percent-encoded or the request path breaks (wrong route / silent 404)
  // and the dashboard appears to "do nothing" when the user clicks delete.
  await httpClient.delete(`/documents/${encodeURIComponent(fileName)}`);
};