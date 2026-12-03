import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import ChatView from "../components/ChatView";
import { deleteConversation, errorMessage, getAgents, listConversations } from "../services/api";
import type { AgentInfo, ConversationSummary, ReportLang } from "../types/api";

const suggestions = ["Analyze our programme data.", "Search organizational policies.", "Check weather for a field visit.", "Research current humanitarian information."];

export default function AssistantPage() {
  const [params, setParams] = useSearchParams();
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("ngo");
  const [reportLang, setReportLang] = useState<ReportLang | null>(null);
  const [error, setError] = useState<string | null>(null);
  const conversationId = params.get("c");

  useEffect(() => {
    Promise.all([getAgents(), listConversations()]).then(([a, c]) => { setAgents(a); setConversations(c); }).catch((e) => setError(errorMessage(e)));
  }, []);

  const availableModes = useMemo(() => agents.filter((a) => a.id === "ngo" || (a.enabled && a.permitted)), [agents]);
  const activeAgent = agents.find((a) => a.id === mode) ?? agents.find((a) => a.id === "ngo");
  const newChat = () => setParams({}, { replace: true });
  const removeConversation = async (id: string) => {
    try { await deleteConversation(id); setConversations((items) => items.filter((item) => item.id !== id)); if (conversationId === id) newChat(); }
    catch (e) { setError(errorMessage(e)); }
  };

  return (
    <main className="assistant-workspace">
      <aside className="assistant-sidebar" aria-label="Conversation history">
        <div className="assistant-sidebar-head"><div><span className="eyebrow">INTELLIGENCE WORKSPACE</span><h1>AI Assistant</h1></div><button className="icon-btn" onClick={newChat} aria-label="Start a new conversation">+</button></div>
        <button className="btn primary assistant-new-chat" onClick={newChat}>+ New conversation</button>
        <input className="in assistant-search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search conversations" aria-label="Search conversations" />
        <div className="conversation-list">
          {conversations.filter((c) => !query || c.title.toLowerCase().includes(query.toLowerCase())).map((c) => <div key={c.id} className={`conversation-row ${conversationId === c.id ? "active" : ""}`}><button onClick={() => setParams({ c: c.id }, { replace: true })}><strong>{c.title || "Untitled conversation"}</strong><small>{new Date(c.updated_at).toLocaleDateString()}</small></button><button className="conversation-delete" onClick={() => void removeConversation(c.id)} aria-label={`Delete ${c.title || "conversation"}`}>x</button></div>)}
          {!conversations.length && <p className="empty-copy">Your conversations will appear here.</p>}
        </div>
      </aside>
      <section className="assistant-main">
        <header className="assistant-toolbar"><div><span className="eyebrow">NGO MOTHER AGENT</span><strong>Organization intelligence</strong></div><div className="assistant-controls"><select className="in" value={mode} onChange={(e) => setMode(e.target.value)} aria-label="Assistant mode"><option value="ngo">NGO Assistant - Automatic</option>{availableModes.filter((a) => a.id !== "ngo").map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select><select className="in language-select" value={reportLang ?? ""} onChange={(e) => setReportLang((e.target.value as ReportLang) || null)} aria-label="Response language"><option value="">Language: auto</option><option value="en">English</option><option value="bn">Bangla</option></select></div></header>
        {error && <div className="notice err assistant-notice">{error}</div>}
        <ChatView key={`${mode}:${conversationId ?? "new"}`} agent={activeAgent} agentId={mode} conversationId={conversationId} onConversation={(id) => { setParams({ c: id }, { replace: true }); void listConversations().then(setConversations).catch(() => undefined); }} reportLang={reportLang} />
        {!conversationId && <div className="assistant-suggestions" aria-label="Suggested questions">{suggestions.map((suggestion) => <button key={suggestion} className="chip-btn" onClick={() => window.dispatchEvent(new CustomEvent("assistant-suggestion", { detail: suggestion }))}>{suggestion}</button>)}</div>}
      </section>
    </main>
  );
}
