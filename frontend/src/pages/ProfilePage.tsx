import { Badge } from "../components/ui";
import { useAuth } from "../hooks/useAuth";

export default function ProfilePage() {
  const { me } = useAuth();
  if (!me) return <div className="page"><p className="sub">Loading…</p></div>;
  return <div className="page"><div className="page-head"><div><h1>My profile</h1><p className="sub">Personal account information and effective permissions.</p></div></div><div className="card"><div style={{ display: "flex", gap: 14, alignItems: "center" }}><div className="avatar" style={{ width: 52, height: 52, fontSize: "1.3rem" }}>{me.username[0]?.toUpperCase()}</div><div><b style={{ fontSize: "1.1rem" }}>{me.username}</b><div><Badge tone="accent">{me.tenant_role ?? me.role}</Badge></div></div></div><h4 style={{ margin: "18px 0 8px", color: "var(--text-muted)", fontSize: ".72rem", textTransform: "uppercase" }}>Effective permissions</h4><div className="tags">{me.permissions.map(p => <span key={p} className="tag">{p}</span>)}</div></div></div>;
}
