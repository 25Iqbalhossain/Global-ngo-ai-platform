import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Notice, PageHead, fmtDate } from "../components/ui";
import { deleteConversation, errorMessage, listConversations, renameConversation } from "../services/api";
import type { ConversationSummary } from "../types/api";

export default function HistoryPage() {
  const nav = useNavigate();
  const [items, setItems] = useState<ConversationSummary[] | null>(null);
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const load = (s = q) => listConversations(s).then(setItems).catch((e) => setErr(errorMessage(e)));
  useEffect(() => { const t = setTimeout(() => void load(q), 250); return () => clearTimeout(t); /* eslint-disable-next-line */ }, [q]);
  const open = (c: ConversationSummary) => nav(`/assistant/${c.agent_id && c.agent_id !== "auto" ? c.agent_id : "ngo"}?c=${c.id}`);
  const rename = async (c: ConversationSummary) => {
    const t = window.prompt("Rename conversation", c.title); if (!t?.trim()) return;
    try { await renameConversation(c.id, t.trim()); await load(); } catch (e) { setErr(errorMessage(e)); }
  };
  const del = async (c: ConversationSummary) => {
    if (!window.confirm("Delete this conversation?")) return;
    try { await deleteConversation(c.id); await load(); } catch (e) { setErr(errorMessage(e)); }
  };
  return (
    <div className="page">
      <PageHead title="Conversation History" sub="Your past conversations." />
      <input className="in" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search conversations" style={{ maxWidth: 360, marginBottom: 14 }} />
      {err && <Notice tone="err">{err}</Notice>}
      {items && !items.length && <p className="sub">No conversations yet.</p>}
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {items?.map((c) => (
          <div key={c.id} className="card" style={{ display: "flex", gap: 12, alignItems: "center", padding: "12px 16px" }}>
            <button className="chip-btn" style={{ flex: 1, background: "none", border: 0 }} onClick={() => open(c)}>
              <b>{c.title || "Untitled"}</b><div style={{ color: "var(--text-muted)", fontSize: ".74rem" }}>{fmtDate(c.updated_at)}{c.message_count != null && ` · ${c.message_count} messages`}</div>
            </button>
            <button className="btn sm" onClick={() => void rename(c)}>Rename</button>
            <button className="btn sm danger" onClick={() => void del(c)}>Delete</button>
          </div>
        ))}
      </div>
    </div>
  );
}
