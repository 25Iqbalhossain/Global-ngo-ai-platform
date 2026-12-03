import { useState, useRef, type FormEvent, type DragEvent } from "react";
import { uploadDocument } from "../services/uploadService";

type NoteTone = "info" | "error" | "success" | "conflict";
type UploadStage = "idle" | "uploading" | "done";

export default function UploadPage() {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [forceUpdate, setForceUpdate] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [note, setNote] = useState("");
  const [noteTone, setNoteTone] = useState<NoteTone>("info");
  const [stage, setStage] = useState<UploadStage>("idle");
  const [dragOver, setDragOver] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleFileSelect = (file: File) => {
    setSelectedFile(file);
    setNote("");
    setStage("idle");
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file) handleFileSelect(file);
  };

  const handleUpload = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setNote("");

    if (!selectedFile) {
      setNote("Please select a file before uploading.");
      setNoteTone("error");
      return;
    }

    setIsSubmitting(true);
    setStage("uploading");
    setUploadProgress(0);

    // Simulate progress
    const interval = setInterval(() => {
      setUploadProgress((p) => Math.min(p + Math.random() * 15, 85));
    }, 200);

    try {
      const result = await uploadDocument(selectedFile, forceUpdate);
      clearInterval(interval);
      setUploadProgress(100);

      if (result.status === "error" || result.status === "conflict") {
        setNoteTone(result.status as NoteTone);
        setStage("idle");
        setUploadProgress(0);
      } else {
        setNoteTone("success");
        setStage("done");
      }
      setNote(result.message);
    } catch (error) {
      clearInterval(interval);
      setUploadProgress(0);
      setStage("idle");
      const message =
        error instanceof Error
          ? error.message
          : "Upload failed. Please try again.";
      setNote(message);
      setNoteTone("error");
    } finally {
      setIsSubmitting(false);
    }
  };

  const formatFileSize = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const getFileIcon = (file: File) => {
    const ext = file.name.split(".").pop()?.toLowerCase();
    const colors: Record<string, string> = {
      pdf: "#ff6b6b",
      doc: "#4fc3f7",
      docx: "#4fc3f7",
      xls: "#81c784",
      xlsx: "#81c784",
      png: "#ce93d8",
      jpg: "#ce93d8",
      jpeg: "#ce93d8",
      zip: "#ffb347",
      txt: "#aaaaaa",
    };
    return colors[ext || ""] || "var(--accent-primary)";
  };

  const resetUpload = () => {
    setSelectedFile(null);
    setNote("");
    setStage("idle");
    setUploadProgress(0);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  return (
    <div
      style={{
        minHeight: "calc(100vh - 64px)",
        display: "flex",
        alignItems: "flex-start",
        justifyContent: "center",
        padding: "3rem 2rem",
      }}
    >
      <div style={{ width: "100%", maxWidth: "560px" }}>
        {/* Page header */}
        <div style={{ marginBottom: "2.5rem" }} className="animate-fade-up">
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: "12px",
              marginBottom: "10px",
            }}
          >
            <div
              style={{
                width: "40px",
                height: "40px",
                borderRadius: "12px",
                background:
                  "linear-gradient(135deg, rgba(108,99,255,0.2), rgba(0,212,170,0.1))",
                border: "1px solid rgba(108,99,255,0.25)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="#6c63ff"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
            </div>
            <div>
              <h1
                style={{
                  fontFamily: "'Syne', sans-serif",
                  fontWeight: 400,
                  fontSize: "1.6rem",
                  margin: 0,
                  letterSpacing: "-0.03em",
                  color: "var(--text-primary)",
                }}
              >
                Document Upload
              </h1>
            </div>
          </div>
          <p
            style={{
              margin: 0,
              fontSize: "0.9rem",
              color: "var(--text-secondary)",
              lineHeight: 1.6,
            }}
          >
            Upload documents to the system. Supported formats include PDF, Word,
            Excel, images, and more.
          </p>
        </div>

        {/* Main card */}
        <div
          style={{
            background: "var(--bg-card)",
            border: "1px solid rgba(255,255,255,0.08)",
            borderRadius: "20px",
            overflow: "hidden",
            position: "relative",
          }}
          className="delay-100 animate-fade-up"
        >
          {/* Top accent line */}
          <div
            style={{
              height: "2px",
              background: "linear-gradient(90deg, #6c63ff, #00d4aa, #6c63ff)",
              backgroundSize: "200% 100%",
            }}
          />

          <form onSubmit={handleUpload} style={{ padding: "2rem" }}>
            {/* Drop zone */}
            <div
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={handleDrop}
              style={{
                border: `2px dashed ${dragOver ? "rgba(108,99,255,0.6)" : selectedFile ? "rgba(0,212,170,0.4)" : "rgba(255,255,255,0.12)"}`,
                borderRadius: "14px",
                padding: "2.5rem 1.5rem",
                textAlign: "center",
                cursor: "pointer",
                background: dragOver
                  ? "rgba(108,99,255,0.06)"
                  : selectedFile
                    ? "rgba(0,212,170,0.04)"
                    : "rgba(255,255,255,0.02)",
                transition: "all 0.2s",
                marginBottom: "1.5rem",
              }}
            >
              {selectedFile ? (
                <div
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    gap: "12px",
                  }}
                >
                  <div
                    style={{
                      width: "52px",
                      height: "52px",
                      borderRadius: "14px",
                      background: `${getFileIcon(selectedFile)}22`,
                      border: `1px solid ${getFileIcon(selectedFile)}44`,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    <svg
                      width="22"
                      height="22"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke={getFileIcon(selectedFile)}
                      strokeWidth="1.5"
                    >
                      <path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" />
                      <polyline points="13 2 13 9 20 9" />
                    </svg>
                  </div>
                  <div>
                    <p
                      style={{
                        margin: "0 0 4px",
                        fontWeight: 600,
                        fontSize: "0.95rem",
                        color: "var(--text-primary)",
                      }}
                    >
                      {selectedFile.name}
                    </p>
                    <p
                      style={{
                        margin: 0,
                        fontSize: "0.8rem",
                        color: "var(--text-muted)",
                      }}
                    >
                      {formatFileSize(selectedFile.size)} • Click to change file
                    </p>
                  </div>
                </div>
              ) : (
                <div
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    gap: "14px",
                  }}
                >
                  <div
                    style={{
                      width: "56px",
                      height: "56px",
                      borderRadius: "16px",
                      background: "rgba(108,99,255,0.1)",
                      border: "1px solid rgba(108,99,255,0.2)",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    <svg
                      width="24"
                      height="24"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="#6c63ff"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <polyline points="16 16 12 12 8 16" />
                      <line x1="12" y1="12" x2="12" y2="21" />
                      <path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3" />
                    </svg>
                  </div>
                  <div>
                    <p
                      style={{
                        margin: "0 0 6px",
                        fontWeight: 600,
                        fontSize: "1rem",
                        color: "var(--text-primary)",
                      }}
                    >
                      Drop your file here
                    </p>
                    <p
                      style={{
                        margin: 0,
                        fontSize: "0.82rem",
                        color: "var(--text-muted)",
                      }}
                    >
                      or{" "}
                      <span
                        style={{
                          color: "var(--accent-primary)",
                          fontWeight: 500,
                        }}
                      >
                        browse to upload
                      </span>
                    </p>
                  </div>
                  <div
                    style={{
                      display: "flex",
                      gap: "8px",
                      flexWrap: "wrap",
                      justifyContent: "center",
                    }}
                  >
                    {["PDF", "DOCX", "XLSX", "PNG", "ZIP"].map((ext) => (
                      <span
                        key={ext}
                        style={{
                          padding: "3px 8px",
                          borderRadius: "6px",
                          background: "rgba(255,255,255,0.04)",
                          border: "1px solid rgba(255,255,255,0.08)",
                          fontSize: "0.72rem",
                          color: "var(--text-muted)",
                          fontWeight: 500,
                          letterSpacing: "0.04em",
                        }}
                      >
                        {ext}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              <input
                ref={fileInputRef}
                type="file"
                style={{ display: "none" }}
                disabled={isSubmitting}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) handleFileSelect(file);
                }}
              />
            </div>

            {/* Options row */}
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "14px 16px",
                background: "rgba(255,255,255,0.03)",
                border: "1px solid rgba(255,255,255,0.07)",
                borderRadius: "10px",
                marginBottom: "1.5rem",
              }}
            >
              <div
                style={{ display: "flex", alignItems: "center", gap: "10px" }}
              >
                <div
                  style={{
                    position: "relative",
                    width: "36px",
                    height: "20px",
                    cursor: "pointer",
                  }}
                  onClick={() => setForceUpdate((v) => !v)}
                >
                  <div
                    style={{
                      width: "36px",
                      height: "20px",
                      borderRadius: "10px",
                      background: forceUpdate
                        ? "var(--accent-primary)"
                        : "rgba(255,255,255,0.1)",
                      transition: "background 0.2s",
                      border: `1px solid ${forceUpdate ? "rgba(108,99,255,0.5)" : "rgba(255,255,255,0.15)"}`,
                    }}
                  />
                  <div
                    style={{
                      position: "absolute",
                      top: "2px",
                      left: forceUpdate ? "18px" : "2px",
                      width: "14px",
                      height: "14px",
                      borderRadius: "50%",
                      background: "white",
                      transition: "left 0.2s",
                      boxShadow: "0 1px 3px rgba(0,0,0,0.4)",
                    }}
                  />
                </div>
                <div>
                  <p
                    style={{
                      margin: 0,
                      fontSize: "0.875rem",
                      fontWeight: 500,
                      color: "var(--text-primary)",
                    }}
                  >
                    Force overwrite
                  </p>
                  <p
                    style={{
                      margin: 0,
                      fontSize: "0.75rem",
                      color: "var(--text-muted)",
                    }}
                  >
                    Replace if file already exists
                  </p>
                </div>
              </div>
              {forceUpdate && (
                <span
                  style={{
                    fontSize: "0.72rem",
                    fontWeight: 600,
                    letterSpacing: "0.04em",
                    color: "var(--warning)",
                    background: "rgba(255,179,71,0.1)",
                    border: "1px solid rgba(255,179,71,0.2)",
                    padding: "3px 8px",
                    borderRadius: "6px",
                  }}
                >
                  OVERWRITE ON
                </span>
              )}
            </div>

            {/* Upload progress */}
            {stage === "uploading" && (
              <div
                style={{ marginBottom: "1.5rem" }}
                className="animate-fade-in"
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    marginBottom: "8px",
                  }}
                >
                  <span
                    style={{
                      fontSize: "0.8rem",
                      color: "var(--text-secondary)",
                    }}
                  >
                    Uploading...
                  </span>
                  <span
                    style={{
                      fontSize: "0.8rem",
                      color: "var(--accent-primary)",
                      fontWeight: 600,
                    }}
                  >
                    {Math.round(uploadProgress)}%
                  </span>
                </div>
                <div
                  style={{
                    height: "4px",
                    borderRadius: "2px",
                    background: "rgba(255,255,255,0.08)",
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      height: "100%",
                      borderRadius: "2px",
                      width: `${uploadProgress}%`,
                      background: "linear-gradient(90deg, #6c63ff, #00d4aa)",
                      transition: "width 0.3s ease",
                      boxShadow: "0 0 8px rgba(108,99,255,0.6)",
                    }}
                  />
                </div>
              </div>
            )}

            {/* Action buttons */}
            <div style={{ display: "flex", gap: "10px" }}>
              {stage === "done" ? (
                <button
                  type="button"
                  onClick={resetUpload}
                  style={{
                    flex: 1,
                    padding: "13px",
                    background: "rgba(0,212,170,0.12)",
                    border: "1px solid rgba(0,212,170,0.3)",
                    borderRadius: "10px",
                    color: "var(--success)",
                    fontFamily: "'Syne', sans-serif",
                    fontWeight: 600,
                    fontSize: "0.9rem",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    gap: "8px",
                    transition: "all 0.2s",
                  }}
                >
                  <svg
                    width="16"
                    height="16"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.5"
                  >
                    <polyline points="20 6 9 17 4 12" />
                  </svg>
                  Upload Another File
                </button>
              ) : (
                <>
                  {selectedFile && (
                    <button
                      type="button"
                      onClick={resetUpload}
                      disabled={isSubmitting}
                      style={{
                        padding: "13px 18px",
                        background: "rgba(255,255,255,0.04)",
                        border: "1px solid rgba(255,255,255,0.1)",
                        borderRadius: "10px",
                        color: "var(--text-secondary)",
                        fontFamily: "'DM Sans', sans-serif",
                        fontWeight: 500,
                        fontSize: "0.9rem",
                        cursor: "pointer",
                        transition: "all 0.2s",
                      }}
                    >
                      Clear
                    </button>
                  )}
                  <button
                    type="submit"
                    disabled={isSubmitting || !selectedFile}
                    style={{
                      flex: 1,
                      padding: "13px",
                      background:
                        !selectedFile || isSubmitting
                          ? "rgba(108,99,255,0.2)"
                          : "linear-gradient(135deg, #6c63ff 0%, #8b5cf6 100%)",
                      border: "none",
                      borderRadius: "10px",
                      color: !selectedFile ? "var(--text-muted)" : "white",
                      fontFamily: "'Syne', sans-serif",
                      fontWeight: 600,
                      fontSize: "0.95rem",
                      letterSpacing: "0.02em",
                      cursor:
                        !selectedFile || isSubmitting
                          ? "not-allowed"
                          : "pointer",
                      transition: "all 0.3s",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      gap: "10px",
                      boxShadow:
                        selectedFile && !isSubmitting
                          ? "0 4px 20px rgba(108,99,255,0.3)"
                          : "none",
                    }}
                    onMouseEnter={(e) => {
                      if (selectedFile && !isSubmitting) {
                        (e.currentTarget as HTMLButtonElement).style.transform =
                          "translateY(-1px)";
                        (e.currentTarget as HTMLButtonElement).style.boxShadow =
                          "0 8px 28px rgba(108,99,255,0.45)";
                      }
                    }}
                    onMouseLeave={(e) => {
                      (e.currentTarget as HTMLButtonElement).style.transform =
                        "translateY(0)";
                      (e.currentTarget as HTMLButtonElement).style.boxShadow =
                        selectedFile
                          ? "0 4px 20px rgba(108,99,255,0.3)"
                          : "none";
                    }}
                  >
                    {isSubmitting ? (
                      <>
                        <div
                          style={{
                            width: "16px",
                            height: "16px",
                            border: "2px solid rgba(255,255,255,0.3)",
                            borderTopColor: "white",
                            borderRadius: "50%",
                            animation: "spin-slow 0.7s linear infinite",
                          }}
                        />
                        Uploading...
                      </>
                    ) : (
                      <>
                        <svg
                          width="16"
                          height="16"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2.5"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        >
                          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                          <polyline points="17 8 12 3 7 8" />
                          <line x1="12" y1="3" x2="12" y2="15" />
                        </svg>
                        Upload Document
                      </>
                    )}
                  </button>
                </>
              )}
            </div>
          </form>

          {/* Result message */}
          {note && (
            <div
              className="animate-fade-in"
              style={{
                margin: "0 2rem 2rem",
                padding: "14px 16px",
                borderRadius: "10px",
                display: "flex",
                alignItems: "flex-start",
                gap: "10px",
                background:
                  noteTone === "error" || noteTone === "conflict"
                    ? "rgba(255,107,107,0.08)"
                    : noteTone === "success"
                      ? "rgba(0,212,170,0.08)"
                      : "rgba(108,99,255,0.08)",
                border: `1px solid ${
                  noteTone === "error" || noteTone === "conflict"
                    ? "rgba(255,107,107,0.2)"
                    : noteTone === "success"
                      ? "rgba(0,212,170,0.2)"
                      : "rgba(108,99,255,0.2)"
                }`,
              }}
            >
              {noteTone === "success" ? (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#00d4aa"
                  strokeWidth="2.5"
                  style={{ flexShrink: 0, marginTop: "2px" }}
                >
                  <polyline points="20 6 9 17 4 12" />
                </svg>
              ) : noteTone === "conflict" ? (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#ffb347"
                  strokeWidth="2"
                  style={{ flexShrink: 0, marginTop: "2px" }}
                >
                  <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
                  <line x1="12" y1="9" x2="12" y2="13" />
                  <line x1="12" y1="17" x2="12.01" y2="17" />
                </svg>
              ) : (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#ff6b6b"
                  strokeWidth="2"
                  style={{ flexShrink: 0, marginTop: "2px" }}
                >
                  <circle cx="12" cy="12" r="10" />
                  <line x1="15" y1="9" x2="9" y2="15" />
                  <line x1="9" y1="9" x2="15" y2="15" />
                </svg>
              )}
              <p
                style={{
                  margin: 0,
                  fontSize: "0.85rem",
                  lineHeight: 1.55,
                  color:
                    noteTone === "success"
                      ? "#00d4aa"
                      : noteTone === "conflict"
                        ? "#ffb347"
                        : "#ff6b6b",
                }}
              >
                {note}
              </p>
            </div>
          )}
        </div>

        {/* Info row */}
        <div
          style={{
            display: "flex",
            gap: "10px",
            marginTop: "1rem",
          }}
          className="delay-200 animate-fade-up"
        >
          {[
            { icon: "🔒", label: "Encrypted transfer" },
            { icon: "⚡", label: "Instant processing" },
            { icon: "✓", label: "Version control" },
          ].map(({ icon, label }) => (
            <div
              key={label}
              style={{
                flex: 1,
                display: "flex",
                alignItems: "center",
                gap: "6px",
                padding: "8px 12px",
                borderRadius: "8px",
                background: "rgba(255,255,255,0.02)",
                border: "1px solid rgba(255,255,255,0.06)",
                fontSize: "0.75rem",
                color: "var(--text-muted)",
                justifyContent: "center",
              }}
            >
              <span>{icon}</span>
              <span>{label}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
