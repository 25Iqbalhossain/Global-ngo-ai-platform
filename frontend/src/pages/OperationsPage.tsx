import { useState, type FormEvent } from "react";
import {
  fetchApifyRunStatus,
  runApifyIngestion,
} from "../services/providerService";
import type { ApifyRunResult } from "../types/providers";

const shellStyle = {
  minHeight: "calc(100vh - 64px)",
  padding: "2.75rem 2rem 3rem",
};

const containerStyle = {
  maxWidth: "1120px",
  margin: "0 auto",
};

const cardStyle = {
  background: "var(--bg-card)",
  border: "1px solid rgba(255,255,255,0.08)",
  borderRadius: "20px",
  overflow: "hidden",
  position: "relative" as const,
  boxShadow: "inset 0 1px 0 rgba(255,255,255,0.02)",
};

const inputStyle = {
  width: "100%",
  background: "rgba(255,255,255,0.03)",
  border: "1px solid rgba(255,255,255,0.1)",
  borderRadius: "12px",
  padding: "12px 14px",
  color: "var(--text-primary)",
  fontSize: "0.92rem",
  outline: "none",
};

const labelStyle = {
  display: "block",
  marginBottom: "8px",
  fontSize: "0.77rem",
  fontWeight: 700,
  letterSpacing: "0.08em",
  textTransform: "uppercase" as const,
  color: "var(--text-muted)",
};

const sectionTitleStyle = {
  fontFamily: "var(--font-display)",
  fontWeight: 400,
  fontSize: "1.15rem",
  letterSpacing: "-0.02em",
  color: "var(--text-primary)",
  margin: 0,
};

const noteStyle = (tone: "success" | "error" | "info") => ({
  marginTop: "1rem",
  padding: "12px 14px",
  borderRadius: "12px",
  background:
    tone === "success"
      ? "rgba(0,212,170,0.08)"
      : tone === "error"
        ? "rgba(255,107,107,0.08)"
        : "rgba(126,161,255,0.08)",
  border:
    tone === "success"
      ? "1px solid rgba(0,212,170,0.2)"
      : tone === "error"
        ? "1px solid rgba(255,107,107,0.2)"
        : "1px solid rgba(126,161,255,0.2)",
  color:
    tone === "success"
      ? "#00d4aa"
      : tone === "error"
        ? "#ff6b6b"
        : "#7ea1ff",
  fontSize: "0.84rem",
  lineHeight: 1.5,
});

const statusPill = (status: string) => {
  const normalized = status.toLowerCase();
  const tone =
    normalized === "succeeded"
      ? { bg: "rgba(0,212,170,0.12)", border: "rgba(0,212,170,0.28)", color: "#00d4aa" }
      : normalized === "running"
        ? { bg: "rgba(126,161,255,0.12)", border: "rgba(126,161,255,0.28)", color: "#7ea1ff" }
        : { bg: "rgba(255,107,107,0.12)", border: "rgba(255,107,107,0.28)", color: "#ff6b6b" };

  return (
    <span
      style={{
        padding: "5px 10px",
        borderRadius: "999px",
        background: tone.bg,
        border: `1px solid ${tone.border}`,
        color: tone.color,
        fontSize: "0.72rem",
        fontWeight: 700,
        letterSpacing: "0.06em",
        textTransform: "uppercase",
      }}
    >
      {status}
    </span>
  );
};

