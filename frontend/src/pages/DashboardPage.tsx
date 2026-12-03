import { useState, useEffect, useCallback } from "react";
import type { CSSProperties, ReactNode } from "react";

import {
  fetchUploadedFiles,
  deleteDocument,
} from "../services/dashboardService";

import type { UploadedFile } from "../types/dashboard";

const fmt = {
  bytes: (b: number) => {
    if (!b || b === 0) return "--";
    if (b < 1024) return `${b} B`;
    if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
    return `${(b / (1024 * 1024)).toFixed(1)} MB`;
  },
  date: (d?: string) => {
    if (!d) return "--";
    const parsed = new Date(d);
    if (Number.isNaN(parsed.getTime())) {
      return d;
    }
    return parsed.toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  },
  ext: (name: string) => name.split(".").pop()?.toUpperCase() ?? "FILE",
};

const EXT_COLORS: Record<string, string> = {
  PDF: "#ff6b6b",
  DOCX: "#4fc3f7",
  DOC: "#4fc3f7",
  XLSX: "#81c784",
  XLS: "#81c784",
  PNG: "#ce93d8",
  JPG: "#ce93d8",
  JPEG: "#ce93d8",
  TXT: "#aaaaaa",
  CSV: "#81c784",
  ZIP: "#ffb347",
  JSON: "#00d4aa",
  MP4: "#f06292",
  MP3: "#f06292",
  PPTX: "#ff9800",
};

const toTimeValue = (value?: string): number => {
  if (!value) return 0;
  const time = Date.parse(value);
  return Number.isFinite(time) ? time : 0;
};

const shellStyle: CSSProperties = {
  minHeight: "calc(100vh - 64px)",
  padding: "2.65rem 2.1rem 2.2rem",
};

const containerStyle: CSSProperties = {
  maxWidth: "1120px",
  margin: "0 auto",
};

const cardBorder = "1px solid rgba(255,255,255,0.08)";
const tableColumns = "minmax(260px,1fr) 92px 98px 170px 116px";

function FileIcon({ name, size = 16 }: { name: string; size?: number }) {
  const ext = fmt.ext(name);
  const color = EXT_COLORS[ext] ?? "#6c63ff";
  return (
    <div
      style={{
        width: size + 20,
        height: size + 20,
        borderRadius: "11px",
        background: `${color}16`,
        border: `1px solid ${color}2f`,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        flexShrink: 0,
      }}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        stroke={color}
        strokeWidth="1.6"
      >
        <path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" />
        <polyline points="13 2 13 9 20 9" />
      </svg>
    </div>
  );
}

function StatCard({
  icon,
  label,
  value,
  sub,
  color,
  loading,
}: {
  icon: ReactNode;
  label: string;
  value: string | number;
  sub?: string;
  color: string;
  loading?: boolean;
}) {
  return (
    <div
      style={{
        background:
          "linear-gradient(180deg, rgba(255,255,255,0.03) 0%, rgba(255,255,255,0.012) 100%)",
        border: cardBorder,
        borderRadius: "18px",
        padding: "1.2rem 1.35rem 1.15rem",
        position: "relative",
        overflow: "hidden",
        minHeight: "162px",
      }}
    >
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          height: "2px",
          background: color,
          opacity: 0.88,
        }}
      />

      <div
        style={{
          width: "42px",
          height: "42px",
          borderRadius: "12px",
          background: `${color}17`,
          border: `1px solid ${color}2f`,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          marginBottom: "15px",
        }}
      >
        {icon}
      </div>

      <div
        style={{
          fontSize: "clamp(1.82rem, 2.6vw, 2.35rem)",
          fontFamily: "var(--font-display)",
          fontWeight: 400,
          color: loading ? "var(--text-muted)" : "var(--text-primary)",
          lineHeight: 1.02,
          letterSpacing: "-0.028em",
          fontVariantNumeric: "tabular-nums lining-nums",
          textWrap: "balance",
        }}
      >
        {loading ? "..." : value}
      </div>

      <div
        style={{
          fontSize: "0.73rem",
          color: "var(--text-secondary)",
          marginTop: "0.65rem",
          fontWeight: 620,
          lineHeight: 1.2,
          letterSpacing: "0.08em",
          textTransform: "uppercase",
        }}
      >
        {label}
      </div>

      {sub && (
        <div
          style={{
            fontSize: "0.78rem",
            color: "var(--text-muted)",
            marginTop: "0.38rem",
            lineHeight: 1.3,
            fontWeight: 500,
          }}
        >
          {sub}
        </div>
      )}
    </div>
  );
}

