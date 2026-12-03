import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { errorMessage, getConversation, streamChat } from "../services/api";
import type { AgentInfo, ChatResponse, ReportLang, Routing, Source, Report } from "../types/api";
import ReportView from "./ReportView";
import { Badge, Markdown, Sources } from "./ui";

interface Msg {
  id: string; role: "user" | "bot"; text: string; agent?: string; routing?: Routing; sources?: Source[];
  analytics?: Report | null; warnings?: string[]; error?: boolean; pending?: boolean;
}
let seq = 0;
const nid = () => `m${++seq}`;

export default function ChatView({ agent, agentId, conversationId, onConversation, reportLang }: {
  agent?: AgentInfo; agentId: string; conversationId: string | null;
  onConversation: (id: string) => void; reportLang: ReportLang | null;
}) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const convRef = useRef<string | null>(conversationId);
  const abort = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => { convRef.current = conversationId; }, [conversationId]);

  useEffect(() => {
    setLoadErr(null);
    if (!conversationId) { setMsgs([]); return; }
    if (msgs.some((m) => m.pending) || busy) return; // don't clobber a live stream
    let live = true;
    getConversation(conversationId).then((c) => {
      if (!live) return;
      setMsgs(c.messages.map((m) => ({
        id: m.id, role: m.role === "user" ? "user" : "bot", text: m.content, agent: m.agent_id ?? undefined,
        routing: m.payload?.routing, sources: m.payload?.sources, analytics: m.payload?.analytics,
        warnings: m.payload?.warnings, error: m.payload?.status === "error",
      })));
    }).catch((e) => live && setLoadErr(errorMessage(e)));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId]);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs]);
  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => {
    const onSuggestion = (event: Event) => setText((event as CustomEvent<string>).detail || "");
    window.addEventListener("assistant-suggestion", onSuggestion);
    return () => window.removeEventListener("assistant-suggestion", onSuggestion);
  }, []);

  const send = useCallback(async (raw: string) => {
    const message = raw.trim();
    if (!message || busy) return;
    const botId = nid();
    setMsgs((m) => [...m, { id: nid(), role: "user", text: message }, { id: botId, role: "bot", text: "", pending: true }]);
    setText(""); setBusy(true);
    const ac = new AbortController(); abort.current = ac;
    const patch = (p: Partial<Msg>) => setMsgs((ms) => ms.map((m) => (m.id === botId ? { ...m, ...p } : m)));
    try {
      await streamChat({ agentId, message, conversationId: convRef.current, reportLang }, (e) => {
        if (e.type === "start") { convRef.current = e.conversation_id; onConversation(e.conversation_id); }
        else if (e.type === "routing") patch({ routing: e as Routing });
        else if (e.type === "chunk") setMsgs((ms) => ms.map((m) => (m.id === botId ? { ...m, text: m.text + e.text } : m)));
        else if (e.type === "done") {
          const r: ChatResponse = e.response;
          convRef.current = r.conversation_id;
          patch({ pending: false, text: r.answer, agent: r.agent_id, routing: r.routing, sources: r.sources,
            analytics: r.analytics, warnings: r.warnings, error: r.status === "error" });
        } else if (e.type === "error") patch({ pending: false, error: true, text: e.message });
      }, ac.signal);
      setMsgs((ms) => ms.map((m) => (m.id === botId && m.pending ? { ...m, pending: false, error: !m.text, text: m.text || "No response was returned." } : m)));
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      patch({ pending: false, error: true, text: errorMessage(err) });
    } finally { setBusy(false); }
  }, [agentId, busy, onConversation, reportLang]);

  const submit = (e: FormEvent) => { e.preventDefault(); void send(text); };
  const key = (e: KeyboardEvent<HTMLTextAreaElement>) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(text); } };

  return (
    <>
      <div className="chat-scroll">
        <div className="chat-inner">
          {loadErr && <div className="notice err">{loadErr}</div>}
          {!msgs.length && !loadErr && (
            <div className="card">
              <b>{agent?.name ?? "Assistant"}</b>
              <p style={{ color: "var(--text-secondary)", margin: "6px 0 12px" }}>{agent?.description}</p>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-start" }}>
                {(agent?.example_prompts ?? []).slice(0, 5).map((p) => <button key={p} className="chip-btn" onClick={() => void send(p)}>{p}</button>)}
              </div>
            </div>
          )}
          {msgs.map((m) => (
            <div key={m.id} className={`msg ${m.role}`}>
              {m.role === "user" ? <div className="bubble">{m.text}</div> : (
                <>
                  {m.routing && (
                    <div className="route-chip">
                      <Badge tone="accent">{m.agent ?? m.routing.agents_invoked[0] ?? "agent"}</Badge>
                      <span>{m.routing.strategy === "explicit" ? "selected" : `auto · ${m.routing.intent}`}</span>
                      {m.routing.chain && <span>chain: {m.routing.chain}</span>}
                    </div>
                  )}
                  {m.pending && !m.text ? <div className="bubble typing"><span /><span /><span /></div>
                    : m.error ? <div className="notice err">{m.text}</div>
                    : <div className="bubble"><Markdown text={m.text} /></div>}
                  {m.analytics && !m.analytics.error && <div className="card"><ReportView report={m.analytics} onAsk={(q) => void send(q)} /></div>}
                  {m.sources && <Sources sources={m.sources} />}
                  {m.warnings?.map((w, i) => <div key={i} className="notice warn">{w}</div>)}
                </>
              )}
            </div>
          ))}
          <div ref={endRef} />
        </div>
      </div>
      <div className="composer">
        <form onSubmit={submit}>
          <textarea className="in" rows={1} value={text} maxLength={2000} placeholder="Ask in English, বাংলা or Banglish…" aria-label="Message"
            onChange={(e) => setText(e.target.value)} onKeyDown={key} disabled={busy} style={{ resize: "none", maxHeight: 140 }} />
          {busy ? <button type="button" className="btn" onClick={() => abort.current?.abort()}>Stop</button>
            : <button className="btn primary" disabled={!text.trim()}>Send</button>}
        </form>
      </div>
    </>
  );
}
