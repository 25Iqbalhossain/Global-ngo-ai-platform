import { useMemo, type ReactNode } from "react";
import type { Source } from "../types/api";

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** Escape everything, then re-allow only <b>/<strong>/<i>/<br> (used for server-built insight HTML). */
export function safeInline(html: string): string {
  return esc(html)
    .replace(/&lt;(\/?)(b|strong|i|em)&gt;/gi, "<$1$2>")
    .replace(/&lt;br\s*\/?&gt;/gi, "<br>");
}

function inlineMd(s: string): string {
  let o = esc(s);
  o = o.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
  o = o.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_m, t, u) => `<a href="${u}" target="_blank" rel="noopener noreferrer nofollow">${t}</a>`);
  return o;
}

/** Minimal, XSS-safe markdown: paragraphs, bullet/numbered lists, **bold**, http(s) links. */
export function Markdown({ text }: { text: string }) {
  const html = useMemo(() => {
    const out: string[] = [];
    let list: "ul" | "ol" | null = null;
    const close = () => { if (list) { out.push(`</${list}>`); list = null; } };
    for (const raw of (text || "").split("\n")) {
      const line = raw.trimEnd();
      const b = /^\s*[-*•]\s+(.*)$/.exec(line);
      const n = /^\s*\d+[.)]\s+(.*)$/.exec(line);
      if (b || n) {
        const kind = b ? "ul" : "ol";
        if (list !== kind) { close(); out.push(`<${kind}>`); list = kind; }
        out.push(`<li>${inlineMd((b || n)![1])}</li>`);
      } else if (!line.trim()) close();
      else { close(); out.push(`<p>${inlineMd(line)}</p>`); }
    }
    close();
    return out.join("");
  }, [text]);
  return <div dangerouslySetInnerHTML={{ __html: html }} />;
}

export function Badge({ tone, children }: { tone?: string; children: ReactNode }) {
  return <span className={`badge ${tone ?? ""}`}>{children}</span>;
}

export const statusTone = (s: string) => (s === "ok" ? "ok" : s === "degraded" ? "degraded" : s === "disabled" ? "" : "down");

export function Notice({ tone, children }: { tone?: "err" | "warn"; children: ReactNode }) {
  return <div className={`notice ${tone ?? ""}`} role={tone === "err" ? "alert" : undefined}>{children}</div>;
}

export function Sources({ sources }: { sources: Source[] }) {
  if (!sources?.length) return null;
  return (
    <div className="sources">
      <h4>Sources</h4>
      {sources.map((s, i) => {
        const inner = (
          <>
            <span className="badge">{s.type}</span>
            <span><b>{s.title || s.url || "source"}</b>{s.snippet && <small>{s.snippet.slice(0, 200)}</small>}</span>
          </>
        );
        const safe = s.url && /^https?:\/\//i.test(s.url);
        return safe
          ? <a key={i} className="src" href={s.url!} target="_blank" rel="noopener noreferrer nofollow">{inner}</a>
          : <div key={i} className="src">{inner}</div>;
      })}
    </div>
  );
}

export function PageHead({ title, sub, right }: { title: string; sub?: string; right?: ReactNode }) {
  return (
    <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "flex-start", flexWrap: "wrap" }}>
      <div><h1>{title}</h1>{sub && <p className="sub">{sub}</p>}</div>
      {right}
    </div>
  );
}

export function fmtDate(s: string): string {
  const d = new Date(s);
  return isNaN(+d) ? s : d.toLocaleString();
}