export default function DashboardPage({ canManage = false }: { canManage?: boolean }) {
  const [files, setFiles] = useState<UploadedFile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<"name" | "size" | "date">("date");
  const [deletingFile, setDeletingFile] = useState<string | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [toast, setToast] = useState<{
    msg: string;
    type: "success" | "error";
  } | null>(null);
  const [page, setPage] = useState(1);
  const [searchFocused, setSearchFocused] = useState(false);
  const PER_PAGE = 10;

  const showToast = useCallback((msg: string, type: "success" | "error") => {
    setToast({ msg, type });
    setTimeout(() => setToast(null), 3500);
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchUploadedFiles();
      setFiles(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load documents.");
      setFiles([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;

    fetchUploadedFiles()
      .then((data) => {
        if (!active) {
          return;
        }
        setFiles(data);
        setError(null);
      })
      .catch((e) => {
        if (!active) {
          return;
        }
        setError(e instanceof Error ? e.message : "Failed to load documents.");
        setFiles([]);
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, []);

  const handleDelete = async (fileName: string) => {
    if (!canManage) return;
    if (deleteConfirm !== fileName) {
      setDeleteConfirm(fileName);
      return;
    }
    setDeletingFile(fileName);
    setDeleteConfirm(null);
    try {
      await deleteDocument(fileName);
      await load();
      showToast(`"${fileName}" deleted.`, "success");
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Delete failed.", "error");
    } finally {
      setDeletingFile(null);
    }
  };

  const filtered = files
    .filter((f) => f.fileName.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => {
      if (sortBy === "name") return a.fileName.localeCompare(b.fileName);
      if (sortBy === "size") return (b.size ?? 0) - (a.size ?? 0);
      return toTimeValue(b.uploadedAt) - toTimeValue(a.uploadedAt);
    });

  const totalPages = Math.max(1, Math.ceil(filtered.length / PER_PAGE));
  const currentPage = Math.min(page, totalPages);
  const paginated = filtered.slice((currentPage - 1) * PER_PAGE, currentPage * PER_PAGE);
  const totalSize = files.reduce((s, f) => s + (f.size ?? 0), 0);
  const totalChunks = files.reduce((s, f) => s + (f.chunks ?? 0), 0);
  const lastUpload = files
    .slice()
    .sort(
      (a, b) => toTimeValue(b.uploadedAt) - toTimeValue(a.uploadedAt),
    )[0]?.uploadedAt;

  const extCounts: Record<string, number> = {};
  files.forEach((f) => {
    const ext = fmt.ext(f.fileName);
    extCounts[ext] = (extCounts[ext] ?? 0) + 1;
  });

  return (
    <div style={shellStyle}>
      <div style={containerStyle}>
        {toast && (
          <div
            className="animate-fade-in"
            style={{
              position: "fixed",
              top: "76px",
              right: "24px",
              zIndex: 200,
              padding: "11px 17px",
              borderRadius: "11px",
              background:
                toast.type === "success"
                  ? "rgba(0,212,170,0.12)"
                  : "rgba(255,107,107,0.12)",
              border: `1px solid ${
                toast.type === "success"
                  ? "rgba(0,212,170,0.3)"
                  : "rgba(255,107,107,0.3)"
              }`,
              color: toast.type === "success" ? "#00d4aa" : "#ff6b6b",
              fontSize: "0.84rem",
              fontWeight: 600,
              lineHeight: 1.25,
              letterSpacing: "0.01em",
              display: "flex",
              alignItems: "center",
              gap: "8px",
              boxShadow: "0 8px 32px rgba(0,0,0,0.52)",
            }}
          >
            {toast.type === "success" ? (
              <svg
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.5"
              >
                <polyline points="20 6 9 17 4 12" />
              </svg>
            ) : (
              <svg
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <circle cx="12" cy="12" r="10" />
                <line x1="15" y1="9" x2="9" y2="15" />
                <line x1="9" y1="9" x2="15" y2="15" />
              </svg>
            )}
            {toast.msg}
          </div>
        )}

        <div
          style={{
            marginBottom: "2.05rem",
            display: "flex",
            alignItems: "flex-start",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: "14px",
          }}
          className="animate-fade-up"
        >
          <div>
            <h1
              style={{
                fontFamily: "var(--font-display)",
                fontWeight: 400,
                fontSize: "2rem",
                margin: "0 0 0.4rem",
                lineHeight: 1,
                letterSpacing: "-0.03em",
                color: "var(--text-primary)",
              }}
            >
              Dashboard
            </h1>
            <p
              style={{
                margin: 0,
                fontSize: "0.93rem",
                fontWeight: 500,
                lineHeight: 1.4,
                color: "var(--text-secondary)",
              }}
            >
              Monitor and manage your document knowledge base
            </p>
          </div>

          <button
            onClick={load}
            disabled={loading}
            style={{
              display: "flex",
              alignItems: "center",
              gap: "8px",
              padding: "9px 16px",
              borderRadius: "10px",
              background: "rgba(255,255,255,0.04)",
              border: "1px solid rgba(255,255,255,0.11)",
              color: "var(--text-secondary)",
              cursor: loading ? "not-allowed" : "pointer",
              fontSize: "0.82rem",
              letterSpacing: "0.01em",
              fontWeight: 620,
              transition: "all 0.2s",
            }}
          >
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              style={{
                animation: loading ? "spin-slow 0.8s linear infinite" : "none",
              }}
            >
              <polyline points="23 4 23 10 17 10" />
              <polyline points="1 20 1 14 7 14" />
              <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15" />
            </svg>
            Refresh
          </button>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(215px, 1fr))",
            gap: "14px",
            marginBottom: "1.7rem",
          }}
          className="delay-100 animate-fade-up"
        >
          <StatCard
            loading={loading}
            color="#6c63ff"
            label="Total Documents"
            value={files.length}
            sub={`${files.length} file${files.length !== 1 ? "s" : ""} indexed`}
            icon={
              <svg
                width="17"
                height="17"
                viewBox="0 0 24 24"
                fill="none"
                stroke="#6c63ff"
                strokeWidth="1.8"
              >
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                <polyline points="14 2 14 8 20 8" />
                <line x1="16" y1="13" x2="8" y2="13" />
                <line x1="16" y1="17" x2="8" y2="17" />
                <polyline points="10 9 9 9 8 9" />
              </svg>
            }
          />

          <StatCard
            loading={loading}
            color="#00d4aa"
            label="Text Chunks"
            value={totalChunks > 0 ? totalChunks.toLocaleString() : "--"}
            sub="Vector segments in index"
            icon={
              <svg
                width="17"
                height="17"
                viewBox="0 0 24 24"
                fill="none"
                stroke="#00d4aa"
                strokeWidth="1.8"
              >
                <rect x="3" y="3" width="7" height="7" />
                <rect x="14" y="3" width="7" height="7" />
                <rect x="14" y="14" width="7" height="7" />
                <rect x="3" y="14" width="7" height="7" />
              </svg>
            }
          />

          <StatCard
            loading={loading}
            color="#ffb347"
            label="Storage Used"
            value={totalSize > 0 ? fmt.bytes(totalSize) : "--"}
            sub="Total uploaded size"
            icon={
              <svg
                width="17"
                height="17"
                viewBox="0 0 24 24"
                fill="none"
                stroke="#ffb347"
                strokeWidth="1.8"
              >
                <ellipse cx="12" cy="5" rx="9" ry="3" />
                <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" />
                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
              </svg>
            }
          />

          <StatCard
            loading={loading}
            color="#ce93d8"
            label="Last Upload"
            value={lastUpload ? fmt.date(lastUpload).split(",")[0] : "--"}
            sub={lastUpload ? fmt.date(lastUpload) : "No uploads yet"}
            icon={
              <svg
                width="17"
                height="17"
                viewBox="0 0 24 24"
                fill="none"
                stroke="#ce93d8"
                strokeWidth="1.8"
              >
                <circle cx="12" cy="12" r="10" />
                <polyline points="12 6 12 12 16 14" />
              </svg>
            }
          />
        </div>

        {!loading && Object.keys(extCounts).length > 0 && (
          <div
            style={{
              background: "var(--bg-card)",
              border: cardBorder,
              borderRadius: "15px",
              padding: "1rem 1.2rem",
              marginBottom: "1.55rem",
              display: "flex",
              alignItems: "center",
              gap: "12px",
              flexWrap: "wrap",
            }}
            className="delay-200 animate-fade-up"
          >
            <span
              style={{
                fontSize: "0.72rem",
                fontWeight: 700,
                color: "var(--text-muted)",
                letterSpacing: "0.09em",
                textTransform: "uppercase",
                whiteSpace: "nowrap",
                lineHeight: 1,
              }}
            >
              File Types
            </span>

            <div style={{ display: "flex", gap: "7px", flexWrap: "wrap" }}>
              {Object.entries(extCounts)
                .sort((a, b) => b[1] - a[1])
                .map(([ext, count]) => {
                  const c = EXT_COLORS[ext] ?? "#6c63ff";
                  return (
                    <span
                      key={ext}
                      style={{
                        padding: "4px 11px",
                        borderRadius: "999px",
                        background: `${c}15`,
                        border: `1px solid ${c}2a`,
                        fontSize: "0.75rem",
                        fontWeight: 650,
                        color: c,
                        display: "flex",
                        alignItems: "center",
                        lineHeight: 1,
                        gap: "6px",
                      }}
                    >
                      {ext}
                      <span
                        style={{
                          background: `${c}20`,
                          borderRadius: "999px",
                          padding: "2px 7px",
                          fontSize: "0.68rem",
                          fontWeight: 700,
                        }}
                      >
                        {count}
                      </span>
                    </span>
                  );
                })}
            </div>
          </div>
        )}

        <div
          style={{
            background: "var(--bg-card)",
            border: cardBorder,
            borderRadius: "20px",
            overflow: "hidden",
            boxShadow: "inset 0 1px 0 rgba(255,255,255,0.02)",
          }}
          className="delay-200 animate-fade-up"
        >
          <div
            style={{
              padding: "1.1rem 1.4rem",
              borderBottom: "1px solid rgba(255,255,255,0.06)",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "10px",
              flexWrap: "wrap",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
              <span
                style={{
                  fontFamily: "var(--font-display)",
                  fontWeight: 400,
                  fontSize: "1.02rem",
                  letterSpacing: "-0.01em",
                  color: "var(--text-primary)",
                }}
              >
                Documents
              </span>

              {!loading && (
                <span
                  style={{
                    fontSize: "0.7rem",
                    fontWeight: 700,
                    padding: "2px 8px",
                    borderRadius: "999px",
                    background: "rgba(108,99,255,0.12)",
                    color: "#8b85ff",
                    border: "1px solid rgba(108,99,255,0.24)",
                    lineHeight: 1.2,
                  }}
                >
                  {filtered.length}
                </span>
              )}
            </div>

            <div
              style={{
                display: "flex",
                gap: "8px",
                alignItems: "center",
                flexWrap: "wrap",
              }}
            >
              <div style={{ position: "relative" }}>
                <div
                  style={{
                    position: "absolute",
                    left: "11px",
                    top: "50%",
                    transform: "translateY(-50%)",
                    color: searchFocused ? "#6c63ff" : "var(--text-muted)",
                    pointerEvents: "none",
                    transition: "color 0.2s",
                  }}
                >
                  <svg
                    width="13"
                    height="13"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.4"
                  >
                    <circle cx="11" cy="11" r="8" />
                    <line x1="21" y1="21" x2="16.65" y2="16.65" />
                  </svg>
                </div>

                <input
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                  onFocus={() => setSearchFocused(true)}
                  onBlur={() => setSearchFocused(false)}
                  placeholder="Search documents..."
                  style={{
                    paddingLeft: "33px",
                    paddingRight: "12px",
                    height: "35px",
                    background: searchFocused
                      ? "rgba(108,99,255,0.06)"
                      : "rgba(255,255,255,0.04)",
                    border: `1px solid ${
                      searchFocused
                        ? "rgba(108,99,255,0.42)"
                        : "rgba(255,255,255,0.09)"
                    }`,
                    borderRadius: "9px",
                    color: "var(--text-primary)",
                    fontSize: "0.83rem",
                    fontWeight: 520,
                    outline: "none",
                    width: "198px",
                    transition: "all 0.2s",
                    boxShadow: searchFocused
                      ? "0 0 0 3px rgba(108,99,255,0.1)"
                      : "none",
                  }}
                />
              </div>

              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
                style={{
                  height: "35px",
                  padding: "0 11px",
                  borderRadius: "9px",
                  background: "rgba(255,255,255,0.04)",
                  border: "1px solid rgba(255,255,255,0.09)",
                  color: "var(--text-secondary)",
                  fontSize: "0.83rem",
                  fontWeight: 520,
                  outline: "none",
                  cursor: "pointer",
                }}
              >
                <option value="date">Sort: Latest</option>
                <option value="name">Sort: Name</option>
                <option value="size">Sort: Size</option>
              </select>
            </div>
          </div>

          {loading && (
            <div style={{ padding: "4.2rem 2rem", textAlign: "center" }}>
              <div
                style={{
                  width: "34px",
                  height: "34px",
                  margin: "0 auto 14px",
                  border: "3px solid rgba(108,99,255,0.15)",
                  borderTopColor: "#6c63ff",
                  borderRadius: "50%",
                  animation: "spin-slow 0.75s linear infinite",
                }}
              />
              <p
                style={{
                  margin: 0,
                  color: "var(--text-muted)",
                  fontSize: "0.88rem",
                  fontWeight: 500,
                }}
              >
                Loading documents...
              </p>
            </div>
          )}

          {!loading && error && (
            <div style={{ padding: "3.6rem 2rem", textAlign: "center" }}>
              <div
                style={{
                  width: "46px",
                  height: "46px",
                  borderRadius: "13px",
                  background: "rgba(255,107,107,0.1)",
                  border: "1px solid rgba(255,107,107,0.2)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  margin: "0 auto 14px",
                }}
              >
                <svg
                  width="20"
                  height="20"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#ff6b6b"
                  strokeWidth="2"
                >
                  <circle cx="12" cy="12" r="10" />
                  <line x1="12" y1="8" x2="12" y2="12" />
                  <line x1="12" y1="16" x2="12.01" y2="16" />
                </svg>
              </div>
              <p
                style={{
                  margin: "0 0 6px",
                  color: "#ff6b6b",
                  fontWeight: 650,
                  fontSize: "0.99rem",
                  lineHeight: 1.2,
                }}
              >
                Failed to load documents
              </p>
              <p
                style={{
                  margin: "0 0 18px",
                  color: "var(--text-muted)",
                  fontSize: "0.84rem",
                  fontWeight: 500,
                }}
              >
                {error}
              </p>
              <button
                onClick={load}
                style={{
                  padding: "8px 20px",
                  borderRadius: "9px",
                  background: "rgba(255,107,107,0.1)",
                  border: "1px solid rgba(255,107,107,0.25)",
                  color: "#ff6b6b",
                  cursor: "pointer",
                  fontSize: "0.82rem",
                  fontWeight: 650,
                }}
              >
                Try Again
              </button>
            </div>
          )}

          {!loading && !error && files.length === 0 && (
            <div style={{ padding: "4.6rem 2rem", textAlign: "center" }}>
              <div
                style={{
                  width: "54px",
                  height: "54px",
                  borderRadius: "16px",
                  background: "rgba(108,99,255,0.08)",
                  border: "1px solid rgba(108,99,255,0.14)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  margin: "0 auto 16px",
                }}
              >
                <svg
                  width="22"
                  height="22"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#6c63ff"
                  strokeWidth="1.5"
                >
                  <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                  <polyline points="14 2 14 8 20 8" />
                </svg>
              </div>
              <p
                style={{
                  margin: "0 0 5px",
                  fontWeight: 700,
                  color: "var(--text-primary)",
                  fontSize: "1rem",
                }}
              >
                No documents uploaded yet
              </p>
              <p
                style={{
                  margin: 0,
                  color: "var(--text-muted)",
                  fontSize: "0.84rem",
                  fontWeight: 500,
                }}
              >
                Upload your first document using the Upload tab
              </p>
            </div>
          )}

          {!loading && !error && files.length > 0 && filtered.length === 0 && (
            <div style={{ padding: "3rem 2rem", textAlign: "center" }}>
              <p
                style={{
                  margin: 0,
                  color: "var(--text-muted)",
                  fontSize: "0.89rem",
                  fontWeight: 500,
                }}
              >
                No results for{" "}
                <strong
                  style={{ color: "var(--text-secondary)", fontWeight: 700 }}
                >
                  "{search}"
                </strong>
              </p>
            </div>
          )}

          {!loading && !error && paginated.length > 0 && (
            <>
              <div style={{ overflowX: "auto" }}>
                <div
                  style={{
                    minWidth: "760px",
                    display: "grid",
                    gridTemplateColumns: tableColumns,
                    padding: "10px 1.4rem",
                    borderBottom: "1px solid rgba(255,255,255,0.04)",
                  }}
                >
                  {(
                    ["Document", "Type", "Size", "Uploaded", "Actions"] as const
                  ).map((h, i) => (
                    <span
                      key={h}
                      style={{
                        fontSize: "0.68rem",
                        fontWeight: 700,
                        letterSpacing: "0.1em",
                        textTransform: "uppercase",
                        color: "var(--text-muted)",
                        textAlign: i === 4 ? "right" : "left",
                        lineHeight: 1,
                      }}
                    >
                      {h}
                    </span>
                  ))}
                </div>

                {paginated.map((file, idx) => {
                  const ext = fmt.ext(file.fileName);
                  const extColor = EXT_COLORS[ext] ?? "#6c63ff";
                  const isDeleting = deletingFile === file.fileName;
                  const isConfirming = deleteConfirm === file.fileName;

                  return (
                    <div
                      key={file.fileName}
                      style={{
                        minWidth: "760px",
                        display: "grid",
                        gridTemplateColumns: tableColumns,
                        padding: "13px 1.4rem",
                        borderBottom:
                          idx < paginated.length - 1
                            ? "1px solid rgba(255,255,255,0.04)"
                            : "none",
                        alignItems: "center",
                        opacity: isDeleting ? 0.4 : 1,
                        transition: "background 0.15s, opacity 0.2s",
                        background: isConfirming
                          ? "rgba(255,107,107,0.04)"
                          : "transparent",
                      }}
                      onMouseEnter={(e) => {
                        if (!isConfirming) {
                          (e.currentTarget as HTMLElement).style.background =
                            "rgba(255,255,255,0.02)";
                        }
                      }}
                      onMouseLeave={(e) => {
                        (e.currentTarget as HTMLElement).style.background =
                          isConfirming
                            ? "rgba(255,107,107,0.04)"
                            : "transparent";
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: "11px",
                          minWidth: 0,
                        }}
                      >
                        <FileIcon name={file.fileName} size={15} />
                        <div style={{ minWidth: 0 }}>
                          <p
                            style={{
                              margin: "0 0 2px",
                              fontSize: "0.9rem",
                              fontWeight: 580,
                              letterSpacing: "0.005em",
                              color: "var(--text-primary)",
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                            }}
                          >
                            {file.fileName}
                          </p>

                          {(file.chunks ?? 0) > 0 && (
                            <p
                              style={{
                                margin: 0,
                                fontSize: "0.73rem",
                                color: "var(--text-muted)",
                                fontWeight: 500,
                              }}
                            >
                              {file.chunks} chunk{file.chunks !== 1 ? "s" : ""}
                            </p>
                          )}
                        </div>
                      </div>

                      <div>
                        <span
                          style={{
                            padding: "4px 8px",
                            borderRadius: "7px",
                            fontSize: "0.67rem",
                            fontWeight: 760,
                            letterSpacing: "0.07em",
                            textTransform: "uppercase",
                            lineHeight: 1,
                            background: `${extColor}17`,
                            color: extColor,
                            border: `1px solid ${extColor}2d`,
                          }}
                        >
                          {ext}
                        </span>
                      </div>

                      <span
                        style={{
                          fontSize: "0.84rem",
                          color: "var(--text-secondary)",
                          fontWeight: 560,
                          fontVariantNumeric: "tabular-nums lining-nums",
                        }}
                      >
                        {fmt.bytes(file.size ?? 0)}
                      </span>

                      <span
                        style={{
                          fontSize: "0.78rem",
                          color: "var(--text-muted)",
                          fontWeight: 520,
                          fontVariantNumeric: "tabular-nums lining-nums",
                        }}
                      >
                        {fmt.date(file.uploadedAt)}
                      </span>

                      <div
                        style={{
                          display: "flex",
                          justifyContent: "flex-end",
                          gap: "6px",
                        }}
                      >
                        {!canManage ? null : isConfirming ? (
                          <>
                            <button
                              onClick={() => setDeleteConfirm(null)}
                              style={{
                                padding: "5px 10px",
                                borderRadius: "7px",
                                cursor: "pointer",
                                background: "rgba(255,255,255,0.05)",
                                border: "1px solid rgba(255,255,255,0.1)",
                                color: "var(--text-secondary)",
                                fontSize: "0.72rem",
                                fontWeight: 560,
                              }}
                            >
                              Cancel
                            </button>
                            <button
                              onClick={() => handleDelete(file.fileName)}
                              style={{
                                padding: "5px 10px",
                                borderRadius: "7px",
                                cursor: "pointer",
                                background: "rgba(255,107,107,0.18)",
                                border: "1px solid rgba(255,107,107,0.35)",
                                color: "#ff6b6b",
                                fontSize: "0.72rem",
                                fontWeight: 700,
                              }}
                            >
                              Delete
                            </button>
                          </>
                        ) : (
                          <button
                            onClick={() => handleDelete(file.fileName)}
                            disabled={isDeleting}
                            title="Delete document"
                            style={{
                              width: "31px",
                              height: "31px",
                              borderRadius: "8px",
                              background: "rgba(255,107,107,0.08)",
                              border: "1px solid rgba(255,107,107,0.14)",
                              color: "#ff6b6b",
                              cursor: isDeleting ? "not-allowed" : "pointer",
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              transition: "all 0.15s",
                            }}
                            onMouseEnter={(e) => {
                              (
                                e.currentTarget as HTMLButtonElement
                              ).style.background = "rgba(255,107,107,0.18)";
                              (
                                e.currentTarget as HTMLButtonElement
                              ).style.borderColor = "rgba(255,107,107,0.3)";
                            }}
                            onMouseLeave={(e) => {
                              (
                                e.currentTarget as HTMLButtonElement
                              ).style.background = "rgba(255,107,107,0.08)";
                              (
                                e.currentTarget as HTMLButtonElement
                              ).style.borderColor = "rgba(255,107,107,0.14)";
                            }}
                          >
                            {isDeleting ? (
                              <div
                                style={{
                                  width: "11px",
                                  height: "11px",
                                  border: "2px solid rgba(255,107,107,0.25)",
                                  borderTopColor: "#ff6b6b",
                                  borderRadius: "50%",
                                  animation: "spin-slow 0.7s linear infinite",
                                }}
                              />
                            ) : (
                              <svg
                                width="12"
                                height="12"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth="2.2"
                              >
                                <polyline points="3 6 5 6 21 6" />
                                <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
                              </svg>
                            )}
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {totalPages > 1 && (
                <div
                  style={{
                    padding: "12px 1.4rem",
                    borderTop: "1px solid rgba(255,255,255,0.05)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "10px",
                    flexWrap: "wrap",
                  }}
                >
                  <span
                    style={{
                      fontSize: "0.77rem",
                      color: "var(--text-muted)",
                      fontWeight: 550,
                      fontVariantNumeric: "tabular-nums lining-nums",
                    }}
                  >
                    {(currentPage - 1) * PER_PAGE + 1}-
                    {Math.min(currentPage * PER_PAGE, filtered.length)} of{" "}
                    {filtered.length}
                  </span>

                  <div style={{ display: "flex", gap: "4px" }}>
                    <button
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      disabled={currentPage === 1}
                      style={{
                        width: "32px",
                        height: "30px",
                        borderRadius: "7px",
                        background: "rgba(255,255,255,0.03)",
                        border: "1px solid rgba(255,255,255,0.08)",
                        color:
                          currentPage === 1
                            ? "var(--text-muted)"
                            : "var(--text-secondary)",
                        cursor: currentPage === 1 ? "not-allowed" : "pointer",
                        fontSize: "0.82rem",
                        fontWeight: 600,
                      }}
                    >
                      <span aria-hidden="true">&larr;</span>
                    </button>

                    {Array.from({ length: totalPages }, (_, i) => i + 1).map(
                      (n) => (
                        <button
                          key={n}
                          onClick={() => setPage(n)}
                          style={{
                            width: "31px",
                            height: "30px",
                            borderRadius: "7px",
                            background:
                              n === currentPage
                                ? "rgba(108,99,255,0.15)"
                                : "rgba(255,255,255,0.03)",
                            border: `1px solid ${
                              n === currentPage
                                ? "rgba(108,99,255,0.35)"
                                : "rgba(255,255,255,0.08)"
                            }`,
                            color:
                              n === currentPage ? "#8b85ff" : "var(--text-secondary)",
                            cursor: "pointer",
                            fontSize: "0.78rem",
                            fontWeight: n === currentPage ? 700 : 520,
                            fontVariantNumeric: "tabular-nums lining-nums",
                          }}
                        >
                          {n}
                        </button>
                      ),
                    )}

                    <button
                      onClick={() =>
                        setPage((p) => Math.min(totalPages, p + 1))
                      }
                      disabled={currentPage === totalPages}
                      style={{
                        width: "32px",
                        height: "30px",
                        borderRadius: "7px",
                        background: "rgba(255,255,255,0.03)",
                        border: "1px solid rgba(255,255,255,0.08)",
                        color:
                          currentPage === totalPages
                            ? "var(--text-muted)"
                            : "var(--text-secondary)",
                        cursor: currentPage === totalPages ? "not-allowed" : "pointer",
                        fontSize: "0.82rem",
                        fontWeight: 600,
                      }}
                    >
                      <span aria-hidden="true">&rarr;</span>
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <div
          style={{
            display: "flex",
            gap: "8px",
            marginTop: "1.2rem",
            flexWrap: "wrap",
          }}
          className="delay-300 animate-fade-up"
        >
          {[
            { label: "JWT auth", dot: "#6c63ff" },
            { label: "Vector indexed", dot: "#00d4aa" },
            { label: "Bilingual (EN/BN)", dot: "#ffb347" },
            { label: "Auto refresh", dot: "#7ea1ff" },
          ].map(({ label, dot }) => (
            <div
              key={label}
              style={{
                display: "flex",
                alignItems: "center",
                gap: "7px",
                padding: "6px 12px",
                borderRadius: "999px",
                background: "rgba(255,255,255,0.02)",
                border: "1px solid rgba(255,255,255,0.06)",
                fontSize: "0.74rem",
                fontWeight: 560,
                letterSpacing: "0.01em",
                color: "var(--text-muted)",
              }}
            >
              <span
                style={{
                  width: "7px",
                  height: "7px",
                  borderRadius: "999px",
                  background: dot,
                  boxShadow: `0 0 0 4px ${dot}22`,
                }}
              />
              <span>{label}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
