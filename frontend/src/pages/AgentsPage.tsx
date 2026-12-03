import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Badge, Notice, PageHead, statusTone } from "../components/ui";
import { useAuth } from "../hooks/useAuth";
import { errorMessage, getAgents, patchAgent } from "../services/api";
import type { AgentInfo } from "../types/api";

export default function AgentsPage() {
  const { can } = useAuth();
  const nav = useNavigate();
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const load = () => getAgents().then(setAgents).catch((e) => setErr(errorMessage(e)));
  useEffect(() => { void load(); }, []);
  const toggle = async (a: AgentInfo) => {
    setErr(null);
    try { await patchAgent(a.id, !a.enabled); await load(); } catch (e) { setErr(errorMessage(e)); }
  };
  return (
    <div className="page">
      <PageHead title="Agent Management" sub="Status, capabilities and availability of every agent." />
      {err && <Notice tone="err">{err}</Notice>}
      <div className="card tablewrap" style={{ marginTop: 12 }}>
        <table className="t">
          <thead><tr><th>Agent</th><th>Status</th><th>Capabilities</th><th>Permission</th><th /></tr></thead>
          <tbody>{agents.map((a) => (
            <tr key={a.id}>
              <td><b>{a.name}</b><div style={{ color: "var(--text-muted)", fontSize: ".78rem" }}>{a.description}</div></td>
              <td><Badge tone={statusTone(a.enabled ? a.status : "disabled")}>{a.enabled ? a.status : "disabled"}</Badge></td>
              <td><div className="tags">{a.capabilities.map((c) => <span key={c} className="tag">{c}</span>)}</div></td>
              <td><code>{a.permission}</code></td>
              <td style={{ whiteSpace: "nowrap" }}>
                {a.permitted && a.enabled && <button className="btn sm" onClick={() => nav(`/assistant/${a.id}`)}>Open</button>}{" "}
                {can("agents:manage") && (a.can_disable
                  ? <button className="btn sm" onClick={() => void toggle(a)}>{a.enabled ? "Disable" : "Enable"}</button>
                  : <span className="tag">managed</span>)}
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}
