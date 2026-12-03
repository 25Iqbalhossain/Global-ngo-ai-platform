import { useEffect, useRef, useState } from "react";
import ReportView from "../components/ReportView";
import { Notice, PageHead } from "../components/ui";
import { buildReport, errorMessage, getExamples, parseQuestion } from "../services/api";
import type { AnalyticsGroup, ParsePreview, Report, ReportLang } from "../types/api";

export default function AnalyticsPage() {
  const [groups, setGroups] = useState<AnalyticsGroup[]>([]);
  const [text, setText] = useState("");
  const [lang, setLang] = useState<ReportLang>("en");
  const [preview, setPreview] = useState<ParsePreview | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = useRef(0);

  useEffect(() => { getExamples().then(setGroups).catch((e) => setErr(errorMessage(e))); }, []);
  useEffect(() => {
    if (text.trim().length < 3) { setPreview(null); return; }
    const ac = new AbortController();
    const t = setTimeout(() => { parseQuestion(text, lang, ac.signal).then(setPreview).catch(() => setPreview(null)); }, 350);
    return () => { clearTimeout(t); ac.abort(); };
  }, [text, lang]);

  const go = async (q: string) => {
    const query = q.trim(); if (!query) return;
    setText(query); setBusy(true); setErr(null);
    const id = ++run.current;
    try { const r = await buildReport(query, lang); if (id === run.current) setReport(r); }
    catch (e) { if (id === run.current) { setErr(errorMessage(e)); setReport(null); } }
    finally { if (id === run.current) setBusy(false); }
  };

  return (
    <div className="page">
      <PageHead title="Analytics & Reports" sub="Deterministic, read-only reports from your reporting database."
        right={<select className="in" style={{ width: "auto" }} value={lang} onChange={(e) => setLang(e.target.value as ReportLang)} aria-label="Language"><option value="en">English</option><option value="bn">বাংলা</option></select>} />
      <form className="card" onSubmit={(e) => { e.preventDefault(); void go(text); }} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", gap: 10 }}>
          <input className="in" value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. foreign experts by country" aria-label="Question" maxLength={2000} />
          <button className="btn primary" disabled={busy || !text.trim()}>{busy ? "Building…" : "Build report"}</button>
        </div>
        {preview && (
          <div className="echo" aria-label="Understood as">
            {preview.chips.map((c, i) => <span key={i} className="tk entity">{c.label}: {c.value}</span>)}
            {preview.spec.unknown_words?.map((w) => <span key={w} className="tk unknown">{w}?</span>)}
          </div>
        )}
      </form>
      {err && <div style={{ marginTop: 14 }}><Notice tone="err">{err}</Notice></div>}
      {report && <div className="card" style={{ marginTop: 16 }}><ReportView report={report} onAsk={(q) => void go(q)} /></div>}
      {!report && !busy && groups.map((g) => (
        <div key={g.id} style={{ marginTop: 18 }}>
          <h3 style={{ fontSize: ".85rem", color: "var(--text-secondary)", margin: "0 0 8px" }}>{lang === "bn" ? g.label : g.label_en}</h3>
          <div className="tags">{g.items.map((q) => <button key={q} className="chip-btn" onClick={() => void go(q)}>{q}</button>)}</div>
        </div>
      ))}
    </div>
  );
}