export default function OperationsPage() {
  const [urlText, setUrlText] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [maxPages, setMaxPages] = useState("10");
  const [scrapeLoading, setScrapeLoading] = useState(false);
  const [scrapeResult, setScrapeResult] = useState<ApifyRunResult | null>(null);
  const [scrapeError, setScrapeError] = useState<string | null>(null);

  const parsedUrls = urlText
    .split(/\r?\n|,/)
    .map((item) => item.trim())
    .filter(Boolean);

  const handleScrapeSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setScrapeError(null);
    setScrapeLoading(true);

    try {
      const result = await runApifyIngestion({
        urls: parsedUrls,
        sourceName,
        maxPages: Number.parseInt(maxPages, 10) || undefined,
      });
      setScrapeResult(result);
    } catch (error) {
      setScrapeError(error instanceof Error ? error.message : "Failed to start scraping.");
      setScrapeResult(null);
    } finally {
      setScrapeLoading(false);
    }
  };

  const handleRefreshStatus = async () => {
    if (!scrapeResult?.runId) {
      return;
    }

    setScrapeLoading(true);
    setScrapeError(null);
    try {
      const result = await fetchApifyRunStatus(scrapeResult.runId);
      setScrapeResult(result);
    } catch (error) {
      setScrapeError(error instanceof Error ? error.message : "Failed to refresh run status.");
    } finally {
      setScrapeLoading(false);
    }
  };

  return (
    <div style={shellStyle}>
      <div style={containerStyle}>
        <div style={{ marginBottom: "2rem" }} className="animate-fade-up">
          <h1
            style={{
              fontFamily: "var(--font-display)",
              fontWeight: 400,
              fontSize: "2rem",
              margin: "0 0 0.45rem",
              lineHeight: 1,
              letterSpacing: "-0.03em",
              color: "var(--text-primary)",
            }}
          >
            Operations
          </h1>
          <p
            style={{
              margin: 0,
              fontSize: "0.93rem",
              fontWeight: 500,
              lineHeight: 1.5,
              color: "var(--text-secondary)",
              maxWidth: "760px",
            }}
          >
            Ingest public web knowledge with Apify into the agentic knowledge base.
          </p>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))",
            gap: "18px",
            alignItems: "start",
          }}
        >
          <div style={cardStyle} className="delay-100 animate-fade-up">
            <div
              style={{
                height: "2px",
                background: "linear-gradient(90deg, #00d4aa, #7ea1ff)",
              }}
            />
            <form onSubmit={handleScrapeSubmit} style={{ padding: "1.5rem" }}>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "10px",
                  marginBottom: "1rem",
                }}
              >
                <div>
                  <h2 style={sectionTitleStyle}>Apify Web Ingestion</h2>
                  <p
                    style={{
                      margin: "0.35rem 0 0",
                      color: "var(--text-muted)",
                      fontSize: "0.83rem",
                      lineHeight: 1.5,
                    }}
                  >
                    Crawl public pages, normalize the extracted text, and index it into
                    OpenSearch through the existing ingestion flow.
                  </p>
                </div>
                {scrapeResult ? statusPill(scrapeResult.status) : null}
              </div>

              <div style={{ marginBottom: "1rem" }}>
                <label htmlFor="apify-urls" style={labelStyle}>
                  URLs
                </label>
                <textarea
                  id="apify-urls"
                  rows={6}
                  placeholder={"https://example.com\nhttps://example.com/docs"}
                  value={urlText}
                  onChange={(event) => setUrlText(event.target.value)}
                  style={{ ...inputStyle, resize: "vertical", minHeight: "132px" }}
                />
              </div>

              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "minmax(0, 1fr) 140px",
                  gap: "12px",
                }}
              >
                <div>
                  <label htmlFor="source-name" style={labelStyle}>
                    Source Name
                  </label>
                  <input
                    id="source-name"
                    type="text"
                    placeholder="example-site"
                    value={sourceName}
                    onChange={(event) => setSourceName(event.target.value)}
                    style={inputStyle}
                  />
                </div>

                <div>
                  <label htmlFor="max-pages" style={labelStyle}>
                    Max Pages
                  </label>
                  <input
                    id="max-pages"
                    type="number"
                    min={1}
                    max={100}
                    value={maxPages}
                    onChange={(event) => setMaxPages(event.target.value)}
                    style={inputStyle}
                  />
                </div>
              </div>

              <div
                style={{
                  display: "flex",
                  gap: "10px",
                  alignItems: "center",
                  marginTop: "1.2rem",
                  flexWrap: "wrap",
                }}
              >
                <button
                  type="submit"
                  disabled={scrapeLoading || parsedUrls.length === 0 || !sourceName.trim()}
                  style={{
                    padding: "12px 16px",
                    borderRadius: "12px",
                    border: "none",
                    background:
                      scrapeLoading || parsedUrls.length === 0 || !sourceName.trim()
                        ? "rgba(0,212,170,0.18)"
                        : "linear-gradient(135deg, #00d4aa 0%, #00aee5 100%)",
                    color: "white",
                    fontWeight: 700,
                    fontSize: "0.86rem",
                    cursor:
                      scrapeLoading || parsedUrls.length === 0 || !sourceName.trim()
                        ? "not-allowed"
                        : "pointer",
                  }}
                >
                  {scrapeLoading ? "Processing..." : "Start Scraping"}
                </button>

                {scrapeResult?.status === "running" ? (
                  <button
                    type="button"
                    onClick={handleRefreshStatus}
                    disabled={scrapeLoading}
                    style={{
                      padding: "12px 16px",
                      borderRadius: "12px",
                      border: "1px solid rgba(126,161,255,0.28)",
                      background: "rgba(126,161,255,0.08)",
                      color: "#7ea1ff",
                      fontWeight: 700,
                      fontSize: "0.86rem",
                      cursor: scrapeLoading ? "not-allowed" : "pointer",
                    }}
                  >
                    Refresh Status
                  </button>
                ) : null}
              </div>

              {scrapeError ? <div style={noteStyle("error")}>{scrapeError}</div> : null}

              {scrapeResult ? (
                <div style={noteStyle(scrapeResult.status === "succeeded" ? "success" : "info")}>
                  <div>
                    <strong>Run ID:</strong> {scrapeResult.runId}
                  </div>
                  <div>
                    <strong>Actor:</strong> {scrapeResult.actorId}
                  </div>
                  <div>
                    <strong>Source:</strong> {scrapeResult.sourceName}
                  </div>
                  <div>
                    <strong>Scraped pages:</strong> {scrapeResult.scrapedPages}
                  </div>
                  <div>
                    <strong>Indexed chunks:</strong> {scrapeResult.indexedChunks}
                  </div>
                  {scrapeResult.errors.length > 0 ? (
                    <div style={{ marginTop: "0.6rem" }}>
                      {scrapeResult.errors.map((item) => (
                        <div key={item}>{item}</div>
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : null}
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}
