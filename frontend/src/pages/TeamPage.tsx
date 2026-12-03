import { useEffect, useState, type FormEvent } from "react";
import { Notice, PageHead } from "../components/ui";
import { httpClient, isHttpApiError } from "../services/httpClient";

type Member = { username: string; role: string };
type Invite = { id: string; email: string; role: string; expires_at: string; accepted_at?: string | null };
const message = (error: unknown) => isHttpApiError(error) ? error.message : "The request could not be completed.";

export default function TeamPage() {
  const [members, setMembers] = useState<Member[]>([]); const [invites, setInvites] = useState<Invite[]>([]);
  const [email, setEmail] = useState(""); const [role, setRole] = useState("member"); const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null); const [loading, setLoading] = useState(true);
  const load = async () => { setLoading(true); setError(null); try { const [m, i] = await Promise.all([httpClient.get<{ members: Member[] }>("/members"), httpClient.get<{ invites: Invite[] }>("/invites")]); setMembers(m.data.members); setInvites(i.data.invites); } catch (e) { setError(message(e)); } finally { setLoading(false); } };
  useEffect(() => { const timer = window.setTimeout(() => { void load(); }, 0); return () => window.clearTimeout(timer); }, []);
  const invite = async (event: FormEvent) => { event.preventDefault(); setToken(null); setError(null); try { const result = await httpClient.post<{ token: string }>("/invites", { email, role }); setToken(result.data.token); setEmail(""); await load(); } catch (e) { setError(message(e)); } };
  return <div className="page"><PageHead title="Team & invitations" sub="Manage tenant members and create expiring, single-use invitation links." />
    {error && <Notice tone="err">{error}</Notice>}{token && <Notice tone="warn">Copy this invitation token now. It is shown once and is not stored in the browser: <code>{token}</code></Notice>}
    <div className="grid3" style={{ marginTop: 12 }}><form className="card" onSubmit={(e) => void invite(e)}><h3 style={{ marginTop: 0 }}>Invite member</h3><label>Email or account name<input className="in" required value={email} onChange={(e) => setEmail(e.target.value)} /></label><label style={{ display: "block", marginTop: 10 }}>Role<select className="in" value={role} onChange={(e) => setRole(e.target.value)}><option value="member">Member</option><option value="analyst">Analyst</option><option value="admin">Admin</option></select></label><button className="btn primary" style={{ marginTop: 12 }} type="submit">Create invitation</button></form>
      <div className="card" style={{ gridColumn: "span 2" }}><h3 style={{ marginTop: 0 }}>Members</h3>{loading ? <p>Loading team…</p> : <div className="tablewrap"><table className="t"><thead><tr><th>Account</th><th>Role</th></tr></thead><tbody>{members.length ? members.map((m) => <tr key={m.username}><td>{m.username}</td><td>{m.role}</td></tr>) : <tr><td colSpan={2}>No members found.</td></tr>}</tbody></table></div>}</div></div>
    <div className="card tablewrap" style={{ marginTop: 16 }}><h3 style={{ marginTop: 0 }}>Invitation history</h3><table className="t"><thead><tr><th>Recipient</th><th>Role</th><th>Expires</th><th>Status</th></tr></thead><tbody>{invites.length ? invites.map((i) => <tr key={i.id}><td>{i.email}</td><td>{i.role}</td><td>{new Date(i.expires_at).toLocaleString()}</td><td>{i.accepted_at ? "Accepted" : "Pending"}</td></tr>) : <tr><td colSpan={4}>No invitations created.</td></tr>}</tbody></table></div>
  </div>;
}
