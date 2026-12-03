import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import ChatView from "../components/ChatView";
import { errorMessage, getAgents } from "../services/api";
import type { AgentInfo, ReportLang } from "../types/api";
import { Badge, statusTone } from "../components/ui";

export default function ChatPage() {
  const { agentId = "ngo" } = useParams();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const [agent, setAgent] = useState<AgentInfo | undefined>();
  const [err, setErr] = useState<string | null>(null);
  const [lang, setLang] = useState<ReportLang | "">(() => { try { return (localStorage.getItem("ngo.reportLang") as ReportLang) || ""; } catch { return ""; } });
  const conv = sp.get("c");
  useEffect(() => { getAgents().then((l) => setAgent(l.find((a) => a.id === agentId))).catch((e) => setErr(errorMessage(e))); }, [agentId]);
  const setL = (v: string) => { setLang(v as ReportLang | ""); try { localStorage.setItem("ngo.reportLang", v); } catch { /* ignore */ } };
  return (
    <div className="page chat">
      <div className="chat-head">
        <Link className="btn sm" to="/assistant">←</Link>
        <h2>{agent?.name ?? agentId}</h2>
        {agent && <Badge tone={statusTone(agent.enabled ? agent.status : "disabled")}>{agent.enabled ? agent.status : "disabled"}</Badge>}
        <span style={{ flex: 1 }} />
        {(agentId === "analytics" || agentId === "ngo") && (
          <select className="in" style={{ width: "auto" }} aria-label="Report language" value={lang} onChange={(e) => setL(e.target.value)}>
            <option value="">Report: auto</option><option value="bn">বাংলা</option><option value="en">English</option>
          </select>
        )}
        <button className="btn sm" onClick={() => { setSp({}); nav(`/assistant/${agentId}`); }}>New chat</button>
      </div>
      {err && <div className="notice err" style={{ margin: 14 }}>{err}</div>}
      {agent && !agent.enabled
        ? <div className="notice warn" style={{ margin: 14 }}>This agent is disabled by an administrator.</div>
        : <ChatView key={`${agentId}`} agent={agent} agentId={agentId} conversationId={conv} reportLang={lang || null}
            onConversation={(id) => setSp({ c: id }, { replace: true })} />}
    </div>
  );
}
