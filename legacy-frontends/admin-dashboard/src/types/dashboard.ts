export interface UploadedFile {
  fileName: string;
  content?: string;
  uploadedAt?: string;
  size?: number;
  chunks?: number;
  extension?: string;
  sourceType?: string;
  status?: "indexed" | "processing" | "error";
}

export interface UploadedFilesResponse {
  files: UploadedFile[];
}

export type UploadedFileApiRecord = Partial<UploadedFile> & {
  file_name?: string;
  filename?: string;
  name?: string;
  file_size?: number | string;
  filesize?: number | string;
  chunk_count?: number | string;
  total_chunks?: number | string;
  uploaded_at?: string;
  upload_time?: string;
  created_at?: string;
  updated_at?: string;
  timestamp?: string;
  extension?: string;
  source_type?: string;
};

export type UploadedFilesApiResponse =
  | UploadedFileApiRecord[]
  | {
      files?: UploadedFileApiRecord[];
      documents?: UploadedFileApiRecord[];
      total?: number;
      status?: string;
      data?:
        | UploadedFileApiRecord[]
        | {
            files?: UploadedFileApiRecord[];
            documents?: UploadedFileApiRecord[];
          };
    };
