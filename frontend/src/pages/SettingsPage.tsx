import { useEffect, useState } from "react";
import { Badge, Notice, PageHead, statusTone } from "../components/ui";
import { useAuth } from "../hooks/useAuth";
import { errorMessage, getHealth, getSystemInfo } from "../services/api";
import type { HealthResponse, SystemInfo } from "../types/api";

export default function SettingsPage() {
  const { can } = useAuth();
  const [theme, setTheme] = useState(() => document.documentElement.getAttribute("data-theme") || "dark");
  const [lang, setLang] = useState(() => { try { return localStorage.getItem("ngo.reportLang") || ""; } catch { return ""; } });
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    getHealth().then(setHealth).catch((e) => setErr(errorMessage(e)));
    if (can("system:read")) getSystemInfo().then(setInfo).catch(() => undefined);
  }, [can]);
  const pickTheme = (t: string) => { setTheme(t); document.documentElement.setAttribute("data-theme", t); try { localStorage.setItem("ngo.theme", t); } catch { /* ignore */ } };
  const pickLang = (v: string) => { setLang(v); try { localStorage.setItem("ngo.reportLang", v); } catch { /* ignore */ } };
  return (
    <div className="page">
      <PageHead title="Settings" />
      <div className="card" style={{ display: "grid", gap: 14, maxWidth: 520 }}>
        <label>Theme<select className="in" value={theme} onChange={(e) => pickTheme(e.target.value)}><option value="dark">Dark</option><option value="light">Light</option></select></label>
        <label>Default report language<select className="in" value={lang} onChange={(e) => pickLang(e.target.value)}><option value="">Auto (follow question)</option><option value="bn">বাংলা</option><option value="en">English</option></select></label>
      </div>
      <h3 style={{ margin: "24px 0 8px" }}>System health {health && <Badge tone={statusTone(health.status)}>{health.status}</Badge>}</h3>
      {err && <Notice tone="err">{err}</Notice>}
      {health && (
        <div className="card tablewrap"><table className="t"><tbody>
          {Object.entries(health.subsystems).map(([k, v]) => (
            <tr key={k}><td><b>{k}</b></td><td><Badge tone={statusTone(v.status)}>{v.status}</Badge></td><td style={{ color: "var(--text-muted)" }}>{v.error ?? ""}</td></tr>
          ))}</tbody></table></div>
      )}
      {info && (
        <div className="card" style={{ marginTop: 16 }}>
          <b>{info.platform}</b> v{info.version} · {info.environment}
          <div className="tags" style={{ marginTop: 8 }}>{Object.entries(info.features).map(([k, v]) => <span key={k} className="tag">{k}: {String(v)}</span>)}</div>
        </div>
      )}
    </div>
  );
}
